"""Round 11: in-play first-hour momentum on NSE equities, hourly bars (refines round 10's closest
candidate, whose profit came almost entirely from 10:15 entries held to 15:15 on high relative volume).

Structure from Zarattini, Barbon & Aziz (2024), "A profitable day trading strategy for the U.S. equity
market" (opening-range momentum on "stocks in play"): trade the direction of the opening candle, only in
stocks whose opening volume is unusually high, with a tight stop (10% of ATR) and an exit at the close.
Adapted to hourly bars: the opening range is the 09:15-10:15 bar.

Rule, decided at 10:15 from data available then:
* universe: top N by 20-day median turnover (previous days), price >= Rs 50
* in play: first-hour volume / 14-day average first-hour volume (previous days) >= rvmin; rank by it
* side: sign of the first-hour candle (close - open), skipping |close - open| < 0.05 ATR
* optional VWAP confirmation: the first-hour close on the trade's side of the first-hour VWAP
* take the top k; enter at the 10:15 bar's open (market); stop s x ATR(14) from entry
* optional VWAP exit: an hourly close back through the session VWAP exits at the next open
* otherwise exit at the 15:15 open (MIS)

Fills: 0.05% slippage on market fills, 0.10% on stop fills (stop gapped through -> the bar's open).
Exposure Rs 2,40,000 split equally over k positions (Rs 50,000 at <= 4.8x). Charges as round 10.

Evaluation fixed before the run (see RESULTS.md, round 11): baseline L on the main universe (A) and on
an untouched holdout universe (B: ranks 151-300 by Oct-Dec 2023 turnover); a 192-setting neighbourhood;
a monthly walk-forward selection (trailing 12 months) on each universe.
"""
from __future__ import annotations

import itertools
import sys
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import hourly as H
from research import hourly_algo as A

NB = H.NB
START, END = "2024-03-01", "2026-12-10"
EXPO = 240_000.0
SLIP_MKT, SLIP_STOP = 0.0005, 0.0010
L = dict(N=150, k=3, s=0.1, rvmin=1.0, vconf=False, vexit=False)


@lru_cache(maxsize=2)
def panel(which):
    """Day x symbol arrays for one universe."""
    syms = [s for s in H.symbols(which) if A.feats(s) is not None and s not in H.ETFS]
    days = np.unique(np.concatenate([A.feats(s).days for s in syms]))
    T, S = len(days), len(syms)
    nan = lambda *sh: np.full(sh, np.nan)  # noqa: E731
    o, h, l, c, vw = nan(T, S, NB), nan(T, S, NB), nan(T, S, NB), nan(T, S, NB), nan(T, S, NB)
    v0, atr, turn = nan(T, S), nan(T, S), nan(T, S)
    for j, s in enumerate(syms):
        f = A.feats(s)
        ix = np.searchsorted(days, f.days)
        n = len(f.days)
        o[ix, j], h[ix, j], l[ix, j], c[ix, j] = (a.reshape(n, NB) for a in (f.o, f.h, f.l, f.c))
        vw[ix, j] = f.vwap.reshape(n, NB)
        v0[ix, j] = f.v.reshape(n, NB)[:, 0]
        atr[ix, j], turn[ix, j] = f.atr, f.turn20
    # 14-day average first-hour volume over each symbol's previous sessions
    av = np.full((T, S), np.nan)
    for j in range(S):
        ok = np.isfinite(v0[:, j])
        sv = pd.Series(v0[ok, j]).rolling(14, min_periods=10).mean().shift(1).to_numpy()
        av[ok, j] = sv
    rv = v0 / av
    trank = pd.DataFrame(turn).rank(axis=1, ascending=False).to_numpy()
    return dict(syms=syms, days=days, o=o, h=h, l=l, c=c, vw=vw, rv=rv, atr=atr, trank=trank)


def run(p, which="A", start=START, end=END):
    P = panel(which)
    o, h, l, c, vw, rv, atr = P["o"], P["h"], P["l"], P["c"], P["vw"], P["rv"], P["atr"]
    d0, d1 = np.datetime64(start), np.datetime64(end)
    body = c[:, :, 0] - o[:, :, 0]
    side = np.sign(body)
    elig = ((P["trank"] <= p["N"]) & (rv >= p["rvmin"]) & np.isfinite(atr) & (c[:, :, 0] >= 50)
            & (np.abs(body) >= 0.05 * atr) & np.isfinite(o[:, :, 1]) & np.isfinite(o[:, :, 6]))
    if p["vconf"]:
        elig &= (c[:, :, 0] - vw[:, :, 0]) * side > 0
    pos = EXPO / p["k"]
    rows = []
    for t in np.flatnonzero((P["days"] >= d0) & (P["days"] <= d1)):
        js = np.flatnonzero(elig[t])
        if not len(js):
            continue
        js = js[np.argsort(-rv[t, js])][: p["k"]]
        for j in js:
            sd = side[t, j]
            e_raw = o[t, j, 1]
            stop = e_raw - sd * p["s"] * atr[t, j] if p["s"] else None
            x_raw, slip_x, why = o[t, j, 6], SLIP_MKT, "TIME"
            for b in range(1, 6):
                if stop is not None:
                    adv = l[t, j, b] if sd > 0 else h[t, j, b]
                    if (adv - stop) * sd <= 0:
                        x_raw = o[t, j, b] if (o[t, j, b] - stop) * sd <= 0 else stop
                        slip_x, why = SLIP_STOP, "STOP"
                        break
                if p["vexit"] and (c[t, j, b] - vw[t, j, b]) * sd < 0:
                    x_raw, why = o[t, j, b + 1], "VWAP"
                    break
            e = e_raw * (1 + SLIP_MKT * sd)
            x = x_raw * (1 - slip_x * sd)
            gross = sd * (x / e - 1) * pos
            rows.append((P["days"][t], P["syms"][j], int(sd), e, x, why, rv[t, j], gross, A.cost_mis(e, x, sd, pos)))
    tr = pd.DataFrame(rows, columns=["day", "sym", "side", "e", "x", "why", "rv", "gross", "cost"])
    tr["net"] = tr.gross - tr.cost
    tr["bps"] = tr.gross / pos * 1e4
    return tr


