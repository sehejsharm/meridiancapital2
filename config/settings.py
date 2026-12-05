"""Run-time settings shared by the backtester and the live/paper trader.

Values can be overridden from a JSON file (``--config my.json``) whose keys
mirror the dataclass fields, e.g. ``{"risk": {"risk_per_trade": 0.015}}``.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields, is_dataclass, replace


@dataclass(frozen=True)
class CostModel:
    """MCX non-agri futures charges (all rates are fractions of turnover)."""

    brokerage_per_order: float = 20.0        # INR per executed order
    ctt_sell: float = 0.0001                 # 0.01% Commodity Transaction Tax, sell side
    exchange_txn: float = 0.000021           # 0.0021% MCX transaction charge, both sides
    sebi_per_crore: float = 10.0             # INR 10 per crore of turnover, both sides
    stamp_buy: float = 0.00002               # 0.002% stamp duty, buy side
    gst: float = 0.18                        # on brokerage + exchange + SEBI
    slippage_pct: float = 0.0005             # 0.05% adverse per side (minimum 1 tick)


@dataclass(frozen=True)
class RiskConfig:
    capital: float = 50_000.0                # hard cap on capital the system uses
    # 2% of capital at the stop, including slippage and charges (top of the 1.5-2% band). At 1.5%
    # one 1 g GOLDPETAL lot at a 2xATR stop no longer fits in high-volatility spells, and the
    # 8 g GOLDGUINEA (which spreads the flat INR 20/order brokerage over 8x the grams) rarely fits.
    risk_per_trade: float = 0.02
    max_margin_util: float = 0.60            # never deploy more than 60% as margin
    max_open_positions: int = 2
    max_total_lots: int = 2                  # across the whole book
    exit_bdays_before_expiry: int = 2        # flat 2 business days before expiry
    min_bdays_to_roll_on_entry: int = 5      # open the next contract if the front must be exited within 5 bdays
    roll_positions: bool = True              # re-open in the next contract after a forced exit
    # False: size on min(equity, capital) - risk never grows past the INR 50k base (conservative brief).
    # True: size on current equity, so profits compound (growth profile).
    compound: bool = False
    # Live/paper kill switch
    daily_loss_limit: float = 0.03           # flatten + halt for the day at -3% on the day
    max_drawdown_halt: float = 0.15          # flatten + halt until manual reset at -15% from peak
    max_orders_per_sec: float = 5.0          # hard ceiling 9.0 (SEBI retail threshold is 10/s)


@dataclass(frozen=True)
class DataConfig:
    source: str = "yahoo"                    # yahoo | csv
    csv_dir: str = "data/csv"
    cache_dir: str = "data/cache"
    download_start: str = "2008-01-01"
    backtest_start: str = "2010-01-01"
    backtest_end: str | None = None          # None = latest available
    fx_ticker: str = "USDINR=X"
    apply_import_duty: bool = True           # approximate Indian customs duty on bullion
    roll_adjust: bool = True                 # strip Yahoo continuous-contract roll gaps
    carry_drift_annual: float = 0.03         # INR-USD rate differential deducted from returns
    is_fraction: float = 0.60                # first 60% of bars in-sample, last 40% out-of-sample


@dataclass(frozen=True)
class ExecutionConfig:
    broker: str = "paper"                    # paper | zerodha | dhan | upstox
    poll_seconds: int = 300                  # stop / kill-switch check interval in the loop
    entry_delay_minutes: int = 5             # act at 09:05 IST: let the opening auction settle
    limit_buffer_pct: float = 0.002          # entries/exits as LIMIT at LTP +/- 0.2% (marketable)
    stop_limit_buffer_pct: float = 0.005     # SL (stop-limit) orders: limit 0.5% beyond trigger
    order_tag: str = "MCXALGO1"              # attached to every order (white-box audit trail)
    holidays_file: str = "config/mcx_holidays.txt"
    expected_static_ip: str = ""             # SEBI: API orders only from a whitelisted static IP
    log_dir: str = "logs"


@dataclass(frozen=True)
class Settings:
    costs: CostModel = field(default_factory=CostModel)
    risk: RiskConfig = field(default_factory=RiskConfig)
    data: DataConfig = field(default_factory=DataConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    universe: tuple = ("GOLD", "SILVER", "CRUDE", "NATGAS")
    # Eligible MCX contracts (micro/mini only). Remove one to stop trading it.
    contracts: tuple = ("GOLDPETAL", "GOLDGUINEA", "SILVERMIC", "CRUDEOILM", "NATGASMINI")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, path: str | None) -> "Settings":
        s = cls()
        if not path:
            return s
        with open(path) as fh:
            return _merge(s, json.load(fh))


def _merge(obj, overrides: dict):
    changes = {}
    for f in fields(obj):
        if f.name not in overrides:
            continue
        cur, new = getattr(obj, f.name), overrides[f.name]
        changes[f.name] = _merge(cur, new) if is_dataclass(cur) and isinstance(new, dict) else (
            tuple(new) if isinstance(cur, tuple) else new)
    return replace(obj, **changes)


DEFAULT_SETTINGS = Settings()
