"""Round 18b: robustness of the round-18 near-misses, the liquid fund's yield, and a third sleeve (2006-2026).

    MERIDIAN_DATA=<joined 2005-2026 root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_boost2

1. Regime grid: breadth thresholds 35-55% (and on/off bands), daily vs rebalance-only checks. A real effect
   should show as a smooth region, not one lucky cell.
2. The best regime settings on shifted rebalance days (trading days 2/9/15, 3/10/16, 4/11/17): the gain must
   not depend on which days the tranches trade.
3. LIQUIDBEES credited with a 4.5% yield inside the tranches (the bhavcopy price is flat: the fund pays in units).
4. A third sleeve, the ETF trend basket of round 17 (mom5.ETF_TREND), in 3-way mixes.
Judged as in study_boost: vol-matched CAGR in both halves, drawdown no worse by more than 2 points.
"""
from __future__ import annotations

import os
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom4 as Q
from research import mom5 as F5
from research import study_boost as B

GRID = {}
for th in (0.35, 0.40, 0.45, 0.50, 0.55):
    for daily in (True, False):
        GRID[f"breadth {th:.0%}, {'daily' if daily else 'at rebalance'}"] = dict(bthr=(th, th), regime_daily=daily)
for on, off in ((0.50, 0.40), (0.45, 0.35), (0.55, 0.40)):
    for daily in (True, False):
        GRID[f"breadth on {on:.0%} / off {off:.0%}, {'daily' if daily else 'at rebalance'}"] = dict(
            bthr=(on, off), regime_daily=daily)


def _job(args):
    name, cfg, offs, liq_yield = args
    d = M.D()
    saved = {}
    if liq_yield:          # the workers are reused, so the panel is restored afterwards
        j = d["syms"].index("LIQUIDBEES")
        days = np.r_[0, np.diff(d["dates"].values).astype("timedelta64[D]").astype(int)].cumsum()
        acc = (1 + liq_yield) ** (days / 365.0)
        base_px = np.nanmedian(d["C"][:, j])
        for key in ("C", "O"):
            saved[key] = d[key][:, j].copy()
            d[key][:, j] = np.where(np.isfinite(saved[key]), base_px * acc, np.nan)
    try:
        parts = []
        for o in offs:
            e, _ = M.sim(dict(Q.R16, **cfg, reb_off=o, cap=M.CAP / 3, brk=0.0), B.START, B.END)
            parts.append(e)
    finally:
        for key, col in saved.items():
            d[key][:, j] = col
    return name, pd.concat(parts, axis=1).ffill().sum(axis=1)


def run(jobs):
    M.D()
    with Pool(4) as pool:
        return dict(pool.map(_job, jobs, chunksize=1))


def main():
    assert M.E.SPLIT_CONFIRM
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 40)
    pd.set_option("display.max_rows", 200)
    cols = ["variant", "A_cagr", "A_maxdd", "A_gain", "B_cagr", "B_maxdd", "B_gain", "all_cagr", "all_maxdd",
            "all_sharpe", "passes_both"]
    out = os.path.join(M.E.D.DATA, "cache")
    # 1. regime grid
    mom = run([("base", {}, B.OFFS, 0.0)] + [(n, c, B.OFFS, 0.0) for n, c in GRID.items()])
    idx = mom["base"].index
    gold = B.gold_curve(idx)
    res = B.evaluate({n: B.balanced(e, gold) for n, e in mom.items()})
    print("\n1. regime grid\n" + res[cols].to_string(index=False), flush=True)
    res.to_csv(f"{out}/study_boost2_regime.csv", index=False)
    # 2. shifted rebalance days for the base and the leading regime settings
    lead = ["breadth 40%, daily", "breadth 50%, at rebalance", "breadth 40%, at rebalance",
            "breadth on 50% / off 40%, daily"]
    rows = []
    for sh in (1, 2, 3):
        offs = tuple(o + sh for o in B.OFFS)
        m2 = run([("base", {}, offs, 0.0)] + [(n, GRID[n], offs, 0.0) for n in lead])
        r = B.evaluate({n: B.balanced(e, gold.reindex(e.index).ffill()) for n, e in m2.items()})
        r.insert(0, "days", "/".join(str(o + 1) for o in offs))
        rows.append(r)
    sh = pd.concat(rows)
    print("\n2. shifted rebalance days\n" + sh[["days"] + cols].to_string(index=False), flush=True)
    sh.to_csv(f"{out}/study_boost2_shift.csv", index=False)
    # 3. liquid fund yield, 4. third sleeve
    m3 = run([("base", {}, B.OFFS, 0.0), ("LIQUIDBEES earns 4.5% in the tranches", {}, B.OFFS, 0.045)])
    curves = {n: B.balanced(e, gold) for n, e in m3.items()}
    ee, _ = M.sim(F5.ETF_TREND, B.START, B.END)
    ee = ee.reindex(idx).ffill()
    cur = pd.DataFrame({"mom": mom["base"] / mom["base"].iloc[0], "gold": gold, "etf": ee / ee.iloc[0], "cash": 1.0})
    for wm, wg, we in ((0.55, 0.30, 0.15), (0.50, 0.25, 0.25), (0.60, 0.25, 0.15), (0.65, 0.20, 0.15)):
        curves[f"3 sleeves {wm:.0%} mom / {wg:.0%} gold / {we:.0%} ETF trend"] = F5.mix(
            cur, {"mom": wm, "gold": wg, "etf": we, "cash": 0.0})
    curves["ETF trend sleeve alone"] = ee / ee.iloc[0] * curves["base"].iloc[0]
    res = B.evaluate(curves)
    print("\n3-4. liquid fund yield, third sleeve\n" + res[cols].to_string(index=False), flush=True)
    res.to_csv(f"{out}/study_boost2_extra.csv", index=False)


if __name__ == "__main__":
    main()
