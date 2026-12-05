"""Central configuration: capital, risk, costs and data windows.

Every number that changes P&L lives here so the backtester, the research loop
and the live/paper runner read the same values.  Override any field from a
JSON file with ``Settings.load(path)`` (keys mirror the dataclass fields).
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class CostModel:
    """Indian NSE cash-equity charges (rates as of FY2025-26)."""

    # Brokerage: discount-broker model, Rs 0 on delivery; intraday min(Rs 20, 0.03%)
    delivery_brokerage_per_order: float = 0.0
    intraday_brokerage_per_order: float = 20.0
    intraday_brokerage_pct: float = 0.0003
    # Securities Transaction Tax
    stt_delivery_pct: float = 0.001          # 0.1% on buy AND sell (delivery)
    stt_intraday_sell_pct: float = 0.00025   # 0.025% on sell side only (intraday)
    # NSE exchange transaction charge (uniform since 1 Oct 2024)
    exchange_txn_pct: float = 0.0000297      # 0.00297%
    # SEBI turnover fee: Rs 10 per crore
    sebi_fee_pct: float = 0.000001
    # Stamp duty on the buy side
    stamp_delivery_buy_pct: float = 0.00015  # 0.015%
    stamp_intraday_buy_pct: float = 0.00003  # 0.003%
    # GST on brokerage + exchange charges + SEBI fee
    gst_pct: float = 0.18
    # Depository (DP) charge per scrip per sell day on delivery, incl. GST
    dp_charge_per_sell: float = 15.93
    # Slippage per side (fraction of price), applied against us on every fill
    slippage_pct: float = 0.001              # 0.10% per side (brief: minimum 0.05%)


@dataclass
class RiskModel:
    capital: float = 50_000.0
    max_positions: int = 3
    risk_per_trade: float = 0.01             # fraction of equity lost if the stop is hit
    max_alloc_per_position: float = 1 / 3    # cap on notional per position (fits 3 in Rs 50k)
    # Kill switch (live / paper)
    daily_loss_limit: float = 0.03           # halt new orders for the day at -3% of equity
    max_drawdown_limit: float = 0.15         # halt the system at -15% from peak equity
    max_orders_per_second: float = 5.0       # SEBI retail-algo threshold is 10/s; stay well below
    max_orders_per_day: int = 20


@dataclass
class DataWindow:
    download_start: str = "2009-01-01"
    backtest_start: str = "2011-01-01"
    backtest_end: str | None = None          # None = latest available bar
    in_sample_frac: float = 0.60             # first 60% of trading days in-sample
    liquidity_lookback: int = 60             # days of median traded value for the universe rank
    universe_top_n: int = 60                 # trade only the top-N most liquid names each day
    min_history: int = 252                   # bars of history before a stock is eligible
    min_price: float = 0.0                   # 0 = off (a filter on back-adjusted prices leaks future splits)


@dataclass
class Settings:
    costs: CostModel = field(default_factory=CostModel)
    risk: RiskModel = field(default_factory=RiskModel)
    data: DataWindow = field(default_factory=DataWindow)
    cache_dir: str = os.path.join(ROOT, "data", "cache")
    reports_dir: str = os.path.join(ROOT, "reports")
    state_dir: str = os.path.join(ROOT, "execution", "state")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def load(cls, path: str | None = None) -> "Settings":
        s = cls()
        if path and os.path.exists(path):
            with open(path) as f:
                raw = json.load(f)
            for sect in ("costs", "risk", "data"):
                obj = getattr(s, sect)
                names = {f.name for f in fields(obj)}
                for k, v in raw.get(sect, {}).items():
                    if k not in names:
                        raise KeyError(f"unknown setting {sect}.{k}")
                    setattr(obj, k, v)
            for k in ("cache_dir", "reports_dir", "state_dir"):
                if k in raw:
                    setattr(s, k, raw[k])
        return s


DEFAULT = Settings()
