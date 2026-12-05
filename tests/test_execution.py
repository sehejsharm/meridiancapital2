import os
import time
from datetime import datetime, timedelta

import pandas as pd
import pytest

from config.settings import DEFAULT_SETTINGS as S
from execution.risk import HARD_MAX_OPS, KillSwitch, RateLimiter
from execution.scheduler import IST
from execution.trader import Trader, load_state
from tests.conftest import make_bars


def test_rate_limiter_hard_capped_below_ten_per_second():
    rl = RateLimiter(50)                       # config asks for 50/s ...
    assert rl.rate == HARD_MAX_OPS < 10        # ... the system never exceeds 9/s
    t = time.monotonic()
    for _ in range(10):
        rl.acquire()
    assert time.monotonic() - t >= 9 / HARD_MAX_OPS - 0.05


def test_kill_switch_daily_loss_and_drawdown(tmp_path):
    state, path = {}, str(tmp_path / "s.json")
    ks = KillSwitch(S, state, path)
    assert not ks.evaluate(50_000, "2026-07-01").halt
    d = ks.evaluate(48_400, "2026-07-01")                  # -3.2% on the day
    assert d.halt and not d.permanent
    assert not ks.evaluate(48_400, "2026-07-02").halt      # new day: re-armed
    d = ks.evaluate(42_400, "2026-07-03")                  # -15.2% from the 50k peak
    assert d.halt and d.permanent
    assert ks.evaluate(60_000, "2026-07-04").halt          # stays halted until reset


def test_kill_file(tmp_path):
    path = str(tmp_path / "s.json")
    open(tmp_path / "KILL", "w").close()
    assert KillSwitch(S, {}, path).evaluate(50_000, "2026-07-01").halt
    KillSwitch.reset(path)
    assert not os.path.exists(tmp_path / "KILL")


class _ScriptedTrader(Trader):
    """Trader whose market data is injected by the test instead of downloaded."""

    def refresh_data(self, force=False):
        pass


def _uptrend_with_dip(n=400):
    b = make_bars(n=n, seed=11, drift=0.0015, vol=0.004, price=9000)
    # last 12 closes slide down to a fresh 10-day low while staying above the 200-day EMA
    for k in range(12):
        i = n - 12 + k
        b.iloc[i, b.columns.get_loc("close")] = b["close"].iloc[n - 13] * (1 - 0.003 * (k + 1))
        b.iloc[i, b.columns.get_loc("open")] = b["close"].iloc[i] * 1.001
        b.iloc[i, b.columns.get_loc("high")] = b["close"].iloc[i] * 1.003
        b.iloc[i, b.columns.get_loc("low")] = b["close"].iloc[i] * 0.997
    b["raw_close"] = b["close"]
    return b


def test_paper_cycle_entry_stop_and_stop_out(tmp_path):
    from dataclasses import replace
    import strategies as ST
    settings = replace(S, universe=("GOLD",), execution=replace(S.execution, log_dir=str(tmp_path)))
    b = _uptrend_with_dip()
    st = ST.default()
    assert st.signals(b)["entry"].iloc[-1] == 1                     # scenario fires an entry

    path = str(tmp_path / "paper.json")
    tr = _ScriptedTrader(settings, st, path, live=False, broker_name="paper")
    tr.bars = {"GOLD": b}
    day = b.index[-1].date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    now = datetime(day.year, day.month, day.day, 9, 10, tzinfo=IST)
    tr.cycle(now)

    pos = tr.state["positions"]["GOLD"]
    assert pos["symbol"] == "GOLDPETAL" and pos["direction"] == 1
    assert pos["stop_quote"] < pos["entry_quote"]
    stop = tr.broker.order(pos["stop_order_id"])
    assert stop.order_type == "SL" and stop.status == "TRIGGER_PENDING"
    assert tr.broker.funds()["margin_used"] <= 0.6 * 50_000

    # price collapses below the stop on the next poll -> stop fills, trade recorded
    b2 = b.copy()
    b2.loc[b2.index[-1], "raw_close"] = pos["stop_quote"] * 0.99
    tr.bars = {"GOLD": b2}
    tr.cycle(now + timedelta(hours=2))
    assert "GOLD" not in tr.state["positions"]
    assert tr.state["trades"][-1]["exit_reason"] == "stop"
    assert tr.state["trades"][-1]["gross_pnl"] < 0
    # re-running the same day does not re-enter on the already processed candle
    tr.cycle(now + timedelta(hours=3))
    assert "GOLD" not in tr.state["positions"]
    assert load_state(path)["last_bar"]["GOLD"] == str(b.index[-1].date())


def test_live_mode_guards():
    from execution.trader import run_trader
    with pytest.raises(SystemExit):
        run_trader(S, live=True, broker_name="zerodha", once=True, confirm_live=False,
                   strategy_name=None, params={}, state_path="/tmp/x.json")
    with pytest.raises(SystemExit):     # no static IP configured
        run_trader(S, live=True, broker_name="zerodha", once=True, confirm_live=True,
                   strategy_name=None, params={}, state_path="/tmp/x.json")
