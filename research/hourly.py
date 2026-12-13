"""Round 10 data: hourly NSE equity / ETF bars with real volume.

Sources (real traded prices, nothing modelled):

* Yahoo Finance chart API, ``interval=60m``: hourly OHLCV for NSE symbols
  (``.NS``), Dec 2023 - Dec 2026. Bars start 09:15, 10:15, ... 15:15 (the last
  one is 15 minutes long). Yahoo reports zero volume on the 09:15 bar; it is
  rebuilt as the day's total volume (Yahoo ``interval=1d``) minus the other six
  bars. Days where that leaves a negative or implausible first bar are dropped.
* Universe: the most-traded symbols by median daily turnover over Oct - Dec 2023
  (NSE bhavcopy, Hugging Face ``lavish5555/nse-intraday-parquet`` raw_2023),
  i.e. chosen with information known before the test period starts (no
  survivorship bias in the choice; symbols that later vanish stay in until
  their data ends).
* Cross-check: Tiru8055 ``NSE_top100_OHLC_60min_tf`` (Hugging Face; hourly
  OHLC without volume, 2015 - Oct 2024) is an independent source for prices on
  the overlap (``check_sources``).

Files go under ``$MERIDIAN_DATA/hourly`` (outside the repository).
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from research import data as D

ROOT = os.path.join(D.DATA, "hourly")
BAR_STARTS = ["09:15", "10:15", "11:15", "12:15", "13:15", "14:15", "15:15"]
NB = len(BAR_STARTS)
UA = {"User-Agent": "Mozilla/5.0 (research client)"}
# Yahoo renamed a few NSE tickers after 2023; map the 2023 symbol to the one Yahoo serves now.
RENAME = {"ZOMATO": "ETERNAL", "LTIM": "LTM", "L&TFH": "LTF", "SWANENERGY": "SWANCORP", "MCDOWELL-N": "UNITDSPR", "ADANITRANS": "ADANIENSOL", "IBULHSGFIN": "SAMMAANCAP",
          "TATAMOTORS": "TMPV"}
ETFS = ["NIFTYBEES", "BANKBEES"]   # the two liquid index ETFs, added to the stock universe


def _get(url, tries=4):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))
            last = e  # noqa: F841


def _chart(sym, interval, extra):
    j = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}.NS?interval={interval}&{extra}")
    res = j["chart"]["result"]
    if not res or "timestamp" not in res[0]:
        return None
    r = res[0]
    q = r["indicators"]["quote"][0]
    df = pd.DataFrame({"ts": pd.to_datetime(np.array(r["timestamp"]) + 19800, unit="s"),
                       "o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"], "v": q["volume"]})
    return df.dropna(subset=["o", "h", "l", "c"])


def universe(n=150):
    """Top-n symbols by median daily turnover, Oct - Dec 2023 (price >= Rs 50)."""
    path = os.path.join(ROOT, "universe.csv")
    if os.path.exists(path):
        return pd.read_csv(path)
    raw = os.path.join(D.DATA, "hf", "lavish5555", "raw_2023.parquet")
    if not os.path.exists(raw):
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        urllib.request.urlretrieve(
            "https://huggingface.co/datasets/lavish5555/nse-intraday-parquet/resolve/main/raw_2023.parquet", raw)
    b = pd.read_parquet(raw)
    b = b[(b.date >= "2023-10-01") & (b.date <= "2023-12-31")]
    g = b.groupby("symbol").agg(turn=("turnover", "median"), px=("close", "last"), days=("date", "count"))
    g = g[(g.px >= 50) & (g.days >= 50)].sort_values("turn", ascending=False).head(n).reset_index()
    g["rank"] = np.arange(1, len(g) + 1)
    os.makedirs(ROOT, exist_ok=True)
    g.to_csv(path, index=False)
    return g


def fetch(n=150, which="A"):
    os.makedirs(os.path.join(ROOT, "bars"), exist_ok=True)
    bad = []
    for s in (list(universe(n).symbol) + ETFS if which == "A" else list(universe_b().symbol)):
        out = os.path.join(ROOT, "bars", f"{s}.parquet")
        if os.path.exists(out):
            continue
        y = RENAME.get(s, s)
        try:
            h = _chart(y, "60m", "range=730d")
            d = _chart(y, "1d", "period1=1688169600&period2=1797000000")
        except Exception as e:  # noqa: BLE001
            bad.append((s, str(e)[:60]))
            continue
        if h is None or d is None or len(h) < 500:
            bad.append((s, "no data"))
            continue
        h.to_parquet(out)
        d.to_parquet(os.path.join(ROOT, "bars", f"{s}.daily.parquet"))
        time.sleep(0.4)
    print("failed:", bad)


@dataclass
class Sym:
    sym: str
    days: np.ndarray          # datetime64[D], sessions with all 7 bars
    o: np.ndarray             # (T, 7)
    h: np.ndarray
    l: np.ndarray             # noqa: E741
    c: np.ndarray
    v: np.ndarray             # volume, first bar rebuilt from the daily total
    dvol: np.ndarray          # daily volume (Yahoo 1d)
    dturn: np.ndarray         # daily turnover, Rs (adjusted daily close x adjusted daily volume)


def fetch_splits(which="A"):
    """Yahoo split / bonus events (needed to put daily and hourly volume in the same units)."""
    for s in symbols(which):
        out = os.path.join(ROOT, "bars", f"{s}.splits.json")
        if os.path.exists(out):
            continue
        j = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{RENAME.get(s, s)}.NS?interval=1d"
                 "&period1=1688169600&period2=1797000000&events=split")
        ev = j["chart"]["result"][0].get("events", {}).get("splits", {})
        rows = [{"day": str(pd.Timestamp(int(e["date"]) + 19800, unit="s").normalize().date()),
                 "ratio": e["numerator"] / e["denominator"]} for e in ev.values()]
        with open(out, "w") as f:
            json.dump(rows, f)
        time.sleep(0.3)


@lru_cache(maxsize=None)
def load(sym) -> Sym | None:
    """Sessions with all seven hourly bars. Prices are put on Yahoo's split-adjusted daily scale (hourly
    prices are adjusted for some symbols and raw for others); the 09:15 bar's volume is the day's total,
    converted back to raw shares with the split events, minus the other six bars. Volume is used only
    within a day (VWAP, volume shares), so its units need only be consistent inside each session."""
    p = os.path.join(ROOT, "bars", f"{sym}.parquet")
    if not os.path.exists(p):
        return None
    h = pd.read_parquet(p)
    d = pd.read_parquet(os.path.join(ROOT, "bars", f"{sym}.daily.parquet"))
    h["day"] = h.ts.dt.normalize()
    h["slot"] = h.ts.dt.strftime("%H:%M").map({b: i for i, b in enumerate(BAR_STARTS)})
    h = h.dropna(subset=["slot"])
    h["slot"] = h.slot.astype(int)
    d["day"] = d.ts.dt.normalize()
    d = d.groupby("day").last()
    keep = h.groupby("day").slot.nunique()
    keep = keep[keep == NB].index
    h = h[h.day.isin(keep)].sort_values("ts").drop_duplicates(["day", "slot"], keep="last")
    piv = {k: h.pivot(index="day", columns="slot", values=k) for k in "ohlcv"}
    days = piv["c"].index
    o, hh, ll, c, v = (piv[k].to_numpy(float, copy=True) for k in "ohlcv")
    dc = d.c.reindex(days).to_numpy(float)
    dvol = d.v.reindex(days).to_numpy(float)
    # price scale: hourly -> daily-adjusted
    pf = dc / c[:, -1]
    pf = np.where(np.abs(pf - 1) > 0.03, pf, 1.0)
    o, hh, ll, c = o * pf[:, None], hh * pf[:, None], ll * pf[:, None], c * pf[:, None]
    rest = np.nansum(v[:, 1:], axis=1)
    # Units: Yahoo's daily volume is split-adjusted, its hourly volume is not, and its event list misses some
    # bonuses. So at each split/bonus date the unit factor is measured, not assumed: the ratio daily / (bars
    # 2-7) is stable within a regime (1 / (1 - first-hour share)) and jumps by the unit factor at the event.
    lr = np.log(np.where((rest > 0) & (dvol > 0), dvol / np.maximum(rest, 1), np.nan))
    sp = os.path.join(ROOT, "bars", f"{sym}.splits.json")
    ev = sorted((pd.Timestamp(e["day"]), e["ratio"]) for e in json.load(open(sp))) if os.path.exists(sp) else []
    F = np.ones(len(days))
    if ev:
        cuts = [e[0] for e in ev]
        ref = np.nanmedian(lr[days >= cuts[-1]])
        edges = [days[0] - pd.Timedelta(days=1)] + cuts
        for i, (a, b) in enumerate(zip(edges[:-1], edges[1:])):
            seg = (days > a) & (days < b)
            if seg.sum() >= 5:
                f = np.exp(np.nanmedian(lr[seg]) - ref)
                listed = float(np.prod([r for _, r in ev[i:]]))     # Yahoo's own cumulative ratio
                F[seg] = listed if abs(np.log(f / listed)) < np.log(1.3) else (f if f > 1.5 else 1.0)
    tot = dvol / F
    first = tot - rest
    rest_mean = rest / (NB - 1)
    ok = (np.isfinite(first) & (first > 0) & (first < 25 * np.maximum(rest_mean, 1)) & np.isfinite(c).all(axis=1)
          & np.isfinite(dc) & (np.abs(c[:, -1] / dc - 1) < 0.03))
    v[:, 0] = first
    o, hh, ll, c, v = o[ok], hh[ok], ll[ok], c[ok], v[ok]
    return Sym(sym, days[ok].to_numpy().astype("datetime64[D]"), o, hh, ll, c, v, dvol[ok], (dc * dvol)[ok])


def universe_b():
    """Holdout universe for round 11: ranks 151-300 by the same Oct-Dec 2023 turnover ranking. Never used to
    design or choose any rule; only to test rules frozen on the main universe."""
    path = os.path.join(ROOT, "universe_b.csv")
    if not os.path.exists(path):
        b = pd.read_parquet(os.path.join(D.DATA, "hf", "lavish5555", "raw_2023.parquet"))
        b = b[(b.date >= "2023-10-01") & (b.date <= "2023-12-31")]
        g = b.groupby("symbol").agg(turn=("turnover", "median"), px=("close", "last"), days=("date", "count"))
        g = g[(g.px >= 50) & (g.days >= 50)].sort_values("turn", ascending=False).iloc[150:300].reset_index()
        g["rank"] = np.arange(151, 151 + len(g))
        g.to_csv(path, index=False)
    return pd.read_csv(path)


def symbols(which="A"):
    """A: the main universe (top 150 + index ETFs). B: the holdout (ranks 151-300)."""
    syms = list(universe().symbol) + ETFS if which == "A" else list(universe_b().symbol)
    return [s for s in syms if os.path.exists(os.path.join(ROOT, "bars", f"{s}.parquet"))]


def check_sources():
    """Yahoo hourly bars vs an independent 1-minute source with volume (Hugging Face
    ``AI-king/NSE_stock_data_1min_frame``: RELIANCE, TCS, BHARTIARTL, Aug 2023 - Mar 2026), aggregated
    to the same hourly bars. Checks prices, and the rebuilt 09:15 volume against the real one."""
    rows = []
    for f, s in (("RELIANCE", "RELIANCE"), ("TCS", "TCS"), ("AIRTEL", "BHARTIARTL")):
        m = pd.read_parquet(os.path.join(D.DATA, "hf", "aiking", f"{f}_1min.parquet")).reset_index()
        m["day"] = m.DateTime.dt.normalize()
        mins = (m.DateTime.dt.hour - 9) * 60 + m.DateTime.dt.minute - 15
        m = m[(mins >= 0) & (mins < 375)]
        m["slot"] = (mins[mins.index.isin(m.index)] // 60).clip(upper=NB - 1)
        g = m.groupby(["day", "slot"]).agg(o=("Open", "first"), h=("High", "max"), l=("Low", "min"),
                                          c=("Close", "last"), v=("Volume", "sum")).reset_index()
        y = load(s)
        yy = pd.DataFrame({"day": np.repeat(y.days.astype("datetime64[ns]"), NB), "slot": np.tile(np.arange(NB), len(y.days)),
                           "yc": y.c.ravel(), "yh": y.h.ravel(), "yl": y.l.ravel(), "yv": y.v.ravel()})
        j = yy.merge(g, on=["day", "slot"])
        rel = (j.yc / j.c - 1).abs()
        first = j[j.slot == 0]
        vr = first.yv / first.v
        other = j[j.slot > 0]
        rows.append({"sym": s, "bars": len(j), "close within 0.05%": round((rel < 5e-4).mean(), 3),
                     "close within 0.2%": round((rel < 2e-3).mean(), 3),
                     "high/low within 0.1%": round(((j.yh / j.h - 1).abs() < 1e-3).mean() * 0.5 + ((j.yl / j.l - 1).abs() < 1e-3).mean() * 0.5, 3),
                     "vol ratio bars 2-7 (median)": round((other.yv / other.v).median(), 3),
                     "09:15 vol ratio median": round(vr.median(), 3), "09:15 vol ratio p10-p90": f"{vr.quantile(.1):.2f}-{vr.quantile(.9):.2f}"})
    r = pd.DataFrame(rows)
    print(r.to_string(index=False))
    return r


if __name__ == "__main__":
    if sys.argv[1:] == ["fetch"]:
        fetch()
    elif sys.argv[1:] == ["fetch_b"]:
        fetch(which="B")
        fetch_splits("B")
    elif sys.argv[1:] == ["splits"]:
        fetch_splits()
    elif sys.argv[1:] == ["check"]:
        check_sources()
