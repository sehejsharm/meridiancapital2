"""Apply the fixed in-sample rule to the pooled stock-options study."""
from __future__ import annotations
import os
import numpy as np, pandas as pd
from research import data as D

def main():
    z = np.load(os.path.join(D.DATA, "cache", "stocks_study.npz"), allow_pickle=True)
    G = pd.read_csv(os.path.join(D.DATA, "cache", "stocks_exits.csv"))
    keys = [eval(k) for k in z["keys"]]
    def pf(w, l): return np.where(l > 0, w / np.maximum(l, 1e-9), 0)
    is_pf, oos_pf = pf(z["is_w"], z["is_l"]), pf(z["oos_w"], z["oos_l"])
    t3 = np.where(np.isfinite(z["top3_is"]), np.maximum(z["top3_is"], 0), 0).sum(-1)
    is_ex3 = pf(z["is_w"] - t3, z["is_l"])
    t3o = np.where(np.isfinite(z["top3_oos"]), np.maximum(z["top3_oos"], 0), 0).sum(-1)
    oos_ex3 = pf(z["oos_w"] - t3o, z["oos_l"])
    hpos = ((z["hw"] / np.maximum(z["hl"], 1e-9)) > 1).sum(-1)
    ok = (z["is_n"] >= 300) & (is_pf >= 1.3) & (is_ex3 >= 1.15) & (hpos >= 5)
    print(f"variants {is_pf.size:,} | median IS PF {np.median(is_pf):.3f} | median held-back PF {np.median(oos_pf):.3f}")
    print(f"IS PF > 1.3 (any n): {(is_pf > 1.3).sum():,} | pass full in-sample rule: {int(ok.sum()):,}")
    rows = []
    for si, j in zip(*np.where(ok)):
        rows.append({"entry": keys[si][0], "contract": keys[si][1], **G.iloc[j].to_dict(), "is_n": int(z["is_n"][si, j]),
                     "is_pf": round(float(is_pf[si, j]), 3), "is_ex3": round(float(is_ex3[si, j]), 3), "h+": int(hpos[si, j]),
                     "oos_n": int(z["oos_n"][si, j]), "oos_pf": round(float(oos_pf[si, j]), 3), "oos_ex3": round(float(oos_ex3[si, j]), 3)})
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 30)
    if len(df):
        df = df.sort_values("is_pf", ascending=False)
        print(df.head(20).to_string(index=False))
        print(f"held-back PF of passing: median {df.oos_pf.median():.2f}, >1.3: {(df.oos_pf > 1.3).mean():.2f}, >1: {(df.oos_pf > 1).mean():.2f}")
    # by factor, all variants
    kdf = pd.DataFrame([{"L": k[0][0], "clr": k[0][1], "start": k[0][2], "filt": k[0][4], "dte": str(k[1][0]), "off": k[1][1]} for k in keys])
    med_is, med_oos = np.median(is_pf, axis=1), np.median(oos_pf, axis=1)
    kdf["is"], kdf["oos"] = med_is, med_oos
    for f in ["L", "clr", "start", "filt", "dte", "off"]:
        print(kdf.groupby(f)[["is", "oos"]].median().round(3).T.to_string())

if __name__ == "__main__":
    main()
