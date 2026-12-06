"""Round 9: classic commodity trend-following and seasonal families (daily bars).

These are the standard managed-futures building blocks:

N1 - Time-series momentum (Moskowitz, Ooi & Pedersen 2012): hold the sign of the
     trailing ``lookback``-day return; exit or reverse when it flips.
N2 - Moving-average crossover: hold the sign of fast EMA minus slow EMA.
N3 - Channel breakout (turtle style, no filter): enter on an ``n_entry``-day
     closing high/low, exit on the opposite ``n_entry/2``-day channel.
N4 - Seasonal windows taken from general commodity-trading lore, fixed before
     any test: gold and silver long 1 Jan-28 Feb and 1 Aug-30 Sep (Indian
     wedding/festival demand), crude long 15 Feb-31 May (US driving-season
     build), natural gas long 15 Aug-15 Nov (pre-winter build).

Every family sizes through ``stop_atr`` x ATR(20): the initial stop and a
chandelier trail at that distance, so risk-per-trade sizing also targets
volatility. ``long_only`` = 1 drops the short side.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from strategies import indicators as I
from strategies.base import Strategy


def _frame(bars, long_sig, short_sig, exit_long, exit_short, a, stop_atr, long_only, **extra):
    entry = np.where(long_sig, 1, np.where(short_sig & (not long_only), -1, 0))
    return pd.DataFrame({
        "entry": entry,
        "exit_long": exit_long,
        "exit_short": exit_short,
        "stop_dist": stop_atr * a,
        "trail_dist": stop_atr * a,
        "atr": a, **extra,
    }, index=bars.index)


@dataclass
class TSMomentum(Strategy):
    name: str = "N1_ts_momentum"
    params: dict = field(default_factory=lambda: {"lookback": 126, "stop_atr": 5.0, "long_only": 1})
    grid: dict = field(default_factory=lambda: {"lookback": [63, 126, 252], "stop_atr": [3.0, 5.0],
                                                "long_only": [1, 0]})

    def signals(self, bars):
        p = self.params
        c = bars["close"]
        r = c / c.shift(int(p["lookback"])) - 1
        a = I.atr(bars, 20)
        return _frame(bars, r > 0, r < 0, r < 0, r > 0, a, p["stop_atr"], bool(p["long_only"]), mom=r)

    def rules(self):
        p = self.params
        side = "long only" if p["long_only"] else "long and short"
        return (f"{side}: hold the sign of the {p['lookback']}-day return (enter the next open, exit or reverse when "
                f"it flips). Initial stop and chandelier trail {p['stop_atr']} x ATR(20).")


@dataclass
class MACrossTrend(Strategy):
    name: str = "N2_ma_cross"
    params: dict = field(default_factory=lambda: {"fast": 50, "slow": 200, "stop_atr": 5.0, "long_only": 1})
    grid: dict = field(default_factory=lambda: {"fast": [20, 50], "slow": [100, 200], "stop_atr": [3.0, 5.0],
                                                "long_only": [1, 0]})

    def signals(self, bars):
        p = self.params
        c = bars["close"]
        f, s = I.ema(c, int(p["fast"])), I.ema(c, int(p["slow"]))
        a = I.atr(bars, 20)
        up, dn = f > s, f < s
        return _frame(bars, up, dn, dn, up, a, p["stop_atr"], bool(p["long_only"]), ema_fast=f, ema_slow=s)

    def rules(self):
        p = self.params
        side = "long only" if p["long_only"] else "long and short"
        return (f"{side}: long while EMA{p['fast']} > EMA{p['slow']}, short while below; enter the next open. "
                f"Initial stop and chandelier trail {p['stop_atr']} x ATR(20).")


@dataclass
class ChannelBreakout(Strategy):
    name: str = "N3_channel_breakout"
    params: dict = field(default_factory=lambda: {"n_entry": 55, "stop_atr": 5.0, "long_only": 1})
    grid: dict = field(default_factory=lambda: {"n_entry": [20, 55, 100], "stop_atr": [3.0, 5.0],
                                                "long_only": [1, 0]})

    def signals(self, bars):
        p = self.params
        n = int(p["n_entry"])
        c = bars["close"]
        hi, lo = c.shift(1).rolling(n).max(), c.shift(1).rolling(n).min()
        xh, xl = c.shift(1).rolling(n // 2).max(), c.shift(1).rolling(n // 2).min()
        a = I.atr(bars, 20)
        return _frame(bars, c > hi, c < lo, c < xl, c > xh, a, p["stop_atr"], bool(p["long_only"]),
                      chan_hi=hi, chan_lo=lo)

    def rules(self):
        p = self.params
        side = "long only" if p["long_only"] else "long and short"
        return (f"{side}: enter on a close above the prior {p['n_entry']}-day closing high (short: below the low); "
                f"exit on a close beyond the opposite {p['n_entry'] // 2}-day channel. Initial stop and chandelier "
                f"trail {p['stop_atr']} x ATR(20).")


SEASONS = {
    "GOLD": [((1, 1), (2, 28)), ((8, 1), (9, 30))],
    "SILVER": [((1, 1), (2, 28)), ((8, 1), (9, 30))],
    "CRUDE": [((2, 15), (5, 31))],
    "NATGAS": [((8, 15), (11, 15))],
}


@dataclass
class SeasonalLong(Strategy):
    name: str = "N4_seasonal_long"
    params: dict = field(default_factory=lambda: {"stop_atr": 3.0, "trend_filter": 0})
    grid: dict = field(default_factory=lambda: {"stop_atr": [2.0, 3.0, 5.0], "trend_filter": [0, 1]})

    def signals(self, bars):
        p = self.params
        und = bars.attrs.get("underlying")
        if und is None:
            raise ValueError("N4 needs bars.attrs['underlying'] (set by backtest.round9.tag_bars)")
        md = bars.index.month * 100 + bars.index.day
        inside = np.zeros(len(bars), dtype=bool)
        for (m1, d1), (m2, d2) in SEASONS.get(und, []):
            inside |= (md >= m1 * 100 + d1) & (md <= m2 * 100 + d2)
        c = bars["close"]
        ok = (c > I.ema(c, 200)) if p["trend_filter"] else pd.Series(True, index=bars.index)
        a = I.atr(bars, 20)
        long_sig = pd.Series(inside, index=bars.index) & ok
        return _frame(bars, long_sig, pd.Series(False, index=bars.index), ~pd.Series(inside, index=bars.index),
                      pd.Series(False, index=bars.index), a, p["stop_atr"], True)

    def rules(self):
        p = self.params
        f = " and only above the 200-day EMA" if p["trend_filter"] else ""
        return (f"LONG ONLY inside fixed seasonal windows{f} (gold/silver 1 Jan-28 Feb and 1 Aug-30 Sep; crude "
                f"15 Feb-31 May; natural gas 15 Aug-15 Nov); exit when the window ends. Stop and trail "
                f"{p['stop_atr']} x ATR(20).")


ROUND9_REGISTRY = {
    "N1_ts_momentum": TSMomentum,
    "N2_ma_cross": MACrossTrend,
    "N3_channel_breakout": ChannelBreakout,
    "N4_seasonal_long": SeasonalLong,
}


def get_round9(name: str, **params) -> Strategy:
    s = ROUND9_REGISTRY[name]()
    return s.with_params(**params) if params else s
