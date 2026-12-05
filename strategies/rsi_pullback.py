"""Strategy C - short-term RSI pullback in the direction of the 50/200-EMA trend."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy

RSI_LEN = 3
RSI_EXIT = 70


@dataclass
class RSIPullback(Strategy):
    name: str = "C_rsi_pullback"
    params: dict = field(default_factory=lambda: {"rsi_entry": 20, "stop_atr": 3.0, "max_hold": 10})
    grid: dict = field(default_factory=lambda: {
        "rsi_entry": [10, 20, 30], "stop_atr": [2.0, 3.0], "max_hold": [5, 10, 15]})

    def __post_init__(self):
        super().__post_init__()
        self.max_hold = int(self.params["max_hold"])

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        c = bars["close"]
        e50, e200 = I.ema(c, 50), I.ema(c, 200)
        r = I.rsi(c, RSI_LEN)
        a = I.atr(bars, 20)
        up = (c > e200) & (e50 > e200)
        dn = (c < e200) & (e50 < e200)
        entry = np.where(up & (r < p["rsi_entry"]), 1, np.where(dn & (r > 100 - p["rsi_entry"]), -1, 0))
        return pd.DataFrame({
            "entry": entry,
            "exit_long": r > RSI_EXIT,
            "exit_short": r < 100 - RSI_EXIT,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": np.nan,
            "atr": a, "rsi": r, "ema50": e50, "ema200": e200,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"Uptrend = close > EMA200 and EMA50 > EMA200. LONG when RSI({RSI_LEN}) < {p['rsi_entry']} in an "
                f"uptrend; SHORT mirror (RSI > {100 - p['rsi_entry']} in a downtrend). Exit when RSI({RSI_LEN}) "
                f"> {RSI_EXIT} (short: < {100 - RSI_EXIT}), after {p['max_hold']} days, or at the fixed "
                f"{p['stop_atr']} x ATR(20) stop.")
