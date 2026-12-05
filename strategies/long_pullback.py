"""Strategies D and E - long-only dip buying inside an established uptrend.

Diagnosis that motivated them (in-sample 2010-2020 only): on INR bullion the
short side of every tested rule lost money (RSI pullback short PF ~0.3) while
the long side of the RSI pullback made money (PF ~2). INR-priced gold has a
structural upward drift (rupee depreciation of ~3-4%/yr on top of the metal),
so shorts fight the drift. Both strategies below only buy, and only when the
long-term trend is up. Short signals are never generated (a fixed design
choice, not a tuned parameter).

D - RSI(3) pullback, long-only (same entry/exit machinery as C).
E - Bollinger lower-band dip, long-only: buy a close below the lower band while
    the 200-day trend is up; take profit at the middle band.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy

RSI_LEN = 3
RSI_EXIT = 70


def _uptrend(c: pd.Series) -> pd.Series:
    e50, e200 = I.ema(c, 50), I.ema(c, 200)
    return (c > e200) & (e50 > e200)


@dataclass
class RSIPullbackLong(Strategy):
    name: str = "D_rsi_pullback_long"
    params: dict = field(default_factory=lambda: {"rsi_entry": 20, "stop_atr": 2.0, "max_hold": 10})
    grid: dict = field(default_factory=lambda: {
        "rsi_entry": [10, 20, 30], "stop_atr": [2.0, 3.0], "max_hold": [5, 10, 15]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = int(self.params["max_hold"])

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        r = I.rsi(c, RSI_LEN)
        a = I.atr(bars, 20)
        up = _uptrend(c)
        return pd.DataFrame({
            "entry": np.where(up & (r < p["rsi_entry"]), 1, 0),
            "exit_long": r > RSI_EXIT,
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "rsi": r, "uptrend": up,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Uptrend = close > EMA200 and EMA50 > EMA200. Buy when RSI({RSI_LEN}) < "
                f"{p['rsi_entry']} in an uptrend. Exit when RSI({RSI_LEN}) > {RSI_EXIT}, after "
                f"{p['max_hold']} days, or at the fixed {p['stop_atr']} x ATR(20) stop.")


@dataclass
class BollingerDipLong(Strategy):
    name: str = "E_bollinger_dip_long"
    params: dict = field(default_factory=lambda: {"length": 20, "bb_k": 2.0, "stop_atr": 2.0, "max_hold": 10})
    grid: dict = field(default_factory=lambda: {
        "length": [10, 20, 30], "bb_k": [1.5, 2.0], "stop_atr": [2.0, 3.0], "max_hold": [10, 20]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = int(self.params["max_hold"])

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        lo, mid, _ = I.bollinger(c, int(p["length"]), p["bb_k"])
        a = I.atr(bars, 20)
        up = _uptrend(c)
        return pd.DataFrame({
            "entry": np.where(up & (c < lo), 1, 0),
            "exit_long": c > mid,
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "bb_lo": lo, "bb_mid": mid, "uptrend": up,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Uptrend = close > EMA200 and EMA50 > EMA200. Buy when the close is below the "
                f"lower Bollinger band ({p['length']}, {p['bb_k']} sd) in an uptrend. Exit on a close above "
                f"the {p['length']}-day mid-band, after {p['max_hold']} days, or at the fixed "
                f"{p['stop_atr']} x ATR(20) stop.")
