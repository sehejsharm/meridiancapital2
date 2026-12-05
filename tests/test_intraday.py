import numpy as np
import pandas as pd
import pytest

from backtest.costs import order_cost, slip
from backtest.growth import growth_settings
from backtest.intraday import build_grid, candidate_trades, run_portfolio, simulate, slot_of
from config.settings import Settings
from strategies.intraday import INTRADAY_REGISTRY, get_intraday

# January dates: New York on standard time, MCX closes 23:55, square-off bar 23:35 (slot 175)
DAYS = pd.bdate_range("2021-01-04", periods=25)


def make_bars(price=5000.0, overrides=None, days=DAYS, seed=None):
    """Flat 5-min bars for every MCX-session slot; ``overrides`` maps (day_idx, slot) -> (o, h, l, c)."""
    rng = np.random.default_rng(seed) if seed is not None else None
    rows = []
    for di, d in enumerate(days):
        for s in range(0, slot_of("23:50") + 1):
            t = pd.Timestamp(d) + pd.Timedelta(minutes=9 * 60 + 5 * s)
            if rng is not None:
                o = price * (1 + rng.normal(0, 0.002))
                c = o * (1 + rng.normal(0, 0.002))
                h, low = max(o, c) * 1.001, min(o, c) * 0.999
            else:
                o = h = low = c = price
            if overrides and (di, s) in overrides:
                o, h, low, c = overrides[(di, s)]
            rows.append((t, o, h, low, c, 100.0, pd.Timestamp(d)))
    df = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume", "day"]).set_index("t")
    df.index = df.index.tz_localize("Asia/Kolkata")
    return df


def test_grid_session_slots():
    g = build_grid(make_bars(), "GOLD")
    assert g.n_days == len(DAYS) and g.valid_day.all()
    assert (g.flat_slot == slot_of("23:35")).all()          # winter: close 23:55, flat after the 23:35 bar
    assert (g.us_slot == slot_of("19:00")).all()            # 08:30 New York = 19:00 IST in winter
    summer = build_grid(make_bars(days=pd.bdate_range("2021-07-05", periods=3)), "GOLD")
    assert (summer.flat_slot == slot_of("23:10")).all() and (summer.us_slot == slot_of("18:00")).all()


def test_stop_entry_then_stop():
    d = 20
    ov = {(d, s): (5000, 5010, 4990, 5000) for s in range(6)}       # 30-minute range 4990-5010
    ov[(d, 8)] = (5005, 5015, 5004, 5012)                           # breaks the high -> long at 5010
    ov[(d, 30)] = (5000, 5001, 4980, 4985)                          # trades through the range low
    g = build_grid(make_bars(overrides=ov), "GOLD")
    st = get_intraday("I1_orb_mcx_open", or_min=30, stop_frac=1.0, target_r=float("inf"))
    tr = st.trades(g)
    t = tr[tr["day"] == DAYS[d]].iloc[0]
    assert t.side == 1 and t.entry_slot == 8 and t.entry_px == pytest.approx(5010)
    assert t.reason == "stop" and t.exit_slot == 30 and t.exit_px == pytest.approx(4990)


def test_gap_through_stop_fills_at_open_and_stop_beats_target():
    side, e_slot, e_px, stop = (np.zeros(len(DAYS), dtype=int) for _ in range(4))
    side, e_slot = side.copy(), e_slot.copy()
    e_px, stop, tgt = (np.full(len(DAYS), np.nan) for _ in range(3))
    ov = {(5, 20): (4900, 4905, 4890, 4900),                        # gap below the 4950 stop
          (6, 20): (5000, 5100, 4900, 5000)}                        # stop and target in one bar
    g = build_grid(make_bars(overrides=ov), "GOLD")
    for d in (5, 6):
        side[d], e_slot[d], e_px[d], stop[d], tgt[d] = 1, 10, 5000, 4950, 5050
    tr = simulate(g, side, e_slot, e_px, stop, tgt).set_index("day")
    assert tr.loc[DAYS[5], "exit_px"] == pytest.approx(4900) and tr.loc[DAYS[5], "reason"] == "stop"
    assert tr.loc[DAYS[6], "exit_px"] == pytest.approx(4950) and tr.loc[DAYS[6], "reason"] == "stop"


def test_time_exit_and_portfolio_pnl():
    n = len(DAYS)
    ov = {(3, slot_of("23:35")): (5000, 5030, 5000, 5025)}
    g = build_grid(make_bars(overrides=ov), "GOLD")
    side = np.zeros(n, dtype=int)
    side[3] = 1
    e_slot = np.full(n, 12)
    e_px = np.full(n, 5000.0)
    stop = np.full(n, 4975.0)
    tr = simulate(g, side, e_slot, e_px, stop)
    assert len(tr) == 1 and tr.iloc[0].reason == "time" and tr.iloc[0].exit_px == pytest.approx(5025)
    s = Settings()
    res = run_portfolio(tr, s, DAYS[0], DAYS[-1])
    t = res.trades.iloc[0]
    units = t.lots * (8 if t.contract == "GOLDGUINEA" else 1)
    fin, fout = slip(5000, "buy", s.costs, 1 / 8 if t.contract == "GOLDGUINEA" else 1.0), \
        slip(5025, "sell", s.costs, 1 / 8 if t.contract == "GOLDGUINEA" else 1.0)
    exp = units * (fout - fin) - order_cost(units * fin, "buy", s.costs).total \
        - order_cost(units * fout, "sell", s.costs).total
    assert t.net_pnl == pytest.approx(exp)
    assert res.equity.iloc[-1] == pytest.approx(s.risk.capital + exp)
    assert t.net_pnl < t.gross_pnl                                  # charges always paid


def test_portfolio_respects_margin_and_positions():
    grids = {"GOLD": build_grid(make_bars(seed=1), "GOLD")}
    G = growth_settings(Settings(), max_open_positions=1)
    tr = candidate_trades(get_intraday("I4_intraday_momentum", t_dec_h=4.0, thr_atr=0.0, stop_atr=0.5), grids)
    res = run_portfolio(tr, G, DAYS[0], DAYS[-1])
    if len(res.trades):
        margin = (res.trades.lots * res.trades.entry_price * 0.10
                  * np.where(res.trades.contract == "GOLDGUINEA", 8, 1))
        assert (margin <= G.risk.max_margin_util * (res.equity.max() + 1)).all()


@pytest.mark.parametrize("name", list(INTRADAY_REGISTRY))
def test_intraday_no_lookahead(name):
    """Trades on earlier days must not change when later data is removed."""
    full = make_bars(seed=7)
    cut = DAYS[18]
    g_full = build_grid(full, "GOLD")
    g_cut = build_grid(full[full["day"] <= cut], "GOLD")
    for p in [dict(zip(get_intraday(name).grid, vals)) for vals in zip(*get_intraday(name).grid.values())]:
        st = get_intraday(name, **p)
        a = st.trades(g_full)
        b = st.trades(g_cut)
        a = a[a["day"] <= cut].reset_index(drop=True)
        pd.testing.assert_frame_equal(a, b.reset_index(drop=True))
