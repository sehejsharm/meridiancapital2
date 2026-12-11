"""Load the backtest datasets in this folder as pandas DataFrames.

    from backtest_data.load import fo, cash, etf_1min, us_etf, crypto, nse_index
    opts = fo(2024, 2025, instr="OPTIDX", symbol="NIFTY")
    tqqq = us_etf("TQQQ")

Needs pandas and pyarrow (pip install pandas pyarrow).
"""
from __future__ import annotations

import glob
import os

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))


def _years(folder: str, prefix: str, start: int | None, end: int | None) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(HERE, folder, f"{prefix}_*.parquet")))
    keep = [f for f in files if (start is None or int(f[-12:-8]) >= start) and (end is None or int(f[-12:-8]) <= end)]
    return pd.concat((pd.read_parquet(f) for f in keep), ignore_index=True)


def fo(start: int | None = None, end: int | None = None, instr: str | None = None, symbol: str | None = None) -> pd.DataFrame:
    """NSE F&O daily bhavcopy rows (futures and NIFTY/BANKNIFTY options) for calendar years start..end."""
    d = _years("nse_fo_daily", "fo", start, end)
    if instr:
        d = d[d.instr == instr]
    if symbol:
        d = d[d.symbol == symbol]
    return d.reset_index(drop=True)


def cash(start: int | None = None, end: int | None = None, symbol: str | None = None) -> pd.DataFrame:
    """NSE cash-market daily bhavcopy (EQ and BE series), unadjusted prices."""
    d = _years("nse_cash_daily", "cm", start, end)
    return (d[d.symbol == symbol] if symbol else d).reset_index(drop=True)


def _long(name: str, symbol: str | None) -> pd.DataFrame:
    d = pd.read_parquet(os.path.join(HERE, name))
    return (d[d.symbol == symbol] if symbol else d).reset_index(drop=True)


def etf_1min(symbol: str | None = None) -> pd.DataFrame:
    """NSE ETF 1-minute OHLCV, Jan 2022 - Nov 2026, timestamps in Asia/Kolkata."""
    return _long("nse_etf_1min_2022_2026.parquet", symbol)


def us_etf(symbol: str | None = None) -> pd.DataFrame:
    """US ETF daily close and dividend/split-adjusted close (adj), plus USDINR."""
    return _long("us_etf_daily.parquet", symbol)


def crypto(symbol: str | None = None) -> pd.DataFrame:
    """Crypto daily OHLCV in USD."""
    return _long("crypto_daily.parquet", symbol)


def nse_index(symbol: str | None = None) -> pd.DataFrame:
    """NIFTY, BANKNIFTY and INDIAVIX daily OHLC."""
    return _long("nse_index_daily.parquet", symbol)
