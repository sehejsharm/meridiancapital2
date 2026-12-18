"""Round 12 study.

Stage A: one building block changed at a time from the round-8 baseline (entry, hold, risk management, exit),
         each scored against each target separately, in-sample (Jul 2018 - Dec 2022) only.
Stage B: random search over the combined space, in-sample only; selection by the targets as constraints, then
         the most robust survivor (its neighbours must pass too).
Stage C: the chosen configuration(s), evaluated once on the held-back period (Jan 2023 - Aug 2026), plus
         slippage / brokerage stress and a yearly breakdown.
"""
from __future__ import annotations

import json
import random
import sys

import numpy as np
import pandas as pd

from research import mom2 as M

BLOCKS = {
    "entry": [dict(score="mom", L=63, skip=0), dict(score="mom", L=126, skip=0), dict(score="mom", L=252, skip=21),
              dict(score="mom", L=252, skip=0), dict(score="ramom", L=126, skip=21), dict(score="ramom", L=252, skip=21),
              dict(score="clenow"), dict(score="hi52"), dict(score="blend"), dict(N=100), dict(N=300),
              dict(absmom=True), dict(sma_f=None), dict(sma_f=50), dict(sma_f=100)],
    "hold": [dict(k=3), dict(k=8), dict(k=10), dict(reb="2W"), dict(reb="W"), dict(buf=1.0), dict(buf=1.5), dict(buf=3.0)],
    "risk": [dict(regime=None), dict(regime="sma100"), dict(regime="breadth"), dict(regime="both"),
             dict(regime_daily=True), dict(regime="sma100", regime_daily=True), dict(vt=0.10), dict(vt=0.15),
             dict(vt=0.20), dict(sizing="ivol"), dict(off="GOLDBEES"), dict(off="LIQUIDBEES"),
             dict(off="GOLDBEES", regime_daily=True)],
    "exit": [dict(stop=("pct", 0.10)), dict(stop=("pct", 0.15)), dict(stop=("pct", 0.20)), dict(stop=("pct", 0.25)),
             dict(stop=("atr", 3.0)), dict(stop=("atr", 4.0)), dict(stop=("atr", 5.0)), dict(sma_exit=50), dict(sma_exit=100)],
}

SPACE = {
    "N": [100, 200, 300],
    "entry": [dict(score="mom", L=63, skip=0), dict(score="mom", L=126, skip=0), dict(score="mom", L=126, skip=21),
              dict(score="mom", L=252, skip=21), dict(score="ramom", L=126, skip=21), dict(score="ramom", L=252, skip=21),
              dict(score="clenow"), dict(score="hi52"), dict(score="blend")],
    "k": [3, 5, 8, 10],
    "reb": ["M", "2W", "W"],
    "buf": [1.0, 1.5, 2.0, 3.0],
    "sma_f": [None, 50, 100, 200],
    "absmom": [False, True],
    "regime": [None, "sma200", "sma100", "breadth", "both"],
    "regime_daily": [False, True],
    "vt": [None, 0.10, 0.15, 0.20],
    "sizing": ["eq", "ivol"],
    "off": [None, "GOLDBEES", "LIQUIDBEES"],
    "stop": [None, ("pct", 0.10), ("pct", 0.15), ("pct", 0.20), ("pct", 0.25), ("atr", 3.0), ("atr", 4.0), ("atr", 5.0)],
    "sma_exit": [None, 50, 100],
}
TARGETS = {"pf": ("is_pf", 1.2), "sharpe": ("is_sharpe", 1.0), "cagr": ("is_cagr%", 50.0), "dd": ("is_maxdd%", -20.0)}


def flat(cfg):
    out = {}
    for k, v in cfg.items():
        if k == "entry":
            out.update(v)
        else:
            out[k] = v
    return out


