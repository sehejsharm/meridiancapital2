"""Synthetic MCX price series from global benchmark futures x USD/INR.

Pipeline for one underlying (all steps are causal except the bad-print filters,
which repair erroneous vendor data and never feed a trading decision directly):

1.  Drop bars with a non-positive or missing price (CL=F printed negative prices
    on 2020-04-20/21) and repair inconsistent OHLC (high below open/close etc.).
2.  "Close-only" bars (high == low, the vendor stored only a settlement) get a
    neutral range: open = previous close, high/low = span of the two closes.
3.  Roll-gap stripping: Yahoo's ``=F`` series is an unadjusted chain of front
    contracts, so every roll prints a fake overnight gap (contango/backwardation;
    NG=F jumped -69% on 2026-01-29). Inside each underlying's known roll window
    the largest overnight gap is treated as the roll if it is > 3x the trailing
    median gap, and earlier history is ratio back-adjusted by it.
4.  INR conversion: open uses the previous USD/INR close (known before the open),
    close uses the same-day USD/INR close.
5.  Units: USD/oz -> INR per gram (gold) or per kg (silver); crude per barrel and
    natural gas per mmBtu are already in exchange units.
6.  Bullion carries Indian customs duty (approximate schedule below).
7.  Carry: MCX futures earn the INR spot return minus INR carry, while the
    adjusted COMEX/NYMEX chain earns minus USD carry. The rate differential
    (default 3%/yr) is deducted as a deterministic drift.

Output columns (INR per base unit): open, high, low, close (adjusted, used for
signals, stops and P&L), raw_close (unadjusted level used for sizing, margin and
costs), scale (= raw_close / close), close_only, usd_close, fx.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from config.contracts import Underlying

log = logging.getLogger(__name__)

# Approximate effective customs duty on gold and silver imports into India
# (basic customs duty + AIDC + social welfare surcharge). Effective dates are
# Union Budget / notification dates. Verify before relying on exact levels.
IMPORT_DUTY_SCHEDULE = [
    ("2000-01-01", 0.020),
    ("2012-03-17", 0.040),
    ("2013-01-21", 0.060),
    ("2013-06-05", 0.080),
    ("2013-08-13", 0.100),
    ("2019-07-05", 0.125),
    ("2021-02-02", 0.1075),
    ("2022-07-01", 0.1545),
    ("2024-07-23", 0.060),
]


def clean_fx(fx: pd.Series, spike: float = 0.025, passes: int = 5) -> tuple[pd.Series, int]:
    """Remove one-day spikes (moves > ``spike`` that fully reverse the next day)."""
    s = fx.astype(float).copy()
    s[s <= 0] = np.nan
    s = s.ffill()
    removed = 0
    for _ in range(passes):
        lr = np.log(s)
        up, dn = lr - lr.shift(1), lr - lr.shift(-1)
        bad = (up.abs() > spike) & (dn.abs() > spike) & (np.sign(up) == np.sign(dn))
        if not bad.any():
            break
        removed += int(bad.sum())
        s[bad] = np.nan
        s = s.ffill()
    return s, removed


def clean_ohlc(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Steps 1-2: drop invalid bars, repair OHLC, give close-only bars a neutral range."""
    d = df[["open", "high", "low", "close"]].astype(float).copy()
    stats = {}
    valid = (d > 0).all(axis=1) & d.notna().all(axis=1)
    stats["dropped_nonpositive"] = int((~valid).sum())
    d = d[valid]
    d["high"] = d[["open", "high", "low", "close"]].max(axis=1)
    d["low"] = d[["open", "high", "low", "close"]].min(axis=1)
    prev = d["close"].shift(1)
    co = (d["high"] == d["low"]) & prev.notna()
    stats["close_only_bars"] = int(co.sum())
    d.loc[co, "open"] = prev[co]
    d.loc[co, "high"] = np.maximum(prev[co], d.loc[co, "close"])
    d.loc[co, "low"] = np.minimum(prev[co], d.loc[co, "close"])
    d["close_only"] = co
    return d, stats


