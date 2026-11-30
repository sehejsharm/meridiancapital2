"""Round 2: multi-day trades on monthly options (NSE bhavcopy prices).
In-sample Aug 2021 - Mar 2025, held back Apr 2025 - Jun 2026; BANKNIFTY and
NIFTY side by side; one lot per trade (raw edge)."""
from __future__ import annotations
import itertools
from datetime import date
from multiprocessing import Pool
import pandas as pd
from research import bhav, positional as P, positional_daily as PD
from research.sim import stats, frame

IS = (date(2021, 8, 1), date(2025, 3, 31))
OOS = (date(2025, 4, 1), date(2026, 6, 30))

def sig_trend_call(dl, i, p):
    s = P.series_today(dl, i)
    return "CE" if s[-1] > s[-20:].mean() else None

FAM = {"P1": (P.sig_donchian, P.exit_donchian), "P2": (P.sig_pullback, P.exit_pullback),
       "P3": (P.sig_strongday, P.exit_none), "P4": (P.sig_always_call, P.exit_none), "P4t": (sig_trend_call, P.exit_none)}

def rob(tr):
    f = frame(tr)
    if f.empty: return {"ex3": 0, "h+": ""}
    s = f.net.sort_values(ascending=False).to_numpy()[3:]
    d = pd.to_datetime(f.d); half = d.dt.year.astype(str) + "H" + ((d.dt.month > 6) + 1).astype(str)
    hp = f.groupby(half).net.sum()
    return {"ex3": round(s[s > 0].sum() / -s[s <= 0].sum(), 2) if (s <= 0).any() else 0, "h+": f"{(hp>0).sum()}/{len(hp)}"}

def one(job):
    fam, p = job
    sig, ex = FAM[fam]
    out = {"fam": fam, **{k: str(v) for k, v in p.items()}}
    for sym in ("BANKNIFTY", "NIFTY"):
        for tag, (a, b) in (("is", IS), ("oos", OOS)):
            tr = PD.run(sym, sig, ex, p, a, b)
            s = stats(tr); r = rob(tr)
            k = f"{sym[:2]}_{tag}"
            out[f"{k}_n"], out[f"{k}_pf"], out[f"{k}_ex3"], out[f"{k}_h"] = s.get("n", 0), s.get("pf", 0), r["ex3"], r["h+"]
    return out

def jobs():
    J = []
    for n, m, hold, stop, off, md in itertools.product([10, 20], [5, 10], [5, 10], [0.35, 0.5], [0, 2], [10, 15]):
        J.append(("P1", dict(n=n, m=m, hold=hold, stop=stop, offset=off, min_dte=md)))
    for lo, tr_, hold, off, both in itertools.product([5, 15], [20, 50], [3, 6], [0, 2], [True, False]):
        J.append(("P2", dict(lo=lo, trend=tr_, hold=hold, stop=0.4, offset=off, both=both, min_dte=10)))
    for k, hold, off in itertools.product([0.8, 1.2, 1.6], [1, 3, 5], [0, 2]):
        J.append(("P3", dict(k=k, near=0.75, hold=hold, stop=0.4, offset=off, min_dte=10)))
    for fam, off in itertools.product(["P4", "P4t"], [0, 2]):
        J.append((fam, dict(exit_open=True, stop=0.99, offset=off, min_dte=10)))
    return J

def main():
    for s in ("BANKNIFTY", "NIFTY"):
        bhav.table(s); P.daily(s, PD.SIG)
    with Pool(4) as pool:
        df = pd.DataFrame(pool.map(one, jobs(), chunksize=2))
    df["is_min"] = df[["BA_is_pf", "NI_is_pf"]].min(axis=1)
    pd.set_option("display.width", 320); pd.set_option("display.max_columns", 40); pd.set_option("display.max_colwidth", 12)
    for fam in df.fam.unique():
        d = df[df.fam == fam]
        print(f"\n=== {fam}: {len(d)} settings | IS PF>1.3 both: {((d.BA_is_pf>1.3)&(d.NI_is_pf>1.3)).sum()} | median IS PF BA {d.BA_is_pf.median():.2f} NI {d.NI_is_pf.median():.2f} | median OOS PF BA {d.BA_oos_pf.median():.2f} NI {d.NI_oos_pf.median():.2f}")
        print(d.sort_values("is_min", ascending=False).head(6).dropna(axis=1, how="all").to_string(index=False))
    df.to_csv(f"{P.D.DATA}/cache/round2_positional.csv", index=False)

if __name__ == "__main__":
    main()
