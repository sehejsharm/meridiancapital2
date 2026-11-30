"""NSE F&O bhavcopy daily option prices (official end-of-day file).

Source: ``rissin/nse-options-intraday`` ``historical_daily`` (NSE bhavcopy,
legacy and UDiFF formats). A contract with no trade that day has open/high/
low = 0 and a carried close; those rows are dropped, so every price used was
traded. Validated against the one-minute data where both exist.
"""
from __future__ import annotations
import glob, os
from functools import lru_cache
import pandas as pd
from research import data as D

@lru_cache(maxsize=2)
def load(sym: str, y0: int = 2021) -> pd.DataFrame:
    parts = []
    for f in sorted(glob.glob(os.path.join(D.DATA, "hf", "rissin", "historical_daily", sym, f"{sym}_*.parquet"))):
        if int(os.path.basename(f)[-12:-8]) < y0:
            continue
        x = pd.read_parquet(f, columns=["date", "expiry", "strike", "option_type", "open", "high", "low", "close", "volume", "oi"])
        parts.append(x)
    x = pd.concat(parts)
    x = x[(x.volume > 0) & (x.open > 0) & (x.low > 0)]
    x["d"] = pd.to_datetime(x["date"]).dt.date
    x["e"] = pd.to_datetime(x["expiry"]).dt.date
    x["strike"] = x["strike"].round().astype(int)
    return x[["d", "e", "strike", "option_type", "open", "high", "low", "close", "volume", "oi"]].reset_index(drop=True)

def monthly_expiries(x: pd.DataFrame) -> list:
    e = pd.Series(sorted(x.e.unique()))
    return sorted(e.groupby([pd.to_datetime(e).dt.year, pd.to_datetime(e).dt.month]).max().tolist())

@lru_cache(maxsize=2)
def table(sym: str) -> dict:
    x = load(sym)
    return {(r.d, r.e, r.strike, r.option_type): (r.open, r.high, r.low, r.close, r.volume)
            for r in x.itertuples(index=False)}
