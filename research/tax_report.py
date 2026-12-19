"""Capital-gains summary by financial year from a Trishul trades CSV, for the owner's CA.

    python -m research.tax_report <algo>_trades.csv

Short-term = held 12 months or less, long-term = more than 12 months (listed shares and ETFs). Gains are the
trades file's `net` (after STT, brokerage and other charges, as the program books them). The rates shown are
today's equity rates (short-term 20%, long-term 12.5% above Rs 1.25 lakh a year) and are only an estimate:
gold ETFs, set-offs, carried-forward losses and slab rates are for the CA. The program books each holding at
its average price from its first entry (top-ups are averaged), so the CA should match lots against Angel's
tax P&L statement. ETF rows (GOLDBEES, LIQUIDBEES) are also shown apart: their short-term gains can be taxed
at the slab rate.
"""
from __future__ import annotations

import sys

import pandas as pd


def summary(path: str) -> pd.DataFrame:
    t = pd.read_csv(path, parse_dates=["entry_ts", "exit_ts"])
    t = t.dropna(subset=["exit_ts"])
    held = t["exit_ts"].dt.normalize() - t["entry_ts"].dt.normalize()
    long = t["exit_ts"].dt.normalize() > (t["entry_ts"].dt.normalize() + pd.DateOffset(years=1))
    fy = t["exit_ts"].dt.year + (t["exit_ts"].dt.month > 3)
    t = t.assign(fy=fy.map(lambda y: f"FY{y - 1}-{str(y)[2:]}"), long=long, days=held.dt.days)
    rows = []
    for f, g in t.groupby("fy"):
        st, lt = g.loc[~g["long"], "net"].sum(), g.loc[g["long"], "net"].sum()
        est = 0.20 * max(st, 0.0) + 0.125 * max(lt + min(st, 0.0) - 125_000, 0.0)
        etf = g["right"].astype(str).eq("ETF") if "right" in g else pd.Series(False, index=g.index)
        rows.append({"financial_year": f, "sells": len(g), "short_term_rs": round(st, 2), "long_term_rs": round(lt, 2),
                     "etf_short_term_rs": round(g.loc[etf & ~g["long"], "net"].sum(), 2),
                     "charges_rs": round(g["charges"].sum(), 2), "median_days_held": int(g["days"].median()),
                     "tax_estimate_rs": round(est, 2)})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(summary(sys.argv[1]).to_string(index=False))
