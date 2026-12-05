"""Engine behaviour on a hand-built two-stock panel."""
import numpy as np
import pandas as pd
import pytest

from backtest import engine
from backtest.engine import Signals
from config.settings import Settings
from data.panel import Panel


def make_panel(O, H, L, C):
    T, N = O.shape
    dates = pd.bdate_range("2024-01-01", periods=T)
    V = np.full((T, N), 1e6)
    return Panel(dates, [f"S{j}" for j in range(N)], O, H, L, C, V, np.ones((T, N)), np.full(T, 100.0),
                 np.ones((T, N), bool))


def zero_cost_settings():
    s = Settings()
    c = s.costs
    c.stt_delivery_pct = c.exchange_txn_pct = c.sebi_fee_pct = c.stamp_delivery_buy_pct = 0.0
    c.dp_charge_per_sell = 0.0
    c.slippage_pct = 0.0
    s.risk.risk_per_trade = 0.01
    s.risk.max_alloc_per_position = 1.0
    return s


def flat(T=10, N=1, px=100.0):
    a = np.full((T, N), px)
    return a.copy(), a.copy() + 1, a.copy() - 1, a.copy()


def test_signal_at_close_fills_next_open_and_stop_gap():
    O, H, L, C = flat()
    O[2, 0] = 101.0                       # day after the signal: the fill price
    O[5, 0], L[5, 0] = 90.0, 89.0         # gap below the stop: fills at the open, not the stop
    entry = np.zeros((10, 1), bool)
    entry[1, 0] = True                    # signal on day 1's close
    sig = Signals(entry=entry, score=np.zeros((10, 1)), stop_dist=np.full((10, 1), 5.0))
    res = engine.run(make_panel(O, H, L, C), sig, settings=zero_cost_settings())
    tr = res.trades.iloc[0]
    assert tr.entry_date == pd.Timestamp("2024-01-03") and tr.entry_px == pytest.approx(101.0)
    assert tr.reason == "stop" and tr.exit_px == pytest.approx(90.0)
    assert tr.qty == 100                  # 1% of 50,000 / 5 = 100 shares


def test_intraday_stop_fills_at_stop_and_slippage_applied():
    O, H, L, C = flat()
    L[4, 0] = 94.0                        # touches the stop (95) intraday, open above it
    entry = np.zeros((10, 1), bool)
    entry[1, 0] = True
    s = zero_cost_settings()
    s.costs.slippage_pct = 0.001
    sig = Signals(entry=entry, score=np.zeros((10, 1)), stop_dist=np.full((10, 1), 5.0))
    tr = engine.run(make_panel(O, H, L, C), sig, settings=s).trades.iloc[0]
    assert tr.entry_px == pytest.approx(100.0 * 1.001)
    assert tr.exit_px == pytest.approx((100.1 - 5.0) * 0.999)


def test_rule_exit_next_open_and_max_positions():
    O, H, L, C = flat(T=12, N=4)
    entry = np.zeros((12, 4), bool)
    entry[1, :] = True                    # four candidates, only three slots
    ex = np.zeros((12, 4), bool)
    ex[5, :] = True
    s = zero_cost_settings()
    s.risk.max_alloc_per_position = 0.25
    sig = Signals(entry=entry, score=np.tile([4.0, 3.0, 2.0, 1.0], (12, 1)), stop_dist=np.full((12, 4), 20.0), exit=ex)
    res = engine.run(make_panel(O, H, L, C), sig, settings=s)
    assert sorted(res.trades.symbol) == ["S0", "S1", "S2"]     # best three by score
    assert (res.trades.exit_date == pd.Timestamp("2024-01-09")).all()   # day 6 open after day 5 signal
    assert set(res.trades.reason) == {"rule"}


def test_whole_shares_and_cash_limit():
    O, H, L, C = flat(px=30_000.0)
    entry = np.zeros((10, 1), bool)
    entry[1, 0] = True
    sig = Signals(entry=entry, score=np.zeros((10, 1)), stop_dist=np.full((10, 1), 100.0))
    s = zero_cost_settings()
    s.risk.max_alloc_per_position = 1 / 3          # Rs 16,667 cap < one share at Rs 30,000
    res = engine.run(make_panel(O, H, L, C), sig, settings=s)
    assert res.trades.empty
