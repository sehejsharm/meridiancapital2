"""Intraday (5-minute, flat by the session end) strategy families for MCX.

Each family maps one underlying's ``DayGrid`` to at most one candidate trade per
session (``backtest.intraday.simulate``). Every signal uses bars that closed
before the entry bar, or a stop level fixed before it; levels that need history
(ATR, the previous session's high/low) use earlier sessions only.

Grids were fixed before any intraday backtest was run (see RESEARCH_LOG.md, round 8).
Fixed structural constants, not tuned: square off 15 minutes before the MCX close,
no entries in the last 30 minutes before that, ATR = mean session range of the
previous 14 sessions. ``inf`` as a target means "no target, hold to the time exit";
it sits at the end of its grid so neighbours stay ordered.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from backtest.intraday import N_SLOTS, DayGrid, _nanreduce, first_breakout, simulate, window
from strategies.base import Strategy

INF = math.inf


def _tgt(level, side, dist, r):
    return np.full_like(level, np.nan) if not math.isfinite(r) else level + side * r * dist


@dataclass
class IntradayStrategy(Strategy):
    def trades(self, g: DayGrid) -> pd.DataFrame:
        raise NotImplementedError

    def signals(self, bars):            # daily-engine interface: not used for intraday families
        raise NotImplementedError("intraday strategy: use trades(DayGrid)")


@dataclass
class OpeningRangeBreakout(IntradayStrategy):
    """Breakout of the first ``or_min`` minutes after an anchor bar."""

    name: str = "I1_orb_mcx_open"
    anchor: str = "mcx"     # "mcx" = 09:00 IST, "us" = 08:30 New York
    params: dict = field(default_factory=lambda: {"or_min": 30, "stop_frac": 1.0, "target_r": INF})
    grid: dict = field(default_factory=lambda: {"or_min": [15, 30, 60], "stop_frac": [0.5, 1.0],
                                                "target_r": [1.5, 3.0, INF]})

    def trades(self, g):
        p = self.params
        k = p["or_min"] // 5
        a = np.zeros(g.n_days, dtype=int) if self.anchor == "mcx" else g.us_slot
        rw = window(g, a, a + k - 1) & g.real
        hi = _nanreduce(np.nanmax, np.where(rw, g.H, np.nan))
        lo = _nanreduce(np.nanmin, np.where(rw, g.L, np.nan))
        width = hi - lo
        ok = np.isfinite(width) & (width > 0) & np.isfinite(g.atr) & (rw.sum(axis=1) >= max(1, k // 2))
        hi, lo = np.where(ok, hi, np.nan), np.where(ok, lo, np.nan)
        side, e_slot, e_px = first_breakout(g, hi, lo, a + k, g.cutoff_slot)
        trig = np.where(side > 0, hi, lo)
        dist = p["stop_frac"] * width
        stop = trig - side * dist
        return simulate(g, side, e_slot, e_px, stop, _tgt(trig, side, dist, p["target_r"]), stop_entry=True)

    def rules(self):
        p = self.params
        where = "09:00 IST (MCX open)" if self.anchor == "mcx" else "08:30 New York (18:00/19:00 IST)"
        tgt = "none" if not math.isfinite(p["target_r"]) else f"{p['target_r']} x initial risk"
        return (f"Range = high/low of the first {p['or_min']} min after {where}. Buy-stop at the range high, "
                f"sell-stop at the range low (first touch wins, one trade a day). Stop {p['stop_frac']} x range "
                f"from the trigger; target {tgt}; flat 15 min before the MCX close.")


@dataclass
class USOpeningRangeBreakout(OpeningRangeBreakout):
    name: str = "I2_orb_us_open"
    anchor: str = "us"


@dataclass
class PriorDayBreakout(IntradayStrategy):
    """Break of the previous session's high/low by ``buf`` x ATR."""

    name: str = "I3_prior_day_breakout"
    params: dict = field(default_factory=lambda: {"buf": 0.1, "stop_atr": 0.5})
    grid: dict = field(default_factory=lambda: {"buf": [0.0, 0.1, 0.25], "stop_atr": [0.25, 0.5, 1.0]})

    def trades(self, g):
        p = self.params
        hi = g.prev_high + p["buf"] * g.atr
        lo = g.prev_low - p["buf"] * g.atr
        side, e_slot, e_px = first_breakout(g, hi, lo, 0, g.cutoff_slot)
        trig = np.where(side > 0, hi, lo)
        stop = trig - side * p["stop_atr"] * g.atr
        return simulate(g, side, e_slot, e_px, stop, stop_entry=True)

    def rules(self):
        p = self.params
        return (f"Buy-stop at the previous session high + {p['buf']} x ATR, sell-stop at the previous low - "
                f"{p['buf']} x ATR (gap opens fill at the open). Stop {p['stop_atr']} x ATR from the trigger; "
                "flat 15 min before the MCX close.")