def summary(tr):
    if len(tr) == 0:
        return {"n": 0, "pf": 0.0}
    x = tr.net.to_numpy()
    pf = lambda z: z[z > 0].sum() / max(-z[z < 0].sum(), 1e-9)  # noqa: E731
    d = pd.to_datetime(tr.day)
    hy = tr.groupby(d.dt.year.astype(str) + np.where(d.dt.month <= 6, "H1", "H2")).net.apply(lambda z: pf(z.to_numpy()))
    eq = np.cumsum(tr.groupby("day").net.sum().to_numpy())
    srt = np.sort(x)[::-1]
    return {"n": len(x), "pf": round(pf(x), 3), "pf_ex10": round(pf(srt[10:]), 3), "win%": round(100 * (x > 0).mean(), 1),
            "gbps": round(tr.bps.mean(), 1), "net": round(x.sum()), "maxdd": round((eq - np.maximum.accumulate(eq)).min()),
            "hy_pos": f"{int((hy > 1).sum())}/{len(hy)}", "hy": " ".join(f"{v:.2f}" for v in hy.to_numpy())}


def grid():
    return [dict(N=N, k=k, s=s, rvmin=rm, vconf=vc, vexit=ve) for N, k, s, rm, vc, ve in
            itertools.product([40, 150], [1, 3, 5], [0.1, 0.25, 0.5, None], [1.0, 2.0], [False, True], [False, True])]


def _one(args):
    p, which = args
    tr = run(p, which)
    tr["key"] = str(p)
    return tr


def all_trades(which):
    panel(which)
    G = grid()
    with Pool(4) as pool:
        trs = pool.map(_one, [(p, which) for p in G], chunksize=4)
    return G, trs


def walk_forward(G, trs, train_months=12, min_n=40):
    """Each month, take the setting with the highest trailing-12-month net (>= min_n trades), trade it next."""
    months = pd.period_range(START, END, freq="M")
    by = [t.assign(m=pd.to_datetime(t.day).dt.to_period("M")) for t in trs]
    picks, out = [], []
    for i in range(train_months, len(months)):
        tr_m, te_m = months[i - train_months:i], months[i]
        best, bnet = None, -np.inf
        for gi, t in enumerate(by):
            w = t[t.m.isin(tr_m)]
            if len(w) >= min_n and w.net.sum() > bnet:
                best, bnet = gi, w.net.sum()
        if best is None:
            continue
        picks.append((str(te_m), G[best]))
        out.append(by[best][by[best].m == te_m])
    return pd.concat(out) if out else pd.DataFrame(), picks


def main():
    pd.set_option("display.width", 220); pd.set_option("display.max_columns", 20)
    for which in ("A", "B"):
        print(f"\n===== universe {which} ({len(panel(which)['syms'])} stocks) =====", flush=True)
        trL = run(L, which)
        print("L (paper settings):", summary(trL))
        print("  by exit:", trL.groupby("why").apply(lambda g: pd.Series({"n": len(g), "gbps": g.bps.mean()})).round(1).to_dict("index"))
        G, trs = all_trades(which)
        S = pd.DataFrame([dict(p, **summary(t)) for p, t in zip(G, trs)])
        print(f"grid of {len(S)}: median PF {S.pf.median():.2f}, share PF>1.3 {100 * (S.pf > 1.3).mean():.0f}%, "
              f"share PF>1 {100 * (S.pf > 1).mean():.0f}%")
        for k in ("N", "k", "s", "rvmin", "vconf", "vexit"):
            print(f"  median PF by {k}:", S.groupby(k, dropna=False).pf.median().round(2).to_dict())
        print(S.sort_values("pf", ascending=False).head(8).to_string(index=False))
        wf, picks = walk_forward(G, trs)
        print("walk-forward (trailing 12 months, from", picks[0][0] if picks else "-", "):", summary(wf))
        print("  picks:", pd.Series([str(p) for _, p in picks]).value_counts().head(5).to_dict())
        S.to_csv(f"{H.ROOT}/round11_grid_{which}.csv", index=False)


if __name__ == "__main__":
    main()