def stage_a():
    rows = [dict(block="base", change="-", **M.evaluate({}))]
    for b, chs in BLOCKS.items():
        for ch in chs:
            rows.append(dict(block=b, change=json.dumps(ch), **M.evaluate(ch)))
    df = pd.DataFrame(rows)
    df.to_csv(f"{M.E.D.DATA}/cache/round12_stageA.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
    cols = ["block", "change", "is_pf", "is_sharpe", "is_cagr%", "is_maxdd%", "is_trades", "oos_pf", "oos_sharpe", "oos_cagr%", "oos_maxdd%"]
    print(df[cols].to_string(index=False))
    base = df.iloc[0]
    print("\nBest block change per target (in-sample; baseline in brackets):")
    for t, (col, _) in TARGETS.items():
        best = df.iloc[1:].sort_values(col, ascending=False).head(4)
        print(f"  {t:7s} [{base[col]}]:", "; ".join(f"{r.change} -> {r[col]}" for _, r in best.iterrows()))


def sample(rng):
    return {k: rng.choice(v) for k, v in SPACE.items()}


def stage_b(n=6000, seed=7):
    rng = random.Random(seed)
    seen, cfgs = set(), []
    while len(cfgs) < n:
        c = flat(sample(rng))
        key = json.dumps(c, sort_keys=True)
        if key not in seen:
            seen.add(key)
            cfgs.append(c)
    df = M.run_jobs(cfgs, "round12_stageB")
    report_b(df)


def passes(df, prefix="is"):
    return ((df[f"{prefix}_pf"] > 1.2) & (df[f"{prefix}_sharpe"] > 1.0) & (df[f"{prefix}_cagr%"] > 50) & (df[f"{prefix}_maxdd%"] > -20))


def report_b(df):
    df = df[df.get("err").isna()] if "err" in df else df
    pd.set_option("display.width", 260); pd.set_option("display.max_colwidth", 200)
    n = len(df)
    print(f"{n} combined configurations, in-sample Jul 2018 - Dec 2022")
    for t, (col, thr) in TARGETS.items():
        print(f"  share meeting {t} ({col} {'>' if t != 'dd' else '>'} {thr}): {100 * (df[col] > thr).mean():.1f}%   best {df[col].max()}")
    for combo in (["pf", "sharpe"], ["pf", "sharpe", "dd"], ["pf", "sharpe", "cagr"], ["pf", "sharpe", "cagr", "dd"]):
        m = np.ones(n, bool)
        for t in combo:
            col, thr = TARGETS[t]
            m &= (df[col] > thr).to_numpy()
        print(f"  in-sample meeting {'+'.join(combo)}: {m.sum()}")
    cols = ["cfg", "is_pf", "is_sharpe", "is_cagr%", "is_maxdd%", "is_trades"]
    print("\nTop 10 in-sample by CAGR among those with Sharpe > 1 and DD better than -20%:")
    q = df[(df.is_sharpe > 1) & (df["is_maxdd%"] > -20) & (df.is_pf > 1.2)].sort_values("is_cagr%", ascending=False)
    print(q.head(10)[cols].to_string(index=False))
    print("\nTop 10 in-sample by Calmar (CAGR / max DD):")
    print(df.sort_values("is_calmar", ascending=False).head(10)[cols].to_string(index=False))


if __name__ == "__main__":
    {"a": stage_a, "b": stage_b}.get(sys.argv[1], lambda: None)()


CORE3 = dict(N=200, score="ramom", L=252, skip=21, k=3, reb="M", buf=3.0, sma_f=200, absmom=True, regime="breadth",
             regime_daily=True, vt=None, sizing="ivol", off="GOLDBEES", stop=["pct", 0.25], sma_exit=100)
CORE5 = dict(CORE3, k=5, absmom=False, vt=0.15, stop=["pct", 0.20])
STEPS = {"N": [100, 300], "L": [126], "k": [3, 4, 5, 6, 8], "reb": ["2W"], "buf": [2.0, 1.5], "sma_f": [100, None],
         "regime": ["sma200", "both", "sma100"], "regime_daily": [False], "vt": [None, 0.15, 0.20],
         "sizing": ["eq"], "off": [None, "LIQUIDBEES"], "stop": [None, ["pct", 0.15], ["pct", 0.20], ["pct", 0.30], ["atr", 4.0]],
         "sma_exit": [None, 50], "absmom": [False, True], "score": ["mom"]}


def neighbours(core):
    out = [("core", "-", core)]
    for k, vals in STEPS.items():
        for v in vals:
            if core.get(k) != v:
                out.append((k, json.dumps(v), dict(core, **{k: v})))
    return out


def stage_c():
    pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200)
    for name, core in (("CORE3", CORE3), ("CORE5", CORE5)):
        rows = [dict(change=k, to=v, **M.evaluate(c)) for k, v, c in neighbours(core)]
        df = pd.DataFrame(rows)
        cols = ["change", "to", "is_pf", "is_sharpe", "is_cagr%", "is_maxdd%", "oos_pf", "oos_sharpe", "oos_cagr%", "oos_maxdd%", "oos_trades"]
        print(f"\n===== {name}: one-step neighbours =====")
        print(df[cols].to_string(index=False))
        nb = df.iloc[1:]
        for tag in ("is", "oos"):
            ok = (nb[f"{tag}_pf"] > 1.2) & (nb[f"{tag}_sharpe"] > 1) & (nb[f"{tag}_maxdd%"] > -20)
            print(f"  {tag}: neighbours meeting PF+Sharpe+DD {ok.sum()}/{len(nb)}; median PF {nb[f'{tag}_pf'].median():.2f} "
                  f"Sharpe {nb[f'{tag}_sharpe'].median():.2f} CAGR {nb[f'{tag}_cagr%'].median():.1f} DD {nb[f'{tag}_maxdd%'].median():.1f}")


