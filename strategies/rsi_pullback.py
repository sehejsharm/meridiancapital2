"""Strategy B: RSI(2) pullback inside an uptrend (Connors-style mean reversion)."""
from __future__ import annotations

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy


class RSIPullback(Strategy):
    name = "B_rsi2_pullback"
    title = "RSI(2) pullback above 200-SMA + NIFTY regime"
    PARAMS = {"rsi_entry": 10.0, "exit_ma": 5, "stop_atr": 2.5, "max_hold": 10}
    GRID = {"rsi_entry": [5.0, 10.0, 20.0], "exit_ma": [3, 5, 10], "stop_atr": [2.0, 3.0], "max_hold": [5, 10, 15]}
    INT_PARAMS = ("exit_ma", "max_hold")

    def signals(self, p: Panel) -> Signals:
        C = p.C
        r2 = I.rsi(C, 2)
        atr = I.atr(p.H, p.L, C, 14)
        idx = p.index_close.reshape(-1, 1)
        regime = idx > I.sma(idx, 200)
        entry = (C > I.sma(C, 200)) & (r2 < self.p["rsi_entry"]) & regime
        exit_ = C > I.sma(C, self.p["exit_ma"])
        return Signals(entry=entry, score=-r2, stop_dist=self.p["stop_atr"] * atr, exit=exit_,
                       max_hold=self.p["max_hold"])

    def rules(self) -> str:
        q = self.p
        return (f"ENTRY at next open when RSI(2) < {q['rsi_entry']}, the stock closes above its 200-day SMA and NIFTY 50 is "
                f"above its 200-day SMA; most oversold first. EXIT at next open when the close is above the "
                f"{q['exit_ma']}-day SMA or after {q['max_hold']} sessions. STOP: entry - {q['stop_atr']} x ATR(14).")
