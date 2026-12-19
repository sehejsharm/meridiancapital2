"""Round 20: the parts of Trishul not yet tuned, and the RB variant combined with round 18's near-misses.

    MERIDIAN_DATA=<joined 2005-2026 root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_round20

Backtest engine (mom2.sim tranches + gold sleeve + mix), judged as study_boost: CAGR at the base's volatility must
beat the base by > 0.1 point in both halves (2006-02..2018-06, 2018-07..2026-11), drawdown no worse than 2 points.
Families:
* tranche schedule: 1, 2, 3 (base) or 4 tranches spread over the month;
* the momentum regime: index (NIFTYBEES) above its 200-day average instead of breadth, or both;
* where risk-off money goes: best of gold / 10-year gilt / liquid by 200-day return ("dual"), or gold only while
  its return beats the liquid fund ("mom");
* the gold sleeve: trend average of 100 / 150 / 250 days, or always in gold;
* the 65/35 reset: monthly (base), quarterly, or only when a sleeve drifts 5 points;
* Trishul RB (breadth at rebalance only) alone and with: no trail stop, breadth 45%, max volatility 60%, k=2.
"""
from __future__ import annotations

import os
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom4 as Q
from research import study_boost as B

RB = dict(regime_daily=False)
TR = {
    "base": ({}, B.OFFS),
    "1 tranche (day 1)": ({}, (0,)),
    "2 tranches (days 1, 11)": ({}, (0, 10)),
    "4 tranches (days 1, 6, 11, 16)": ({}, (0, 5, 10, 15)),
    "regime: index above 200-day avg (daily)": (dict(regime="sma200", regime_daily=True), B.OFFS),
    "regime: breadth and index (daily)": (dict(regime="both"), B.OFFS),
    "risk-off: best of gold / gilt / liquid": (dict(safe="dual"), B.OFFS),
    "risk-off: gold only if beating liquid": (dict(safe="mom"), B.OFFS),
    "RB": (RB, B.OFFS),
    "RB + no trail stop": (dict(RB, stop=None), B.OFFS),
    "RB + breadth 45%": (dict(RB, bthr=(0.45, 0.45)), B.OFFS),
    "RB + max volatility 60%": (dict(RB, volcap=0.6), B.OFFS),
    "RB + k=2": (dict(RB, k=2), B.OFFS),
    "RB + 4 tranches": (RB, (0, 5, 10, 15)),
}


def _job(args):
    name, cfg, offs, shift = args
    parts = []
    for o in offs:
        e, _ = M.sim(dict(Q.R16, **cfg, reb_off=o + shift, cap=M.CAP / len(offs), brk=0.0), B.START, B.END)
        parts.append(e)
    return name, shift, pd.concat(parts, axis=1).ffill().sum(axis=1)


