"""Checks for round 10 (no market data needed): python -m research.test_vwap_ma

Synthetic prices here only test the code (fills, stops, no look-ahead); they
say nothing about whether the strategies work.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from research import minute_bars as M
from research import vwap_ma as V


def synthetic_minutes(days=60, seed=0, drift=0.0, vol=0.0008, start="2024-01-01"):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=days)
    rows, px = [], 1000.0
    for d in dates:
        px *= 1 + rng.normal(0, 0.005)                      # overnight gap
        r = rng.normal(drift, vol, 375)
        c = px * np.cumprod(1 + r)
        o = np.r_[px, c[:-1]]
        h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, vol / 3, 375)))
        l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, vol / 3, 375)))
        v = rng.integers(1_000, 10_000, 375).astype(float)
        ts = d + pd.Timedelta(hours=9, minutes=15) + pd.to_timedelta(np.arange(375), "min")
        rows.append(pd.DataFrame({"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": v}))
        px = c[-1]
    return pd.concat(rows, ignore_index=True)


def test_bars_and_vwap():
    x = synthetic_minutes(5)
    b = M.to_bars(x, "T", 5)
    assert len(b.c) == 5 * 75 and b.k.max() == 74
    # first 5-minute bar = minutes 09:15..09:19
    assert np.isclose(b.o[0], x.open[0]) and np.isclose(b.c[0], x.close[4]) and np.isclose(b.v[0], x.volume[:5].sum())
    vw = M.rolling_vwap(b, 60)
    tp = (b.h + b.l + b.c) / 3
    i = 40
    assert np.isclose(vw[i], (tp[i - 11:i + 1] * b.v[i - 11:i + 1]).sum() / b.v[i - 11:i + 1].sum())
    assert np.isnan(vw[10]) and not np.isnan(vw[11])
    # 30-minute bars: 12 full bars + a short 15:15-15:30 bar
    b30 = M.to_bars(x, "T", 30)
    assert b30.per_day == 13 and len(b30.c) == 5 * 13 and np.isclose(b30.c[12], x.close[374])
    from research.vwap_ma import force_bar
    assert force_bar(b30) == 11 and force_bar(b) == 71


def test_no_lookahead():
    b = M.to_bars(synthetic_minutes(20, seed=1), "T", 5)
    w1, e1 = V.vwap_signal(b, 60, 5)
    m1 = V.ma_signal(b, 9, 21)[0]
    cut = 600
    for arr in (b.o, b.h, b.l, b.c, b.v):
        arr[cut + 1:] = arr[cut + 1:] * 1.37 + 5          # change the future only
    w2, e2 = V.vwap_signal(b, 60, 5)
    assert (w1[:cut + 1] == w2[:cut + 1]).all() and (e1[:cut + 1] == e2[:cut + 1]).all()
    assert m1[:cut + 1].tolist() == V.ma_signal(b, 9, 21)[0][:cut + 1].tolist()


def _walk(o, h, l, c, want, evt, stop=0.0, trail=0.0, tgt=0.0, shorts=True, force_k=99):
    n = len(o)
    k = np.arange(n, dtype=np.int64)
    f = lambda v: np.full(n, float(v))  # noqa: E731
    return V.walk(np.array(o, float), np.array(h, float), np.array(l, float), np.array(c, float), k,
                  np.array(want, np.int64), np.array(evt, bool), np.ones(n, bool), force_k,
                  f(stop), f(trail), f(tgt), shorts, True)


def test_kernel_fills():
    # long signal on bar 0's close -> filled at bar 1's open (100); stop 2% = 98 hit on bar 2's low
    E, X, S, PE, PX, R = _walk([99, 100, 99, 97], [100, 101, 100, 98], [98, 99, 97.5, 96], [100, 100, 98, 97],
                               [1, 0, 0, 0], [1, 0, 0, 0], stop=0.02)
    assert (E[0], X[0], S[0], PE[0], PX[0], R[0]) == (1, 2, 1, 100, 98, V.R_STOP)
    # gap through the stop fills at the open (95), not the stop
    E, X, S, PE, PX, R = _walk([99, 100, 95, 94], [100, 101, 96, 95], [98, 99.5, 94, 93], [100, 100, 95, 94],
                               [1, 0, 0, 0], [1, 0, 0, 0], stop=0.02)
    assert PX[0] == 95 and X[0] == 2
    # opposite signal on bar 2's close reverses at bar 3's open; no shorts -> just flat
    o = [100, 100, 101, 102, 103, 104]
    args = (o, [x + .5 for x in o], [x - .5 for x in o], o, [1, 0, -1, 0, 0, 0], [1, 0, 1, 0, 0, 0])
    E, X, S, PE, PX, R = _walk(*args, force_k=5)
    assert S.tolist() == [1, -1] and X[0] == 3 and E[1] == 3 and R.tolist() == [V.R_SIGNAL, V.R_TIME]
    E, X, S, PE, PX, R = _walk(*args, shorts=False, force_k=5)
    assert S.tolist() == [1] and R[0] == V.R_SIGNAL
    # trailing stop: entry 100, high 110 -> trail 5% = 104.5, low 104 hits it the next bar
    E, X, S, PE, PX, R = _walk([99, 100, 109, 106], [100, 110, 110, 107], [98, 99.5, 108, 104], [100, 109, 109, 105],
                               [1, 0, 0, 0], [1, 0, 0, 0], stop=0.02, trail=0.05)
    assert R[0] == V.R_TRAIL and np.isclose(PX[0], 104.5)
    # target 3% = 103
    E, X, S, PE, PX, R = _walk([99, 100, 101, 102], [100, 101, 103.5, 103], [98, 99.5, 100.5, 101], [100, 101, 103, 102],
                               [1, 0, 0, 0], [1, 0, 0, 0], stop=0.02, tgt=0.03)
    assert R[0] == V.R_TGT and np.isclose(PX[0], 103)


def test_costs():
    # Rs 50,000 buy and sell at the same price: brokerage 15+15, STT 12.5, stamp 1.5, exchange 2.97, SEBI 0.1, GST
    c = V.charges(np.array([50_000.0]), np.array([50_000.0]))[0]
    exp = 30 + 12.5 + 1.5 + 2.97 + 0.1 + 0.18 * (30 + 2.97 + 0.1)
    assert abs(c - exp) < 1e-6


def test_random_walk_has_no_edge():
    b = M.to_bars(synthetic_minutes(250, seed=7), "T", 5)
    gp, n = [], 0
    for win in (30, 60, 120):
        w, e = V.vwap_signal(b, win, 5)
        t = V.simulate(b, w, e, stop=0.01, slip=0.0)
        s = V.stats(t)
        gp.append(s["gpf"]); n += s["n"]
        assert s["pf"] < s["gpf"]                      # costs always hurt
    assert n > 300 and 0.8 < np.median(gp) < 1.2, gp  # no look-ahead: noise gives gross PF near 1


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
