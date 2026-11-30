"""Stage 3: the held-back period, opened once, for the setting chosen in-sample
(and for the whole stage-2 grid, to see whether the edge is a plateau)."""
from __future__ import annotations
import itertools, sys
from datetime import date
from multiprocessing import Pool
import pandas as pd
from research import runner, families as F
from research.sim import stats, by_period, frame
from research.study_e_grid import BASE, robust

OOS0, OOS1 = date(2025, 4, 1), date(2026, 7, 2)
CHOSEN = dict(BASE, dte_ok=(0, 1, 2), k=0.3, persist=0.85, band=0.05, stop=0.3)

def one(args):
    sym, p, s0, s1 = args
    tr = runner.run(sym, F.fam_e, p, s0, s1)
    return {**{k: str(v) for k, v in p.items() if k not in BASE}, **stats(tr), **robust(tr)}

def main(sym="SENSEX"):
    runner.chains(sym)
    tr = runner.run(sym, F.fam_e, CHOSEN, OOS0, OOS1)
    print("CHOSEN setting, held-back", OOS0, "..", OOS1); print(stats(tr), robust(tr)); print(by_period(tr))
    f = frame(tr); print(f.groupby("dte").net.agg(["size", "sum"]).round())
    jobs = [(sym, dict(BASE, dte_ok=(0, 1, 2), k=k, persist=per, band=band, stop=stop), OOS0, OOS1)
            for k, per, band, stop in itertools.product([0.2, 0.3, 0.4], [0.75, 0.85], [0.03, 0.05, 0.1], [0.3, 0.4, 0.5])]
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, jobs, chunksize=4))
    pd.set_option("display.width", 250)
    print(f"\nwhole grid (dte 0-2), held-back: {len(df)} settings | PF>1.3: {(df.pf>1.3).sum()} | PF>1: {(df.pf>1).sum()} | median PF {df.pf.median():.2f} | median PF_ex3 {df.pf_ex3.median():.2f}")
    print(df.sort_values("pf", ascending=False).to_string(index=False))

if __name__ == "__main__":
    main(*sys.argv[1:])
