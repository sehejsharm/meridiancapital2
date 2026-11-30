"""BANKNIFTY monthly options on every day of the month (Upstox, Oct 2024 - Jun
2026), permuting the expiry window, entry, strike and exits."""
from __future__ import annotations
from datetime import date
import numpy as np, pandas as pd
from research.opt_generic import stats_arrays, passes
from research.opt_stage2 import exit_grid

PER = ((date(2024, 10, 1), date(2025, 7, 31)), (date(2025, 8, 1), date(2026, 6, 30)))
ENTRY = dict(lookbacks=(60, 90, 120), clearances=(0.0, 0.0005), starts=(59, 89, 119), ends=(194, 284),
             filters=("none", "twap", "gapdir"))
DTES = ((0, 1), (2, 6), (7, 13), (14, 21), (22, 35))

def main():
    r = stats_arrays("bnf_upstox", "BANKNIFTY", PER, ENTRY, DTES, (0, 1, 2, 3), source="upstox", max_days=35)
    keys = [eval(k) for k in r["keys"]]
    G, _ = exit_grid(0)
    p = passes(r, nmin=60)
    print(f"variants {p.size:,} | pass in-sample (n>=60): {int(p.sum()):,}")
    by = {}
    for si, k in enumerate(keys):
        by.setdefault(k[1][0], []).append(si)
    for dte, sis in by.items():
        pp = p[sis]
        oos = r["oos_pf"][sis][pp]
        print(f"  expiry window {dte}: pass {int(pp.sum()):,} | held-back PF median {np.median(oos) if len(oos) else float('nan'):.2f} | >1.3: {(oos > 1.3).mean() if len(oos) else 0:.2f}")
    rows = []
    for si, j in zip(*np.where(p)):
        rows.append({"entry": keys[si][0], "dte": keys[si][1][0], "off": keys[si][1][1], **G.iloc[j].to_dict(),
                     "is_n": int(r["is_n"][si, j]), "is_pf": float(r["is_pf"][si, j]), "is_ex3": float(r["is_ex3"][si, j]),
                     "oos_n": int(r["oos_n"][si, j]), "oos_pf": float(r["oos_pf"][si, j]), "oos_ex3": float(r["oos_ex3"][si, j])})
    df = pd.DataFrame(rows)
    if len(df):
        df = df.sort_values("is_pf", ascending=False)
        pd.set_option("display.width", 320); pd.set_option("display.max_columns", 30)
        print(df.head(15).round(3).to_string(index=False))
        t = df.head(200)
        print(f"top 200 by in-sample PF: held-back median {t.oos_pf.median():.2f}, >1.3: {(t.oos_pf > 1.3).mean():.2f}")

if __name__ == "__main__":
    main()