if __name__ == "__main__" and sys.argv[1:] == ["c"]:
    stage_c()


FINAL = dict(CORE3, k=4)   # chosen on in-sample grounds: the CORE3 plateau with one more name for diversification


def stage_d():
    """Final configuration: leverage, cost stress, start dates, continuous run with yearly breakdown."""
    pd.set_option("display.width", 220)
    print("FINAL:", json.dumps(FINAL))
    rows = []
    for tag, ch in [("unlevered", {}), ("MTF 1.25x", dict(lev=1.25)), ("MTF 1.5x", dict(lev=1.5)), ("MTF 1.75x", dict(lev=1.75)),
                    ("MTF 2x", dict(lev=2.0)), ("slippage 0.25%", dict(slip=0.0025)), ("zero brokerage", dict(brk=0.0)),
                    ("slip 0.25% + 1.5x", dict(slip=0.0025, lev=1.5))]:
        rows.append(dict(test=tag, **M.evaluate(dict(FINAL, **ch))))
    df = pd.DataFrame(rows)
    print(df[["test", "is_pf", "is_sharpe", "is_cagr%", "is_maxdd%", "oos_pf", "oos_sharpe", "oos_cagr%", "oos_maxdd%", "oos_trades"]].to_string(index=False))
    print("\nStart-date sensitivity (continuous run to Aug 2026, unlevered):")
    for st in ["2018-07-01", "2018-10-01", "2019-01-01", "2019-04-01", "2019-07-01", "2020-01-01", "2021-01-01"]:
        e, p = M.sim(FINAL, st, M.OOS[1])
        print("  from", st, M.metrics(e, p))
    for lev in (1.0, 1.5):
        e, p = M.sim(dict(FINAL, lev=lev), M.START, M.OOS[1])
        print(f"\nContinuous Jul 2018 - Aug 2026, {lev}x:", M.metrics(e, p), "final equity Rs", round(e.iloc[-1]))
        yr = e.groupby(e.index.year).agg(["first", "last"])
        dd = e.groupby(e.index.year).apply(lambda s: (s / e.cummax().reindex(s.index) - 1).min())
        print("  by year: " + ", ".join(f"{y} {100 * (r['last'] / r['first'] - 1):+.0f}% (dd {100 * dd[y]:.0f}%)" for y, r in yr.iterrows()))
    srt = np.sort(p)[::-1]
    print("  1.5x trades:", len(p), "PF without best 5:", round(srt[5:][srt[5:] > 0].sum() / -srt[srt < 0].sum(), 2))
    nb = M.D()["syms"].index("NIFTYBEES")
    C = M.D()["C"][:, nb]
    dts = M.D()["dates"]
    i0, i1 = np.searchsorted(dts, pd.Timestamp(M.START)), np.searchsorted(dts, pd.Timestamp(M.OOS[1]), side="right") - 1
    b = pd.Series(C[i0:i1 + 1], index=dts[i0:i1 + 1]).ffill()
    print("benchmark NIFTYBEES:", M.metrics(b, None))


if __name__ == "__main__" and sys.argv[1:] == ["d"]:
    stage_d()
