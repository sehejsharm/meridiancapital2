"""Download and cache daily OHLC from Yahoo Finance (via yfinance)."""
from __future__ import annotations

import logging
import os
import time

import pandas as pd

log = logging.getLogger(__name__)


def _cache_path(cache_dir: str, ticker: str) -> str:
    return os.path.join(cache_dir, f"yahoo_{ticker.replace('=', '_').replace('^', '')}.csv")


def fetch(ticker: str, start: str, cache_dir: str, refresh: bool = False,
          max_age_hours: float = 12.0, retries: int = 4) -> pd.DataFrame:
    """Daily OHLCV for ``ticker`` from ``start``; cached as CSV in ``cache_dir``.

    The cache is reused while younger than ``max_age_hours`` unless ``refresh``.
    Columns: open, high, low, close, volume (lower case), DatetimeIndex (naive).
    """
    os.makedirs(cache_dir, exist_ok=True)
    path = _cache_path(cache_dir, ticker)
    if not refresh and os.path.exists(path):
        age_h = (time.time() - os.path.getmtime(path)) / 3600
        if age_h < max_age_hours:
            return _read(path)

    import yfinance as yf  # imported lazily so the CSV path works without it

    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            df = yf.download(ticker, start=start, progress=False, auto_adjust=False,
                             multi_level_index=False, threads=False)
            if df is None or df.empty:
                raise RuntimeError(f"empty download for {ticker}")
            df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
            df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
            df.index.name = "date"
            df.to_csv(path)
            return df
        except Exception as exc:  # network / rate limit: back off and retry
            last_err = exc
            wait = 2 ** attempt * 3
            log.warning("yahoo %s attempt %d failed (%s); retrying in %ss", ticker, attempt + 1, exc, wait)
            time.sleep(wait)
    if os.path.exists(path):
        log.warning("using stale cache for %s after download failure", ticker)
        return _read(path)
    raise RuntimeError(f"could not download {ticker}: {last_err}")


def _read(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    df.index.name = "date"
    return df
