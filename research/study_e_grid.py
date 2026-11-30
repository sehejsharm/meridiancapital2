"""Stage 2 (in-sample only): a finer grid for family E, by days-to-expiry set."""
from __future__ import annotations
import itertools, sys
from datetime import date
from multiprocessing import Pool
import numpy as np, pandas as pd
from research import runner, families as F
from research.sim import stats, frame

IS0, IS1 = date(2023, 8, 1), date(2025, 3, 31)
BASE = {"risk_rs": 5000, "cap_frac": 0.5, "max_lots": 10, "capital": 50_000, "offset": 0}

def robust(tr):
    f = frame(tr)
    if f.empty: return {}
    s = f.net.sort_values(ascending=False).to_numpy()
    r = s[3:]
    pf3 = r[r > 0].sum() / -r[r <= 0].sum() if (r <= 0).any() else np.inf
    d = pd.to_datetime(f.d); half = d.dt.year.astype(str) + "H" + ((d.dt.month > 6) + 1).astype(str)
    hp = f.groupby(half).net.sum()
    return {"pf_ex3": round(pf3, 2), "halves+": f"{(hp > 0).sum()}/{len(hp)}"}

def one(args):
    sym, p, s0, s1 = args
    tr = runner.run(sym, F.fam_e, p, s0, s1)
    return {**{k: str(v) for k, v in p.items() if k not in BASE}, **stats(tr), **robust(tr)}

def main(sym="SENSEX"):
    runner.chains(sym)
    jobs = []
    for dte, k, per, band, stop in itertools.product([(0,), (0, 1), (0, 1, 2), (0, 1, 2, 3, 4)],
                                                     [0.2, 0.3, 0.4], [0.75, 0.85], [0.03, 0.05, 0.1], [0.3, 0.4, 0.5]):
        jobs.append((sym, dict(BASE, dte_ok=dte, k=k, persist=per, band=band, stop=stop), IS0, IS1))
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, jobs, chunksize=4))
    pd.set_option("display.width", 250)
    for dte in df.dte_ok.unique():
        d = df[df.dte_ok == dte]
        print(f"\n== dte {dte}: {len(d)} settings | PF>1.3: {(d.pf>1.3).sum()} | PF_ex3>1.3: {(d.pf_ex3>1.3).sum()} | median PF {d.pf.median():.2f} | median PF_ex3 {d.pf_ex3.median():.2f}")
        print(d.sort_values("pf_ex3", ascending=False).head(8).drop(columns=["dte_ok"]).to_string(index=False))
    df.to_csv(f"{runner.CACHE_DIR}/stage2_e_{sym}.csv", index=False)

if __name__ == "__main__":
    main(*sys.argv[1:])
