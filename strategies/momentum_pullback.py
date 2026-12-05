"""Strategy D: buy short pullbacks in momentum leaders (2-15 day swing)."""
from __future__ import annotations

import numpy as np

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy
from strategies.ranking import cross_rank


class MomentumPullback(Strategy):
    name = "D_momentum_pullback"
    title = "Pullback in momentum leaders (RSI(3) dip, top-decile 126d RS) + NIFTY regime"
    PARAMS = {"leader_rank": 10, "rsi_entry": 30.0, "stop_atr": 2.5, "max_hold": 10}
    GRID = {"leader_rank": [5, 10, 15], "rsi_entry": [20.0, 30.0, 40.0], "stop_atr": [2.0, 3.0], "max_hold": [5, 10, 15]}
    INT_PARAMS = ("leader_rank", "max_hold")

    def signals(self, p: Panel) -> Signals:
        C = p.C
        mom = I.roc(C, 126, skip=5)
        ok = p.tradable & np.isfinite(mom) & (mom > 0) & (C > I.sma(C, 50))
        rank = cross_rank(np.where(ok, mom, np.nan))
        r3 = I.rsi(C, 3)
        atr = I.atr(p.H, p.L, C, 14)
        idx = p.index_close.reshape(-1, 1)
        regime = idx > I.sma(idx, 200)
        entry = (rank <= self.p["leader_rank"]) & (r3 < self.p["rsi_entry"]) & regime
        prior_high5 = I.shift(I.rolling_max(C, 5), 1)
        exit_ = C > prior_high5                      # bounce: close above the previous 5-day closing high
        return Signals(entry=entry, score=-rank, stop_dist=self.p["stop_atr"] * atr, exit=exit_,
                       max_hold=self.p["max_hold"])

    def rules(self) -> str:
        q = self.p
        return (f"Leaders = top {q['leader_rank']} liquid stocks by 126-day return (skip 5 days), above their 50-day SMA. "
                f"ENTRY at next open when a leader's RSI(3) < {q['rsi_entry']} and NIFTY 50 is above its 200-day SMA; "
                f"strongest leader first. EXIT at next open when the close exceeds the prior 5-day closing high or after "
                f"{q['max_hold']} sessions. STOP: entry - {q['stop_atr']} x ATR(14).")
