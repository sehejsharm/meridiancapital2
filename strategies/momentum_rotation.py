"""Strategy C: relative-strength rotation across the most liquid NSE stocks."""
from __future__ import annotations

import numpy as np

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy, rebalance_days
from strategies.ranking import cross_rank


class MomentumRotation(Strategy):
    name = "C_momentum_rotation"
    title = "Relative-strength rotation (top-3) + NIFTY regime + ATR stop"
    PARAMS = {"lookback": 126, "rebal_days": 10, "keep_rank": 8, "stop_atr": 3.0}
    GRID = {"lookback": [63, 126, 252], "rebal_days": [5, 10, 21], "keep_rank": [5, 10], "stop_atr": [2.0, 3.0, 4.0]}
    INT_PARAMS = ("lookback", "rebal_days", "keep_rank")

    def signals(self, p: Panel) -> Signals:
        C = p.C
        T = len(p.dates)
        mom = I.roc(C, self.p["lookback"], skip=5)          # skip the last week (short-term reversal)
        atr = I.atr(p.H, p.L, C, 20)
        idx = p.index_close.reshape(-1, 1)
        regime = (idx > I.sma(idx, 200))[:, 0]
        ok = p.tradable & (C > I.sma(C, 200)) & np.isfinite(mom) & (mom > 0)
        score = np.where(ok, mom, np.nan)
        rank = cross_rank(score)                            # cross-sectional rank at each close (1 = best)
        rebalance = rebalance_days(p.dates, self.p["rebal_days"], self.phase)
        entry = (rank <= 3) & regime.reshape(-1, 1) & rebalance.reshape(-1, 1)
        keep = (rank <= self.p["keep_rank"]) & regime.reshape(-1, 1)
        return Signals(entry=entry, score=-rank, stop_dist=self.p["stop_atr"] * atr, rebalance=rebalance, keep=keep)

    def rules(self) -> str:
        q = self.p
        return (f"Every {q['rebal_days']} sessions rank the liquid universe by {q['lookback']}-day return (skipping the "
                f"latest 5 days), only names above their 200-day SMA with positive momentum. BUY the top 3 at next open "
                f"when NIFTY 50 is above its 200-day SMA. On each rotation day SELL holdings that fall out of the top "
                f"{q['keep_rank']} or when NIFTY is below its 200-day SMA. STOP: entry - {q['stop_atr']} x ATR(20).")
