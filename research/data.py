"""Real one-minute index and option data for the backtests.

Sources (all real traded prices, nothing modelled):

* TradeMarkk ``india-index-options-1m`` (Hugging Face): index spot and option
  chains for NIFTY, BANKNIFTY and SENSEX. Its NIFTY spot matches the owner's own
  NIFTY file on every one of 220,775 overlapping minutes, and its NIFTY option
  closes match the owner's ``chain_long.parquet`` to within Rs 0.50 on 82-99.7%
  of minutes (97-98% tick-exact from May 2025).
* Upstox expired-instrument candles (``rissin/nse-options-intraday``): an
  independent second source used to re-run the final strategy. Its SENSEX option
  closes agree with TradeMarkk's tick-for-tick on 94-96% of overlapping minutes.

The data directory is outside the repository (the files are ~3 GB and licensed
for non-commercial research); point ``MERIDIAN_DATA`` at it.
"""

from __future__ import annotations

import glob
import os
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache

import numpy as np
import pandas as pd

DATA = os.environ.get("MERIDIAN_DATA", "")
TM = os.path.join(DATA, "hf", "thetrademarkk")
UPSTOX = os.path.join(DATA, "hf", "rissin", "upstox_intraday")

N_MIN = 375  # 09:15 .. 15:29 inclusive
STRIKE_STEP = {"SENSEX": 100, "NIFTY": 50, "BANKNIFTY": 100}
EXCHANGE = {"SENSEX": "BSE", "NIFTY": "NSE", "BANKNIFTY": "NSE"}


def minute_index(ts: pd.Series) -> np.ndarray:
    return ((ts.dt.hour - 9) * 60 + ts.dt.minute - 15).to_numpy()


def m2hm(m: int) -> str:
    h, mi = divmod(m + 9 * 60 + 15, 60)
    return f"{h:02d}:{mi:02d}"


def hm2m(h: int, mi: int) -> int:
    return (h - 9) * 60 + mi - 15


def _naive_ist(s: pd.Series) -> pd.Series:
    s = pd.to_datetime(s)
    if s.dt.tz is not None:
        s = s.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return s


@dataclass
class Day:
    d: date
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray
    prev_close: float
    prev_high: float
    prev_low: float


@lru_cache(maxsize=4)
def load_index(sym: str) -> dict[date, Day]:
    x = pd.read_parquet(os.path.join(TM, "index", f"{sym}.parquet"))
    x["ts"] = _naive_ist(x["timestamp"])
    x["m"] = minute_index(x["ts"])
    x = x[(x.m >= 0) & (x.m < N_MIN)]
    x["d"] = x["ts"].dt.date
    out: dict[date, Day] = {}
    prev = None
    for d, g in x.groupby("d", sort=True):
        if len(g) < 300:  # half sessions / broken days are skipped
            continue
        arr = {}
        for k in ("open", "high", "low", "close"):
            a = np.full(N_MIN, np.nan)
            a[g.m.to_numpy()] = g[k].to_numpy()
            # an untraded index minute is carried from the last close
            s = pd.Series(a).ffill().bfill().to_numpy()
            arr[k] = s
        pc = prev.c[-1] if prev is not None else np.nan
        ph = np.nanmax(prev.h) if prev is not None else np.nan
        pl = np.nanmin(prev.l) if prev is not None else np.nan
        day = Day(d, arr["open"], arr["high"], arr["low"], arr["close"], pc, ph, pl)
        out[d] = day
        prev = day
    return out


@lru_cache(maxsize=8)
def expiries(sym: str, source: str = "tm") -> list[date]:
    if source == "tm":
        files = glob.glob(os.path.join(TM, "options", sym, "*.parquet"))
        return sorted(datetime.strptime(os.path.basename(f)[:10], "%Y-%m-%d").date() for f in files)
    if source == "upstox":
        import pyarrow.parquet as pq
        out = set()
        for f in glob.glob(os.path.join(UPSTOX, sym, f"{sym}_*.parquet")):
            out |= set(pq.read_table(f, columns=["expiry"]).column(0).unique().to_pylist())
        return sorted(date.fromisoformat(e) for e in out)
    raise ValueError(source)


