"""Deep history (1990-2026) for the leveraged-ETF strategies: real ETFs where they exist, synthetic before.

Why: the 2023-2026 holdout has been looked at several times, so it is no longer clean. 1990-2010 (1990
recession, 1998, the 2000-02 crash with the Nasdaq-100 down 83%, 2008) has never been used for any selection.

Synthetic leveraged fund (daily): r = L * r_index_total - (L - 1) * r_cash - fee/252, where
  r_index_total = index price return + dividend yield/252 (S&P 500 uses ^SP500TR directly),
  r_cash = 13-week T-bill (^IRX) daily accrual, fee = 0.95%/yr (ProShares/Direxion 3x level) plus a
  financing spread of 0.5%/yr on the borrowed (L-1) part, calibrated against real TQQQ/UPRO/SOXL 2010-2026.
UUP (dollar index fund): DXY daily return + a carry term calibrated on 2007-2026 overlap.
BIL: ^IRX accrual. Breadth input: ^RUT / ^GSPC before IWM/SPY existed.
Before INR=X starts (Dec 2003) returns are in USD.

`panel()` returns a DataFrame of DAILY RETURNS (USD) for: TQQQ QLD QQQ UPRO SSO SPY TNA IWM SOXL UUP BIL IEF TLT
GLD (bond funds rebuilt from 10-year yields with fixed durations; gold from futures from Aug 2000, NaN before),
plus price-like series for signals: IWM_px, SPY_px (for breadth), VIX, and INR (USDINR, NaN before 2003-12).
Real ETF returns replace the synthetic ones from each ETF's first full month.

Run: python -m research_loop.g3_deep     (prints the calibration check)
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

D = "data/cache/g3ext"
G2 = "data/cache/g2"
FEE = 0.0095
SPREAD = 0.005
DIV = {"^NDX": 0.008, "^RUT": 0.013, "^SOX": 0.010}


@lru_cache(maxsize=1)
def raw():
    c = pd.read_parquet(f"{D}/close.parquet")
    g = pd.read_parquet(f"{G2}/close.parquet")
    c = c.combine_first(g[[x for x in g.columns if x not in c.columns]])
    for x in ("TQQQ", "QLD", "UPRO", "SSO", "TNA", "SOXL"):
        if x in g:
            c[x] = g[x]
    return c.sort_index()


def cash_ret(c):
    return (c["^IRX"].ffill() / 100 / 252).fillna(0.0)


def synth(c, index, lev, total=None):
    r = c[total].pct_change() if total else c[index].pct_change() + DIV.get(index, 0) / 252
    rf = cash_ret(c)
    return lev * r - (lev - 1) * (rf + SPREAD / 252) - (FEE if lev > 1 else 0.002) / 252


def splice(syn: pd.Series, real: pd.Series | None) -> pd.Series:
    if real is None or real.dropna().empty:
        return syn
    rr = real.pct_change()
    start = real.dropna().index[0] + pd.Timedelta(days=31)
    out = syn.copy()
    out[out.index >= start] = rr[rr.index >= start]
    return out


@lru_cache(maxsize=1)
def panel() -> pd.DataFrame:
    c = raw()
    c = c[c.index >= "1988-01-04"]
    c = c[c["^GSPC"].notna()]
    c = c.ffill()
    P = pd.DataFrame(index=c.index)
    P["TQQQ"] = splice(synth(c, "^NDX", 3), c.get("TQQQ"))
    P["QLD"] = splice(synth(c, "^NDX", 2), c.get("QLD"))
    P["QQQ"] = splice(synth(c, "^NDX", 1), c.get("QQQ"))
    P["UPRO"] = splice(synth(c, "^GSPC", 3, "^SP500TR"), c.get("UPRO"))
    P["SSO"] = splice(synth(c, "^GSPC", 2, "^SP500TR"), c.get("SSO"))
    P["SPY"] = splice(synth(c, "^GSPC", 1, "^SP500TR"), c.get("SPY"))
    P["TNA"] = splice(synth(c, "^RUT", 3), c.get("TNA"))
    P["IWM"] = splice(synth(c, "^RUT", 1), c.get("IWM"))
    P["SOXL"] = splice(synth(c, "^SOX", 3), c.get("SOXL"))
    carry = uup_carry(c)
    P["UUP"] = splice(c["DX-Y.NYB"].pct_change() + carry / 252, c.get("UUP"))
    P["BIL"] = splice(cash_ret(c), c.get("BIL"))
    # bond funds from yields: r = y/252 - duration * dy (+ convexity ignored); IEF ~ 7.5y, TLT ~ 17y duration
    y10 = c["^TNX"].ffill() / 100
    P["IEF"] = splice(y10.shift(1) / 252 - 7.5 * y10.diff(), c.get("IEF"))
    P["TLT"] = splice(y10.shift(1) / 252 - 17.0 * y10.diff(), c.get("TLT"))
    gold = c["GC=F"].pct_change() - 0.004 / 252
    P["GLD"] = splice(gold, c.get("GLD"))
    P["IWM_px"] = c["IWM"].where(c["IWM"].notna(), c["^RUT"] * (c["IWM"].dropna().iloc[0] / c["^RUT"][c["IWM"].dropna().index[0]]))
    P["SPY_px"] = c["SPY"].where(c["SPY"].notna(), c["^GSPC"] * (c["SPY"].dropna().iloc[0] / c["^GSPC"][c["SPY"].dropna().index[0]]))
    P["VIX"] = c["^VIX"]
    P["INR"] = c["INR=X"]
    return P.dropna(subset=["TQQQ", "UPRO"]).fillna({"BIL": 0.0})


def uup_carry(c) -> float:
    """Annual carry that makes DXY + carry match UUP's average return on the overlap."""
    both = pd.concat([c["DX-Y.NYB"].pct_change(), c["UUP"].pct_change()], axis=1).dropna()
    return float((both.iloc[:, 1] - both.iloc[:, 0]).mean() * 252)


