"""Intraday (5-minute) backtest engine for MCX micro/mini futures.

Every intraday strategy here is flat by the end of the session, so the work
splits into two independent steps:

1. ``DayGrid``: one underlying's MCX-session bars laid out as a (days x slots)
   matrix, slot 0 = the 09:00 IST bar. Strategies compute their trades on it,
   vectorised across days. A trade's path (entry, stop, target, exit) does not
   depend on position size, so it is computed once per parameter set.
2. ``run_portfolio``: walks every candidate trade of every underlying in time
   order, sizes it on the equity of that moment (``backtest.sizing``), applies
   slippage and the full MCX charge set per order, and enforces the margin cap,
   the position limit and the lot limit across the whole book.

Fill rules (all conservative):

* market entry: the open of the bar after the signal bar, plus slippage;
* stop entry: max(open, trigger) for a long, min(open, trigger) for a short, plus slippage;
* protective stop: the stop level, or the open if the bar gaps through it, minus slippage.
  It is checked from the entry bar onwards; on a stop-entry bar it fills at the stop;
* target: exactly the target level (no gap improvement). It is never credited
  on the bar a stop entry triggers on, and when stop and target fall in the
  same bar the stop is assumed to come first;
* time exit: the close of the last bar ending ``FLAT_BEFORE_CLOSE_MIN`` minutes
  before the MCX close (23:15 or 23:40 IST), minus slippage.

No new entry is taken in the last ``NO_ENTRY_BEFORE_FLAT_MIN`` minutes before that.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd

from backtest.costs import order_cost, slip
from backtest.engine import Result
from backtest.sizing import size_position
from config.settings import Settings
from data.intraday import mcx_close_time

SLOT_MIN = 5
SESSION_START_MIN = 9 * 60                     # 09:00 IST
N_SLOTS = (23 * 60 + 55 - SESSION_START_MIN) // SLOT_MIN   # 179 bars: 09:00 ... 23:50
FLAT_BEFORE_CLOSE_MIN = 15                     # square off 15 minutes before the MCX close
NO_ENTRY_BEFORE_FLAT_MIN = 30                  # no new entries in the last 30 minutes before that
ATR_DAYS = 14                                  # daily range average used for stops and filters
MIN_BAR_FRACTION = 0.6                         # a session needs 60% of its bars to be traded


def slot_of(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return (h * 60 + m - SESSION_START_MIN) // SLOT_MIN


@dataclass
class DayGrid:
    underlying: str
    days: pd.DatetimeIndex
    O: np.ndarray
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray
    real: np.ndarray          # True where a bar exists in the data (others are flat fills)
    valid_day: np.ndarray     # enough bars to trade this session
    flat_slot: np.ndarray     # last bar of the session the strategies may hold through
    cutoff_slot: np.ndarray   # last bar a new entry may be filled on
    us_slot: np.ndarray       # bar starting 08:30 New York (18:00 IST summer / 19:00 IST winter)
    sess_open: np.ndarray     # first real open of the session
    atr: np.ndarray           # mean session range (high - low) of the previous ATR_DAYS sessions
    prev_high: np.ndarray
    prev_low: np.ndarray
    prev_close: np.ndarray

    @property
    def n_days(self) -> int:
        return len(self.days)

    def rows(self) -> np.ndarray:
        return np.arange(self.n_days)


def _nanreduce(fn, a, axis=1):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return fn(a, axis=axis)


def build_grid(df: pd.DataFrame, underlying: str) -> DayGrid:
    """``df``: output of ``data.intraday.to_mcx`` (IST index, OHLCV in INR per base unit, ``day``)."""
    idx = df.index
    slot = ((idx.hour * 60 + idx.minute - SESSION_START_MIN) // SLOT_MIN).to_numpy()
    keep = (slot >= 0) & (slot < N_SLOTS)
    df, slot = df[keep], slot[keep]
    days, di = np.unique(pd.DatetimeIndex(df["day"]).to_numpy(), return_inverse=True)
    days = pd.DatetimeIndex(days)
    D, S = len(days), N_SLOTS
    mats = {}
    for c in ("open", "high", "low", "close", "volume"):
        m = np.full((D, S), np.nan)
        m[di, slot] = df[c].to_numpy(dtype=float)
        mats[c] = m
    real = ~np.isnan(mats["close"])
    C = pd.DataFrame(mats["close"]).ffill(axis=1).to_numpy()
    fill = ~real & ~np.isnan(C)
    O, H, L = mats["open"], mats["high"], mats["low"]
    for m in (O, H, L):
        m[fill] = C[fill]
    V = np.where(real, np.nan_to_num(mats["volume"]), 0.0)

    close_min = np.array([int(mcx_close_time(d)[:2]) * 60 + int(mcx_close_time(d)[3:]) for d in days])
    end_slot = (close_min - SLOT_MIN - SESSION_START_MIN) // SLOT_MIN
    flat_slot = (close_min - FLAT_BEFORE_CLOSE_MIN - SLOT_MIN - SESSION_START_MIN) // SLOT_MIN
    cutoff_slot = flat_slot - NO_ENTRY_BEFORE_FLAT_MIN // SLOT_MIN
    us_slot = np.where(close_min == 23 * 60 + 30, slot_of("18:00"), slot_of("19:00"))
    nbars = real.sum(axis=1)
    valid = nbars >= MIN_BAR_FRACTION * (end_slot + 1)

    r = np.arange(D)
    first = np.where(real.any(axis=1), real.argmax(axis=1), 0)
    sess_open = np.where(real.any(axis=1), O[r, first], np.nan)
    hi = _nanreduce(np.nanmax, np.where(real, H, np.nan))
    lo = _nanreduce(np.nanmin, np.where(real, L, np.nan))
    last = np.where(real.any(axis=1), S - 1 - real[:, ::-1].argmax(axis=1), 0)
    cl = np.where(real.any(axis=1), C[r, last], np.nan)
    rng = pd.Series(np.where(valid, hi - lo, np.nan))
    atr = rng.rolling(ATR_DAYS, min_periods=ATR_DAYS // 2).mean().shift(1).to_numpy()
    sh = lambda a: pd.Series(np.where(valid, a, np.nan)).shift(1).to_numpy()   # noqa: E731
    return DayGrid(underlying, days, O, H, L, C, V, real, valid, flat_slot, cutoff_slot, us_slot,
                   sess_open, atr, sh(hi), sh(lo), sh(cl))


def first_true(mask: np.ndarray) -> np.ndarray:
    """Index of the first True per row; N_SLOTS-like sentinel (= n columns) when none."""
    return np.where(mask.any(axis=1), mask.argmax(axis=1), mask.shape[1])


def window(g: DayGrid, start, end) -> np.ndarray:
    """(days x slots) mask of slots start..end inclusive (per-day arrays or scalars)."""
    j = np.arange(N_SLOTS)[None, :]
    start = np.broadcast_to(np.asarray(start), (g.n_days,))[:, None]
    end = np.broadcast_to(np.asarray(end), (g.n_days,))[:, None]
    return (j >= start) & (j <= end)


def first_breakout(g: DayGrid, hi, lo, start, end):
    """First bar in [start, end] whose high reaches ``hi`` (long) or low reaches ``lo`` (short).

    Returns (side, entry_slot, entry_price). If both levels are reached in the
    same bar the order is unknown and the day is skipped (side 0).
    """
    w = window(g, start, end)
    hi = np.asarray(hi, dtype=float)
    lo = np.asarray(lo, dtype=float)
    with np.errstate(invalid="ignore"):
        up = w & (g.H >= hi[:, None])
        dn = w & (g.L <= lo[:, None])
    ju, jd = first_true(up), first_true(dn)
    side = np.where(ju < jd, 1, np.where(jd < ju, -1, 0))
    e_slot = np.where(side > 0, ju, jd)
    r = g.rows()
    es = np.minimum(e_slot, N_SLOTS - 1)
    e_px = np.where(side > 0, np.fmax(g.O[r, es], hi), np.fmin(g.O[r, es], lo))
    return side, e_slot, e_px


def simulate(g: DayGrid, side, e_slot, e_px, stop, target=None, x_slot=None,
             stop_entry: bool = False) -> pd.DataFrame:
    """Resolve each day's trade (at most one per day) into an exit. Prices are pre-slippage."""
    D = g.n_days
    side = np.asarray(side, dtype=int)
    e_slot = np.asarray(e_slot, dtype=int)
    e_px = np.asarray(e_px, dtype=float)
    stop = np.asarray(stop, dtype=float)
    target = np.full(D, np.nan) if target is None else np.asarray(target, dtype=float)
    x_slot = g.flat_slot if x_slot is None else np.broadcast_to(np.asarray(x_slot, dtype=int), (D,))
    with np.errstate(invalid="ignore"):
        act = (g.valid_day & (side != 0) & (e_slot <= np.minimum(x_slot, N_SLOTS - 1))
               & np.isfinite(e_px) & np.isfinite(stop) & ((e_px - stop) * side > 0))
    w = window(g, e_slot, x_slot) & act[:, None]
    lng = (side > 0)[:, None]
    with np.errstate(invalid="ignore"):
        s_hit = w & np.where(lng, g.L <= stop[:, None], g.H >= stop[:, None])
        t_hit = w & np.isfinite(target)[:, None] & np.where(lng, g.H >= target[:, None], g.L <= target[:, None])
    if stop_entry:
        t_hit &= np.arange(N_SLOTS)[None, :] > e_slot[:, None]
    js, jt = first_true(s_hit), first_true(t_hit)
    by_stop = (js < N_SLOTS) & (js <= jt)
    by_tgt = ~by_stop & (jt < N_SLOTS)
    r = g.rows()
    jsc = np.minimum(js, N_SLOTS - 1)
    o_js = g.O[r, jsc]
    stop_fill = np.where(side > 0, np.fmin(o_js, stop), np.fmax(o_js, stop))
    if stop_entry:
        stop_fill = np.where(js == e_slot, stop, stop_fill)
    xs = np.minimum(x_slot, N_SLOTS - 1)
    exit_slot = np.where(by_stop, js, np.where(by_tgt, jt, xs))
    exit_px = np.where(by_stop, stop_fill, np.where(by_tgt, target, g.C[r, xs]))
    reason = np.where(by_stop, "stop", np.where(by_tgt, "target", "time"))
    sel = act & np.isfinite(exit_px)
    day = g.days[sel]
    base = day + pd.Timedelta(minutes=SESSION_START_MIN)
    return pd.DataFrame({
        "underlying": g.underlying,
        "day": day,
        "side": side[sel],
        "entry_slot": e_slot[sel],
        "exit_slot": exit_slot[sel],
        "entry_px": e_px[sel],
        "stop_px": stop[sel],
        "exit_px": exit_px[sel],
        "reason": reason[sel],
        "entry_time": base + pd.to_timedelta(e_slot[sel] * SLOT_MIN, unit="min"),
        "exit_time": base + pd.to_timedelta((exit_slot[sel] + 1) * SLOT_MIN, unit="min"),
    })