def _in_roll_window(idx: pd.DatetimeIndex, und: Underlying) -> pd.Series:
    """Label each date with the roll event (year*12+month) whose window contains it, or -1."""
    d1, d2 = und.roll_window
    day, month, year = idx.day, idx.month, idx.year
    ev = np.full(len(idx), -1, dtype=np.int64)
    if d2 >= d1:   # window inside the roll month
        m = (day >= d1) & (day <= d2)
        ev[m] = year[m] * 12 + month[m]
    else:          # window wraps: d1.. of previous month, ..d2 of roll month
        late = day >= d1
        early = day <= d2
        nxt = year * 12 + month + 1          # roll month for late days
        ev[late] = nxt[late]
        ev[early] = (year * 12 + month)[early]
    roll_month = ((ev - 1) % 12) + 1
    ev[(ev >= 0) & ~np.isin(roll_month, und.roll_months)] = -1
    return pd.Series(ev, index=idx)


def detect_roll_gaps(d: pd.DataFrame, und: Underlying, k: float = 3.0,
                     min_gap: float = 0.004) -> pd.Series:
    """Log roll gap on each detected roll day (0 elsewhere)."""
    gap = np.log(d["open"] / d["close"].shift(1))
    med = gap.abs().rolling(60, min_periods=20).median().shift(1)
    ev = _in_roll_window(d.index, und)
    out = pd.Series(0.0, index=d.index)
    cand = gap.where((ev >= 0) & ~d["close_only"])
    for key, g in cand.groupby(ev):
        if key < 0 or g.isna().all():
            continue
        t = g.abs().idxmax()
        thr = max(k * (med.get(t) if pd.notna(med.get(t)) else 0.0), min_gap)
        if abs(g[t]) > thr:
            out[t] = g[t]
    return out


def duty_factor(idx: pd.DatetimeIndex) -> pd.Series:
    sched = pd.Series([v for _, v in IMPORT_DUTY_SCHEDULE],
                      index=pd.to_datetime([d for d, _ in IMPORT_DUTY_SCHEDULE]))
    return 1.0 + sched.reindex(sched.index.union(idx)).ffill().reindex(idx)


def build_underlying(usd: pd.DataFrame, fx_close: pd.Series, und: Underlying, *,
                     apply_duty: bool = True, roll_adjust: bool = True,
                     carry_drift_annual: float = 0.03) -> tuple[pd.DataFrame, dict]:
    """Synthetic MCX series for ``und`` in INR per base unit (see module doc)."""
    d, stats = clean_ohlc(usd)

    # 3. roll gaps -> cumulative ratio back-adjustment (applied to bars BEFORE the roll)
    if roll_adjust:
        rg = detect_roll_gaps(d, und)
        stats["roll_gaps_removed"] = int((rg != 0).sum())
        stats["roll_gap_sum_log"] = round(float(rg.sum()), 4)
        log_adj = rg[::-1].cumsum()[::-1].shift(-1).fillna(0.0)
    else:
        log_adj = pd.Series(0.0, index=d.index)

    # 4. FX as of each bar
    fx = fx_close.reindex(fx_close.index.union(d.index)).ffill().reindex(d.index)
    fx_prev = fx.shift(1).fillna(fx)
    unit = und.usd_to_base
    duty = duty_factor(d.index) if (apply_duty and und.import_duty) else pd.Series(1.0, index=d.index)

    raw = pd.DataFrame(index=d.index)
    raw["open"] = d["open"] * fx_prev * unit * duty
    raw["close"] = d["close"] * fx * unit * duty
    raw["high"] = d["high"] * np.maximum(fx_prev, fx) * unit * duty
    raw["low"] = d["low"] * np.minimum(fx_prev, fx) * unit * duty

    # 7. carry drift, anchored at the last bar (recent levels stay real)
    years_to_end = (d.index[-1] - d.index).days / 365.25
    log_carry = carry_drift_annual * np.asarray(years_to_end)

    factor = np.exp(log_adj.values + log_carry)       # adjusted = raw * factor
    out = raw[["open", "high", "low", "close"]].mul(factor, axis=0)
    out["raw_close"] = raw["close"]
    out["scale"] = 1.0 / factor
    out["close_only"] = d["close_only"].values
    out["usd_close"] = d["close"]
    out["fx"] = fx
    out = out.dropna(subset=["open", "high", "low", "close"])
    stats["bars"] = len(out)
    return out, stats
