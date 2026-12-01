"""Round 9 study: intraday frameworks on NIFTY / BANKNIFTY via index ETFs.
Chosen on in-sample (to Mar 2025), held back Apr 2025 - Jul 2026; a setting
must pass in-sample on both NIFTY and BANKNIFTY."""
from __future__ import annotations
import itertools
from datetime import date
from multiprocessing import Pool
import pandas as pd
from research import etf_intraday as X

PER = {"NIFTY": ((date(2021, 6, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2))),
       "BANKNIFTY": ((date(2021, 6, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2))),
       "SENSEX": ((date(2022, 10, 1), date(2025, 3, 31)), (date(2025, 4, 1), date(2026, 7, 2)))}

def grid():
    G = []
    for R, st, tr in itertools.product([15, 30], ["far", "mid"], [None, 2.0]):
        G.append(("ORB", dict(R=R, stop_at=st, tgt_r=tr)))
    for L, stop, trail in itertools.product([60, 90, 120], [0.003, 0.005], [None, 0.004]):
        G.append(("DONCH", dict(L=L, stop=stop, trail=trail)))
    for k, per, band in itertools.product([0.2, 0.3, 0.4], [0.75, 0.85], [0.05, 0.1]):
        G.append(("PULLBACK", dict(k=k, per=per, band=band)))
    for k, stop in itertools.product([0.3, 0.4, 0.5], [0.003, 0.005]):
        G.append(("FADE", dict(k=k, stop=stop)))
    for at, full, thr in itertools.product([(14, 29), (14, 59)], [False, True], [0.0, 0.2]):
        G.append(("IMOM", dict(at=at, full=full, thr=thr)))
    for mult, every, stop in itertools.product([1.0, 1.5], [30, 15], [None, 0.005]):
        G.append(("NOISE", dict(mult=mult, every=every, stop=stop)))
    for g, mode, stop in itertools.product([0.2, 0.4], ["fade", "go"], [0.003, 0.006]):
        G.append(("GAP", dict(g=g, mode=mode, stop=stop)))
    for R, k in itertools.product([5, 15, 30], [0.1, 0.25]):
        G.append(("DRIVE", dict(R=R, k=k)))
    return G

def one(job):
    fam, p = job
    out = {"fam": fam, "p": str(p)}
    for sym, (is_, oos) in PER.items():
        for tag, (a, b) in (("is", is_), ("oos", oos)):
            s = X.stats(X.run(sym, fam, p, a, b))
            out[f"{sym[:2]}_{tag}_n"], out[f"{sym[:2]}_{tag}_pf"], out[f"{sym[:2]}_{tag}_ex3"] = s["n"], s["pf"], s.get("ex3", 0)
    return out

def main():
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, grid(), chunksize=2))
    df["is_min"] = df[["NI_is_pf", "BA_is_pf"]].min(axis=1)
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 30); pd.set_option("display.max_colwidth", 60)
    for f in df.fam.unique():
        d = df[df.fam == f]
        print(f"\n== {f}: {len(d)} | both IS>1.3: {((d.NI_is_pf>1.3)&(d.BA_is_pf>1.3)).sum()} | median PF NIFTY is/oos {d.NI_is_pf.median():.2f}/{d.NI_oos_pf.median():.2f}"
              f" BNF {d.BA_is_pf.median():.2f}/{d.BA_oos_pf.median():.2f} SENSEX {d.SE_is_pf.median():.2f}/{d.SE_oos_pf.median():.2f}")
        print(d.sort_values("is_min", ascending=False).head(4).drop(columns=["fam"]).to_string(index=False))
    df.to_csv(f"{X.D.DATA}/cache/study_etf.csv", index=False)

if __name__ == "__main__":
    main()
