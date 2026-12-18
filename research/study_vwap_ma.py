"""Round 10 study: VWAP trend and moving-average crossover, per security.

    python -m research.study_vwap_ma                     # every symbol in $MERIDIAN_DATA/equity_minute
    python -m research.study_vwap_ma RELIANCE NIFTYBEES  # chosen symbols
    python -m research.study_vwap_ma --split 2025-01-01 --slip 0.0003 NIFTYBEES

Split: each security's sessions are cut into in-sample (first 60% by default,
or before ``--split``) and held back (the rest). Held-back data is never used
to choose anything.

Target logic (the owner's brief: "based on a split data test, depending upon
the security"): for every security and every base setting, the target is
chosen from TARGETS on in-sample trades only (highest in-sample PF with at
least MIN_N trades), then that same target is applied to the held-back period.

Pass rule fixed before any run (as in round 4): in-sample n >= MIN_N, PF >=
1.3, PF without the 3 best trades >= 1.15. Reported: how many settings pass,
and what those settings then do held back. A setting is also scored pooled
across all securities (one rupee P&L stream), the stricter test of whether an
idea works on the asset class rather than on one name's history.
"""
from __future__ import annotations

import argparse
import itertools
import os
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import minute_bars as M
from research import vwap_ma as V

TARGETS = [0.0, 0.005, 0.01, 0.015, 0.02, 0.03]     # 0 = no target
MIN_N = 30
OPT: dict = {}


def grid():
    G = []
    exits = [dict(stop=s, trail=t) for s, t in itertools.product([0.005, 0.01], [0.0, 0.005, 0.01])]
    exits += [dict(stop=0.0, stop_atr=a, trail=t) for a, t in itertools.product([0.5], [0.0, 0.01])]
    # 1. VWAP: 5-minute bars read every 5/15/30 min, and 30-minute bars
    for (bar, check), win, band, cross, shorts, ex in itertools.product(
            [(5, 5), (5, 15), (5, 30), (30, 30)], [30, 60, 120], [0.0, 0.001, 0.002],
            [True, False], [False, True], exits):
        if win < bar * 2:
            continue
        G.append(("VWAP", dict(bar=bar, check=check, win=win, band=band), dict(cross_only=cross, shorts=shorts, **ex)))
    # 2. MA crossover on 5-minute bars, optional volume filter
    for (fast, slow), kind, band, vol, shorts, ex in itertools.product(
            [(5, 20), (9, 21), (10, 50), (20, 50), (20, 100)], ["ema", "sma"], [0.0, 0.001],
            [0.0, 1.5], [False, True], exits):
        G.append(("MA", dict(bar=5, fast=fast, slow=slow, kind=kind, band=band), dict(shorts=shorts, vol_min=vol, **ex)))
    return G


@lru_cache(maxsize=8)
def bars(sym, bar):
    return M.load(sym, bar)


@lru_cache(maxsize=256)
def signal(sym, fam, key):
    p = dict(key)
    b = bars(sym, p["bar"])
    if fam == "VWAP":
        return V.vwap_signal(b, p["win"], p["check"], p["band"])
    return V.ma_signal(b, p["fast"], p["slow"], p["kind"], p["band"])


def split_mask(b, t):
    days = np.unique(b.dates)
    cut = np.datetime64(OPT["split"]) if OPT.get("split") else days[int(len(days) * OPT["frac"])]
    return t["date"] < cut, cut


def one_symbol(sym):
    rows, pooled = [], []
    for gi, (fam, sp, xp) in enumerate(grid()):
        b = bars(sym, sp["bar"])
        want, evt = signal(sym, fam, tuple(sorted(sp.items())))
        best = None
        for tg in TARGETS:
            t = V.simulate(b, want, evt, tgt=tg, slip=OPT["slip"], pos=OPT["pos"], **xp)
            ins, cut = split_mask(b, t)
            s_is = V.stats(t, ins)
            score = s_is["pf"] if s_is["n"] >= MIN_N else -1
            if best is None or score > best[0]:
                best = (score, tg, t, ins, s_is)
        _, tg, t, ins, s_is = best
        s_oos = V.stats(t, ~ins)
        row = {"sym": sym, "gi": gi, "fam": fam, "sig": str(sp), "exit": str(xp), "tgt": tg, "cut": str(cut)}
        row.update({f"is_{k}": v for k, v in s_is.items()})
        row.update({f"oos_{k}": v for k, v in s_oos.items()})
        rows.append(row)
        for flag, m in ((True, ins), (False, ~ins)):     # totals only: pooled PF = sum of wins / sum of losses
            z, g = t["net"][m], t["gross"][m]
            pooled.append((gi, flag, len(z), z[z > 0].sum(), -z[z < 0].sum(), g[g > 0].sum(), -g[g < 0].sum()))
    return pd.DataFrame(rows), pd.DataFrame(pooled, columns=["gi", "is", "n", "w", "l", "gw", "gl"])


