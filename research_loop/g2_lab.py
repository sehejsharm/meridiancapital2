"""Shared research harness for optimising G1 / G2 Turbo (leveraged US ETF strategies, INR, Rs 50,000).

Every research agent uses THIS file so results are comparable.

Data:   data/cache/g2/{open,high,low,close,volume}.parquet (Yahoo, adjusted, to 2026-12-04). Load with `load()`.
Engine: `run(W)` takes target weights decided at the CLOSE of day t (DataFrame, columns = tickers, rows = dates,
        sum <= 1; no margin, no shorting). The position is established at the close of t+1 and earns from t+1 to t+2
        (one full day of delay: no look-ahead). Weight left over goes to BIL. Cost: 0.15% per unit of turnover
        (0.10% commission + 0.05% slippage). Returns are converted to INR with USDINR.
        Use `weekly(W)` to keep only Friday decisions (forward-filled), or pass daily weights.
Stats:  `stats(r)` -> cagr, max_dd, sharpe, sortino, calmar, pf_weekly, worst_year, ...

PROTOCOL (mandatory, to avoid fitting noise)
1. Choose everything on the DESIGN period only (2010-03-12 .. 2022-12-31): `design(r)`.
2. Objective on design: `objective(r)` = Calmar (CAGR / |max DD|), subject to design CAGR >= 25% and design
   Sortino >= baseline G1's. Report Sharpe, Sortino, CAGR, max DD alongside.
3. Count every configuration you evaluate on design; keep the count honest.
4. Pick at most 3 finalists by the design objective, THEN run each once with `holdout(r)`
   (validation 2023-2025 and the unseen 2026). Never re-tune after looking at holdout numbers.
5. Signals may only use data up to and including the decision day's close. Use `.shift()` correctly.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

D = "data/cache/g2"
START = "2010-03-12"
DESIGN = (START, "2022-12-31")
VALID = ("2023-01-01", "2025-12-31")
LOCK = ("2026-01-01", "2026-12-05")
FULL = (START, "2026-12-05")
COST = 0.0015


@lru_cache(maxsize=1)
def load() -> dict[str, pd.DataFrame]:
    out = {f: pd.read_parquet(f"{D}/{f}.parquet") for f in ("open", "high", "low", "close", "volume")}
    idx = out["close"].dropna(subset=["TQQQ", "SOXL"]).index
    for f in out:
        out[f] = out[f].reindex(idx).ffill()
    return out


def close() -> pd.DataFrame:
    return load()["close"]


def rets() -> pd.DataFrame:
    return close().pct_change()


def weekly(W: pd.DataFrame | pd.Series):
    """Keep only Friday decisions and hold them until the next Friday."""
    return W.where(pd.Series(W.index.dayofweek == 4, index=W.index), np.nan).ffill().fillna(0.0)


def run(W: pd.DataFrame, cost: float = COST) -> pd.Series:
    c = close()
    W = W.reindex(c.index).fillna(0.0).clip(lower=0.0)
    s = W.sum(axis=1)
    W = W.div(np.maximum(s, 1.0), axis=0)                       # never more than 100% invested
    W = W.drop(columns=["BIL"], errors="ignore")
    W["BIL"] = 1.0 - W.sum(axis=1)
    held = W.shift(1).fillna(0.0)                                # set at close t+1
    pos = held.shift(1).fillna(0.0)                              # earns t+1 -> t+2
    R = c[W.columns].pct_change().fillna(0.0)
    turn = (held - held.shift(1).fillna(0.0)).abs().sum(axis=1)
    usd = (pos * R).sum(axis=1) - turn * cost
    inr = (1 + usd) * (1 + c["INR=X"].pct_change().fillna(0.0)) - 1
    inr.attrs["turnover"] = turn
    return inr[FULL[0]:FULL[1]]


def stats(r: pd.Series) -> dict:
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = len(r) / 252
    dd = eq / eq.cummax() - 1
    wk = (1 + r).resample("W-FRI").prod() - 1
    down = r[r < 0]
    cagr = eq.iloc[-1] ** (1 / yrs) - 1
    yr = (1 + r).groupby(r.index.year).prod() - 1
    return {"cagr": cagr, "max_dd": dd.min(), "sharpe": r.mean() / r.std() * np.sqrt(252),
            "sortino": r.mean() / np.sqrt((np.minimum(r, 0) ** 2).mean()) * np.sqrt(252),
            "calmar": cagr / abs(dd.min()) if dd.min() < 0 else np.nan,
            "pf_weekly": wk[wk > 0].sum() / -wk[wk < 0].sum(), "vol": r.std() * np.sqrt(252),
            "worst_year": yr.min(), "best_year": yr.max()}


def design(r):
    return stats(r[DESIGN[0]:DESIGN[1]])


def holdout(r):
    return {"validation_2023_25": stats(r[VALID[0]:VALID[1]]), "lockbox_2026": stats(r[LOCK[0]:LOCK[1]]),
            "full": stats(r[FULL[0]:FULL[1]])}


def yearly(r):
    return (1 + r).groupby(r.index.year).prod() - 1


# ----------------------------------------------------------------------------- baselines
UND = {"TQQQ": "QQQ", "TECL": "XLK", "SOXL": "SMH", "UPRO": "SPY", "TNA": "IWM", "QLD": "QQQ", "SSO": "SPY",
       "ROM": "XLK", "USD": "SMH"}


def vol(sym, n=20):
    return rets()[sym].rolling(n).std() * np.sqrt(252)


def g1(tv=0.30) -> pd.DataFrame:
    return weekly(pd.DataFrame({"TQQQ": (tv / vol("TQQQ")).clip(upper=1).fillna(0.0)}))


def g2_turbo(up=0.45, down=0.30, n=150, basket=("TQQQ", "TECL", "SOXL", "UPRO")) -> pd.DataFrame:
    c = close()
    cols = {}
    for a in basket:
        u = c[UND[a]]
        t = pd.Series(np.where(u > u.rolling(n).mean(), up, down), index=c.index)
        cols[a] = (t / vol(a)).clip(upper=1).fillna(0.0) / len(basket)
    return weekly(pd.DataFrame(cols))


BASE_G1_DESIGN = None


def baseline_design():
    global BASE_G1_DESIGN
    if BASE_G1_DESIGN is None:
        BASE_G1_DESIGN = design(run(g1()))
    return BASE_G1_DESIGN


def objective(r) -> float:
    """Design Calmar if design CAGR >= 25% and design Sortino >= G1's; else -inf."""
    s = design(r)
    b = baseline_design()
    if s["cagr"] < 0.25 or s["sortino"] < b["sortino"]:
        return -np.inf
    return s["calmar"]


if __name__ == "__main__":
    for nm, W in (("G1 30%", g1()), ("G2 Turbo", g2_turbo())):
        r = run(W)
        print(nm, "design", {k: round(v, 3) for k, v in design(r).items()})
        print("   objective", round(objective(r), 3))
