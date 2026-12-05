"""NSE cash-market bhavcopy prices as an independent check on Yahoo Finance data.

The file is the official NSE end-of-day equity bhavcopy (one row per symbol per
day: open, high, low, close, traded quantity), compiled into a single parquet
by a public Hugging Face dataset (``Abhishek9045/nse-bhavcopy-data``,
``Master_EQ_Bhavcopy_Till_July.parquet``; 2017-07-03 to 2026-08-05).  Prices
are as traded, not adjusted; ``data.panel.clean_frame`` applies the same split
repair to them as to Yahoo data.

Uses:
* ``python -m data.bhavcopy`` compares every ETF's Yahoo close with the NSE close.
* ``data.panel.build(..., loader=bhavcopy.load)`` builds a panel from NSE prices;
  ``research_loop.validate`` re-runs the selected ETF strategy on it.

Download (about 60 MB) into data/cache/:
    curl -L -o data/cache/bhavcopy_master.parquet \\
      https://huggingface.co/datasets/Abhishek9045/nse-bhavcopy-data/resolve/main/Master_EQ_Bhavcopy_Till_July.parquet
"""
from __future__ import annotations

import argparse
import os
from functools import lru_cache

import numpy as np
import pandas as pd

from config.settings import DEFAULT
from data import downloader as DL
from data import universe as U

FILE = "bhavcopy_master.parquet"
URL = ("https://huggingface.co/datasets/Abhishek9045/nse-bhavcopy-data/resolve/main/"
       "Master_EQ_Bhavcopy_Till_July.parquet")
# symbols that NSE renamed: old symbol(s) are stitched in front of the current one
ALIASES = {"MON100": ["N100"]}


def path(cache_dir: str | None = None) -> str:
    return os.path.join(cache_dir or DEFAULT.cache_dir, FILE)


def available(cache_dir: str | None = None) -> bool:
    return os.path.exists(path(cache_dir))


@lru_cache(maxsize=2)
def _master(file: str) -> pd.DataFrame:
    x = pd.read_parquet(file)
    x["TradeDate"] = pd.to_datetime(x["TradeDate"])
    return x


def load(ticker: str, cache_dir: str | None = None) -> pd.DataFrame | None:
    """OHLCV frame for a Yahoo-style ticker (``NIFTYBEES.NS``) from the bhavcopy; None if absent."""
    if not available(cache_dir):
        return None
    sym = ticker.replace(".NS", "")
    x = _master(path(cache_dir))
    parts = []
    for s in ALIASES.get(sym, []) + [sym]:
        parts.append(x[x.Symbol == s])
    y = pd.concat(parts).sort_values("TradeDate").drop_duplicates("TradeDate", keep="last")
    if y.empty:
        return None
    df = y.set_index("TradeDate")[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    df.index.name = "Date"
    return df


def cross_check(tickers: list[str] | None = None, cache_dir: str | None = None, tol: float = 0.005) -> pd.DataFrame:
    """Per ticker: overlapping days, share of days where |Yahoo/NSE close - 1| <= tol, and the worst gap.

    Both series go through ``clean_frame`` first, so this measures the data the backtester actually uses.
    """
    from data.panel import clean_frame

    rows = []
    for t in tickers or U.etf_tickers():
        y, b = DL.load(t, cache_dir), load(t, cache_dir)
        if y is None or b is None:
            rows.append({"ticker": t, "days": 0})
            continue
        y = clean_frame(y, {}, t)
        b = clean_frame(b, {}, t)
        j = pd.concat([y.Close.rename("yahoo"), b.Close.rename("nse")], axis=1, join="inner").dropna()
        dev = (j.yahoo / j.nse - 1).abs()
        rows.append({"ticker": t, "days": len(j), "first": str(j.index.min().date()), "last": str(j.index.max().date()),
                     "within_tol": round(float((dev <= tol).mean()), 4), "median_dev": float(dev.median()),
                     "worst_dev": round(float(dev.max()), 4), "worst_day": str(dev.idxmax().date()),
                     "nse_days_missing_in_yahoo": int(len(b.dropna(subset=["Close"]).index.difference(y.dropna(subset=["Close"]).index)))})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description="Compare Yahoo Finance ETF closes with NSE bhavcopy closes")
    ap.add_argument("--tickers", nargs="*", default=None)
    a = ap.parse_args()
    if not available():
        raise SystemExit(f"bhavcopy file missing: download it to {path()} (see the module docstring)")
    pd.set_option("display.width", 200)
    print(cross_check(a.tickers).to_string(index=False))


if __name__ == "__main__":
    main()
