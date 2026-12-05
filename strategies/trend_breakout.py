"""Strategy A: N-day closing-high breakout with a NIFTY regime filter and an ATR trailing stop."""
from __future__ import annotations

import numpy as np

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy


class TrendBreakout(Strategy):
    name = "A_trend_breakout"
    title = "Trend breakout (N-day high) + NIFTY regime + ATR trail"
    PARAMS = {"breakout": 50, "stop_atr": 2.0, "trail_atr": 3.0, "regime_ma": 200}
    GRID = {"breakout": [20, 50, 100], "stop_atr": [1.5, 2.0, 3.0], "trail_atr": [2.0, 3.0, 4.0], "regime_ma": [100, 200]}
    INT_PARAMS = ("breakout", "regime_ma")

    def signals(self, p: Panel) -> Signals:
        n, ma = self.p["breakout"], self.p["regime_ma"]
        C = p.C
        prior_high = I.shift(I.rolling_max(C, n), 1)
        atr = I.atr(p.H, p.L, C, 20)
        idx = p.index_close
        regime = (idx > I.ema(idx.reshape(-1, 1), ma)[:, 0]).reshape(-1, 1)
        stock_trend = C > I.sma(C, ma)
        entry = (C > prior_high) & stock_trend & regime
        score = I.roc(C, 126)
        return Signals(entry=entry, score=score, stop_dist=self.p["stop_atr"] * atr,
                       trail_dist=self.p["trail_atr"] * atr)

    def rules(self) -> str:
        q = self.p
        return (f"ENTRY at next open when the close makes a new {q['breakout']}-day closing high, the stock is above its "
                f"{q['regime_ma']}-day SMA and NIFTY 50 is above its {q['regime_ma']}-day EMA; ties ranked by 126-day "
                f"return. STOP: entry - {q['stop_atr']} x ATR(20). TRAIL: highest close since entry - "
                f"{q['trail_atr']} x ATR(20), ratchets up only. No profit target, no time stop.")
