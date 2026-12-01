"""Checks on the intraday gap fade: slippage, years, sides, neighbours, glitches."""
from __future__ import annotations
import itertools
from multiprocessing import Pool
import pandas as pd
from research import stock_intraday as S

BASE = dict(fam="GAPFADE", N=200, g=0.03, stop=0.02, k=3)

def frame(tr):
    return pd.DataFrame(tr, columns=["d", "sym", "side", "e", "x", "net", "why"])

def neighbour(prm):
    out = dict(prm)
    for tag, (a, b) in (("is", S.IS), ("oos", S.OOS)):
        s = S.stats(S.run(prm, a, b)); out[f"{tag}_pf"], out[f"{tag}_n"], out[f"{tag}_bps"] = s["pf"], s["n"], s.get("avg_bps", 0)
    return out

def main():
    full = frame(S.run(BASE, "2017-07-01", "2026-08-05"))
    full["gap"] = 0.0
    print("trades", len(full), "| stop exits", round(100 * (full.why == "STOP").mean(), 1), "%")
    print("biggest winners:", full.nlargest(5, "net")[["d", "sym", "side", "e", "x", "net"]].round(1).to_dict("records"))
    print("biggest losers :", full.nsmallest(3, "net")[["d", "sym", "side", "e", "x", "net"]].round(1).to_dict("records"))
    def pf(s): return round(s[s > 0].sum() / -s[s < 0].sum(), 2)
    full["yr"] = pd.to_datetime(full.d).dt.year
    print("by year (n, net Rs, PF):", {int(y): (len(g), round(g.net.sum()), pf(g.net)) for y, g in full.groupby("yr")})
    for tag, (a, b) in (("is", S.IS), ("oos", S.OOS)):
        x = full[(full.d >= a) & (full.d <= b)]
        print(f"{tag}: long (gap-down) PF {pf(x[x.side > 0].net)} n {int((x.side > 0).sum())} | short (gap-up) PF {pf(x[x.side < 0].net)} n {int((x.side < 0).sum())}")
    m = full.set_index(pd.to_datetime(full.d)).net.resample("ME").sum()
    eq = full.net.cumsum()
    print(f"months positive: {(m > 0).sum()}/{len(m)} | worst month Rs {m.min():,.0f} | max drawdown Rs {(eq - eq.cummax()).min():,.0f} | net Rs {full.net.sum():,.0f}")
    for slip in (0.001, 0.0015):
        S.SLIP = slip
        r = [neighbour(BASE)]
        print(f"slippage {slip*100:.2f}%/side: IS PF {r[0]['is_pf']} ({r[0]['is_bps']} bps) | OOS PF {r[0]['oos_pf']} ({r[0]['oos_bps']} bps)")
    S.SLIP = 0.0005
    J = [dict(fam="GAPFADE", N=N, g=g, stop=st, k=k) for N, g, st, k in
         itertools.product([150, 200, 300], [0.025, 0.03, 0.04, 0.05], [0.015, 0.02, 0.03], [1, 3, 5])]
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(neighbour, J))
    print(f"\nneighbourhood: {len(df)} settings | IS PF>1.3: {(df.is_pf>1.3).sum()} | IS&OOS PF>1.3: {((df.is_pf>1.3)&(df.oos_pf>1.3)).sum()} "
          f"| median PF IS {df.is_pf.median():.2f} OOS {df.oos_pf.median():.2f}")
    pd.set_option("display.width", 250)
    print(df.groupby("g")[["is_pf", "oos_pf"]].median().round(2).T.to_string())
    print(df.groupby("stop")[["is_pf", "oos_pf"]].median().round(2).T.to_string())
    print(df.groupby("k")[["is_pf", "oos_pf"]].median().round(2).T.to_string())
    print(df.groupby("N")[["is_pf", "oos_pf"]].median().round(2).T.to_string())

if __name__ == "__main__":
    main()