@dataclass
class IntradayMomentum(IntradayStrategy):
    """Trade in the direction of the move from the MCX open to a decision time."""

    name: str = "I4_intraday_momentum"
    params: dict = field(default_factory=lambda: {"t_dec_h": 7.0, "thr_atr": 0.25, "stop_atr": 0.5})
    grid: dict = field(default_factory=lambda: {"t_dec_h": [4.0, 7.0, 10.0], "thr_atr": [0.0, 0.25, 0.5],
                                                "stop_atr": [0.5, 1.0]})

    def trades(self, g):
        p = self.params
        t = int(round(p["t_dec_h"] * 60 / 5))
        r = g.rows()
        move = (g.C[r, t - 1] - g.sess_open) / g.atr
        with np.errstate(invalid="ignore"):
            side = np.where(move >= p["thr_atr"], 1, np.where(move <= -p["thr_atr"], -1, 0))
            side = np.where(np.isfinite(move) & (move != 0), side, 0)
        e_px = g.O[r, t]
        stop = e_px - side * p["stop_atr"] * g.atr
        return simulate(g, side, np.full(g.n_days, t), e_px, stop)

    def rules(self):
        p = self.params
        hh = 9 + p["t_dec_h"]
        return (f"At {int(hh):02d}:{int(round((hh % 1) * 60)):02d} IST, if price has moved >= {p['thr_atr']} x ATR "
                f"from the 09:00 open, enter in that direction at the next bar's open. Stop {p['stop_atr']} x ATR; "
                "flat 15 min before the MCX close.")


@dataclass
class VWAPFade(IntradayStrategy):
    """Fade a stretch of ``k_dev`` x ATR away from the session VWAP back towards it."""

    name: str = "I5_vwap_fade"
    params: dict = field(default_factory=lambda: {"k_dev": 0.75, "stop_atr": 0.5, "start_h": 1.0})
    grid: dict = field(default_factory=lambda: {"k_dev": [0.5, 0.75, 1.0], "stop_atr": [0.25, 0.5],
                                                "start_h": [1.0, 5.0, 9.5]})

    def trades(self, g):
        p = self.params
        tp = (g.H + g.L + g.C) / 3
        w = np.where(g.real, np.maximum(g.V, 1.0), 0.0)        # tick volume; 1 when a bar reports none
        pv = np.nancumsum(np.where(g.real, tp * w, 0.0), axis=1)
        vv = np.cumsum(w, axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            vwap = pv / vv
            dev = (g.C - vwap) / g.atr[:, None]
        s0 = int(round(p["start_h"] * 60 / 5))
        sig = window(g, s0, g.cutoff_slot - 1) & g.real & (np.abs(dev) >= p["k_dev"])
        j = np.where(sig.any(axis=1), sig.argmax(axis=1), N_SLOTS)
        r = g.rows()
        jc = np.minimum(j, N_SLOTS - 2)
        side = np.where(j < N_SLOTS, -np.sign(np.nan_to_num(dev[r, jc])).astype(int), 0)
        e_slot = jc + 1
        e_px = g.O[r, e_slot]
        target = vwap[r, jc]
        with np.errstate(invalid="ignore"):
            side = np.where((target - e_px) * side > 0, side, 0)       # skip if the entry is already past VWAP
        stop = e_px - side * p["stop_atr"] * g.atr
        return simulate(g, side, e_slot, e_px, stop, target)

    def rules(self):
        p = self.params
        hh = 9 + p["start_h"]
        return (f"From {int(hh):02d}:{int(round((hh % 1) * 60)):02d} IST, the first bar closing >= {p['k_dev']} x ATR "
                f"from the session VWAP is faded at the next open; target = that VWAP, stop {p['stop_atr']} x ATR; "
                "flat 15 min before the MCX close.")


@dataclass
class SessionDrift(IntradayStrategy):
    """Hold one time-of-day window in one direction (tests for intraday seasonality)."""

    name: str = "I6_session_drift"
    params: dict = field(default_factory=lambda: {"window": 2, "side": 1, "stop_atr": 1.0})
    grid: dict = field(default_factory=lambda: {"window": [0, 1, 2], "side": [-1, 1], "stop_atr": [0.5, 1.0, 2.0]})

    def trades(self, g):
        p = self.params
        n = g.n_days
        london = np.full(n, 48)                      # 13:00 IST
        if p["window"] == 0:
            a, b = np.zeros(n, dtype=int), london - 1
        elif p["window"] == 1:
            a, b = london, g.us_slot - 1
        else:
            a, b = g.us_slot, g.flat_slot
        r = g.rows()
        e_px = g.O[r, a]
        side = np.where(g.real[r, a] | g.real[r, np.minimum(a + 1, N_SLOTS - 1)], p["side"], 0)
        stop = e_px - side * p["stop_atr"] * g.atr
        return simulate(g, side, a, e_px, stop, x_slot=b)

    def rules(self):
        p = self.params
        win = {0: "09:00-13:00 IST", 1: "13:00 IST to 08:30 New York", 2: "08:30 New York to the square-off"}[p["window"]]
        return f"{'Long' if p['side'] > 0 else 'Short'} over {win}, market in and out, stop {p['stop_atr']} x ATR."


INTRADAY_REGISTRY = {
    "I1_orb_mcx_open": OpeningRangeBreakout,
    "I2_orb_us_open": USOpeningRangeBreakout,
    "I3_prior_day_breakout": PriorDayBreakout,
    "I4_intraday_momentum": IntradayMomentum,
    "I5_vwap_fade": VWAPFade,
    "I6_session_drift": SessionDrift,
}


def get_intraday(name: str, **params) -> IntradayStrategy:
    s = INTRADAY_REGISTRY[name]()
    return s.with_params(**params) if params else s
