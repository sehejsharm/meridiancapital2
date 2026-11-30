"""Stage 1: screen the candidate families on SENSEX, in-sample only.

In-sample  : SENSEX 2023-08-01 .. 2025-03-31 (about 20 months)
Held back  : 2025-04-01 .. 2026-07-02 — not looked at in this stage.

Each family gets a small grid (tens of settings, not thousands) so that a
winner has to be a broad plateau rather than one lucky corner.

    MERIDIAN_DATA=/path/to/data python -m research.study_families
"""

from __future__ import annotations

import itertools
import sys
from datetime import date
from multiprocessing import Pool

import pandas as pd

from research import runner
from research.families import FAMILIES
from research.sim import stats

IS_START, IS_END = date(2023, 8, 1), date(2025, 3, 31)
BASE = {"risk_rs": 5000, "cap_frac": 0.5, "max_lots": 10, "capital": 50_000}


def grid(fam: str) -> list[dict]:
    g = []
    if fam == "A":
        for k, conf, stop, hold in itertools.product([0.25, 0.35, 0.5], [3, 10], [0.25, 0.4], [45, 90]):
            g.append({"k": k, "conf": conf, "stop": stop, "hold": hold, "offset": 0})
    elif fam == "B":
        for gg, cf, stop, force in itertools.product([0.15, 0.25, 0.4], [(9, 20), (9, 30), (9, 45)], [0.25, 0.4], [(12, 0), (15, 15)]):
            g.append({"g": gg, "confirm": cf, "stop": stop, "force": force, "offset": 0})
    elif fam == "C":
        for k, st, stop, off, tgt in itertools.product([0.3, 0.5, 0.7], [(13, 0), (14, 0)], [0.3, 0.5], [0, 1], [None, 1.0]):
            g.append({"k": k, "start": st, "end": (st[0] + 1, 0), "stop": stop, "offset": off, "target": tgt})
    elif fam == "E":
        for k, per, band, stop, tr in itertools.product([0.3, 0.5], [0.7, 0.85], [0.05, 0.15], [0.25, 0.4], [False, True]):
            p = {"k": k, "persist": per, "band": band, "stop": stop, "offset": 0}
            if tr:
                p.update(trail_at=0.5, trail_gap=0.3)
            g.append(p)
    return [dict(BASE, **p) for p in g]


def one(args):
    sym, fam, p = args
    tr = runner.run(sym, FAMILIES[fam], p, IS_START, IS_END)
    s = stats(tr)
    return {"fam": fam, **{k: str(v) for k, v in p.items() if k not in BASE}, **s}


def main(sym: str = "SENSEX", fams: str = "ABCE") -> None:
    runner.chains(sym)  # load once before forking
    jobs = [(sym, f, p) for f in fams for p in grid(f)]
    with Pool(4) as pool:
        rows = pool.map(one, jobs, chunksize=2)
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    for f in fams:
        d = df[df.fam == f].dropna(axis=1, how="all").sort_values("pf", ascending=False)
        print(f"\n=== family {f}  ({len(d)} settings)  in-sample {IS_START}..{IS_END}")
        print(d.head(12).to_string(index=False))
        print(f"  settings with PF>1.3 and n>=30: {int(((d.pf > 1.3) & (d.n >= 30)).sum())} of {len(d)};"
              f" median PF {d.pf.median():.2f}")
    df.to_csv(f"{runner.CACHE_DIR}/stage1_{sym}.csv", index=False)


if __name__ == "__main__":
    main(*sys.argv[1:])
