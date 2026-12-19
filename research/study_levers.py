"""Round 19: operating levers of Trishul (account size, brokerage, slippage, tax), on the program's own code.

    MERIDIAN_DATA=<joined 2005-2026 root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_levers [features.pkl]

Replays programs/trishul.py as deployed (65/35 books, month-end transfers, 45% symbol cap, charges) with the gold
sleeve's parked cash earning 4.5% a year (LIQUIDBEES pays its yield in units the bhavcopy price does not show),
changing one lever at a time. Tax: today's rates applied to every year (short-term 20%, long-term 12.5% above
Rs 1.25 lakh, net losses carried forward), each financial year's tax paid from the account on 31 July after it.
"""
from __future__ import annotations

import functools
import os
import pickle
import sys
from multiprocessing import Pool

import pandas as pd

from research import equity as E
from research import replay_trishul as R

START, END = "2006-02-01", "2026-11-13"
VARS = {
    "Rs 50k (base)": dict(cap=50_000),
    "Rs 2 lakh": dict(cap=200_000),
    "Rs 10 lakh": dict(cap=1_000_000),
    "Rs 50 lakh": dict(cap=5_000_000),
    "Rs 50k, brokerage Rs 0": dict(cap=50_000, brk0=True),
    "Rs 10 lakh, brokerage Rs 0": dict(cap=1_000_000, brk0=True),
    "Rs 50k, slippage 0.05%": dict(cap=50_000, slip=0.0005),
    "Rs 50k, slippage 0.25%": dict(cap=50_000, slip=0.0025),
    "Rs 50k, slippage 0.50%": dict(cap=50_000, slip=0.005),
}
F = None


def features(path: str | None):
    if path and os.path.exists(path):
        return pickle.load(open(path, "rb"))
    P = R.load_program()
    dates, syms, (O, H, L, C, V) = R.raw_panel()
    return P.compute_features(dates, syms, O, H, L, C, V)


def job(name):
    c = VARS[name]
    P = R.load_program()
    P.GOLD_IDLE_TO_LIQUID = False
    if "slip" in c:
        P.paper_execute = functools.partial(P.paper_execute, slip=c["slip"])
    cap = c["cap"]
    brk = (lambda x: 0.0) if c.get("brk0") else P.brokerage
    books = [P.new_book(f"T{i + 1}", "mom", cap * P.MOM_WEIGHT / 3, o) for i, o in enumerate(P.TRANCHE_OFFSETS)] + \
            [P.new_book("G", "gold", cap * P.GOLD_WEIGHT)]
    e, tr = R.replay(P, F, START, END, books=books, brk_mom=brk, brk_gold=brk,
                     reserve=0.0 if c.get("brk0") else P.BROKERAGE_RS * 1.2, use_cap=True, mix=True,
                     gold_cash_yield=0.045)
    return name, e, tr


def cagr(e):
    return 100 * ((e.iloc[-1] / e.iloc[0]) ** (365.25 / (e.index[-1] - e.index[0]).days) - 1)


def after_tax(e: pd.Series, tr: list) -> tuple[pd.Series, pd.DataFrame]:
    df = pd.DataFrame(tr)
    df["exit"] = pd.to_datetime(df["exit_ts"].str[:10])
    df["days"] = (df["exit"] - pd.to_datetime(df["entry_day"])).dt.days
    df["fy"] = df["exit"].dt.year + (df["exit"].dt.month > 3)
    df["long"] = df["days"] > 365
    tax, cf = {}, 0.0
    for fy, g in df.groupby("fy"):
        st, lt = g.loc[~g["long"], "net"].sum(), g.loc[g["long"], "net"].sum() + cf
        cf = 0.0
        if st < 0:
            lt, st = lt + st, 0.0
        if lt < 0:
            cf, lt = lt, 0.0
        tax[fy] = 0.20 * st + 0.125 * max(lt - 125_000, 0.0)
    f = pd.Series(1.0, index=e.index)
    for fy, t in tax.items():
        d = pd.Timestamp(f"{fy}-07-31")
        if t > 0 and d <= e.index[-1]:
            i = e.index.searchsorted(d)
            f.iloc[i:] *= 1 - t / (e.iloc[i] * f.iloc[i])
    return e * f, df


def main():
    global F
    assert E.SPLIT_CONFIRM
    F = features(sys.argv[1] if len(sys.argv) > 1 else None)
    with Pool(4) as pool:
        res = pool.map(job, list(VARS), chunksize=1)
    rows = []
    for name, e, tr in res:
        s = R.stats(e)
        rows.append({"variant": name, "cagr": round(cagr(e), 2), "maxdd": s["maxdd%"], "sells": len(tr),
                     "charges_x_start": round(sum(x["charges"] for x in tr) / e.iloc[0], 2)})
        if name in ("Rs 50k (base)", "Rs 10 lakh"):
            et, df = after_tax(e, tr)
            rows.append({"variant": f"{name}, after tax", "cagr": round(cagr(et), 2),
                         "median_hold_days": df["days"].median(), "share_long_term": round(df["long"].mean(), 3)})
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(out.to_string(index=False))
    out.to_csv(os.path.join(E.D.DATA, "cache", "study_levers.csv"), index=False)


if __name__ == "__main__":
    main()
