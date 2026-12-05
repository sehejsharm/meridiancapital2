"""Strategy B - Bollinger-inside-Keltner squeeze, then volatility-expansion breakout."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy

SQUEEZE_LOOKBACK = 5   # a squeeze must have been on within the last 5 bars (fixed)


@dataclass
class SqueezeBreakout(Strategy):
    name: str = "B_squeeze_breakout"
    params: dict = field(default_factory=lambda: {"length": 20, "bb_k": 2.0, "kc_k": 1.5, "stop_atr": 2.0})
    grid: dict = field(default_factory=lambda: {
        "length": [15, 20, 30], "kc_k": [1.25, 1.5, 2.0], "stop_atr": [2.0, 3.0]})

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        n = int(p["length"])
        c = bars["close"]
        bl, mid, bu = I.bollinger(c, n, p["bb_k"])
        kl, _, ku = I.keltner(bars, n, p["kc_k"])
        sq = ((bu < ku) & (bl > kl)).astype(float)
        recent = sq.rolling(SQUEEZE_LOOKBACK, min_periods=1).max().shift(1) > 0
        a = I.atr(bars, 20)
        entry = np.where(recent & (c > bu), 1, np.where(recent & (c < bl), -1, 0))
        return pd.DataFrame({
            "entry": entry,
            "exit_long": c < mid,
            "exit_short": c > mid,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": p["stop_atr"] * a,
            "atr": a, "bb_up": bu, "bb_lo": bl, "squeeze": sq,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"Squeeze = BB({p['length']},{p['bb_k']}) inside Keltner({p['length']},{p['kc_k']} ATR) on any of "
                f"the last {SQUEEZE_LOOKBACK} bars. LONG on close above upper BB after a squeeze; SHORT mirror. "
                f"Stop and chandelier trail {p['stop_atr']} x ATR(20); exit on close back through the "
                f"{p['length']}-day mid-band.")
