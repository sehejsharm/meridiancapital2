"""1-minute NSE ETF bars -> cleaned minute frame -> daily ``Panel`` for the backtester.

Input: a parquet (or CSV) with columns timestamp (IST), symbol, open, high, low,
close, volume, one row per symbol per minute (NSE_ETF_1MIN_OHLCV_2022_2026).

Cleaning (counts go to ``qa``)
------------------------------
* zero-volume bars are the vendor's forward-filled placeholders: they carry no
  trade, so they are ignored for open / high / low and get no VWAP weight;
* the first bar of each session is the pre-open call auction and is kept as
  it is: its open is NSE's official open (it matches Yahoo/NSE opens in 28 of
  29 checked cases) even when the thin auction clears 1-18% away from where
  the ETF trades a minute later (GOLDBEES 29-Apr-2022: auction 52.45, then
  44.5).  ``auction_dislocation`` measures this;
* bad ticks in later bars: each bar is compared with ``ref``, the median close
  of the 11 surrounding bars of the same session.  An open more than
  ``TICK_TOL`` (1%) away from ``ref`` is replaced by the bar's close; highs and
  lows are clipped to ``max(open, close, ref x 1.01)`` /
  ``min(open, close, ref x 0.99)``;
* degraded sessions (three or fewer distinct minute closes while the other
  ETFs trade normally) are counted per symbol: MON100 has 73 of them in 2026.

Daily bar definitions
---------------------
* ``Open``  : first minute's open = the pre-open auction price, which is what
  an after-market (AMO) market order receives;
* ``High`` / ``Low`` : extremes of the repaired minute highs / lows;
* ``Close`` : VWAP of the last 30 minutes of the session (15:00-15:29), which
  is how NSE computes the official closing price; ``CloseLast`` keeps the
  15:29 last trade;
* extra execution prices (continuous market, auction minute excluded):
  ``VWAP_0916_0930``, ``VWAP_0916_1015``; ``Close1515`` and ``VWAP_1520_1529``.

``segment_panel`` re-cuts the minute tape into "sessions" that run from 15:20
of the previous day to 15:15 of day t, so a signal read at 15:15 can be filled
at the 15:20-15:29 VWAP of the same day (no overnight gap between signal and fill).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from data.panel import Panel

TICK_TOL = 0.01
REF_WINDOW = 11
CLOSE_VWAP_BARS = 30


def load_minutes(path: str, qa: dict | None = None) -> pd.DataFrame:
    qa = qa if qa is not None else {}
    df = pd.read_parquet(path) if path.endswith(".parquet") else pd.read_csv(path)
    ts = pd.to_datetime(df["timestamp"])
    if ts.dt.tz is None:
        ts = ts.dt.tz_localize("Asia/Kolkata")
    df["timestamp"] = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    for c in ("open", "high", "low", "close"):
        df[c] = df[c].astype(float)
    df = df.sort_values(["symbol", "timestamp"]).drop_duplicates(["symbol", "timestamp"]).reset_index(drop=True)
    df["date"] = df.timestamp.dt.normalize()
    df["hhmm"] = df.timestamp.dt.hour * 100 + df.timestamp.dt.minute
    qa["minute_rows"] = int(len(df))
    qa["symbols"] = sorted(df.symbol.unique().tolist())
    qa["sessions"] = int(df.date.nunique())
    qa["first"], qa["last"] = str(df.date.min().date()), str(df.date.max().date())
    qa["zero_volume_bars"] = int((df.volume == 0).sum())
    df["traded"] = df.volume > 0

    ref = df.groupby(["symbol", "date"]).close.transform(
        lambda s: s.rolling(REF_WINDOW, center=True, min_periods=1).median())
    first = ~df.duplicated(["symbol", "date"])
    qa["auction_bars_off_by_1pct"] = int((((df.open / ref - 1).abs() > TICK_TOL) & first).sum())
    later = ~first
    bad_open = later & ((df.open / ref - 1).abs() > TICK_TOL)
    qa["bad_opens_repaired"] = int(bad_open.sum())
    df.loc[bad_open, "open"] = df.loc[bad_open, "close"]
    hi_cap = np.maximum(np.maximum(df.open, df.close), ref * (1 + TICK_TOL))
    lo_cap = np.minimum(np.minimum(df.open, df.close), ref * (1 - TICK_TOL))
    hi_bad, lo_bad = later & (df.high > hi_cap + 1e-9), later & (df.low < lo_cap - 1e-9)
    qa["highs_clipped"], qa["lows_clipped"] = int(hi_bad.sum()), int(lo_bad.sum())
    df.loc[hi_bad, "high"] = hi_cap[hi_bad]
    df.loc[lo_bad, "low"] = lo_cap[lo_bad]

    nun = df.groupby(["symbol", "date"]).close.nunique()
    deg = nun[nun <= 3]
    qa["degraded_sessions"] = {s: int(v) for s, v in deg.groupby(level=0).size().items()}
    qa["degraded_dates"] = {s: [str(d.date()) for d in g.index.get_level_values(1)] for s, g in deg.groupby(level=0)}
    return df


def _vwap(g: pd.DataFrame) -> float:
    v = g.volume.to_numpy(float)
    px = ((g.high + g.low + g.close) / 3).to_numpy()
    return float((px * v).sum() / v.sum()) if v.sum() > 0 else float(g.close.iloc[-1])


def daily_bars(m: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Per-symbol daily OHLCV with the official-close proxy and alternative fill prices."""
    out = {}
    for sym, g in m.groupby("symbol"):
        rows = []
        for d, s in g.groupby("date", sort=True):
            t = s[s.traded] if s.traded.any() else s
            last30 = s.iloc[-CLOSE_VWAP_BARS:]
            rows.append({
                "date": d, "Open": s.open.iloc[0], "High": t.high.max(), "Low": t.low.min(),
                "Close": _vwap(last30), "CloseLast": s.close.iloc[-1], "Volume": float(s.volume.sum()),
                "VWAP_0916_0930": _vwap(s[(s.hhmm >= 916) & (s.hhmm <= 930)]) if ((s.hhmm >= 916) & (s.hhmm <= 930)).any() else s.open.iloc[0],
                "VWAP_0916_1015": _vwap(s[(s.hhmm >= 916) & (s.hhmm <= 1015)]) if ((s.hhmm >= 916) & (s.hhmm <= 1015)).any() else s.open.iloc[0],
                "Close1515": s[s.hhmm <= 1515].close.iloc[-1] if (s.hhmm <= 1515).any() else s.close.iloc[-1],
                "VWAP_1520_1529": _vwap(s[(s.hhmm >= 1520) & (s.hhmm <= 1529)]) if ((s.hhmm >= 1520) & (s.hhmm <= 1529)).any() else s.close.iloc[-1],
                "Value": float((s.close * s.volume).sum()),
                # continuous-session extremes: the auction minute contributes only its close
                "HighCont": max(float(s.close.iloc[0]), float(s.iloc[1:][s.iloc[1:].traded].high.max()) if s.iloc[1:].traded.any() else float(s.close.iloc[0])),
                "LowCont": min(float(s.close.iloc[0]), float(s.iloc[1:][s.iloc[1:].traded].low.min()) if s.iloc[1:].traded.any() else float(s.close.iloc[0])),
            })
        out[sym] = pd.DataFrame(rows).set_index("date")
    return out


