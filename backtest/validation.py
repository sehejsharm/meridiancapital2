"""In-sample / out-of-sample split, acceptance gates and robustness helpers."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backtest import engine, metrics
from config.settings import DEFAULT, Settings
from data.panel import Panel

GATES = {"profit_factor": 1.30, "min_trades": 60, "max_dd": 0.20}


@dataclass
class Split:
    is_start: pd.Timestamp
    is_end: pd.Timestamp
    oos_start: pd.Timestamp
    oos_end: pd.Timestamp


def split(panel: Panel, settings: Settings | None = None) -> Split:
    s = settings or DEFAULT
    t0, t1 = panel.slice_dates(s.data.backtest_start, s.data.backtest_end)
    d = panel.dates[t0:t1]
    k = int(len(d) * s.data.in_sample_frac)
    return Split(d[0], d[k - 1], d[k], d[-1])


def run_window(panel: Panel, strat, start, end, settings: Settings | None = None, slippage=None, sig=None):
    sig = sig if sig is not None else strat.signals(panel)
    res = engine.run(panel, sig, start, end, settings, slippage)
    return res, metrics.summary(res)


def gates(m: dict) -> dict:
    return {
        "pf>1.30": bool(np.isfinite(m["profit_factor"]) and m["profit_factor"] > GATES["profit_factor"]),
        "trades>=60": m["trades"] >= GATES["min_trades"],
        "maxdd<20%": m["max_dd"] < GATES["max_dd"],
    }


def passes(m: dict) -> bool:
    return all(gates(m).values())


def bootstrap_pf(trades: pd.DataFrame, n: int = 5000, seed: int = 7) -> tuple[float, float, float]:
    """5th / 50th / 95th percentile of profit factor when trades are resampled with replacement."""
    x = trades.net.to_numpy()
    if len(x) < 5:
        return (np.nan, np.nan, np.nan)
    rng = np.random.default_rng(seed)
    s = rng.choice(x, size=(n, len(x)), replace=True)
    gp = np.where(s > 0, s, 0).sum(1)
    gl = -np.where(s <= 0, s, 0).sum(1)
    pf = np.where(gl > 0, gp / np.maximum(gl, 1e-9), np.inf)
    return tuple(round(float(v), 3) for v in np.percentile(pf, [5, 50, 95]))
