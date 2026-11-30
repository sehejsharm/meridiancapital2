"""Stage 4: expiry-day-only trend pullback (E0), SENSEX and NIFTY side by side.

Settings are ranked by in-sample results only; held-back columns are printed
next to them so the plateau's stability can be judged, not to choose from.
"""
from __future__ import annotations
import itertools
from datetime import date
from multiprocessing import Pool
import pandas as pd
from research import runner, families as F
from research.sim import stats
from research.study_e_grid import BASE, robust

PERIODS = {"SENSEX": ((date(2023, 8, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2))),
           "NIFTY": ((date(2021, 5, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2)))}

def one(args):
    p = args
    out = {k: str(v) for k, v in p.items() if k not in BASE and k != "dte_ok"}
    for sym, (is_, oos) in PERIODS.items():
        for tag, (a, b) in (("is", is_), ("oos", oos)):
            tr = runner.run(sym, F.fam_e, p, a, b)
            s = stats(tr); r = robust(tr)
            out[f"{sym[:2]}_{tag}_n"] = s.get("n", 0)
            out[f"{sym[:2]}_{tag}_pf"] = s.get("pf", 0)
            out[f"{sym[:2]}_{tag}_ex3"] = r.get("pf_ex3", 0)
            out[f"{sym[:2]}_{tag}_dd"] = s.get("max_dd", 0)
    return out

def main():
    runner.chains("SENSEX"); runner.chains("NIFTY")
    jobs = []
    for end, off, stop, k, per in itertools.product([(12, 0), (13, 0), (14, 0)], [0, -1], [0.3, 0.5], [0.2, 0.3], [0.8, 0.85]):
        jobs.append(dict(BASE, dte_ok=(0,), start=(10, 0), end=end, offset=off, stop=stop, k=k, persist=per, band=0.05))
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, jobs, chunksize=2))
    df["is_score"] = df[["SE_is_ex3", "NI_is_ex3"]].min(axis=1)
    pd.set_option("display.width", 300); pd.set_option("display.max_columns", 40)
    print(df.sort_values("is_score", ascending=False).to_string(index=False))
    for c in ["SE_oos_pf", "NI_oos_pf"]:
        print(c, "median", df[c].median(), "share>1.3", (df[c] > 1.3).mean().round(2))
    df.to_csv(f"{runner.CACHE_DIR}/stage4_e0.csv", index=False)

if __name__ == "__main__":
    main()
