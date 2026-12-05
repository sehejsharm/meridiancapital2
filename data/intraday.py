"""Intraday (5-minute) data for the MCX research.

Source: OANDA mid-price candles re-published on Hugging Face by ``bunqi``
(datasets ``bunqi/OANDA_<INSTRUMENT>``). They hold monthly parquet files of
5-minute bars (UTC epoch seconds, OHLC mid, tick volume) back to 2003-2005.
No license is stated on the datasets: use them for personal research only.

The bars are converted into MCX terms the same way as the daily series
(``data/synthetic.py``):

* timestamps -> IST, restricted to the MCX session (09:00 to 23:30 IST while
  the US is on daylight time, 23:55 otherwise), Monday to Friday;
* USD prices x USD/INR (the previous day's close, known before the session
  opens) x unit conversion (oz -> g / kg) x bullion import duty.

OANDA's gold and silver are spot; WTI and natural gas are CFDs on futures.
Checked 2009-2026: overnight gaps inside the NYMEX roll windows have the same
size distribution as gaps outside them (median and 99th percentile), so the
CFD series carry no roll jumps and need no adjustment.
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from config.contracts import UNDERLYINGS
from data.synthetic import duty_factor

log = logging.getLogger(__name__)

HF = "https://huggingface.co"
OANDA_DATASETS = {
    "GOLD": "bunqi/OANDA_XAUUSD_Gold",
    "SILVER": "bunqi/OANDA_XAGUSD_Silver",
    "CRUDE": "bunqi/OANDA_WTICOUSD_West-Texas-Oil",
    "NATGAS": "bunqi/OANDA_NATGASUSD_Natural-Gas",
}
IST = "Asia/Kolkata"
NY = "America/New_York"


def _get_json(url: str, retries: int = 4):
    for k in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)
        except Exception as e:                      # network hiccup: back off and retry
            if k == retries - 1:
                raise
            log.warning("retry %s: %s", url, e)
            time.sleep(2 ** k)


def _download(url: str, path: str, retries: int = 4) -> None:
    for k in range(retries):
        try:
            tmp = path + ".part"
            with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as fh:
                fh.write(r.read())
            os.replace(tmp, path)
            return
        except Exception as e:
            if k == retries - 1:
                raise
            log.warning("retry %s: %s", url, e)
            time.sleep(2 ** k)


def fetch_oanda(underlying: str, cache_dir: str = "data/cache/intraday", granularity: str = "5",
                start_year: int = 2009, workers: int = 4) -> list[str]:
    """Download the monthly parquet files (cached; only missing or the latest month are fetched)."""
    ds = OANDA_DATASETS[underlying]
    out_dir = os.path.join(cache_dir, underlying)
    os.makedirs(out_dir, exist_ok=True)
    listing = _get_json(f"{HF}/api/datasets/{ds}/tree/main/{granularity}")
    files = sorted(f["path"] for f in listing if f["path"].endswith(".parquet"))
    files = [p for p in files if int(p.split("_to_")[0][-10:-6]) >= start_year]
    latest = files[-1] if files else None
    jobs = []
    for p in files:
        local = os.path.join(out_dir, os.path.basename(p))
        if not os.path.exists(local) or p == latest:
            jobs.append((f"{HF}/datasets/{ds}/resolve/main/{urllib.parse.quote(p)}", local))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(lambda j: _download(*j), jobs))
    return [os.path.join(out_dir, os.path.basename(p)) for p in files]


def load_raw(underlying: str, cache_dir: str = "data/cache/intraday", refresh: bool = False,
             start_year: int = 2009) -> pd.DataFrame:
    out_dir = os.path.join(cache_dir, underlying)
    have = sorted(f for f in os.listdir(out_dir) if f.endswith(".parquet")) if os.path.isdir(out_dir) else []
    paths = fetch_oanda(underlying, cache_dir, start_year=start_year) if (refresh or not have) else \
        [os.path.join(out_dir, f) for f in have]
    df = pd.concat([pd.read_parquet(p) for p in paths], ignore_index=True)
    df = df.drop_duplicates("time").sort_values("time")
    df.index = pd.to_datetime(df["time"], unit="s", utc=True)
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def mcx_close_time(day: pd.Timestamp) -> str:
    """MCX closes 23:30 IST while New York is on daylight time, else 23:55."""
    noon_ny = pd.Timestamp(day.date()).tz_localize(NY) + pd.Timedelta(hours=12)
    return "23:30" if noon_ny.dst() != pd.Timedelta(0) else "23:55"


def to_mcx(raw: pd.DataFrame, underlying: str, fx_close: pd.Series, apply_duty: bool = True,
           holidays: set | None = None) -> pd.DataFrame:
    """Convert UTC USD bars to IST INR-per-base-unit bars inside the MCX session."""
    und = UNDERLYINGS[underlying]
    d = raw.copy()
    d.index = d.index.tz_convert(IST)
    d = d[d.index.dayofweek < 5]
    day = d.index.normalize().tz_localize(None)
    days = pd.DatetimeIndex(day.unique())
    close_map = {x: mcx_close_time(x) for x in days}
    tod = d.index.strftime("%H:%M")
    end = pd.Index(day).map(close_map)
    keep = (tod >= "09:00") & (tod < end)
    if holidays:
        keep &= ~pd.Index(day).isin(pd.DatetimeIndex(sorted(holidays)))
    d = d[keep]
    day = d.index.normalize().tz_localize(None)
    # previous business day's USD/INR close: known before the MCX session opens
    fx = fx_close.copy()
    fx.index = pd.DatetimeIndex(fx.index).tz_localize(None).normalize()
    fx_prev = fx.shift(1).reindex(pd.DatetimeIndex(day), method="ffill").to_numpy()
    if apply_duty and und.import_duty:
        udays = pd.DatetimeIndex(day.unique())
        duty = pd.Series(duty_factor(udays).to_numpy(), index=udays).reindex(pd.DatetimeIndex(day)).to_numpy()
    else:
        duty = 1.0
    k = und.usd_to_base * fx_prev * duty
    for c in ("open", "high", "low", "close"):
        d[c] = d[c].to_numpy() * k
    d["day"] = day
    return d.dropna(subset=["open", "high", "low", "close"])


def usdinr_close(settings, refresh: bool = False) -> pd.Series:
    """Cleaned daily USD/INR close (same source and spike filter as the daily research)."""
    from data import synthetic, yahoo
    raw = yahoo.fetch(settings.data.fx_ticker, settings.data.download_start, settings.data.cache_dir, refresh=refresh)
    fx, _ = synthetic.clean_fx(raw["close"])
    return fx


def load_intraday(settings, fx_close: pd.Series | None = None, refresh: bool = False,
                  universe=None) -> dict[str, pd.DataFrame]:
    """5-minute MCX-session bars in INR per base unit for each underlying."""
    universe = universe or settings.universe
    if fx_close is None:
        fx_close = usdinr_close(settings)
    hol = set()
    hf = settings.execution.holidays_file
    if hf and os.path.exists(hf):
        with open(hf) as fh:
            hol = {pd.Timestamp(x.strip()) for x in fh if x.strip() and not x.startswith("#")}
    out = {}
    for u in universe:
        raw = load_raw(u, refresh=refresh)
        out[u] = to_mcx(raw, u, fx_close, settings.data.apply_import_duty, hol)
    return out
