"""Performance statistics. Profit factor and win rate use trades NET of all charges."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def profit_factor(pnl: pd.Series) -> float:
    wins, losses = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    if losses <= 0:
        return math.inf if wins > 0 else float("nan")
    return float(wins / losses)


def max_drawdown(equity: pd.Series) -> float:
    """Largest peak-to-trough fall of the daily mark-to-market equity, as a fraction."""
    e = equity.dropna()
    if e.empty:
        return float("nan")
    peak = e.cummax()
    return float(((peak - e) / peak).max())


def cagr(equity: pd.Series) -> float:
    e = equity.dropna()
    if len(e) < 2 or e.iloc[0] <= 0:
        return float("nan")
    years = (e.index[-1] - e.index[0]).days / 365.25
    if years <= 0 or e.iloc[-1] <= 0:
        return float("nan")
    return float((e.iloc[-1] / e.iloc[0]) ** (1 / years) - 1)


def sharpe(equity: pd.Series) -> float:
    r = equity.dropna().pct_change().dropna()
    if r.std() == 0 or r.empty:
        return float("nan")
    return float(r.mean() / r.std() * np.sqrt(252))


def summarize(result) -> dict:
    t, eq = result.trades, result.equity
    pnl = t["net_pnl"] if len(t) else pd.Series(dtype=float)
    n = len(t)
    start_cap = result.settings.risk.capital
    out = {
        "start": str(result.start.date()) if result.start is not None else None,
        "end": str(result.end.date()) if result.end is not None else None,
        "trades": n,
        "legs": len(result.legs),
        "win_rate": float((pnl > 0).mean()) if n else float("nan"),
        "profit_factor": profit_factor(pnl) if n else float("nan"),
        "net_pnl": float(pnl.sum()) if n else 0.0,
        "gross_pnl": float(t["gross_pnl"].sum()) if n else 0.0,
        "costs": float(t["costs"].sum()) if n else 0.0,
        "avg_trade": float(pnl.mean()) if n else float("nan"),
        "avg_win": float(pnl[pnl > 0].mean()) if (pnl > 0).any() else float("nan"),
        "avg_loss": float(pnl[pnl < 0].mean()) if (pnl < 0).any() else float("nan"),
        "max_drawdown": max_drawdown(eq),
        "cagr": cagr(eq),
        "sharpe": sharpe(eq),
        "final_equity": float(eq.dropna().iloc[-1]) if eq.notna().any() else start_cap,
        "avg_bars_held": float(t["bars_held"].mean()) if n else float("nan"),
        "long_trades": int((t["direction"] > 0).sum()) if n else 0,
        "long_pf": profit_factor(pnl[t["direction"] > 0]) if n else float("nan"),
        "short_pf": profit_factor(pnl[t["direction"] < 0]) if n else float("nan"),
        "pf_ex_top3": _pf_ex_top(pnl, 3) if n else float("nan"),
        "by_underlying": {u: int(c) for u, c in t["underlying"].value_counts().items()} if n else {},
        "skipped": {u: v for u, v in result.skipped.items() if v},
    }
    return out


def _pf_ex_top(pnl: pd.Series, k: int) -> float:
    """Profit factor after deleting the k best trades (fragility check)."""
    return profit_factor(pnl.sort_values().iloc[:-k]) if len(pnl) > k else float("nan")


def yearly_pnl(result) -> pd.Series:
    t = result.trades
    if t.empty:
        return pd.Series(dtype=float)
    return t.groupby(pd.to_datetime(t["exit_date"]).dt.year)["net_pnl"].sum()
