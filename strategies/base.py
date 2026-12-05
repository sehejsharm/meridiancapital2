"""Strategy interface.

A strategy turns one underlying's daily bars into signals evaluated AT THE CLOSE
of each bar. The engine executes them at the NEXT bar's open. Required columns:

* ``entry``      : +1 open long, -1 open short, 0 nothing
* ``exit_long``  : close an open long at the next open
* ``exit_short`` : close an open short at the next open
* ``stop_dist``  : initial stop distance (price units) for an entry on this bar
* ``trail_dist`` : trailing-stop distance from the best price since entry (NaN = no trail)

Any extra columns are indicator values, written to the white-box rule log.
Each strategy exposes at most four tunable parameters.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

MAX_TUNABLE = 4


@dataclass
class Strategy:
    name: str = "base"
    params: dict = field(default_factory=dict)
    grid: dict = field(default_factory=dict)       # in-sample search space
    max_hold: int | None = None

    def __post_init__(self):
        if len(self.grid) > MAX_TUNABLE or len(self.params) > MAX_TUNABLE:
            raise ValueError(f"{self.name}: more than {MAX_TUNABLE} tunable parameters")

    def with_params(self, **kw) -> "Strategy":
        p = {**self.params, **kw}
        return type(self)(params=p)

    def signals(self, bars: pd.DataFrame) -> pd.DataFrame:
        raise NotImplementedError

    def rules(self) -> str:
        raise NotImplementedError

    def label(self) -> str:
        return f"{self.name}(" + ", ".join(f"{k}={v}" for k, v in self.params.items()) + ")"


def empty_signals(index) -> pd.DataFrame:
    return pd.DataFrame({"entry": 0, "exit_long": False, "exit_short": False,
                         "stop_dist": float("nan"), "trail_dist": float("nan")}, index=index)
