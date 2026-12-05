"""Round-2 candidates (higher trade frequency, long-only, trend-aligned).

Motivation: strategy E had a positive edge in both segments but only ~6 trades a
year, because gold is the only market whose 1-lot stop risk fits the cap. These
variants trade more often without adding parameters.

F - Bollinger dip, long-only, with a single-condition trend filter
    (close > EMA200 instead of close > EMA200 AND EMA50 > EMA200).
G - Internal-bar-strength (IBS) reversion, long-only: buy a close in the bottom
    of the day's range while above the 200-day EMA; sell on a close above the
    previous day's high. IBS = (close - low) / (high - low).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy


@dataclass
class BollingerDipLongV2(Strategy):
    name: str = "F_bollinger_dip_long_v2"
    params: dict = field(default_factory=lambda: {"length": 10, "bb_k": 1.5, "stop_atr": 2.0, "max_hold": 10})
    grid: dict = field(default_factory=lambda: {
        "length": [10, 20, 30], "bb_k": [1.0, 1.5, 2.0], "stop_atr": [2.0, 3.0], "max_hold": [10, 20]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = int(self.params["max_hold"])

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        lo, mid, _ = I.bollinger(c, int(p["length"]), p["bb_k"])
        e200 = I.ema(c, 200)
        a = I.atr(bars, 20)
        up = c > e200
        return pd.DataFrame({
            "entry": np.where(up & (c < lo), 1, 0),
            "exit_long": c > mid,
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "bb_lo": lo, "bb_mid": mid, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Buy at the next open when the close is below the lower Bollinger band "
                f"({p['length']}, {p['bb_k']} sd) and above the 200-day EMA. Exit at the next open after a "
                f"close above the {p['length']}-day mid-band, after {p['max_hold']} trading days, or intraday at "
                f"the fixed stop {p['stop_atr']} x ATR(20) below entry.")


@dataclass
class IBSReversionLong(Strategy):
    name: str = "G_ibs_reversion_long"
    params: dict = field(default_factory=lambda: {"ibs_entry": 0.2, "stop_atr": 2.0, "max_hold": 5})
    grid: dict = field(default_factory=lambda: {
        "ibs_entry": [0.1, 0.2, 0.3], "stop_atr": [2.0, 3.0], "max_hold": [3, 5, 10]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = int(self.params["max_hold"])

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c, h, l = bars["close"], bars["high"], bars["low"]
        rng = (h - l).replace(0, np.nan)
        ibs = (c - l) / rng
        e200 = I.ema(c, 200)
        a = I.atr(bars, 20)
        up = c > e200
        return pd.DataFrame({
            "entry": np.where(up & (ibs < p["ibs_entry"]), 1, 0),
            "exit_long": c > h.shift(1),
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "ibs": ibs, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Buy when IBS < {p['ibs_entry']} (close in the bottom of the day's range) and "
                f"close > EMA200. Exit on a close above the previous day's high, after {p['max_hold']} days, "
                f"or at the fixed {p['stop_atr']} x ATR(20) stop.")