def report(df: pd.DataFrame, tr: pd.DataFrame):
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 70)
    print(f"\n{df.sym.nunique()} securities, {df.gi.nunique()} settings each; target chosen per security on in-sample")
    passed = (df.is_n >= MIN_N) & (df.is_pf >= 1.3) & (df.is_ex3 >= 1.15)
    for fam, d in df.groupby("fam"):
        p = passed[d.index]
        print(f"\n== {fam}, per security x setting: {len(d)} cells")
        print(f"   median PF in-sample {d.is_pf.median():.2f} (before costs {d.is_gpf.median():.2f}), "
              f"held back {d.oos_pf.median():.2f} (before costs {d.oos_gpf.median():.2f})")
        print(f"   median per trade: gross {d.is_gbps.median():.1f} bps, net {d.is_bps.median():.1f} bps; "
              f"median trades in-sample {d.is_n.median():.0f}")
        print(f"   pass in-sample rule: {p.sum()}  ->  their held-back PF median "
              f"{d[p].oos_pf.median() if p.any() else float('nan'):.2f}, share > 1.3: "
              f"{(d[p].oos_pf > 1.3).mean() if p.any() else 0:.0%}")
        print(f"   PF > 1.3 in BOTH periods: {((d.is_pf > 1.3) & (d.oos_pf > 1.3) & (d.is_n >= MIN_N)).sum()} of {len(d)}")
        by_sym = d.groupby("sym").agg(is_pf=("is_pf", "median"), oos_pf=("oos_pf", "median"),
                                      gbps=("is_gbps", "median"), n=("is_n", "median"))
        print(by_sym.round(2).to_string())
    # pooled: one P&L stream per setting across all securities (targets as chosen per security)
    g = tr.groupby(["gi", "is"]).sum()
    pool = pd.DataFrame({"pf": g.w / g.l.where(g.l > 0), "gpf": g.gw / g.gl.where(g.gl > 0), "n": g.n}).unstack("is")
    pool.columns = [f"{a}_{'is' if b else 'oos'}" for a, b in pool.columns]
    meta = df.drop_duplicates("gi").set_index("gi")[["fam", "sig", "exit"]]
    pool = meta.join(pool)
    print("\n== pooled across securities: settings with PF > 1.3 in-sample, ranked by in-sample PF")
    for fam, d in pool.groupby("fam"):
        ok = d[(d.pf_is > 1.3) & (d.n_is >= MIN_N)]
        print(f"   {fam}: {len(ok)} of {len(d)} pass in-sample; held-back PF of those: median "
              f"{ok.pf_oos.median():.2f}, share > 1.3: {(ok.pf_oos > 1.3).mean() if len(ok) else 0:.0%}; "
              f"all settings median {d.pf_is.median():.2f} / {d.pf_oos.median():.2f}")
        top = d[d.n_is >= MIN_N].sort_values("pf_is", ascending=False).head(5)
        print(top.round(2).to_string())
    return pool


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbols", nargs="*")
    ap.add_argument("--split", help="first held-back date, YYYY-MM-DD (default: 60%% of each security's sessions)")
    ap.add_argument("--frac", type=float, default=0.6)
    ap.add_argument("--slip", type=float, default=0.0005, help="slippage per side, fraction (0.0005 = 0.05%%)")
    ap.add_argument("--pos", type=float, default=50_000.0, help="rupees of stock per trade")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    OPT.update(split=a.split, frac=a.frac, slip=a.slip, pos=a.pos)
    syms = a.symbols or M.symbols()
    if not syms:
        raise SystemExit(f"no data: put <SYMBOL>.parquet / .csv minute files in {M.FOLDER}")
    print(f"{len(syms)} securities, {len(grid())} settings x {len(TARGETS)} targets each")
    with Pool(min(a.workers, len(syms)), initializer=OPT.update, initargs=(dict(OPT),)) as pool:
        res = pool.map(one_symbol, syms)
    df = pd.concat([r[0] for r in res], ignore_index=True)
    tr = pd.concat([r[1] for r in res], ignore_index=True)
    pool = report(df, tr)
    out = os.path.join(M.DATA, "cache")
    os.makedirs(out, exist_ok=True)
    df.to_csv(os.path.join(out, "study_vwap_ma.csv"), index=False)
    pool.to_csv(os.path.join(out, "study_vwap_ma_pooled.csv"))
    print(f"\nsaved {out}/study_vwap_ma.csv and study_vwap_ma_pooled.csv")


if __name__ == "__main__":
    main()
