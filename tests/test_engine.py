import numpy as np
import pandas as pd
import pytest

import strategies as ST
from backtest.engine import Backtester
from backtest.metrics import max_drawdown, profit_factor
from config.settings import DEFAULT_SETTINGS as S
from tests.conftest import make_bars


def _signals(bars, entries=(), stop=100.0, exits=()):
    s = pd.DataFrame({"entry": 0, "exit_long": False, "exit_short": False,
                      "stop_dist": stop, "trail_dist": np.nan}, index=bars.index)
    for d in entries:
        s.loc[d, "entry"] = 1
    for d in exits:
        s.loc[d, "exit_long"] = True
    return s


def test_signal_on_close_fills_next_open_with_slippage(gold_bars):
    b = gold_bars
    t0, t1, t5 = b.index[300], b.index[301], b.index[305]
    sig = _signals(b, entries=[t0], stop=300.0, exits=[t5])
    res = Backtester({"GOLD": b}, {"GOLD": sig}, S).run()
    leg = res.legs.iloc[0]
    assert leg["entry_date"] == t1.date()
    assert leg["entry_price"] == pytest.approx(b.loc[t1, "open"] * (1 + S.costs.slippage_pct), rel=1e-9)
    assert leg["exit_date"] == b.index[306].date()                 # exit signal at t5 close -> t6 open
    assert leg["exit_price"] == pytest.approx(b.loc[b.index[306], "open"] * (1 - S.costs.slippage_pct), rel=1e-9)


def test_stop_fills_at_stop_or_gap_open(gold_bars):
    b = gold_bars.copy()
    t0, t1, t2 = b.index[300], b.index[301], b.index[302]
    sig = _signals(b, entries=[t0], stop=50.0)
    entry = b.loc[t1, "open"] * (1 + S.costs.slippage_pct)
    # make the next bar gap 200 below the stop
    gap_open = entry - 250
    b.loc[t2, ["open", "high", "low", "close"]] = [gap_open, gap_open + 5, gap_open - 5, gap_open]
    b.loc[t1, "low"] = entry - 10                                   # no stop on the entry bar
    res = Backtester({"GOLD": b}, {"GOLD": sig}, S).run()
    leg = res.legs.iloc[0]
    assert leg["exit_reason"] == "stop_gap"
    assert leg["exit_price"] == pytest.approx(gap_open * (1 - S.costs.slippage_pct), rel=1e-9)


def test_no_lookahead_truncation_invariance():
    """Trades closed before T must not change when data after T is removed."""
    b = make_bars(n=1400, seed=3)
    st = ST.default()
    cut = b.index[1000]
    full = Backtester({"GOLD": b}, {"GOLD": st.signals(b)}, S, max_hold=st.max_hold).run()
    bt = b.loc[:cut]
    part = Backtester({"GOLD": bt}, {"GOLD": st.signals(bt)}, S, max_hold=st.max_hold).run()
    f = full.legs[pd.to_datetime(full.legs.exit_date) < cut - pd.Timedelta(days=1)]
    p = part.legs[pd.to_datetime(part.legs.exit_date) < cut - pd.Timedelta(days=1)]
    assert len(f) > 5
    pd.testing.assert_frame_equal(f.reset_index(drop=True), p.reset_index(drop=True))


def test_indicators_are_causal():
    b = make_bars(n=600, seed=5)
    for name in ST.REGISTRY:
        st = ST.get(name)
        full = st.signals(b)
        part = st.signals(b.iloc[:400])
        cols = ["entry", "exit_long", "exit_short", "stop_dist"]
        pd.testing.assert_frame_equal(full[cols].iloc[:400], part[cols], check_dtype=False)


def test_forced_expiry_exit_and_roll():
    b = make_bars(vol=0.002, drift=0.0)
    t0 = b.index[b.index.get_loc(pd.Timestamp("2021-06-01"))]
    sig = _signals(b, entries=[t0], stop=400.0)        # never stopped, never signalled out
    res = Backtester({"GOLD": b}, {"GOLD": sig}, S).run(end="2021-09-30")
    legs = res.legs
    assert (legs["exit_reason"] == "expiry_roll").sum() >= 2
    assert legs["campaign"].nunique() == 1            # rolls stay one trade
    for _, leg in legs.iterrows():
        if leg["exit_reason"] == "expiry_roll":
            # flat at least 2 business days before the contract's expiry
            assert np.busday_count(leg["exit_date"], leg["expiry"]) >= 2
    assert len(res.trades) == 1 and res.trades.iloc[0]["legs"] == len(legs)


def test_costs_are_charged_on_every_leg(gold_bars):
    b = gold_bars
    sig = _signals(b, entries=[b.index[300]], stop=300.0, exits=[b.index[303]])
    res = Backtester({"GOLD": b}, {"GOLD": sig}, S).run()
    leg = res.legs.iloc[0]
    assert leg["costs"] > 2 * S.costs.brokerage_per_order
    assert leg["net_pnl"] == pytest.approx(leg["gross_pnl"] - leg["costs"])


def test_metrics():
    assert profit_factor(pd.Series([100, -50, 50])) == pytest.approx(3.0)
    eq = pd.Series([100, 120, 90, 130], index=pd.bdate_range("2020-01-01", periods=4))
    assert max_drawdown(eq) == pytest.approx(0.25)


def test_round9_signals_are_causal():
    from strategies.trend_family import ROUND9_REGISTRY, get_round9
    b = make_bars(n=600, seed=9)
    b.attrs["underlying"] = "GOLD"
    for name in ROUND9_REGISTRY:
        for vals in __import__("itertools").product(*get_round9(name).grid.values()):
            st = get_round9(name, **dict(zip(get_round9(name).grid, vals)))
            part_bars = b.iloc[:400].copy()
            part_bars.attrs["underlying"] = "GOLD"
            full, part = st.signals(b), st.signals(part_bars)
            cols = ["entry", "exit_long", "exit_short", "stop_dist"]
            pd.testing.assert_frame_equal(full[cols].iloc[:400], part[cols], check_dtype=False)
