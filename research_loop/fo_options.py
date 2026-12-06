"""Index-option strategies on NSE daily bhavcopies (NIFTY, BANKNIFTY), held to weekly/monthly expiry.

Honest-backtest rules
---------------------
* Entry at the option's official closing price on entry day E (NSE F&O close = last-30-minute weighted price),
  minus/plus slippage; only strikes that traded on E (contracts > 0, close > 0).
* Strike distance is set by information known at E: the at-the-money straddle price EM (market's expected move).
  Short strikes at spot +/- m x EM; optional long wings a further w x EM out.
* Held to expiry and cash-settled on the index close of expiry day (official settlement = index closing value).
  Optional stop: checked ONLY at daily closes (no intraday data), exit at those closes plus slippage.
* Charges (date-aware): brokerage Rs 20 per order; STT on option sales 0.05% of premium (to Mar 2023), 0.0625%
  (Apr 2023 - Sep 2024), 0.1% (Oct 2024 on); STT 0.125% of intrinsic value on long options exercised at expiry;
  exchange 0.053% of premium (to Sep 2024) then 0.03503%; SEBI Rs 10/cr; stamp 0.003% on buys; 18% GST.
* Slippage per leg per trade: max(Rs 0.25, 1%) of premium for NIFTY, max(Rs 0.50, 1.5%) for BANKNIFTY.
* Return = P&L / margin. Margin: naked short legs 12% of spot notional; with wings, the wider wing's width.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LOT = {  # lot sizes before UDiFF (Jul 2024) carried the size; afterwards read from the file
    "NIFTY": [("2019-01-01", 75), ("2021-07-01", 50), ("2024-04-26", 25)],
    "BANKNIFTY": [("2019-01-01", 20), ("2020-07-01", 25), ("2023-07-01", 15)],
}
SLIP = {"NIFTY": (0.25, 0.010), "BANKNIFTY": (0.50, 0.015)}


def lot_size(sym, d, file_lot=np.nan):
    if np.isfinite(file_lot) and file_lot > 0:
        return float(file_lot)
    v = LOT[sym][0][1]
    for start, n in LOT[sym]:
        if d >= pd.Timestamp(start):
            v = n
    return float(v)


def stt_sell(d):
    return 0.0005 if d < pd.Timestamp("2023-04-01") else (0.000625 if d < pd.Timestamp("2024-10-01") else 0.001)


def exch(d):
    return 0.00053 if d < pd.Timestamp("2024-10-01") else 0.0003503


def leg_cost(prem, side, d, lot):
    """Charges per unit of underlying for one order leg (excluding slippage)."""
    turn = prem
    brok = 20.0 / lot
    ex = turn * exch(d)
    sebi = turn * 1e-6
    stt = turn * stt_sell(d) if side == "SELL" else 0.0
    stamp = turn * 3e-5 if side == "BUY" else 0.0
    return brok + ex + sebi + stt + stamp + 0.18 * (brok + ex + sebi)


class Chains:
    """Fast lookup of an option chain by (date, expiry)."""

    def __init__(self, fo: pd.DataFrame, sym: str):
        o = fo[(fo.instr == "OPTIDX") & (fo.symbol == sym)][["date", "expiry", "strike", "opt", "close", "settle",
                                                           "contracts", "lot"]]
        self.sym = sym
        self.g = {k: v.set_index(["opt", "strike"]).sort_index() for k, v in o.groupby(["date", "expiry"])}
        self.expiries = sorted(o.expiry.unique())
        self.dates = sorted(o.date.unique())

    def get(self, d, x):
        return self.g.get((d, x))


def _px(ch, opt, k, traded_only=True):
    try:
        r = ch.loc[(opt, k)]
    except KeyError:
        return np.nan
    if traded_only and (r.contracts <= 0 or r.close <= 0):
        return np.nan
    return float(r.close if r.contracts > 0 and r.close > 0 else r.settle)


def pick(ch, opt, target, side):
    """Nearest traded strike at or beyond target: CE upward, PE downward."""
    t = ch.loc[opt]
    t = t[(t.contracts > 0) & (t.close > 0)]
    if t.empty:
        return np.nan
    ks = t.index.values
    c = ks[ks >= target] if side == "up" else ks[ks <= target]
    if len(c) == 0:
        return np.nan
    return float(c.min() if side == "up" else c.max())


def run(C: Chains, spot: pd.Series, n: int, m: float, w: float, stop: float | None, short: bool = True,
        start=None, end=None, slip_mult: float = 1.0) -> pd.DataFrame:
    """One trade per expiry. n = entry this many sessions before expiry. Returns a trade table."""
    sym = C.sym
    sa, sp = SLIP[sym]
    dates = pd.DatetimeIndex(C.dates)
    rows = []
    last_exit = pd.Timestamp("1900-01-01")
    for x in C.expiries:
        x = pd.Timestamp(x)
        if (start and x < pd.Timestamp(start)) or (end and x > pd.Timestamp(end)):
            continue
        ix = dates.searchsorted(x)
        if ix >= len(dates) or dates[ix] != x or ix - n < 0:
            continue
        e = dates[ix - n]
        if e <= last_exit or e not in spot.index or x not in spot.index:
            continue
        ch = C.get(e, x)
        if ch is None:
            continue
        s0 = float(spot[e])
        lot = lot_size(sym, e, float(ch.lot.dropna().iloc[0]) if ch.lot.notna().any() else np.nan)
        atm_ks = ch.index.get_level_values(1).unique().values
        atm = float(atm_ks[np.argmin(np.abs(atm_ks - s0))])
        ce_atm, pe_atm = _px(ch, "CE", atm), _px(ch, "PE", atm)
        if not np.isfinite(ce_atm + pe_atm):
            continue
        em = ce_atm + pe_atm
        legs = []                                              # (opt, strike, qty sign: -1 short / +1 long)
        kc = pick(ch, "CE", s0 + m * em, "up") if m > 0 else atm
        kp = pick(ch, "PE", s0 - m * em, "down") if m > 0 else atm
        if not np.isfinite(kc + kp):
            continue
        sgn = -1 if short else 1
        legs += [("CE", kc, sgn), ("PE", kp, sgn)]
        if w > 0:
            wc = pick(ch, "CE", kc + w * em, "up")
            wp = pick(ch, "PE", kp - w * em, "down")
            if not np.isfinite(wc + wp):
                continue
            legs += [("CE", wc, -sgn), ("PE", wp, -sgn)]
        ent = []
        ok = True
        for opt, k, q in legs:
            p = _px(ch, opt, k)
            if not np.isfinite(p):
                ok = False
                break
            sl = max(sa, sp * p) * slip_mult
            fill = p - sl if q < 0 else p + sl
            ent.append(max(fill, 0.0))
        if not ok:
            continue
        credit = -sum(q * f for (opt, k, q), f in zip(legs, ent))      # >0 for net short premium
        cost = sum(leg_cost(f, "SELL" if q < 0 else "BUY", e, lot) for (opt, k, q), f in zip(legs, ent))
        # path: daily-close stop checks
        exit_d, exit_px, reason = x, None, "expiry"
        if stop is not None and credit > 0:
            for j in range(ix - n + 1, ix):
                d = dates[j]
                cj = C.get(d, x)
                if cj is None:
                    continue
                pj = [_px(cj, opt, k, traded_only=False) for opt, k, q in legs]
                if not np.isfinite(pj).all():
                    continue
                mtm = credit + sum(q * p for (opt, k, q), p in zip(legs, pj))   # value of closing now
                if -mtm >= stop * credit:
                    exit_d, reason = d, "stop"
                    exit_px = [p + max(sa, sp * p) * slip_mult if q < 0 else max(p - max(sa, sp * p) * slip_mult, 0.0)
                               for (opt, k, q), p in zip(legs, pj)]
                    break
        if exit_px is None:
            sx = float(spot[x])
            exit_px = [max(sx - k, 0.0) if opt == "CE" else max(k - sx, 0.0) for opt, k, q in legs]
            # STT on exercise: 0.125% of intrinsic value, paid by the long holder
            cost += sum(0.00125 * p for (opt, k, q), p in zip(legs, exit_px) if q > 0 and p > 0)
        else:
            cost += sum(leg_cost(p, "BUY" if q < 0 else "SELL", exit_d, lot) for (opt, k, q), p in zip(legs, exit_px))
        pnl = credit + sum(q * p for (opt, k, q), p in zip(legs, exit_px)) - cost
        if w > 0:
            margin = max(legs[2][1] - legs[0][1], legs[1][1] - legs[3][1])
        else:
            margin = 0.12 * s0
        if not short:
            margin = -credit                                   # buyer pays the premium
        rows.append({"entry": e, "expiry": x, "exit": exit_d, "reason": reason, "spot": s0, "em": em,
                     "em_pct": em / s0, "kc": kc, "kp": kp, "credit": credit, "cost": cost, "pnl": pnl,
                     "margin": margin, "ret": pnl / margin, "move": float(spot[x]) / s0 - 1, "lot": lot})
        last_exit = exit_d
    return pd.DataFrame(rows)


def summarize(tr: pd.DataFrame, frac: float = 1.0) -> dict:
    """Compound each trade's return on margin with `frac` of equity posted as margin."""
    if tr.empty:
        return {"trades": 0}
    eq = (1 + frac * tr.ret.clip(lower=-1 / frac)).cumprod()
    yrs = max((tr.expiry.iloc[-1] - tr.entry.iloc[0]).days / 365.25, 0.25)
    dd = eq / eq.cummax() - 1
    win, loss = tr.pnl[tr.pnl > 0].sum(), -tr.pnl[tr.pnl < 0].sum()
    yearly = tr.groupby(tr.expiry.dt.year).ret.apply(lambda r: float((1 + frac * r).prod() - 1))
    return {"trades": int(len(tr)), "trades_per_year": len(tr) / yrs,
            "cagr": float(eq.iloc[-1] ** (1 / yrs) - 1) if eq.iloc[-1] > 0 else -1.0,
            "max_dd": float(dd.min()), "pf": float(win / loss) if loss > 0 else float("inf"),
            "win_rate": float((tr.pnl > 0).mean()), "avg_ret": float(tr.ret.mean()),
            "worst_trade": float(tr.ret.min()), "best_trade": float(tr.ret.max()),
            "stops": int((tr.reason == "stop").sum()), "yearly": {str(k): v for k, v in yearly.items()},
            "final_multiple": float(eq.iloc[-1])}
