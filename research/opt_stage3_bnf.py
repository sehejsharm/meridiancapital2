"""Stage 3 on BANKNIFTY (monthly contracts traded in their expiry week),
same grid and in-sample rule; NIFTY pairing as the second-market check."""
from __future__ import annotations
import numpy as np, pandas as pd
from research import opt_stage3 as S3
from research.opt_stage2 import exit_grid

def main():
    rB = S3.stats_arrays("BANKNIFTY")
    rN = S3.stats_arrays("NIFTY")
    kB = [eval(k) for k in rB["keys"]]; kN = [eval(k) for k in rN["keys"]]
    G, _ = exit_grid(0)
    pB = S3.passes(rB)
    print(f"BANKNIFTY settings x exits: {pB.size:,} | pass in-sample rule: {int(pB.sum()):,}")
    rows = []
    for si, j in zip(*np.where(pB)):
        rows.append({"entry": kB[si][0], "dte": kB[si][1][0], "off": kB[si][1][1], **G.iloc[j].to_dict(),
                     "is_n": int(rB["is_n"][si, j]), "is_pf": float(rB["is_pf"][si, j]), "is_ex3": float(rB["is_ex3"][si, j]),
                     "oos_n": int(rB["oos_n"][si, j]), "oos_pf": float(rB["oos_pf"][si, j]), "oos_ex3": float(rB["oos_ex3"][si, j])})
    df = pd.DataFrame(rows)
    if len(df):
        df = df.sort_values("is_pf", ascending=False)
        pd.set_option("display.width", 320); pd.set_option("display.max_columns", 30)
        print(df.head(20).round(3).to_string(index=False))
        print(f"held-back PF of passing settings: median {df.oos_pf.median():.2f}, >1.3: {(df.oos_pf>1.3).mean():.2f}, >1: {(df.oos_pf>1).mean():.2f}")
        t = df.head(200); print(f"top 200 by in-sample PF: held-back median {t.oos_pf.median():.2f}, >1.3: {(t.oos_pf>1.3).mean():.2f}")
    # paired with NIFTY (same entry, expiry window, strikes in the money)
    iN = {k: i for i, k in enumerate(kN)}
    pN = S3.passes(rN)
    both = 0
    for si, k in enumerate(kB):
        ni = iN.get(k)
        if ni is not None:
            both += int((pB[si] & pN[ni]).sum())
    print("pass in-sample on both BANKNIFTY and NIFTY:", both)

if __name__ == "__main__":
    main()
