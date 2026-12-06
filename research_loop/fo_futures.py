"""Stock- and index-futures strategies on NSE daily F&O bhavcopies (2019 onward), survivorship-free.

Honest-backtest rules
---------------------
* Continuous near-month futures: on each day hold the nearest contract whose expiry is more than ROLL calendar days
  away; the day's return is that contract's close-to-close change (no roll gap is ever booked as P&L).
* Signals use closes up to day t and are traded at the close of t+1 (NSE closing price = last-30-minute VWAP, which
  an order working in the final half hour can reach). No same-close fills.
* Costs per side on notional: brokerage Rs 20/order (as % of a typical contract), STT 0.0125% on sells (0.02% from
  1 Oct 2024), exchange 0.00173%, SEBI 0.0001%, stamp 0.002% on buys, 18% GST, plus slippage (0.03% index,
  0.05% stocks). Every monthly roll is charged as a full round trip on the position held.
* Universe on day t = stocks that had a futures contract trading that day (so delisted / excluded names are kept
  for the days they were in F&O).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

ROLL = 4


def stt_fut(d):
    return np.where(d < np.datetime64("2024-10-01"), 0.000125, 0.0002)


def side_cost(dates: pd.DatetimeIndex, slip: float) -> pd.Series:
    """Average one-side cost as a fraction of notional (buy+sell / 2), date-aware."""
    stt = stt_fut(dates.values) / 2
    stamp = 0.00002 / 2
    exch = 0.0000173
    sebi = 0.000001
    brok = 20 / 1_000_000                      # Rs 20 on a ~Rs 10 lakh contract
    return pd.Series(stt + stamp + exch + sebi + brok + 0.18 * (exch + sebi + brok) + slip, index=dates)


def continuous(fut: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Returns (ret, close, rolled) wide frames (date x symbol). ret[t] = return of the contract held from t-1."""
    f = fut[(fut.close > 0)][["date", "symbol", "expiry", "close", "contracts"]].copy()
    f = f[(f.expiry - f.date).dt.days >= 0]
    f["dte"] = (f.expiry - f.date).dt.days
    front = f[f.dte > ROLL].sort_values("expiry").groupby(["date", "symbol"]).head(1)
    held = front.set_index(["date", "symbol"]).expiry.unstack()          # contract chosen at day t's close
    px = f.set_index(["date", "symbol", "expiry"]).close
    dates = held.index
    rets = {}
    for i in range(1, len(dates)):
        d0, d1 = dates[i - 1], dates[i]
        h = held.loc[d0].dropna()
        k0 = list(zip([d0] * len(h), h.index, h.values))
        k1 = list(zip([d1] * len(h), h.index, h.values))
        p0 = px.reindex(k0).values
        p1 = px.reindex(k1).values
        rets[d1] = pd.Series(p1 / p0 - 1, index=h.index)
    ret = pd.DataFrame(rets).T.sort_index()
    rolled = (held != held.shift(1)) & held.shift(1).notna()
    close = front.set_index(["date", "symbol"]).close.unstack()
    return ret, close, rolled


REAL_CRASHES = {("2020-03-06", "YESBANK")}       # genuine one-day collapses below -38% kept as real P&L


