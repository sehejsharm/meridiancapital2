"""Strategy E3: daily-checked dual-momentum rotation across five NSE ETFs.

Round-3 refinement of Strategy E (which only acted on rotation days and so
depended on the calendar phase).  At every close the five risk ETFs
(NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES, MON100) are ranked by their
``lookback`` return.  An ETF is *eligible* when that return is positive and it
closes above its 200-day SMA (absolute momentum).  Buy the eligible ETFs
ranked in the top ``top_k`` that are not held; sell a holding when it drops
below rank ``top_k + 1`` or loses eligibility (one-rank buffer limits churn).
When nothing is eligible the account sits in cash.  Three tunable parameters.
"""
from __future__ import annotations

import numpy as np

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy
from strategies.etf_dual_momentum import RISK_ETFS
from strategies.ranking import cross_rank


class ETFTrendRotation(Strategy):
    name = "E3_etf_trend_rotation"
    title = "Shubh Labh: ETF dual momentum checked daily (5 ETFs, top-k, 1-rank buffer, cash filter)"
    display_name = "Shubh Labh"   # शुभ लाभ: auspicious profit, the sons of Ganesha on every trader's ledger
    PARAMS = {"lookback": 63, "top_k": 2, "stop_atr": 3.0}
    GRID = {"lookback": [42, 63, 126, 252], "top_k": [1, 2, 3], "stop_atr": [2.0, 3.0, 4.0]}
    INT_PARAMS = ("lookback", "top_k")
    PANEL = "etf"

    def signals(self, p: Panel) -> Signals:
        C = p.C
        mom = I.roc(C, self.p["lookback"])
        risky = np.array([s in RISK_ETFS for s in p.syms])
        elig = risky & np.isfinite(mom) & (mom > 0) & (C > I.sma(C, 200)) & p.tradable
        rank = cross_rank(np.where(elig, mom, np.nan))
        atr = I.atr(p.H, p.L, C, 20)
        entry = rank <= self.p["top_k"]
        exit_ = rank > self.p["top_k"] + 1
        return Signals(entry=entry, score=-rank, stop_dist=self.p["stop_atr"] * atr, exit=exit_)

    def rules(self) -> str:
        q = self.p
        return (f"At every close rank NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES and MON100 by {q['lookback']}-day return. "
                f"Eligible = positive return and close above the 200-day SMA. BUY at next open each eligible ETF ranked in "
                f"the top {q['top_k']} that is not held. SELL at next open when a holding ranks below {q['top_k'] + 1} or "
                f"is no longer eligible; otherwise stay in cash. HARD STOP: entry - {q['stop_atr']} x ATR(20).")
