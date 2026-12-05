import os

import pytest

from config.settings import RiskModel
from execution.audit import AuditLog
from execution.models import Order
from execution.rate_limiter import RateLimiter
from execution.risk import KillSwitch, pre_trade_check


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, d):
        self.t += d


def test_rate_limiter_stays_below_sebi_threshold():
    with pytest.raises(ValueError):
        RateLimiter(10.0)
    clk = FakeClock()
    rl = RateLimiter(5.0, max_per_day=1000, clock=clk, sleep=clk.sleep)
    for _ in range(50):
        rl.acquire()
    # 50 orders: 5 from the initial bucket, 45 refilled at 5/s -> at least 9 seconds
    assert clk.t >= 9.0 - 1e-9
    assert 50 / clk.t < 10


def test_rate_limiter_daily_cap():
    clk = FakeClock()
    rl = RateLimiter(5.0, max_per_day=3, clock=clk, sleep=clk.sleep)
    for _ in range(3):
        rl.acquire()
    with pytest.raises(RuntimeError):
        rl.acquire()


def test_kill_switch_daily_and_drawdown(tmp_path):
    ks = KillSwitch(RiskModel(), str(tmp_path))
    assert ks.update(50_000, "2026-01-01") == []
    ev = ks.update(48_000, "2026-01-02")                  # -4% in a day
    assert any("DAILY_LOSS" in e for e in ev)
    assert ks.entries_allowed("2026-01-02")[0] is False
    assert ks.entries_allowed("2026-01-03")[0] is True
    ev = ks.update(42_000, "2026-01-05")                  # -16% from the 50k peak
    assert any("HALT" in e for e in ev)
    assert ks.entries_allowed("2026-02-01")[0] is False
    ks.reset()
    assert ks.entries_allowed("2026-02-01")[0] is True


def test_manual_kill_file(tmp_path):
    ks = KillSwitch(RiskModel(), str(tmp_path))
    open(os.path.join(tmp_path, "KILL"), "w").close()
    assert ks.orders_allowed()[0] is False


def test_pre_trade_checks():
    r = RiskModel()
    ok = pre_trade_check(Order("NIFTYBEES", "BUY", 10), 50_000, 290.0, {"NIFTYBEES"}, [], r, 0)
    assert ok[0]
    assert not pre_trade_check(Order("XYZ", "BUY", 10), 50_000, 290.0, {"NIFTYBEES"}, [], r, 0)[0]
    assert not pre_trade_check(Order("NIFTYBEES", "BUY", 100), 50_000, 290.0, {"NIFTYBEES"}, [], r, 0)[0]  # > cap
    assert not pre_trade_check(Order("NIFTYBEES", "BUY", 0), 50_000, 290.0, {"NIFTYBEES"}, [], r, 0)[0]
    dup = [Order("NIFTYBEES", "BUY", 5)]
    assert not pre_trade_check(Order("NIFTYBEES", "BUY", 5), 50_000, 290.0, {"NIFTYBEES"}, dup, r, 0)[0]


def test_audit_chain_detects_tampering(tmp_path):
    path = os.path.join(tmp_path, "audit.jsonl")
    log = AuditLog(path)
    for i in range(5):
        log.log("order", i=i)
    assert AuditLog.verify(path)
    lines = open(path).read().splitlines()
    lines[2] = lines[2].replace('"i": 2', '"i": 9')
    open(path, "w").write("\n".join(lines) + "\n")
    assert not AuditLog.verify(path)


def test_runner_uses_last_complete_bar_and_runs_once_per_day(tmp_path):
    """A feed that publishes today's bar without closes must not blank out every instrument."""
    import copy

    import numpy as np
    import pandas as pd

    from config.settings import DEFAULT
    from data.panel import Panel
    from execution.runner import Runner, last_complete_bar

    T, N = 300, 3
    dates = pd.bdate_range("2024-01-01", periods=T)
    C = 100 * np.cumprod(1 + np.full((T, N), 0.001), axis=0)
    C[-1] = np.nan                                     # today's bar: open/high/low but no close
    O, H, L = C.copy(), C * 1.01, C * 0.99
    O[-1], H[-1], L[-1] = C[-2], C[-2] * 1.01, C[-2] * 0.99
    p = Panel(dates, ["NIFTYBEES", "BANKBEES", "GOLDBEES"], O, H, L, C, np.full((T, N), 1e6), np.ones((T, N)),
              np.full(T, 100.0), np.isfinite(C))
    assert last_complete_bar(p) == T - 2

    s = copy.deepcopy(DEFAULT)
    s.state_dir = str(tmp_path)
    r = Runner({"strategy": "E3_etf_trend_rotation", "params": {"lookback": 63, "top_k": 2, "stop_atr": 3.0}},
               "paper", settings=s, state_dir=str(tmp_path))
    out = r.end_of_day(p)
    assert out["date"] == str(dates[-2].date())
    assert any("latest_bar_incomplete" in e for e in out["events"])
    assert len(out["orders"]) == 2                     # the two top-ranked ETFs, decided on the last complete bar
    again = r.end_of_day(p)
    assert any("already_processed" in e for e in again["events"]) and again["orders"] == []
