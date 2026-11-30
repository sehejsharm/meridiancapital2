"""Stage 5: family E by strike moneyness x days-to-expiry, SENSEX and NIFTY.
Ranked on in-sample (worst of the two markets); held-back shown alongside."""
from __future__ import annotations
import itertools
from multiprocessing import Pool
import pandas as pd
from research import runner, families as F
from research.sim import stats
from research.study_e_grid import robust
from research.study_e0 import PERIODS

BASE = {"risk_rs": 1e9, "cap_frac": 0.5, "max_lots": 1, "capital": 50_000}  # one lot, always (raw edge)

def one(p):
    out = {k: str(v) for k, v in p.items() if k not in BASE}
    for sym, (is_, oos) in PERIODS.items():
        for tag, (a, b) in (("is", is_), ("oos", oos)):
            tr = runner.run(sym, F.fam_e, p, a, b)
            s = stats(tr); r = robust(tr)
            out[f"{sym[:2]}_{tag}_n"] = s.get("n", 0)
            out[f"{sym[:2]}_{tag}_pf"] = s.get("pf", 0)
            out[f"{sym[:2]}_{tag}_ex3"] = r.get("pf_ex3", 0)
            out[f"{sym[:2]}_{tag}_h+"] = r.get("halves+", "")
            out[f"{sym[:2]}_{tag}_dd"] = s.get("max_dd", 0)
    return out

def main():
    runner.chains("SENSEX"); runner.chains("NIFTY")
    jobs = []
    for off, dte, stop, st, k in itertools.product([0, -1, -2], [(0,), (0, 1), (0, 1, 2), (0, 1, 2, 3, 4)],
                                                   [0.3, 0.45], [(10, 0), (10, 30)], [0.2, 0.3]):
        jobs.append(dict(BASE, offset=off, dte_ok=dte, stop=stop, start=st, k=k, persist=0.85, band=0.05))
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, jobs, chunksize=2))
    df["is_score"] = df[["SE_is_ex3", "NI_is_ex3"]].min(axis=1)
    df["oos_min_pf"] = df[["SE_oos_pf", "NI_oos_pf"]].min(axis=1)
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 50)
    cols = ["offset", "dte_ok", "stop", "start", "k", "SE_is_n", "SE_is_pf", "SE_is_ex3", "NI_is_n", "NI_is_pf", "NI_is_ex3",
            "is_score", "SE_oos_n", "SE_oos_pf", "SE_oos_ex3", "SE_oos_dd", "NI_oos_n", "NI_oos_pf", "NI_oos_ex3", "NI_oos_dd", "oos_min_pf"]
    print(df.sort_values("is_score", ascending=False)[cols].head(30).to_string(index=False))
    print("\nby offset: median OOS PF (SE, NI)")
    print(df.groupby("offset")[["SE_is_pf", "NI_is_pf", "SE_oos_pf", "NI_oos_pf", "SE_oos_ex3", "NI_oos_ex3"]].median())
    print(df.groupby("start")[["SE_is_pf", "NI_is_pf", "SE_oos_pf", "NI_oos_pf", "SE_oos_ex3", "NI_oos_ex3"]].median())
    print(df.groupby("dte_ok")[["SE_is_pf", "NI_is_pf", "SE_oos_pf", "NI_oos_pf", "SE_oos_ex3", "NI_oos_ex3"]].median())
    df.to_csv(f"{runner.CACHE_DIR}/stage5b_e_itm_1lot.csv", index=False)

if __name__ == "__main__":
    main()
