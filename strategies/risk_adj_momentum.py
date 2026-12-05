"""Strategy C2: volatility-adjusted relative-strength rotation.

Same mechanics as Strategy C, but stocks are ranked by return divided by
volatility over the lookback (the idea behind NSE's NIFTY200 Momentum 30
index): smooth, steady trends rank above erratic spikes, which tend to hit
their stops.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy, rebalance_days
from strategies.ranking import cross_rank


class RiskAdjMomentum(Strategy):
    name = "C2_riskadj_momentum"
    title = "Volatility-adjusted momentum rotation (top-3) + NIFTY regime + ATR stop"
    PARAMS = {"lookback": 126, "rebal_days": 5, "keep_rank": 10, "stop_atr": 3.0}
    GRID = {"lookback": [63, 126, 252], "rebal_days": [5, 10, 21], "keep_rank": [5, 10], "stop_atr": [2.0, 3.0, 4.0]}
    INT_PARAMS = ("lookback", "rebal_days", "keep_rank")

    def signals(self, p: Panel) -> Signals:
        C = p.C
        n = self.p["lookback"]
        ret = I.roc(C, n, skip=5)
        vol = pd.DataFrame(C).pct_change(fill_method=None).rolling(n, min_periods=int(n * 0.8)).std().to_numpy() * np.sqrt(252)
        score = ret / vol
        atr = I.atr(p.H, p.L, C, 20)
        idx = p.index_close.reshape(-1, 1)
        regime = idx > I.sma(idx, 200)
        ok = p.tradable & (C > I.sma(C, 200)) & np.isfinite(score) & (ret > 0)
        rank = cross_rank(np.where(ok, score, np.nan))
        T = len(p.dates)
        rebalance = rebalance_days(p.dates, self.p["rebal_days"], self.phase)
        entry = (rank <= 3) & regime & rebalance.reshape(-1, 1)
        keep = (rank <= self.p["keep_rank"]) & regime
        return Signals(entry=entry, score=-rank, stop_dist=self.p["stop_atr"] * atr, rebalance=rebalance, keep=keep)

    def rules(self) -> str:
        q = self.p
        return (f"Every {q['rebal_days']} sessions rank the liquid universe by {q['lookback']}-day return (skipping the "
                f"latest 5 days) divided by annualised volatility over the same window; only names above their "
                f"200-day SMA with positive return. BUY the top 3 at next open when NIFTY 50 is above its 200-day SMA. "
                f"On each rotation day SELL holdings outside the top {q['keep_rank']} or when NIFTY is below its "
                f"200-day SMA. STOP: entry - {q['stop_atr']} x ATR(20).")