def clean_corporate_actions(ret: pd.DataFrame, floor: float = -0.38) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Splits, bonuses and demergers appear as -40% to -90% one-day 'returns' in unadjusted futures closes
    (e.g. a 1:10 split = -90%). NSE adjusts the contract, so no holder lost that money. Days below `floor`
    are set to 0 unless listed in REAL_CRASHES. Returns (clean, flagged list)."""
    s = ret.stack()
    bad = s[s < floor]
    keep = [(d, sym) for d, sym in bad.index if (str(pd.Timestamp(d).date()), sym) in REAL_CRASHES]
    bad = bad.drop(keep)
    out = ret.copy()
    for d, sym in bad.index:
        out.loc[d, sym] = 0.0
    return out, bad.rename("ret").reset_index().rename(columns={"level_0": "date"})


def backtest(weights: pd.DataFrame, ret: pd.DataFrame, rolled: pd.DataFrame, slip: float,
             gross: float = 1.0) -> pd.DataFrame:
    """weights: target weights decided at close t (sum |w| = 1), traded at close t+1, earning ret from t+2.
    gross scales notional per unit of capital (leverage). Returns daily frame: ret, turnover, cost."""
    w = weights.reindex(ret.index).fillna(0.0).shift(1).fillna(0.0) * gross        # held from close t+1
    pos = w.shift(1).fillna(0.0)                                                    # earning on day t+2
    r = ret.reindex(columns=w.columns).fillna(0.0)
    gross_ret = (pos * r).sum(axis=1)
    turn = (w - w.shift(1).fillna(0.0)).abs().sum(axis=1)
    roll_turn = (w.abs() * rolled.reindex(index=w.index, columns=w.columns).fillna(False).astype(float)).sum(axis=1) * 2
    c = side_cost(w.index, slip)
    cost = (turn + roll_turn) * c
    out = pd.DataFrame({"gross": gross_ret, "cost": cost, "ret": gross_ret - cost, "turnover": turn})
    return out


def xs_momentum(close: pd.DataFrame, ret: pd.DataFrame, look: int, k: int, rebalance: str = "W-FRI",
                reverse: bool = False, long_only: bool = False, skip: int = 0) -> pd.DataFrame:
    """Rank on cumulative return over `look` days (skipping the last `skip`), long top k / short bottom k."""
    lr = np.log1p(ret.fillna(0.0)).rolling(look).sum().shift(skip)
    avail = ret.notna() & close.reindex(index=ret.index, columns=ret.columns).notna()
    lr = lr.where(avail)
    reb = lr.resample(rebalance).last().index
    days = ret.index[ret.index.isin(pd.DatetimeIndex([ret.index[ret.index <= d][-1] for d in reb if (ret.index <= d).any()]))]
    W = pd.DataFrame(np.nan, index=ret.index, columns=ret.columns)
    for d in days:
        s = lr.loc[d].dropna()
        if len(s) < 4 * k:
            continue
        s = -s if reverse else s
        top, bot = s.nlargest(k).index, s.nsmallest(k).index
        row = pd.Series(0.0, index=ret.columns)
        if long_only:
            row[top] = 1.0 / k
        else:
            row[top] = 0.5 / k
            row[bot] = -0.5 / k
        W.loc[d] = row
    return W.ffill().fillna(0.0)


def trend(close_idx: pd.Series, fast: int, slow: int, allow_short: bool = True) -> pd.Series:
    f, s = close_idx.rolling(fast).mean(), close_idx.rolling(slow).mean()
    sig = np.where(f > s, 1.0, -1.0 if allow_short else 0.0)
    return pd.Series(sig, index=close_idx.index).where(s.notna(), 0.0)


RF = 0.055   # yield on collateral (liquid fund / LIQUIDBEES pledged as margin), approx. 2019-2026 average


def stats(daily: pd.Series, rf: float = RF) -> dict:
    """CAGR / drawdown include `rf` a year earned on capital; profit factor and Sharpe use trading P&L only."""
    daily = daily.dropna()
    if daily.empty:
        return {}
    eq = (1 + daily + rf / 248).cumprod()
    yrs = len(daily) / 248
    dd = eq / eq.cummax() - 1
    # profit factor on weekly P&L buckets (a "trade" is one weekly holding period for rebalanced books)
    wk = (1 + daily).resample("W-FRI").prod() - 1
    pf = wk[wk > 0].sum() / -wk[wk < 0].sum() if (wk < 0).any() else np.inf
    yearly = (1 + daily + rf / 248).groupby(daily.index.year).prod() - 1
    return {"cagr": float(eq.iloc[-1] ** (1 / yrs) - 1) if eq.iloc[-1] > 0 else -1.0, "max_dd": float(dd.min()),
            "pf_weekly": float(pf), "vol": float(daily.std() * np.sqrt(248)),
            "sharpe": float(daily.mean() / daily.std() * np.sqrt(248)) if daily.std() > 0 else 0.0,
            "worst_day": float(daily.min()), "yearly": {str(k): float(v) for k, v in yearly.items()},
            "final_multiple": float(eq.iloc[-1]),
            "cagr_ex_cash": float((1 + daily).prod() ** (1 / yrs) - 1)}
