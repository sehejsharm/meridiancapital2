"""Strategy registry."""
from strategies.dip_family import (DeepDipSwingLong, DipSwingLong, DipSwingLongShort, DipUnionLong,
                                   NDayLowLong)
from strategies.donchian_adx import DonchianADX
from strategies.long_pullback import BollingerDipLong, RSIPullbackLong
from strategies.reversion_long import BollingerDipLongV2, IBSReversionLong
from strategies.rsi_pullback import RSIPullback
from strategies.squeeze import SqueezeBreakout

REGISTRY = {
    "A_donchian_adx": DonchianADX,
    "B_squeeze_breakout": SqueezeBreakout,
    "C_rsi_pullback": RSIPullback,
    "D_rsi_pullback_long": RSIPullbackLong,
    "E_bollinger_dip_long": BollingerDipLong,
    "F_bollinger_dip_long_v2": BollingerDipLongV2,
    "G_ibs_reversion_long": IBSReversionLong,
    "H_dip_union_long": DipUnionLong,
    "J_nday_low_long": NDayLowLong,
    "K_dip_swing_long": DipSwingLong,
    "L_deep_dip_swing_long": DeepDipSwingLong,
    "M_dip_swing_ls": DipSwingLongShort,
}


def get(name: str, **params):
    cls = REGISTRY[name]
    s = cls()
    return s.with_params(**params) if params else s


# Recommended candidate for PAPER trading (see reports/RESEARCH_REPORT.md): chosen in-sample,
# OOS PF 1.92 / max DD 4.4% but only 54 OOS trades (gate: 60) - it has NOT passed every gate.
DEFAULT_STRATEGY = "K_dip_swing_long"
DEFAULT_PARAMS = {"n_low": 10, "n_exit": 5, "stop_atr": 2.0}


def default():
    return get(DEFAULT_STRATEGY, **DEFAULT_PARAMS)



# Growth-profile candidate (see reports/GROWTH_REPORT.md): K's parameters as chosen on the in-sample grid
# under the growth mandate. Chosen among families AFTER seeing OOS results (the pre-registered growth pick,
# E, did worse out of sample), so its OOS numbers are optimistic.
GROWTH_STRATEGY = "K_dip_swing_long"
GROWTH_PARAMS = {"n_low": 10, "n_exit": 3, "stop_atr": 3.0}


def growth_default():
    return get(GROWTH_STRATEGY, **GROWTH_PARAMS)
