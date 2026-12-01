"""Round 9b: intraday (open -> close) rules on NSE stocks, daily bars, MIS.

Universe each day: top N by 60-session median traded value known the previous
evening (no survivorship bias). Each day up to k positions of Rs 50,000
(3 x Rs 50,000 = Rs 1.5 lakh at 3x margin), long or short, entered at the open
and closed at the close; an optional stop is taken if the day's low (high for
shorts) reaches it -- assumed hit even when the close recovered (conservative,
daily bars cannot order the high and low).

Intraday charges per trade: brokerage min(Rs 20, 0.03%) per order, STT 0.025%
on the sell side, exchange 0.00297%, SEBI 0.0001%, stamp 0.003% on the buy,
GST 18%; slippage 0.05% per side.
"""
from __future__ import annotations

import itertools
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import equity as E

POS = 50_000.0
SLIP = 0.0005
IS = ("2017-07-01", "2022-12-31")
OOS = ("2023-01-01", "2026-08-05")


def cost(e, x, side):
    buy, sell = (e, x) if side > 0 else (x, e)
    q = POS / e
    tb, ts = buy * q, sell * q
    brk = min(20, 0.0003 * tb) + min(20, 0.0003 * ts)
    exch, sebi = (tb + ts) * 0.0000297, (tb + ts) * 1e-6
    return brk + exch + sebi + ts * 0.00025 + tb * 0.00003 + 0.18 * (brk + exch + sebi)


def run(prm, start, end):
    p = E.panel()
    C, O, H, L = p.C, p.O, p.H, p.L
    T, N = C.shape
    prevC = np.vstack([np.full((1, N), np.nan), C[:-1]])
    gap = O / prevC - 1
    r1 = prevC / np.vstack([np.full((2, N), np.nan), C[:-2]]) - 1          # yesterday's return
    mom = np.vstack([np.full((22, N), np.nan), C[:-22]]) / np.vstack([np.full((127, N), np.nan), C[:-127]]) - 1
    s200 = np.vstack([np.full((1, N), np.nan), E.sma(C, 200)[:-1]])       # known at the open
    rankprev = np.vstack([np.full((1, N), 1e9), p.rank[:-1]])
    univ = (rankprev <= prm["N"]) & np.isfinite(O) & np.isfinite(C) & np.isfinite(prevC)
    fam, k = prm["fam"], prm.get("k", 3)
    t0 = np.searchsorted(p.dates, pd.Timestamp(start)); t1 = np.searchsorted(p.dates, pd.Timestamp(end), side="right")
    out = []
    for t in range(max(t0, 200), t1):
        u = univ[t]
        if fam == "GAPFADE":      # fade large gaps, both sides
            sc = np.where(u & (np.abs(gap[t]) > prm["g"]), -np.abs(gap[t]), np.inf)
            side = -np.sign(gap[t])
        elif fam == "GAPGO":
            sc = np.where(u & (np.abs(gap[t]) > prm["g"]), -np.abs(gap[t]), np.inf)
            side = np.sign(gap[t])
        elif fam == "REV1":       # buy yesterday's worst
            sc = np.where(u, r1[t], np.inf); side = np.ones(N)
            if prm.get("trend"):
                sc = np.where(prevC[t] > s200[t], sc, np.inf)
        elif fam == "MOM1":       # buy yesterday's best
            sc = np.where(u, -r1[t], np.inf); side = np.ones(N)
        elif fam == "TUGSHORT":   # short the strongest 6-1 month momentum names intraday
            sc = np.where(u & np.isfinite(mom[t]), -mom[t], np.inf); side = -np.ones(N)
        elif fam == "TUGLONG":    # buy the weakest momentum names intraday
            sc = np.where(u & np.isfinite(mom[t]), mom[t], np.inf); side = np.ones(N)
        order = np.argsort(sc)[:k]
        for j in order:
            if not np.isfinite(sc[j]):
                continue
            s = side[j]
            e_raw = O[t, j]
            px = C[t, j]
            why = "CLOSE"
            if prm.get("stop"):
                stp = e_raw * (1 - s * prm["stop"])
                if (s > 0 and L[t, j] <= stp) or (s < 0 and H[t, j] >= stp):
                    px, why = stp, "STOP"
            e = e_raw * (1 + SLIP * s); x = px * (1 - SLIP * s)
            out.append((p.dates[t], p.syms[j], s, e, x, s * (x / e - 1) * POS - cost(e, x, s), why))
    return out


def stats(tr):
    if not tr:
        return {"n": 0, "pf": 0}
    x = np.array([t[5] for t in tr])
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    return {"n": len(x), "pf": round(w / l, 3) if l > 0 else 99, "win": round(100 * (x > 0).mean(), 1),
            "net": round(x.sum()), "avg_bps": round(x.mean() / POS * 1e4, 1)}


def job(prm):
    out = dict(prm)
    for tag, (a, b) in (("is", IS), ("oos", OOS)):
        s = stats(run(prm, a, b))
        out[f"{tag}_n"], out[f"{tag}_pf"], out[f"{tag}_bps"] = s["n"], s["pf"], s.get("avg_bps", 0)
    return out


def main():
    J = []
    for N, g, stop in itertools.product([100, 200], [0.02, 0.03], [None, 0.02]):
        J += [dict(fam="GAPFADE", N=N, g=g, stop=stop), dict(fam="GAPGO", N=N, g=g, stop=stop)]
    for N, trend, stop in itertools.product([100, 200], [False, True], [None, 0.02]):
        J.append(dict(fam="REV1", N=N, trend=trend, stop=stop))
    for N, stop in itertools.product([100, 200], [None, 0.02]):
        J += [dict(fam="MOM1", N=N, stop=stop), dict(fam="TUGSHORT", N=N, stop=stop), dict(fam="TUGLONG", N=N, stop=stop)]
    E.panel()
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(job, J))
    pd.set_option("display.width", 250)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
