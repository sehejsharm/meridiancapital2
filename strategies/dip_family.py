"""Round-3 candidates: higher-frequency long-only dip buying on gold.

Motivation (diagnosis of rounds 1-2): only gold fits the risk cap, and at
today's prices only 1-2 g GOLDPETAL lots fit, so each trade carries ~INR 55 of
charges plus slippage (~0.3% of notional). The Bollinger-dip rule (E) kept a
gross edge out of sample but traded only ~6 times a year. These rules aim for
more entries from the same "buy weakness inside an uptrend" effect.

H - Dip union: buy if the close is below the lower Bollinger band OR RSI(3) is
    below a threshold, inside an EMA50 > EMA200 uptrend; exit at the mid-band.
J - N-day low: buy a close that is the lowest close of the last N days while
    close > EMA200; exit on a close above the previous day's high.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy

DIP_MAX_HOLD = 10


@dataclass
class DipUnionLong(Strategy):
    name: str = "H_dip_union_long"
    params: dict = field(default_factory=lambda: {"length": 10, "bb_k": 1.5, "rsi_entry": 20, "stop_atr": 3.0})
    grid: dict = field(default_factory=lambda: {
        "length": [10, 20], "bb_k": [1.5, 2.0], "rsi_entry": [10, 20, 30], "stop_atr": [2.0, 3.0]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = DIP_MAX_HOLD

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        lo, mid, _ = I.bollinger(c, int(p["length"]), p["bb_k"])
        r = I.rsi(c, 3)
        e50, e200 = I.ema(c, 50), I.ema(c, 200)
        a = I.atr(bars, 20)
        up = (c > e200) & (e50 > e200)
        dip = (c < lo) | (r < p["rsi_entry"])
        return pd.DataFrame({
            "entry": np.where(up & dip, 1, 0),
            "exit_long": c > mid,
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "bb_lo": lo, "bb_mid": mid, "rsi3": r,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Uptrend = close > EMA200 and EMA50 > EMA200. Buy when the close is below the lower "
                f"Bollinger band ({p['length']}, {p['bb_k']} sd) OR RSI(3) < {p['rsi_entry']}. Exit on a close "
                f"above the {p['length']}-day mid-band, after {DIP_MAX_HOLD} days, or at the fixed "
                f"{p['stop_atr']} x ATR(20) stop.")


@dataclass
class NDayLowLong(Strategy):
    name: str = "J_nday_low_long"
    params: dict = field(default_factory=lambda: {"n_low": 5, "stop_atr": 3.0, "max_hold": 10})
    grid: dict = field(default_factory=lambda: {
        "n_low": [3, 5, 7, 10], "stop_atr": [2.0, 3.0], "max_hold": [5, 10]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = int(self.params["max_hold"])

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c, h = bars["close"], bars["high"]
        n = int(p["n_low"])
        is_low = c <= c.rolling(n, min_periods=n).min()
        e200 = I.ema(c, 200)
        a = I.atr(bars, 20)
        up = c > e200
        return pd.DataFrame({
            "entry": np.where(up & is_low, 1, 0),
            "exit_long": c > h.shift(1),
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Buy when the close is the lowest close of the last {p['n_low']} days and above the "
                f"200-day EMA. Exit on a close above the previous day's high, after {p['max_hold']} days, or at "
                f"the fixed {p['stop_atr']} x ATR(20) stop.")


SWING_MAX_HOLD = 15


@dataclass
class DipSwingLong(Strategy):
    """K - N-day-low dip buy that rides the rebound to a new closing high.

    Round-4 diagnosis: rules J/E exit on the first up-close, so a round trip
    captures a small move while paying a fixed ~INR 55 of charges on a 1-2 g
    lot; in-sample, charges took J's PF from 2.80 (gross) to 1.87 (net). K keeps
    J's entry but holds until the close makes a new ``n_exit``-day closing high
    (or 15 days, or the stop), so each round trip captures a larger swing.
    """
    name: str = "K_dip_swing_long"
    params: dict = field(default_factory=lambda: {"n_low": 10, "n_exit": 5, "stop_atr": 2.0})
    grid: dict = field(default_factory=lambda: {
        "n_low": [5, 7, 10], "n_exit": [3, 5, 10], "stop_atr": [2.0, 3.0]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = SWING_MAX_HOLD

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        n = int(p["n_low"])
        is_low = c <= c.rolling(n, min_periods=n).min()
        new_high = c > c.rolling(int(p["n_exit"]), min_periods=int(p["n_exit"])).max().shift(1)
        e200 = I.ema(c, 200)
        a = I.atr(bars, 20)
        up = c > e200
        return pd.DataFrame({
            "entry": np.where(up & is_low, 1, 0),
            "exit_long": new_high,
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Buy at the next open when the close is the lowest close of the last {p['n_low']} "
                f"days and above the 200-day EMA. Exit at the next open after a close above the highest close "
                f"of the prior {p['n_exit']} days, after {SWING_MAX_HOLD} trading days, or intraday at the fixed "
                f"stop {p['stop_atr']} x ATR(20) below entry.")


@dataclass
class DeepDipSwingLong(Strategy):
    """L - union of the two strongest in-sample dip definitions, with K's swing exit.

    Round-5 diagnosis: with a trade floor matching the 60-trade OOS gate, every
    family had to use shallower dips (e.g. 7-day lows) whose edge did not cover
    charges. L keeps DEEP dips but accepts either definition - a close that is
    the lowest of the last ``n_low`` days, or a close below the lower Bollinger
    band (10 days, ``bb_k`` sd) - to raise frequency without diluting depth.
    """
    name: str = "L_deep_dip_swing_long"
    params: dict = field(default_factory=lambda: {"n_low": 10, "bb_k": 1.5, "n_exit": 5, "stop_atr": 2.0})
    grid: dict = field(default_factory=lambda: {
        "n_low": [7, 10, 15], "bb_k": [1.5, 2.0], "n_exit": [3, 5, 10], "stop_atr": [2.0, 3.0]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = SWING_MAX_HOLD

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        n = int(p["n_low"])
        is_low = c <= c.rolling(n, min_periods=n).min()
        lo, _, _ = I.bollinger(c, 10, p["bb_k"])
        new_high = c > c.rolling(int(p["n_exit"]), min_periods=int(p["n_exit"])).max().shift(1)
        e200 = I.ema(c, 200)
        a = I.atr(bars, 20)
        up = c > e200
        return pd.DataFrame({
            "entry": np.where(up & (is_low | (c < lo)), 1, 0),
            "exit_long": new_high,
            "exit_short": False,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "bb_lo": lo, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG ONLY. Buy at the next open when the close is above the 200-day EMA AND either the lowest "
                f"close of the last {p['n_low']} days or below the lower Bollinger band (10, {p['bb_k']} sd). "
                f"Exit at the next open after a close above the highest close of the prior {p['n_exit']} days, "
                f"after {SWING_MAX_HOLD} trading days, or intraday at the fixed stop {p['stop_atr']} x ATR(20).")


@dataclass
class DipSwingLongShort(Strategy):
    """M - K made symmetric: also SHORT a rally to an N-day closing high in a downtrend.

    Round-6 diagnosis: K was the only candidate whose OOS edge survived costs
    (OOS PF 1.92) but it produced 54 OOS trades against the 60-trade gate,
    because it trades gold only and only in uptrends. M adds the exact mirror
    rule for the periods when gold is below its 200-day EMA, with the same three
    parameters and grid, so trade count rises without a new parameter.
    """
    name: str = "M_dip_swing_ls"
    params: dict = field(default_factory=lambda: {"n_low": 10, "n_exit": 5, "stop_atr": 2.0})
    grid: dict = field(default_factory=lambda: {
        "n_low": [5, 7, 10], "n_exit": [3, 5, 10], "stop_atr": [2.0, 3.0]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = SWING_MAX_HOLD

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        n, k = int(p["n_low"]), int(p["n_exit"])
        is_low = c <= c.rolling(n, min_periods=n).min()
        is_high = c >= c.rolling(n, min_periods=n).max()
        new_high = c > c.rolling(k, min_periods=k).max().shift(1)
        new_low = c < c.rolling(k, min_periods=k).min().shift(1)
        e200 = I.ema(c, 200)
        a = I.atr(bars, 20)
        up, down = c > e200, c < e200
        entry = np.where(up & is_low, 1, np.where(down & is_high, -1, 0))
        return pd.DataFrame({
            "entry": entry,
            "exit_long": new_high,
            "exit_short": new_low,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG/SHORT. Buy at the next open when the close is the lowest close of the last {p['n_low']} "
                f"days and above the 200-day EMA; short when it is the highest close of the last {p['n_low']} "
                f"days and below the 200-day EMA. Exit a long after a close above the highest close of the prior "
                f"{p['n_exit']} days (short: below the lowest), after {SWING_MAX_HOLD} trading days, or intraday "
                f"at the fixed stop {p['stop_atr']} x ATR(20) from entry.")
