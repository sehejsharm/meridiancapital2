"""Strategy E: dual-momentum rotation across NSE ETFs (NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES, MON100).

Relative momentum picks the strongest ETFs; absolute momentum (return > 0 and
above the 200-day SMA) decides whether to hold them or sit in cash.  Runs on
an ETF panel (``data.panel.build(tickers=universe.etf_tickers())``).
"""
from __future__ import annotations

import numpy as np

from backtest import indicators as I
from backtest.engine import Signals
from data.panel import Panel
from strategies.base import Strategy, rebalance_days
from strategies.ranking import cross_rank

RISK_ETFS = ("NIFTYBEES", "JUNIORBEES", "BANKBEES", "GOLDBEES", "MON100")


class ETFDualMomentum(Strategy):
    name = "E_etf_dual_momentum"
    title = "ETF dual momentum (5 ETFs, top-2, cash filter)"
    PARAMS = {"lookback": 126, "rebal_days": 21, "top_k": 2, "stop_atr": 3.0}
    GRID = {"lookback": [63, 126, 252], "rebal_days": [10, 21], "top_k": [1, 2], "stop_atr": [2.0, 3.0, 4.0]}
    INT_PARAMS = ("lookback", "rebal_days", "top_k")
    PANEL = "etf"

    def signals(self, p: Panel) -> Signals:
        C = p.C
        mom = I.roc(C, self.p["lookback"])
        risky = np.array([s in RISK_ETFS for s in p.syms])
        ok = risky & np.isfinite(mom) & (mom > 0) & (C > I.sma(C, 200)) & p.tradable
        rank = cross_rank(np.where(ok, mom, np.nan))
        atr = I.atr(p.H, p.L, C, 20)
        T = len(p.dates)
        rebalance = rebalance_days(p.dates, self.p["rebal_days"], self.phase)
        entry = (rank <= self.p["top_k"]) & rebalance.reshape(-1, 1)
        keep = rank <= self.p["top_k"]
        return Signals(entry=entry, score=-rank, stop_dist=self.p["stop_atr"] * atr, rebalance=rebalance, keep=keep)

    def rules(self) -> str:
        q = self.p
        return (f"Every {q['rebal_days']} sessions rank NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES and MON100 by "
                f"{q['lookback']}-day return; hold the top {q['top_k']} that have positive return and close above their "
                f"200-day SMA, else cash. STOP: entry - {q['stop_atr']} x ATR(20).")
