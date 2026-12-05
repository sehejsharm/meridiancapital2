"""Aligned daily panel (dates x symbols) with data-quality repairs.

Everything downstream (strategies, backtester, live runner) reads a ``Panel``.
Arrays are float64 with NaN where a stock did not trade / was not listed.

Data checks (counts are reported by ``Panel.qa``):
* rows with missing/non-positive prices dropped; High/Low made consistent
  with Open/Close;
* zero-volume bars (Yahoo's placeholder for holidays / special sessions)
  dropped;
* unadjusted splits/bonuses: when both the next open and the next close sit
  at a standard factor (1/2, 1/3, 1/4, 1/5, 1/10, 2/3) of the previous close,
  earlier prices are scaled; 1:3 / 1:4 bonuses and demergers (ratios that look
  like a 20% circuit move) come from the CORPORATE_ACTIONS table;
* power-of-ten scaling errors (Yahoo's ETF histories): glitches that revert
  within 5 sessions are dropped, persistent level shifts are rescaled;
* bad opening prints (open >10% from the previous close, close back within
  3%) are replaced by the previous close;
* one-day spikes: a close more than 25% away from both neighbours, which then
  reverts, is treated as a bad print and blanked (no trading on it).

Liquidity rank: for each day, the rank of each symbol's median traded value
(close x volume) over the previous ``liquidity_lookback`` sessions, computed
only from data up to that day (no look-ahead).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
import pandas as pd

from config.settings import DEFAULT, Settings
from data import downloader as DL
from data import universe as U

FACTORS = np.array([1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10, 2 / 3, 3 / 4, 4 / 5, 3 / 5])
AUTO_FACTORS = np.array([1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10, 2 / 3])

# Corporate actions Yahoo leaves unadjusted and the automatic rule cannot tell
# apart from a circuit move: (ex-date, price factor).  The factor is checked
# against the data (open / previous close within 5%) before it is applied.
CORPORATE_ACTIONS: dict[str, list[tuple[str, float]]] = {
    "TMPV": [("2025-10-14", 0.605)],      # Tata Motors demerger of the CV business (1 TMCV per share)
    "CONCOR": [("2025-01-01", 0.8)],      # 1:4 bonus
}


@dataclass
class Panel:
    dates: pd.DatetimeIndex
    syms: list[str]
    O: np.ndarray
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray
    rank: np.ndarray                 # liquidity rank at each close (1 = most traded), 1e9 if unknown
    index_close: np.ndarray          # NIFTY 50 close aligned to dates (ffilled)
    tradable: np.ndarray             # bool: eligible universe at each close
    qa: dict = field(default_factory=dict)

    def col(self, sym: str) -> int:
        return self.syms.index(sym)

    def slice_dates(self, start, end) -> tuple[int, int]:
        t0 = int(np.searchsorted(self.dates, pd.Timestamp(start)))
        t1 = int(np.searchsorted(self.dates, pd.Timestamp(end), side="right")) if end else len(self.dates)
        return t0, t1


def clean_frame(df: pd.DataFrame, qa: dict | None = None, symbol: str = "") -> pd.DataFrame:
    """Apply the data checks to one ticker's OHLCV frame."""
    qa = qa if qa is not None else {}
    df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
    n0 = len(df)
    df = df[(df.Close > 0) & (df.Open > 0) & (df.High > 0) & (df.Low > 0)].dropna(subset=["Open", "High", "Low", "Close"])
    df = df[df.Volume.fillna(0) > 0]
    qa["dropped_rows"] = qa.get("dropped_rows", 0) + (n0 - len(df))
    df["High"] = df[["High", "Open", "Close"]].max(axis=1)
    df["Low"] = df[["Low", "Open", "Close"]].min(axis=1)

    # power-of-ten scaling errors (seen in Yahoo's ETF histories): a close-to-
    # close ratio within 12% of 10^k.  If the reverse jump follows within 5
    # sessions the bars in between are a glitch and are dropped; otherwise it
    # is a level shift and all earlier prices are rescaled.
    for _ in range(10):
        c = df.Close.to_numpy()
        lr = np.log10(c[1:] / c[:-1])
        k = np.round(lr)
        hits = np.where((np.abs(k) >= 1) & (np.abs(lr - k) < 0.05))[0]
        if not len(hits):
            break
        i = int(hits[0])
        back = [m for m in range(i + 1, min(i + 6, len(lr))) if round(lr[m]) == -k[i] and abs(lr[m] + k[i]) < 0.05]
        if back:
            df = df.drop(df.index[i + 1: back[0] + 1])
            qa["pow10_glitches"] = qa.get("pow10_glitches", 0) + 1
        else:
            f = 10.0 ** k[i]
            for col in ("Open", "High", "Low", "Close"):
                df.iloc[: i + 1, df.columns.get_loc(col)] *= f
            df.iloc[: i + 1, df.columns.get_loc("Volume")] /= f
            qa["pow10_rescales"] = qa.get("pow10_rescales", 0) + 1

    # unadjusted split / bonus repair (backward adjustment).  Both the open AND
    # the close must sit at the new level, and only factors of 2/3 or less are
    # automatic: a 0.8 / 0.75 ratio is indistinguishable from a 20% circuit
    # move, so 1:4 / 1:3 bonuses and demergers come from the explicit table.
    o, c = df.Open.to_numpy(), df.Close.to_numpy()
    adj = np.ones(len(df))
    ro, rc = o[1:] / c[:-1], c[1:] / c[:-1]
    for i in np.where(ro < 0.7)[0]:
        k = int(np.argmin(np.abs(AUTO_FACTORS - ro[i])))
        if abs(ro[i] / AUTO_FACTORS[k] - 1) < 0.03 and abs(rc[i] / AUTO_FACTORS[k] - 1) < 0.06:
            adj[: i + 1] *= AUTO_FACTORS[k]
            qa["split_repairs"] = qa.get("split_repairs", 0) + 1
    for d, f in CORPORATE_ACTIONS.get(symbol, []):
        pos = int(np.searchsorted(df.index, pd.Timestamp(d)))
        if 0 < pos < len(df) and df.index[pos] == pd.Timestamp(d) and abs(o[pos] / c[pos - 1] / f - 1) < 0.05:
            adj[:pos] *= f
            qa["table_repairs"] = qa.get("table_repairs", 0) + 1
    if (adj != 1).any():
        for col in ("Open", "High", "Low", "Close"):
            df[col] = df[col] * adj
        df["Volume"] = df["Volume"] / adj

    # bad opening print: open >10% away from the previous close while the close
    # is back within 3% of it (Yahoo sometimes stores the circuit limit as the
    # open).  Replace the open with the previous close so that no stop or entry
    # is filled at a price that did not trade.
    o, c = df.Open.to_numpy().copy(), df.Close.to_numpy()
    lo = df.Low.to_numpy().copy()
    gap, cc = o[1:] / c[:-1] - 1, c[1:] / c[:-1] - 1
    badopen = np.where((np.abs(gap) > 0.10) & (np.abs(cc) < 0.03))[0] + 1
    if len(badopen):
        o[badopen] = c[badopen - 1]
        lo[badopen] = np.minimum(o[badopen], c[badopen]) * 0.99
        df["Open"], df["Low"] = o, lo
        df["High"] = df[["High", "Open", "Close"]].max(axis=1)
        qa["bad_opens_fixed"] = qa.get("bad_opens_fixed", 0) + len(badopen)

    # one-day spike (bad print): far from both neighbours, then reverts
    c = df.Close.to_numpy()
    if len(c) > 2:
        up = c[1:-1] / c[:-2] - 1
        back = c[2:] / c[1:-1] - 1
        bad = np.where((np.abs(up) > 0.25) & (np.abs(back) > 0.2) & (np.sign(up) != np.sign(back))
                       & (np.abs(c[2:] / c[:-2] - 1) < 0.08))[0] + 1
        if len(bad):
            df.iloc[bad, :4] = np.nan
            qa["spikes_blanked"] = qa.get("spikes_blanked", 0) + len(bad)
    return df


