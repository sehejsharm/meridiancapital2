"""Strategy C3: relative-strength rotation checked every session (no rebalance calendar).

Round-3 refinement of Strategy C.  C trades only on rotation days, and with
three holdings the result depended heavily on *which* days those were
(in-sample PF 0.92-1.56 across the ten possible 10-day phases).  C3 removes
the calendar: the ranking is read at every close, a free slot is filled by the
best-ranked name not held, and a holding is sold as soon as it drops out of
the top ``keep_rank`` (the buffer that keeps turnover low), loses its 200-day
trend, or NIFTY 50 falls below its 200-day average.  Three tunable parameters.
"""
from __future__ import annotations

import numpy as np

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy
from strategies.ranking import cross_rank


class DailyMomentum(Strategy):
    name = "C3_daily_momentum"
    title = "Relative-strength rotation checked daily (top-3, rank buffer) + NIFTY regime + ATR stop"
    PARAMS = {"lookback": 126, "keep_rank": 10, "stop_atr": 3.0}
    GRID = {"lookback": [63, 126, 252], "keep_rank": [5, 10, 15], "stop_atr": [2.0, 3.0, 4.0]}
    INT_PARAMS = ("lookback", "keep_rank")
    ENTRY_RANK = 3            # fixed: buy only names ranked in the top 3

    def signals(self, p: Panel) -> Signals:
        C = p.C
        mom = I.roc(C, self.p["lookback"], skip=5)          # skip the latest week (short-term reversal)
        sma200 = I.sma(C, 200)
        atr = I.atr(p.H, p.L, C, 20)
        idx = p.index_close.reshape(-1, 1)
        regime = idx > I.sma(idx, 200)
        ok = p.tradable & (C > sma200) & np.isfinite(mom) & (mom > 0)
        rank = cross_rank(np.where(ok, mom, np.nan))
        entry = (rank <= self.ENTRY_RANK) & regime
        exit_ = (rank > self.p["keep_rank"]) | ~regime
        return Signals(entry=entry, score=-rank, stop_dist=self.p["stop_atr"] * atr, exit=exit_)

    def rules(self) -> str:
        q = self.p
        return (f"At every close rank the {60} most liquid NSE stocks by {q['lookback']}-day return, skipping the latest "
                f"5 sessions; only stocks above their 200-day SMA with positive return are ranked. BUY at next open the "
                f"best-ranked stock in the top {self.ENTRY_RANK} that is not held, when a slot is free (max 3) and NIFTY 50 "
                f"is above its 200-day SMA. SELL at next open when a holding ranks below {q['keep_rank']} (or loses its "
                f"200-day trend) or NIFTY 50 closes below its 200-day SMA. HARD STOP: entry - {q['stop_atr']} x ATR(20), "
                f"placed as a stop-loss order on the exchange.")
