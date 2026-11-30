"""Checks on monthly momentum: whole shares, data sanity, yearly results,
slippage, benchmark."""
from __future__ import annotations
import itertools
from multiprocessing import Pool
import numpy as np, pandas as pd
from research import equity as E, momentum as M

def grid_job(prm):
    p = E.panel(); out = dict(prm)
    for tag, (a, b) in (("is", M.IS), ("oos", M.OOS)):
        st = M.portfolio_stats(M.simulate(p, start=a, end=b, whole=True, **prm), a, b)
        out[f"{tag}_pf"], out[f"{tag}_n"], out[f"{tag}_ret"], out[f"{tag}_dd"] = st.get("pf", 0), st.get("n", 0), st.get("ret%/yr", 0), st.get("dd", 0)
    return out

def main():
    p = E.panel()
    J = [dict(k=k, N=N, L=L, sma_f=sf, mkt_f=mf, buf=b) for k, N, L, sf, mf, b in
         itertools.product([3, 5], [100, 200], [126, 252], [True, False], [True, False], [1.0, 2.0])]
    with Pool(4) as pool:
        g = pd.DataFrame(pool.map(grid_job, J))
    print(f"WHOLE SHARES grid: {len(g)} settings | IS&OOS PF>1.3: {((g.is_pf>1.3)&(g.oos_pf>1.3)).sum()} | "
          f"median PF IS {g.is_pf.median():.2f} OOS {g.oos_pf.median():.2f}")
    # the conservative choice fixed in advance: 5 names, top-200, both filters, buffer 2, both lookbacks
    for L in (126, 252):
        prm = dict(k=5, N=200, L=L, sma_f=True, mkt_f=True, buf=2.0)
        tr = M.simulate(p, start="2017-07-01", end="2026-08-05", whole=True, **prm)
        df = pd.DataFrame(tr, columns=["entry", "exit", "sym", "buy", "sell", "pnl"])
        df["ret"] = df.sell / df.buy - 1
        print(f"\n=== k=5 N=200 L={L} both filters buffer 2, whole shares, full period: {E.stats(tr)}")
        print("  biggest winners:", df.nlargest(5, "pnl")[["entry", "exit", "sym", "ret", "pnl"]].round(2).to_dict("records"))
        print("  biggest losers :", df.nsmallest(3, "pnl")[["entry", "exit", "sym", "ret", "pnl"]].round(2).to_dict("records"))
        df["yr"] = pd.to_datetime(df.exit).dt.year
        yr = df.groupby("yr").pnl.agg(n="size", net="sum", pf=lambda s: s[s > 0].sum() / max(-s[s < 0].sum(), 1e-9))
        print("  by year:", {int(k): (int(v.n), round(v.net), round(v.pf, 2)) for k, v in yr.iterrows()})
        for sl in (0.0025,):
            for tag, (a, b) in (("is", M.IS), ("oos", M.OOS)):
                st = E.stats(M.simulate(p, start=a, end=b, whole=True, slip=sl, **prm))
                print(f"  slippage {sl*100:.2f}%/fill {tag}: PF {st['pf']} n {st['n']} net {st['net']}")
    nb = p.syms.index("NIFTYBEES")
    for tag, (a, b) in (("is", M.IS), ("oos", M.OOS)):
        t0 = np.searchsorted(p.dates, pd.Timestamp(a)); t1 = np.searchsorted(p.dates, pd.Timestamp(b), side="right") - 1
        years = (p.dates[t1] - p.dates[t0]).days / 365.25
        print(f"benchmark NIFTYBEES buy & hold {tag}: {100*((p.C[t1, nb]/p.C[t0, nb])**(1/years)-1):.1f}%/yr compounded, "
              f"max drawdown {100*np.min(p.C[t0:t1+1, nb]/np.maximum.accumulate(p.C[t0:t1+1, nb])-1):.0f}%")

if __name__ == "__main__":
    main()
