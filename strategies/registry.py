"""Name -> strategy class lookup used by the CLI, research loop and live runner."""
from __future__ import annotations

from strategies.daily_momentum import DailyMomentum
from strategies.etf_dual_momentum import ETFDualMomentum
from strategies.etf_trend_rotation import ETFTrendRotation
from strategies.momentum_pullback import MomentumPullback
from strategies.momentum_rotation import MomentumRotation
from strategies.risk_adj_momentum import RiskAdjMomentum
from strategies.rsi_pullback import RSIPullback
from strategies.trend_breakout import TrendBreakout

_ALL = (TrendBreakout, RSIPullback, MomentumRotation, RiskAdjMomentum, MomentumPullback, ETFDualMomentum, DailyMomentum, ETFTrendRotation)
REGISTRY = {cls.name: cls for cls in _ALL}
ALIASES = {cls.name.split("_")[0]: cls.name for cls in _ALL}
# the selected strategy's own name
ALIASES.update({"shubh_labh": ETFTrendRotation.name, "shubh-labh": ETFTrendRotation.name,
                "shubhlabh": ETFTrendRotation.name, "SHUBH_LABH": ETFTrendRotation.name})


def register(cls) -> None:
    REGISTRY[cls.name] = cls
    ALIASES[cls.name.split("_")[0]] = cls.name


def get(name: str):
    name = ALIASES.get(name, name)
    if name not in REGISTRY:
        raise KeyError(f"unknown strategy {name}; choose from {sorted(REGISTRY)} or {sorted(ALIASES)}")
    return REGISTRY[name]
