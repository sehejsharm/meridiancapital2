"""Literature hypotheses on SENSEX (and NIFTY as a second market), one lot per
trade, in-sample / held-back as before."""
from __future__ import annotations
import itertools, sys
from datetime import date
from multiprocessing import Pool
import pandas as pd
from research import runner, families as F
from research.sim import stats
from research.study_e_grid import robust

PER = {"SENSEX": ((date(2023, 8, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2))),
       "NIFTY": ((date(2021, 5, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 6, 30)))}
BASE = {"risk_rs": 1e9, "hard_risk_rs": 1e9, "cap_frac": 99, "max_lots": 1, "capital": 50_000}

def grid(fam):
    g = []
    if fam == "IM":
        for k, cm, at, off, dte in itertools.product([0.0, 0.1, 0.2], [False, True], [(14, 59), (14, 29)], [0, -2],
                                                     [None, (0,), (1, 2, 3, 4)]):
            p = dict(k=k, confirm_mid=cm, at=at, offset=off, stop=0.5, force=(15, 25))
            if dte: p["dte_ok"] = dte
            g.append(p)
    if fam == "NA":
        for mult, ev, st, off, stop, dte in itertools.product([1.0, 1.5], [30, 15], [(9, 45), (10, 15)], [0, -2], [0.3, 0.5],
                                                             [None, (0, 1)]):
            p = dict(mult=mult, every=ev, start=st, end=(14, 30), offset=off, stop=stop, force=(15, 15))
            if dte: p["dte_ok"] = dte
            g.append(p)
    return [dict(BASE, **p) for p in g]

def one(a):
    fam, p = a
    out = {"fam": fam, **{k: str(v) for k, v in p.items() if k not in BASE}}
    for sym, (is_, oos) in PER.items():
        for tag, (s0, s1) in (("is", is_), ("oos", oos)):
            tr = runner.run(sym, F.FAMILIES[fam], p, s0, s1)
            s = stats(tr); r = robust(tr)
            k = f"{sym[:2]}_{tag}"
            out[f"{k}_n"], out[f"{k}_pf"], out[f"{k}_ex3"] = s.get("n", 0), s.get("pf", 0), r.get("pf_ex3", 0)
    return out

def main(fams="IM,NA"):
    runner.chains("SENSEX"); runner.chains("NIFTY")
    jobs = [(f, p) for f in fams.split(",") for p in grid(f)]
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, jobs, chunksize=2))
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40)
    for f in df.fam.unique():
        d = df[df.fam == f].copy()
        d["is_min"] = d[["SE_is_pf", "NI_is_pf"]].min(axis=1)
        print(f"\n=== {f}: {len(d)} settings | SENSEX IS PF>1.3: {(d.SE_is_pf>1.3).sum()} | both IS>1.3: {((d.SE_is_pf>1.3)&(d.NI_is_pf>1.3)).sum()} "
              f"| median PF SE is/oos {d.SE_is_pf.median():.2f}/{d.SE_oos_pf.median():.2f} NI is/oos {d.NI_is_pf.median():.2f}/{d.NI_oos_pf.median():.2f}")
        print(d.sort_values("is_min", ascending=False).head(10).to_string(index=False))
    df.to_csv(f"{runner.D.DATA}/cache/study_lit.csv", index=False)

if __name__ == "__main__":
    main(*sys.argv[1:])