def to_panel(daily: dict[str, pd.DataFrame], warmup: int = 200, open_col: str = "Open", close_col: str = "Close",
             qa: dict | None = None, high_col: str = "High", low_col: str = "Low") -> Panel:
    """Daily bars -> Panel.  ``tradable`` switches on once ``warmup`` sessions exist (the 200-day SMA needs them)."""
    syms = sorted(daily)
    dates = pd.DatetimeIndex(sorted(set().union(*(df.index for df in daily.values()))))

    def mat(col):
        return pd.DataFrame({k: daily[k][col] for k in syms}).reindex(dates).to_numpy(float)

    O, H, L, C, V = mat(open_col), mat(high_col), mat(low_col), mat(close_col), mat("Volume")
    H = np.fmax(H, np.fmax(O, C))
    L = np.fmin(L, np.fmin(O, C))
    T, N = C.shape
    hist = np.cumsum(np.isfinite(C), axis=0)
    tradable = (hist >= warmup) & np.isfinite(C)
    rank = np.ones((T, N))
    idx = C[:, syms.index("NIFTYBEES")] if "NIFTYBEES" in syms else np.nanmean(C, axis=1)
    q = dict(qa or {})
    q.update({"panel_days": T, "warmup_sessions": warmup, "first_tradable": str(dates[warmup - 1].date())})
    return Panel(dates, syms, O, H, L, C, V, rank, idx, tradable, q)


def segment_panel(m: pd.DataFrame, warmup: int = 200, cut: int = 1515, fill_from: int = 1520) -> Panel:
    """Sessions that end at ``cut`` (15:15) and open with the ``fill_from``-15:29 VWAP of the previous day.

    Row t: Open = VWAP 15:20-15:29 of day t-1 (fill for a signal read at 15:15 of day t-1),
    High/Low = extremes from 15:20 of day t-1 to 15:15 of day t, Close = 15:15 close of day t.
    """
    syms = sorted(m.symbol.unique())
    frames = {}
    for sym, g in m.groupby("symbol"):
        rows = []
        prev_tail = None
        for d, s in g.groupby("date", sort=True):
            head = s[s.hhmm <= cut]
            tail = s[s.hhmm >= fill_from]
            if head.empty:
                head = s
            if prev_tail is not None and not prev_tail.empty:
                seg = pd.concat([prev_tail, head])
                op = _vwap(prev_tail)
            else:
                seg, op = head, head.open.iloc[0]
            t = seg[seg.traded] if seg.traded.any() else seg
            rows.append({"date": d, "Open": op, "High": t.high.max(), "Low": t.low.min(), "Close": head.close.iloc[-1],
                         "Volume": float(seg.volume.sum())})
            prev_tail = tail if not tail.empty else s.iloc[-1:]
        frames[sym] = pd.DataFrame(rows).set_index("date")
    return to_panel(frames, warmup)
