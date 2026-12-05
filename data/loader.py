"""Load the trading universe from Yahoo (synthetic) or from broker MCX CSV files."""
from __future__ import annotations

import logging
import os

import pandas as pd

from config.contracts import CONTRACTS, UNDERLYINGS
from config.settings import Settings
from data import synthetic, yahoo

log = logging.getLogger(__name__)


def load_universe(settings: Settings, refresh: bool = False) -> tuple[dict[str, pd.DataFrame], dict]:
    """Return ({underlying: bars}, data-quality report)."""
    dc = settings.data
    if dc.source == "csv":
        return load_csv_universe(settings)
    report: dict = {}
    fx_raw = yahoo.fetch(dc.fx_ticker, dc.download_start, dc.cache_dir, refresh=refresh)
    fx, n_spikes = synthetic.clean_fx(fx_raw["close"])
    report["USDINR"] = {"bars": len(fx), "spikes_removed": n_spikes}
    out = {}
    for name in settings.universe:
        und = UNDERLYINGS[name]
        usd = yahoo.fetch(und.yahoo, dc.download_start, dc.cache_dir, refresh=refresh)
        bars, stats = synthetic.build_underlying(
            usd, fx, und, apply_duty=dc.apply_import_duty, roll_adjust=dc.roll_adjust,
            carry_drift_annual=dc.carry_drift_annual)
        out[name] = _trim(bars, dc.backtest_end)
        report[name] = stats
    return out, report


def load_csv_universe(settings: Settings) -> tuple[dict[str, pd.DataFrame], dict]:
    """Broker/exchange MCX data: one CSV per contract, e.g. data/csv/GOLDPETAL.csv.

    Required columns: date, open, high, low, close (prices as quoted by MCX for that
    contract, ideally a back-adjusted continuous front month). Optional column
    ``raw_close`` (unadjusted quote) lets the engine size on true price levels.
    The first file found per underlying is used.
    """
    dc = settings.data
    out, report = {}, {}
    for name in settings.universe:
        for c in sorted(CONTRACTS.values(), key=lambda c: c.lot_units):
            if c.underlying != name:
                continue
            path = os.path.join(dc.csv_dir, f"{c.symbol}.csv")
            if not os.path.exists(path):
                continue
            df = pd.read_csv(path)
            df.columns = [x.strip().lower() for x in df.columns]
            df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize()
            df = df.set_index("date").sort_index()
            bars, stats = synthetic.clean_ohlc(df)
            bars[["open", "high", "low", "close"]] /= c.quote_units
            raw = df["raw_close"].reindex(bars.index) / c.quote_units if "raw_close" in df else bars["close"]
            bars["raw_close"] = raw
            bars["scale"] = bars["raw_close"] / bars["close"]
            out[name] = _trim(bars, dc.backtest_end)
            report[name] = {**stats, "source": path, "bars": len(bars)}
            break
        else:
            log.warning("no CSV for %s in %s; skipping", name, dc.csv_dir)
    if not out:
        raise FileNotFoundError(f"no MCX CSV files found in {dc.csv_dir}")
    return out, report


def _trim(df: pd.DataFrame, end: str | None) -> pd.DataFrame:
    return df.loc[:end] if end else df
