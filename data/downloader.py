"""yfinance downloader with a local parquet cache.

Prices are taken with ``auto_adjust=False``: Yahoo's Open/High/Low/Close for
NSE symbols are split/bonus adjusted but **not** dividend adjusted, so the
backtest earns no dividends (a conservative choice).  ``Adj Close`` is kept
only for reference.

Usage::

    python -m data.downloader                 # full history for every ticker
    python -m data.downloader --refresh       # top up the cache to today (live/paper)
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import date, timedelta

import pandas as pd

from config.settings import DEFAULT
from data import universe as U

log = logging.getLogger("data.downloader")
COLS = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]


def _path(cache_dir: str, ticker: str) -> str:
    safe = ticker.replace("^", "IDX_").replace("&", "_AND_")
    return os.path.join(cache_dir, "yf", f"{safe}.parquet")


def _fetch(tickers: list[str], start: str, end: str | None = None, retries: int = 3) -> dict[str, pd.DataFrame]:
    import yfinance as yf

    out: dict[str, pd.DataFrame] = {}
    for attempt in range(retries):
        try:
            raw = yf.download(tickers, start=start, end=end, auto_adjust=False, actions=False,
                              group_by="ticker", progress=False, threads=True)
            break
        except Exception as e:  # network hiccup / rate limit
            log.warning("download attempt %d failed: %s", attempt + 1, e)
            time.sleep(5 * (attempt + 1))
    else:
        return out
    if raw is None or raw.empty:
        return out
    for t in tickers:
        try:
            df = raw[t] if isinstance(raw.columns, pd.MultiIndex) else raw
        except KeyError:
            continue
        df = df.reindex(columns=COLS).dropna(subset=["Open", "High", "Low", "Close"], how="all")
        if df.empty:
            continue
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        out[t] = df.astype(float)
    return out


def download(tickers: list[str] | None = None, start: str | None = None, cache_dir: str | None = None,
             chunk: int = 40, refresh: bool = False) -> dict[str, str]:
    """Download (or top up) tickers into the cache.  Returns {ticker: status}."""
    tickers = tickers or U.all_tickers()
    start = start or DEFAULT.data.download_start
    cache_dir = cache_dir or DEFAULT.cache_dir
    os.makedirs(os.path.join(cache_dir, "yf"), exist_ok=True)
    status: dict[str, str] = {}

    todo_full, todo_top = [], {}
    for t in tickers:
        p = _path(cache_dir, t)
        if os.path.exists(p) and refresh:
            last = pd.read_parquet(p).index.max()
            todo_top[t] = (last - timedelta(days=10)).strftime("%Y-%m-%d")
        elif os.path.exists(p) and not refresh:
            status[t] = "cached"
        else:
            todo_full.append(t)

    for i in range(0, len(todo_full), chunk):
        part = todo_full[i:i + chunk]
        got = _fetch(part, start)
        for t in part:
            if t in got and len(got[t]) > 0:
                got[t].to_parquet(_path(cache_dir, t))
                status[t] = f"ok {len(got[t])} bars"
            else:
                status[t] = "missing (no Yahoo data)"
        time.sleep(1.0)

    if todo_top:
        since = min(todo_top.values())
        names = list(todo_top)
        for i in range(0, len(names), chunk):
            part = names[i:i + chunk]
            got = _fetch(part, since)
            for t in part:
                p = _path(cache_dir, t)
                old = pd.read_parquet(p)
                if t in got:
                    new = pd.concat([old[old.index < got[t].index.min()], got[t]])
                    new = new[~new.index.duplicated(keep="last")].sort_index()
                    new.to_parquet(p)
                    status[t] = f"refreshed to {new.index.max().date()}"
                else:
                    status[t] = "refresh failed (kept cache)"
    return status


def load(ticker: str, cache_dir: str | None = None) -> pd.DataFrame | None:
    p = _path(cache_dir or DEFAULT.cache_dir, ticker)
    return pd.read_parquet(p) if os.path.exists(p) else None


def main() -> None:
    ap = argparse.ArgumentParser(description="Download NSE daily bars from Yahoo Finance")
    ap.add_argument("--refresh", action="store_true", help="top up existing cache to today")
    ap.add_argument("--start", default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    st = download(start=args.start, refresh=args.refresh)
    ok = sum(1 for v in st.values() if not v.startswith("missing") and "failed" not in v)
    for t, v in sorted(st.items()):
        if v.startswith("missing") or "failed" in v:
            print(f"  {t:18s} {v}")
    print(f"{ok}/{len(st)} tickers available in cache (as of {date.today()})")


if __name__ == "__main__":
    main()
