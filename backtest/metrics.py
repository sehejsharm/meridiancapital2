"""Performance statistics for a backtest Result.

Profit factor is computed on trade net P&L (after slippage and every charge).
Max drawdown is measured on the daily mark-to-market equity curve.
``post_tax_net`` additionally applies short-term capital-gains tax (20% since
23 Jul 2024; 15% before) on each financial year's positive realised gains,
with losses carried forward, as a rough estimate of what the account keeps.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from backtest.engine import Result


def _stcg_rate(fy_end_year: int) -> float:
    return 0.20 if fy_end_year >= 2025 else 0.15


def post_tax_net(trades: pd.DataFrame) -> float:
    if trades.empty:
        return 0.0
    d = pd.to_datetime(trades.exit_date)
    fy = np.where(d.dt.month >= 4, d.dt.year + 1, d.dt.year)
    by = trades.net.groupby(fy).sum().sort_index()
    carry, tax = 0.0, 0.0
    for y, v in by.items():
        v = v + carry
        if v > 0:
            tax += v * _stcg_rate(int(y))
            carry = 0.0
        else:
            carry = v
    return float(by.sum() - tax)


def cagr_with_cash_yield(res: Result, annual: float = 0.05) -> float:
    """CAGR if uninvested cash had earned ``annual`` (e.g. parked in LIQUIDBEES / a liquid fund).

    An estimate only: the interest is accrued on the idle cash each day and is
    not fed back into position sizing.  Not used in any gate.
    """
    cash, eq = res.cash.dropna(), res.equity.dropna()
    if len(eq) < 2:
        return float("nan")
    d = annual / 252
    extra = 0.0
    for c in cash.to_numpy():
        extra = extra * (1 + d) + max(c, 0.0) * d
    years = max((res.end - res.start).days / 365.25, 1e-9)
    return float(((eq.iloc[-1] + extra) / res.capital) ** (1 / years) - 1)


def summary(res: Result) -> dict:
    tr, eq = res.trades, res.equity.dropna()
    n = len(tr)
    wins, losses = tr.net[tr.net > 0], tr.net[tr.net <= 0]
    gp, gl = wins.sum(), -losses.sum()
    pf = gp / gl if gl > 0 else (np.inf if gp > 0 else np.nan)
    years = max((res.end - res.start).days / 365.25, 1e-9)
    final = eq.iloc[-1] if len(eq) else res.capital
    cagr = (final / res.capital) ** (1 / years) - 1 if final > 0 else -1.0
    dd = eq / eq.cummax() - 1 if len(eq) else pd.Series([0.0])
    rets = eq.pct_change().dropna()
    sharpe = rets.mean() / rets.std() * np.sqrt(252) if len(rets) > 2 and rets.std() > 0 else np.nan
    top3 = tr.net.nlargest(3).sum() if n >= 3 else 0.0
    pf_ex3 = (gp - top3) / gl if gl > 0 and n > 3 else np.nan
    return {
        "start": res.start.date().isoformat(), "end": res.end.date().isoformat(), "years": round(years, 2),
        "trades": n, "trades_per_year": round(n / years, 1),
        "profit_factor": round(float(pf), 3) if np.isfinite(pf) else float(pf),
        "pf_ex_top3": round(float(pf_ex3), 3) if np.isfinite(pf_ex3) else np.nan,
        "win_rate": round(len(wins) / n, 3) if n else np.nan,
        "avg_win": round(wins.mean(), 1) if len(wins) else 0.0,
        "avg_loss": round(losses.mean(), 1) if len(losses) else 0.0,
        "avg_r": round(tr.r_multiple.mean(), 3) if n else np.nan,
        "net_pnl": round(float(tr.net.sum()), 0),
        "charges": round(float(tr.charges.sum()), 0),
        "post_tax_net": round(post_tax_net(tr), 0),
        "final_equity": round(float(final), 0),
        "cagr": round(float(cagr), 4),
        "max_dd": round(float(-dd.min()), 4),
        "sharpe": round(float(sharpe), 2) if np.isfinite(sharpe) else np.nan,
        "avg_bars": round(tr.bars.mean(), 1) if n else np.nan,
        "exposure": round(float(_exposure(res)), 3),
        "cagr_idle_cash_5pct": round(cagr_with_cash_yield(res, 0.05), 4),
    }


def _exposure(res: Result) -> float:
    tr = res.trades
    if tr.empty:
        return 0.0
    days = res.equity.index
    held = np.zeros(len(days))
    for e, x, q, p in zip(tr.entry_date, tr.exit_date, tr.qty, tr.entry_px):
        i0, i1 = days.searchsorted(e), days.searchsorted(x)
        held[i0:i1] += q * p
    return float(np.nanmean(held / res.equity.to_numpy()))


def yearly(res: Result) -> pd.DataFrame:
    tr = res.trades.copy()
    if tr.empty:
        return pd.DataFrame()
    tr["year"] = pd.to_datetime(tr.exit_date).dt.year
    g = tr.groupby("year").net
    out = pd.DataFrame({"trades": g.size(), "net": g.sum().round(0),
                        "pf": g.apply(lambda x: x[x > 0].sum() / -x[x <= 0].sum() if (x <= 0).any() else np.inf).round(2)})
    eq = res.equity.dropna()
    last = eq.groupby(eq.index.year).last()
    ret = (last / last.shift(1).fillna(res.capital) - 1).round(3)
    out = out.reindex(ret.index).fillna({"trades": 0, "net": 0.0})
    out["return"] = ret
    out.index.name = "year"
    return out