class Chain:
    """One expiry's option bars for one trading day, as minute-aligned arrays.

    A minute with no trade is NaN: the backtest fills only on minutes that
    traded, and marks a position with the last traded price in between.
    """

    def __init__(self, bars: dict[tuple[int, str], dict[str, np.ndarray]], strikes: list[int]):
        self.bars = bars
        self.strikes = strikes

    def get(self, strike: int, right: str):
        return self.bars.get((strike, right))


@lru_cache(maxsize=3)
def _load_expiry_tm(sym: str, exp: date) -> dict[date, Chain]:
    f = os.path.join(TM, "options", sym, f"{exp.isoformat()}.parquet")
    x = pd.read_parquet(f, columns=["timestamp", "open", "high", "low", "close", "volume", "strike", "option_type"])
    return _chains_from_frame(x)


@lru_cache(maxsize=2)
def _load_upstox_year(sym: str, year: int) -> pd.DataFrame:
    f = os.path.join(UPSTOX, sym, f"{sym}_{year}.parquet")
    x = pd.read_parquet(f, columns=["timestamp", "expiry", "open", "high", "low", "close", "volume", "strike", "option_type"])
    x["strike"] = x["strike"].astype(int)
    return x


def _load_expiry_upstox(sym: str, exp: date) -> dict[date, Chain]:
    import pyarrow.parquet as pq
    parts = []
    for y in {exp.year, exp.year - 1}:
        f = os.path.join(UPSTOX, sym, f"{sym}_{y}.parquet")
        if not os.path.exists(f):
            continue
        t = pq.read_table(f, columns=["timestamp", "expiry", "open", "high", "low", "close", "volume", "strike", "option_type"],
                          filters=[("expiry", "=", exp.isoformat())])
        if t.num_rows:
            parts.append(t.to_pandas())
    if not parts:
        return {}
    x = pd.concat(parts)
    x["strike"] = x["strike"].astype(int)
    # Upstox writes a row for minutes with no trade (volume 0, last price
    # carried). Keep only traded minutes so both sources are treated alike.
    x = x[x.volume > 0]
    return _chains_from_frame(x)


_UP_CACHE: dict = {}


def load_expiry(sym: str, exp: date, source: str = "tm") -> dict[date, Chain]:
    if source == "tm":
        return _load_expiry_tm(sym, exp)
    key = (sym, exp)
    if key not in _UP_CACHE:
        if len(_UP_CACHE) > 3:
            _UP_CACHE.clear()
        _UP_CACHE[key] = _load_expiry_upstox(sym, exp)
    return _UP_CACHE[key]


def _chains_from_frame(x: pd.DataFrame) -> dict[date, Chain]:
    x = x.copy()
    x["ts"] = _naive_ist(x["timestamp"])
    x["m"] = minute_index(x["ts"])
    x = x[(x.m >= 0) & (x.m < N_MIN)]
    x = x.drop_duplicates(["ts", "strike", "option_type"], keep="last")
    x["d"] = x["ts"].dt.date
    out: dict[date, Chain] = {}
    for d, g in x.groupby("d", sort=True):
        bars: dict[tuple[int, str], dict[str, np.ndarray]] = {}
        for (k, r), gg in g.groupby(["strike", "option_type"], sort=False):
            m = gg.m.to_numpy()
            rec = {}
            for col, short in (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"), ("volume", "v")):
                a = np.full(N_MIN, np.nan)
                a[m] = gg[col].to_numpy(dtype=float)
                rec[short] = a
            bars[(int(k), r)] = rec
        out[d] = Chain(bars, sorted({k for (k, _) in bars}))
    return out


def trading_days(sym: str) -> list[date]:
    return sorted(load_index(sym).keys())


def nearest_expiry(exps: list[date], d: date, max_days: int = 7, skip: int = 0) -> date | None:
    """The `skip`-th expiry on or after d, if the nearest is within max_days.

    A gap in the data (a missing weekly file) would otherwise make a contract
    two weeks out look like the current week's.
    """
    i = np.searchsorted(np.array(exps, dtype="datetime64[D]"), np.datetime64(d))
    if i >= len(exps) or (exps[i] - d).days > max_days:
        return None
    j = i + skip
    return exps[j] if j < len(exps) else None