def calibration() -> pd.DataFrame:
    c = raw().ffill()
    rows = []
    y10 = c["^TNX"] / 100
    for real, syn in (("IEF", y10.shift(1) / 252 - 7.5 * y10.diff()), ("TLT", y10.shift(1) / 252 - 17.0 * y10.diff())):
        both = pd.concat([syn, c[real].pct_change()], axis=1).dropna()
        yrs = len(both) / 252
        rows.append({"fund": real, "from": str(both.index[0].date()), "corr_daily": both.corr().iloc[0, 1],
                     "cagr_synthetic": (1 + both.iloc[:, 0]).prod() ** (1 / yrs) - 1,
                     "cagr_real": (1 + both.iloc[:, 1]).prod() ** (1 / yrs) - 1})
    for real, idx, lev, tot in (("TQQQ", "^NDX", 3, None), ("QLD", "^NDX", 2, None), ("UPRO", "^GSPC", 3, "^SP500TR"),
                                ("SOXL", "^SOX", 3, None), ("TNA", "^RUT", 3, None)):
        s = synth(c, idx, lev, tot)
        r = c[real].pct_change()
        both = pd.concat([s, r], axis=1).dropna()
        both = both[both.index >= c[real].dropna().index[0] + pd.Timedelta(days=31)]
        yrs = len(both) / 252
        cg = lambda x: (1 + x).prod() ** (1 / yrs) - 1
        rows.append({"fund": real, "from": str(both.index[0].date()), "corr_daily": both.corr().iloc[0, 1],
                     "cagr_synthetic": cg(both.iloc[:, 0]), "cagr_real": cg(both.iloc[:, 1])})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    pd.set_option("display.width", 200)
    print(calibration().round(4).to_string(index=False))
    P = panel()
    print("panel", P.index.min().date(), P.index.max().date(), P.shape)
    print("UUP carry (annual):", round(uup_carry(raw().ffill()), 4))
    for k in ("TQQQ", "UPRO", "SOXL", "UUP"):
        x = P[k]["1990":"2009"]
        print(k, "1990-2009 synthetic CAGR", round((1 + x).prod() ** (252 / len(x)) - 1, 3))
