"""Strategy A - Donchian channel breakout, ADX trend filter, ATR chandelier stop."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy


@dataclass
class DonchianADX(Strategy):
    name: str = "A_donchian_adx"
    params: dict = field(default_factory=lambda: {"n_entry": 40, "adx_min": 20, "stop_atr": 3.0})
    grid: dict = field(default_factory=lambda: {
        "n_entry": [20, 40, 55], "adx_min": [15, 20, 25], "stop_atr": [2.0, 3.0, 4.0]})

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        p = self.params
        n_exit = max(int(p["n_entry"]) // 2, 5)
        a = I.atr(bars, 20)
        x = I.adx(bars, 14)
        hi, lo = I.donchian_high(bars, int(p["n_entry"])), I.donchian_low(bars, int(p["n_entry"]))
        xhi, xlo = I.donchian_high(bars, n_exit), I.donchian_low(bars, n_exit)
        c = bars["close"]
        trend = x > p["adx_min"]
        entry = np.where((c > hi) & trend, 1, np.where((c < lo) & trend, -1, 0))
        return pd.DataFrame({
            "entry": entry,
            "exit_long": c < xlo,
            "exit_short": c > xhi,
            "stop_dist": p["stop_atr"] * a,
            "trail_dist": p["stop_atr"] * a,
            "atr": a, "adx": x, "chan_hi": hi, "chan_lo": lo,
        }, index=bars.index)

    def rules(self) -> str:
        p = self.params
        return (f"LONG when close > highest high of prior {p['n_entry']} days AND ADX(14) > {p['adx_min']}; "
                f"SHORT mirror. Initial stop and chandelier trail {p['stop_atr']} x ATR(20). "
                f"Exit long on close < lowest low of prior {max(p['n_entry'] // 2, 5)} days (short mirror).")
