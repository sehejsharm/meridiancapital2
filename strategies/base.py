"""Strategy interface shared by the backtester and the live/paper runner.

A strategy turns a Panel into ``Signals`` (arrays read at each close).  It
must be causal: row t may only use data up to and including row t.  The same
``signals()`` output drives both the backtest (every row) and live trading
(the last row only), so research and production cannot drift apart.

Each strategy exposes at most four tunable parameters (``PARAMS``) with a
small research grid (``GRID``) and plain-English rules (``rules()``) that are
written to the audit log for SEBI's white-box requirement.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np
import pandas as pd

from backtest.engine import Signals
from data.panel import Panel

EPOCH = np.datetime64("2009-01-05")   # a Monday: anchors every rotation calendar


def rebalance_days(dates: pd.DatetimeIndex, every: int, phase: int = 0) -> np.ndarray:
    """True on the first trading day of each block of ``every`` weekdays counted from EPOCH.

    The calendar depends only on the date, not on which bars a data source
    happens to contain, so backtest and live trading rebalance on the same
    days.  ``phase`` shifts the blocks (used to test timing luck).
    """
    d = np.asarray(dates.values.astype("datetime64[D]"))
    block = (np.busday_count(EPOCH, d) + phase) // every
    out = np.ones(len(d), bool)
    out[1:] = block[1:] != block[:-1]
    return out


class Strategy(ABC):
    name: str = "base"
    title: str = ""
    PARAMS: dict = {}          # name -> default (<= 4 entries)
    GRID: dict = {}            # name -> list of values for the in-sample search
    INT_PARAMS: tuple = ()     # parameters that must stay integers in sensitivity tests

    def __init__(self, phase: int = 0, **params):
        self.phase = int(phase)          # rotation-calendar offset (robustness tests only, not tuned)
        unknown = set(params) - set(self.PARAMS)
        if unknown:
            raise ValueError(f"{self.name}: unknown parameters {unknown}")
        assert len(self.PARAMS) <= 4, "keep strategies to 4 or fewer tunable parameters"
        self.p = {**self.PARAMS, **params}
        for k in self.INT_PARAMS:
            self.p[k] = int(round(self.p[k]))

    @abstractmethod
    def signals(self, panel: Panel) -> Signals:
        ...

    @abstractmethod
    def rules(self) -> str:
        ...

    def __repr__(self) -> str:
        return f"{self.name}({', '.join(f'{k}={v}' for k, v in self.p.items())})"