def gold_curve_n(idx, n=200, trend=True, slip=0.001):
    """The gold sleeve with an n-day trend average (min 0.75 n days), parked cash at 4.5%, as B.gold_curve."""
    d = M.D()
    g = d["syms"].index("GOLDBEES")
    Cg = pd.Series(d["C"][:, g]).ffill()
    Og = pd.Series(d["O"][:, g]).ffill().to_numpy()
    up = (Cg > Cg.rolling(n, min_periods=int(0.75 * n)).mean()).to_numpy() if trend else np.ones(len(Cg), bool)
    Cg = Cg.to_numpy()
    dates = d["dates"]
    t0 = int(np.searchsorted(dates, idx[0]))
    t1 = int(np.searchsorted(dates, idx[-1]))
    cy = (1 + B.CASH) ** (1 / 248) - 1
    cash, q, want, eq = 1.0e6, 0, None, []
    for t in range(t0, t1 + 1):
        if want is not None:
            if want and q == 0:
                fpx = Og[t] * (1 + slip)
                q = int((cash - 30) // (fpx * 1.0012))
                turn = q * fpx
                cash -= turn + M.charges(turn, False, 20.0)
            elif not want and q > 0:
                turn = q * Og[t] * (1 - slip)
                cash += turn - M.charges(turn, True, 20.0)
                q = 0
            want = None
        if q == 0 and t > t0:
            cash *= 1 + cy
        eq.append(cash + (q * Cg[t] if q else 0.0))
        if bool(up[t]) != (q > 0) and np.isfinite(Cg[t]):
            want = bool(up[t])
    e = pd.Series(eq, index=dates[t0:t1 + 1]).reindex(idx).ffill()
    return e / e.iloc[0]


def mix_rule(mom, gold, w=0.65, rule="monthly", band=0.05, cost=0.0015):
    """65/35 mix reset at month starts: every month, every quarter, or only when the drift exceeds `band`."""
    X = np.c_[(mom / mom.iloc[0]).to_numpy(), gold.to_numpy()]
    tw = np.array([w, 1 - w])
    idx = mom.index
    month = idx.year * 12 + idx.month
    starts = np.flatnonzero(np.r_[True, month[1:] != month[:-1]])
    out = np.empty(len(X))
    val, wts = 1.0, tw.copy()       # month by month; without a reset the drifted weights carry on
    for k, s0 in enumerate(starts):
        s1 = starts[k + 1] if k + 1 < len(starts) else len(X)
        base = X[s0 - 1] if s0 > 0 else X[0]
        g = X[s0:s1] / base
        port = val * (g @ wts)
        out[s0:s1] = port
        end = g[-1] * wts
        drift = end / end.sum()
        nxt = idx[s1] if s1 < len(X) else None
        reset = rule == "monthly" or (rule == "quarterly" and nxt is not None and nxt.month in (1, 4, 7, 10)) or \
            (rule == "band" and abs(drift[0] - tw[0]) > band)
        if reset:
            val = port[-1] * (1 - cost * np.abs(drift - tw).sum())
            wts = tw.copy()
        else:
            val, wts = port[-1], drift
    return pd.Series(out, index=idx)


def main():
    assert M.E.SPLIT_CONFIRM
    pd.set_option("display.width", 320)
    pd.set_option("display.max_rows", 200)
    M.D()
    with Pool(4) as pool:
        res = pool.map(_job, [(n, c, o, 0) for n, (c, o) in TR.items()], chunksize=1)
    mom = {n: e for n, _, e in res}
    idx = mom["base"].index
    gold = B.gold_curve(idx)
    curves = {n: B.balanced(e, gold) for n, e in mom.items()}
    g200 = gold_curve_n(idx, 200)
    curves["check: gold sleeve rebuilt (200-day)"] = B.balanced(mom["base"], g200)
    for n in (100, 150, 250):
        curves[f"gold sleeve: {n}-day average"] = B.balanced(mom["base"], gold_curve_n(idx, n))
    curves["gold sleeve: always in gold"] = B.balanced(mom["base"], gold_curve_n(idx, trend=False))
    for rule in ("quarterly", "band"):
        curves[f"65/35 reset: {rule}"] = mix_rule(mom["base"], gold, rule=rule) * curves["base"].iloc[0]
    curves["check: 65/35 monthly rebuilt"] = mix_rule(mom["base"], gold) * curves["base"].iloc[0]
    res = B.evaluate(curves)
    cols = ["variant", "A_cagr", "A_maxdd", "A_gain", "B_cagr", "B_maxdd", "B_gain", "all_cagr", "all_maxdd",
            "all_sharpe", "passes_both"]
    print(res[cols].to_string(index=False), flush=True)
    out = os.path.join(M.E.D.DATA, "cache")
    res.to_csv(f"{out}/study_round20.csv", index=False)
    # robustness: everything that passed, on three shifted sets of rebalance days
    win = [n for n in res.loc[res.passes_both, "variant"] if n in TR]
    if win:
        jobs = [(n, *TR[n], s) for s in (1, 2, 3) for n in ["base"] + win]
        with Pool(4) as pool:
            sh = pool.map(_job, jobs, chunksize=1)
        rows = []
        for s in (1, 2, 3):
            cs = {n: B.balanced(e, gold.reindex(e.index).ffill()) for n, ss, e in sh if ss == s}
            r = B.evaluate(cs)
            r.insert(0, "shift", s)
            rows.append(r)
        r = pd.concat(rows)
        print("\nshifted rebalance days\n" + r[["shift"] + cols].to_string(index=False))
        r.to_csv(f"{out}/study_round20_shift.csv", index=False)


if __name__ == "__main__":
    main()