def candidate_trades(strategy, grids: dict[str, DayGrid]) -> pd.DataFrame:
    parts = [strategy.trades(g) for g in grids.values()]
    parts = [p for p in parts if len(p)]
    if not parts:
        return pd.DataFrame(columns=["underlying", "day", "side", "entry_slot", "exit_slot", "entry_px",
                                     "stop_px", "exit_px", "reason", "entry_time", "exit_time"])
    return pd.concat(parts, ignore_index=True)


def run_portfolio(trades: pd.DataFrame, settings: Settings, start, end,
                  calendar: pd.DatetimeIndex | None = None) -> Result:
    """Size and cost candidate trades in time order; returns the daily-engine ``Result`` shape."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    rc, cm = settings.risk, settings.costs
    t = trades[(trades["day"] >= start) & (trades["day"] <= end)]
    n = len(t)
    ev_time = np.concatenate([t["exit_time"].to_numpy(), t["entry_time"].to_numpy()])
    ev_kind = np.concatenate([np.zeros(n, dtype=int), np.ones(n, dtype=int)])   # exits first on ties
    ev_id = np.concatenate([np.arange(n), np.arange(n)])
    order = np.lexsort((ev_kind, ev_time))
    und = t["underlying"].to_numpy()
    side = t["side"].to_numpy()
    e_px = t["entry_px"].to_numpy()
    s_px = t["stop_px"].to_numpy()
    x_px = t["exit_px"].to_numpy()
    e_sl = t["entry_slot"].to_numpy()
    x_sl = t["exit_slot"].to_numpy()
    days = t["day"].to_numpy()

    equity = rc.capital
    margin_used, lots_used = 0.0, 0
    open_pos: dict[int, tuple] = {}
    rows, skipped = [], {}
    pnl_by_day: dict = {}
    for k in order:
        i = ev_id[k]
        if ev_kind[k] == 1:                                 # entry
            if equity <= 0:
                skipped["ruin"] = skipped.get("ruin", 0) + 1
                continue
            if len(open_pos) >= rc.max_open_positions:
                skipped["max_positions"] = skipped.get("max_positions", 0) + 1
                continue
            if any(p[0] == und[i] for p in open_pos.values()):
                skipped["already_open"] = skipped.get("already_open", 0) + 1
                continue
            dec = size_position(und[i], e_px[i], abs(e_px[i] - s_px[i]), equity, margin_used, lots_used, settings)
            if dec.contract is None:
                skipped[dec.reason] = skipped.get(dec.reason, 0) + 1
                continue
            c = dec.contract
            units = dec.lots * c.lot_units
            fill = slip(e_px[i], "buy" if side[i] > 0 else "sell", cm, c.tick_base)
            cost_in = order_cost(units * fill, "buy" if side[i] > 0 else "sell", cm).total
            open_pos[i] = (und[i], c, dec.lots, units, fill, cost_in, dec.margin_inr)
            margin_used += dec.margin_inr
            lots_used += dec.lots
        elif i in open_pos:                                 # exit
            u, c, lots, units, fill_in, cost_in, m = open_pos.pop(i)
            xside = "sell" if side[i] > 0 else "buy"
            fill_out = slip(x_px[i], xside, cm, c.tick_base)
            cost_out = order_cost(units * fill_out, xside, cm).total
            gross = side[i] * units * (fill_out - fill_in)
            net = gross - cost_in - cost_out
            equity += net
            margin_used -= m
            lots_used -= lots
            d = pd.Timestamp(days[i])
            pnl_by_day[d] = pnl_by_day.get(d, 0.0) + net
            rows.append({"underlying": u, "contract": c.symbol, "direction": int(side[i]), "lots": lots,
                         "entry_date": d.date(), "exit_date": d.date(), "entry_slot": int(e_sl[i]),
                         "exit_slot": int(x_sl[i]), "entry_price": fill_in, "exit_price": fill_out,
                         "stop": s_px[i], "reason": t["reason"].iat[i], "gross_pnl": gross,
                         "costs": cost_in + cost_out, "net_pnl": net, "bars_held": int(x_sl[i] - e_sl[i] + 1)})
    cal = calendar if calendar is not None else pd.DatetimeIndex(sorted(set(pd.DatetimeIndex(days))))
    cal = cal[(cal >= start) & (cal <= end)]
    daily = pd.Series(pnl_by_day, dtype=float).reindex(cal, fill_value=0.0)
    eq = rc.capital + daily.cumsum()
    tr = pd.DataFrame(rows)
    return Result(legs=tr, trades=tr, equity=eq, skipped=skipped, settings=settings,
                  start=cal[0] if len(cal) else start, end=cal[-1] if len(cal) else end)


def trading_calendar(grids: dict[str, DayGrid]) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(sorted(set().union(*[set(g.days[g.valid_day]) for g in grids.values()])))
