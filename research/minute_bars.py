"""Round 10 data: intraday bars WITH VOLUME for single NSE stocks and ETFs.

The rest of the repository has no per-stock minute data with volume (the index
series carry no volume; NIFTY 50 stock prices were rebuilt from options).
This loader reads whatever 1-minute (or coarser) candles the owner exports from
a broker's historical API (Upstox, Kite, ...), one file per symbol:

    $MERIDIAN_DATA/equity_minute/<SYMBOL>.parquet   (or .csv)

Columns, case-insensitive: a timestamp column (``timestamp``, ``datetime``,
``date`` or ``time``; naive IST or tz-aware) and ``open high low close volume``.
Candles are labelled by their START time (09:15 = the 09:15-09:16 candle), as
NSE and the broker APIs do.

Bars are rebuilt on a fixed NSE clock: 09:15-15:30, ``bar`` minutes each
(75 five-minute bars a day; with 30-minute bars the last is 15:15-15:30). Sessions with fewer than ``min_frac`` of their
minutes present (half days, broken days) are dropped.
"""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from research.data import DATA, N_MIN, _naive_ist

FOLDER = os.path.join(DATA, "equity_minute")
_TS_NAMES = ("timestamp", "datetime", "date", "time", "ts")


@dataclass
class Bars:
    """Fixed-clock intraday bars for one symbol, all days stacked."""
    sym: str
    bar: int                 # minutes per bar
    dates: np.ndarray        # datetime64[D], one per bar
    k: np.ndarray            # bar index within the day, 0 .. per_day-1
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray            # noqa: E741
    c: np.ndarray
    v: np.ndarray
    seg: np.ndarray          # indicator segment id: changes where carrying across sessions is unsafe

    @property
    def per_day(self) -> int:
        return -(-N_MIN // self.bar)       # the last bar may be short (30-min bars: 15:15-15:30)

    def bar_at(self, h: int, mi: int) -> int:
        """Index of the bar that contains clock time h:mi."""
        return ((h - 9) * 60 + mi - 15) // self.bar


def symbols() -> list[str]:
    out = {os.path.splitext(os.path.basename(p))[0]
           for p in glob.glob(os.path.join(FOLDER, "*.parquet")) + glob.glob(os.path.join(FOLDER, "*.csv"))}
    return sorted(out)


def read_raw(sym: str) -> pd.DataFrame:
    pq, csv = os.path.join(FOLDER, f"{sym}.parquet"), os.path.join(FOLDER, f"{sym}.csv")
    x = pd.read_parquet(pq) if os.path.exists(pq) else pd.read_csv(csv)
    x.columns = [str(c).strip().lower() for c in x.columns]
    ts = next((c for c in _TS_NAMES if c in x.columns), None)
    miss = [c for c in ("open", "high", "low", "close", "volume") if c not in x.columns]
    if ts is None or miss:
        raise ValueError(f"{sym}: need a timestamp column and open/high/low/close/volume; got {list(x.columns)}")
    x = x.rename(columns={ts: "ts"})
    x["ts"] = _naive_ist(x["ts"])
    return x[["ts", "open", "high", "low", "close", "volume"]].dropna().sort_values("ts").drop_duplicates("ts")


def to_bars(x: pd.DataFrame, sym: str, bar: int = 5, min_frac: float = 0.8,
            break_gap: float = 0.2) -> Bars:
    """Resample start-labelled candles to fixed ``bar``-minute bars.

    ``break_gap``: an overnight move larger than this (a split, bonus or
    demerger the raw file did not adjust) starts a new indicator segment, so a
    rolling VWAP or moving average never mixes pre- and post-action prices.
    """
    m = (x.ts.dt.hour - 9) * 60 + x.ts.dt.minute - 15
    x = x.assign(m=m.to_numpy(), d=x.ts.dt.normalize())
    x = x[(x.m >= 0) & (x.m < N_MIN)]
    # candles may be coarser than 1 minute: count coverage in minutes spanned
    step = int(np.median(np.diff(x.m.to_numpy()))) if len(x) > 1 else 1
    step = max(1, min(step, bar))
    cover = x.groupby("d").m.count() * step / N_MIN
    x = x[x.d.isin(cover.index[cover >= min_frac])]
    x = x.assign(k=x.m // bar)
    g = x.groupby(["d", "k"], sort=True)
    b = pd.DataFrame({"o": g.open.first(), "h": g.high.max(), "l": g.low.min(),
                      "c": g.close.last(), "v": g.volume.sum()})
    # put every day on the full clock; a missing bar copies the previous close, zero volume
    per_day = -(-N_MIN // bar)
    days = b.index.get_level_values(0).unique()
    full = pd.MultiIndex.from_product([days, range(per_day)], names=["d", "k"])
    b = b.reindex(full)
    b["c"] = b.c.ffill().bfill()
    for col in ("o", "h", "l"):
        b[col] = b[col].fillna(b.c)
    b["v"] = b.v.fillna(0.0)
    d = b.index.get_level_values(0).to_numpy().astype("datetime64[D]")
    k = b.index.get_level_values(1).to_numpy()
    o, c = b.o.to_numpy(float), b.c.to_numpy(float)
    first = k == 0
    prev_c = np.r_[np.nan, c[:-1]]
    jump = first & (np.abs(o / prev_c - 1) > break_gap)
    seg = np.cumsum(jump)
    arr = lambda z: np.array(z, dtype=float)  # noqa: E731  (own, writable copies)
    return Bars(sym, bar, d, np.array(k), arr(o), arr(b.h), arr(b.l), arr(c), arr(b.v), seg)


def load(sym: str, bar: int = 5) -> Bars:
    return to_bars(read_raw(sym), sym, bar)


# ── indicators (bar-close values; known at the close of the bar they sit on) ──
def _seg_roll_sum(x: np.ndarray, seg: np.ndarray, w: int) -> np.ndarray:
    """Rolling sum over the last w bars, NaN until w bars exist in the segment."""
    s = pd.Series(x).groupby(seg).rolling(w, min_periods=w).sum()
    return s.reset_index(level=0, drop=True).sort_index().to_numpy()


def rolling_vwap(b: Bars, minutes: int, carry: bool = True) -> np.ndarray:
    """Volume-weighted average of the typical price over the last ``minutes``.

    ``carry=True``: the window reaches back into the previous session (so the
    first hour has a value); ``carry=False``: it restarts every morning.
    """
    w = max(1, minutes // b.bar)
    tp = (b.h + b.l + b.c) / 3
    seg = b.seg if carry else b.dates.astype(np.int64)
    pv, vv = _seg_roll_sum(tp * b.v, seg, w), _seg_roll_sum(b.v, seg, w)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = pv / vv
    return np.where(vv > 0, out, np.nan)


def session_vwap(b: Bars) -> np.ndarray:
    tp = (b.h + b.l + b.c) / 3
    d = b.dates.astype(np.int64)
    pv = pd.Series(tp * b.v).groupby(d).cumsum().to_numpy()
    vv = pd.Series(b.v).groupby(d).cumsum().to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(vv > 0, pv / vv, np.nan)


def moving_average(b: Bars, n: int, kind: str = "ema") -> np.ndarray:
    s = pd.Series(b.c)
    if kind == "sma":
        out = s.groupby(b.seg).rolling(n, min_periods=n).mean().reset_index(level=0, drop=True).sort_index()
    else:
        out = s.groupby(b.seg).transform(lambda z: z.ewm(span=n, adjust=False, min_periods=n).mean())
    return out.to_numpy()


def rel_volume(b: Bars, days: int = 20) -> np.ndarray:
    """Bar volume / average volume of the SAME clock bar over the previous
    ``days`` sessions (removes the U-shaped intraday volume curve)."""
    per = b.per_day
    v = b.v.reshape(-1, per)
    avg = pd.DataFrame(v).rolling(days, min_periods=days).mean().shift(1).to_numpy()
    with np.errstate(invalid="ignore", divide="ignore"):
        return (v / avg).ravel()


def atr_pct(b: Bars, n: int = 14) -> np.ndarray:
    """Average daily range as a fraction of price over the previous n sessions,
    broadcast to every bar of the next day (known before the open)."""
    per = b.per_day
    H, L, C = b.h.reshape(-1, per).max(1), b.l.reshape(-1, per).min(1), b.c.reshape(-1, per)[:, -1]
    r = pd.Series((H - L) / C).rolling(n, min_periods=n).mean().shift(1).to_numpy()
    return np.repeat(r, per)
