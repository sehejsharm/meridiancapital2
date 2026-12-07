"""Round-2 research harness: optimise G3 (G1 + breadth scaler + UUP) on a returns panel that reaches back to 1988.

Data: research_loop.g3_deep.panel(): daily USD returns for TQQQ QLD QQQ UPRO SSO SPY TNA IWM SOXL UUP BIL IEF TLT GLD
(real ETFs from inception, calibrated synthetic before; SOXL from 1994), plus IWM_px / SPY_px (breadth),
VIX, INR (USDINR, from Dec 2003). `px(sym)` gives a price index rebuilt from returns (for trend signals).

PERIODS
  DEEP    1990-01-01 .. 2009-12-31   UNTOUCHED. Research agents must NOT compute any metric on it.
                                       The lead runs it once on frozen finalists.
  DESIGN  2010-03-12 .. 2022-12-31   all choices are made here.
  RECENT  2023-01-01 .. 2026-12-04   already seen in earlier rounds (report it, don't select on it).

ENGINE  `run(W)`: W = target weights decided at the close of day t (rows dates, columns tickers from the panel,
        sum <= 1, no shorting). Executed at close t+1, earning from t+1 -> t+2. Remainder goes to BIL unless W
        already sums to 1. Cost 0.15% per unit turnover. Returns in INR where USDINR exists, USD before.
        Helpers: weekly(W), vol(sym, n), px(sym), breadth_z(n).
OBJECTIVE `objective(r)`: design Calmar, provided design CAGR >= 33% and design Sharpe >= 1.10 (G3: CAGR 35.1%,
        max DD -28.5%, Sharpe 1.11, Sortino 1.61, Calmar 1.23); else -inf.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from research_loop.g3_deep import panel

DEEP = ("1990-01-01", "2009-12-31")
DESIGN = ("2010-03-12", "2022-12-31")
RECENT = ("2023-01-01", "2026-12-05")
COST = 0.0015
ASSETS = ["TQQQ", "QLD", "QQQ", "UPRO", "SSO", "SPY", "TNA", "IWM", "SOXL", "UUP", "BIL", "IEF", "TLT", "GLD"]


@lru_cache(maxsize=1)
def P() -> pd.DataFrame:
    return panel()


def R() -> pd.DataFrame:
    return P()[ASSETS]


@lru_cache(maxsize=None)
def px(sym: str) -> pd.Series:
    return (1 + P()[sym].fillna(0.0)).cumprod()


def vol(sym: str, n: int = 20) -> pd.Series:
    return P()[sym].rolling(n).std() * np.sqrt(252)


def breadth_z(n: int = 63) -> pd.Series:
    x = np.log(P()["IWM_px"] / P()["SPY_px"])
    return ((x - x.rolling(n).mean()) / x.rolling(n).std()).replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)


def weekly(W):
    return W.where(pd.Series(W.index.dayofweek == 4, index=W.index), np.nan).ffill().fillna(0.0)


def run(W: pd.DataFrame, cost: float = COST) -> pd.Series:
    rets = R()
    W = W.reindex(rets.index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0)
    W = W.drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1.0 - W.sum(axis=1)).clip(lower=0)
    held = W.shift(1).fillna(0.0)
    pos = held.shift(1).fillna(0.0)
    turn = (held - held.shift(1).fillna(0.0)).abs().sum(axis=1)
    usd = (pos * rets[W.columns].fillna(0.0)).sum(axis=1) - turn * cost
    fx = P()["INR"].pct_change().fillna(0.0)
    out = (1 + usd) * (1 + fx) - 1
    return out[DEEP[0]:RECENT[1]]


def stats(r: pd.Series) -> dict:
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    dd = eq / eq.cummax() - 1
    wk = (1 + r).resample("W-FRI").prod() - 1
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    yr = (1 + r).groupby(r.index.year).prod() - 1
    return {"cagr": cagr, "max_dd": dd.min(), "sharpe": r.mean() / r.std() * np.sqrt(252),
            "sortino": r.mean() / np.sqrt((np.minimum(r, 0) ** 2).mean()) * np.sqrt(252),
            "calmar": cagr / abs(dd.min()) if dd.min() < 0 else np.nan,
            "pf_weekly": wk[wk > 0].sum() / -wk[wk < 0].sum(), "worst_year": yr.min()}


def design(r):
    return stats(r[DESIGN[0]:DESIGN[1]])


def recent(r):
    return stats(r[RECENT[0]:RECENT[1]])


def deep(r):
    """LEAD ONLY. Research agents must not call this (needs G3_LEAD=1 in the environment)."""
    import os
    if os.environ.get("G3_LEAD") != "1":
        raise RuntimeError("deep history is reserved for the final check of frozen finalists")
    return stats(r[DEEP[0]:DEEP[1]])


def objective(r) -> float:
    s = design(r)
    if s["cagr"] < 0.33 or s["sharpe"] < 1.10:
        return -np.inf
    return s["calmar"]


# ----------------------------------------------------------------------------- baselines
def g1(tv=0.30):
    return weekly(pd.DataFrame({"TQQQ": (tv / vol("TQQQ")).clip(upper=1).fillna(0.0)}))


def g3(k=0.5, n=63, base=0.30):
    f = (1 + k * breadth_z(n)).clip(0.5, 1.5)
    w = weekly((base * f / vol("TQQQ")).clip(upper=1).fillna(0.0))
    return pd.DataFrame({"TQQQ": w, "UUP": 1 - w})


if __name__ == "__main__":
    for nm, W in (("G1", g1()), ("G3", g3())):
        r = run(W)
        print(nm, "design", {k: round(v, 3) for k, v in design(r).items()})
        print(nm, "recent", {k: round(v, 3) for k, v in recent(r).items()})