@lru_cache(maxsize=4)
def market_calendar(cache_dir: str) -> pd.DatetimeIndex:
    """NSE trading days: NIFTY 50 index days plus any day on which at least 30%
    of the cached stock universe traded (catches Muhurat / Budget sessions and
    the few days Yahoo's index series misses)."""
    counts = None
    for t in U.stock_tickers():
        df = DL.load(t, cache_dir)
        if df is None:
            continue
        ok = ((df.Volume.fillna(0) > 0) & (df.Close > 0)).astype(int)
        counts = ok if counts is None else counts.add(ok, fill_value=0)
    idx = DL.load(U.INDEX, cache_dir)
    days = set(idx.index[idx.Close > 0]) if idx is not None else set()
    if counts is not None:
        thresh = np.maximum(5, 0.3 * counts.rolling(20, min_periods=1).max())
        days |= set(counts.index[counts >= thresh])
    if not days:
        raise RuntimeError("no market calendar: run `python -m data.downloader` first")
    return pd.DatetimeIndex(sorted(days))


def build(tickers: list[str] | None = None, settings: Settings | None = None, cache_dir: str | None = None,
          top_n: int | None = None, loader=None) -> Panel:
    """``loader(ticker, cache_dir)`` returns an OHLCV frame (default: the Yahoo cache; ``data.bhavcopy.load``
    builds the same panel from NSE bhavcopy prices as an independent source)."""
    s = settings or DEFAULT
    tickers = tickers or U.stock_tickers()
    loader = loader or DL.load
    qa: dict = {"tickers_requested": len(tickers)}
    frames = {}
    for t in tickers:
        df = loader(t, cache_dir or s.cache_dir)
        if df is None or df.empty:
            qa.setdefault("missing", []).append(t)
            continue
        sym = t.replace(".NS", "")
        frames[sym] = clean_frame(df, qa, sym)
    idx = DL.load(U.INDEX, cache_dir or s.cache_dir)
    if idx is None:
        raise RuntimeError("NIFTY 50 index (^NSEI) not in cache: run `python -m data.downloader` first")
    idx = idx[idx.Close > 0]

    # one exchange calendar for every panel (stocks, ETFs, single tickers)
    dates = market_calendar(cache_dir or s.cache_dir)
    first = min(df.index.min() for df in frames.values())
    dates = dates[dates >= first]
    syms = sorted(frames)

    def mat(col):
        return pd.DataFrame({k: frames[k][col] for k in syms}).reindex(dates).to_numpy(float)

    O, H, L, C, V = (mat(c) for c in ("Open", "High", "Low", "Close", "Volume"))
    index_close = idx.Close.reindex(dates).ffill().to_numpy(float)

    look = s.data.liquidity_lookback
    tv = pd.DataFrame(C * V).rolling(look, min_periods=int(look * 0.7)).median()
    rank = tv.rank(axis=1, ascending=False).to_numpy()
    rank = np.where(np.isfinite(rank), rank, 1e9)
    hist = pd.DataFrame(np.isfinite(C)).cumsum().to_numpy()
    n_top = top_n or s.data.universe_top_n
    tradable = (rank <= n_top) & (hist >= s.data.min_history) & np.isfinite(C)
    if s.data.min_price > 0:
        tradable &= C >= s.data.min_price
    qa.update({"symbols": len(syms), "days": len(dates), "first": str(dates[0].date()), "last": str(dates[-1].date())})
    return Panel(dates, syms, O, H, L, C, V, rank, index_close, tradable, qa)


def load_default(settings: Settings | None = None) -> Panel:
    return build(settings=settings)


def for_strategy(strategy, settings: Settings | None = None) -> Panel:
    """Stock panel for most strategies; ETF panel when the strategy declares PANEL = 'etf'."""
    if getattr(strategy, "PANEL", "stocks") == "etf":
        return build(tickers=U.etf_tickers(), settings=settings)
    return build(settings=settings)
