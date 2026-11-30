"""Multi-day option trades on daily signals (BANKNIFTY / NIFTY monthly options).

Timing, so nothing is used before it is known:

* The daily signal is read at 15:15 from the index's 15:15 price, today's
  09:15-15:15 range, and earlier sessions' 15:29 closes. The option is bought
  at its next traded open (15:16-15:18) the same day.
* On every later session a premium stop is checked minute by minute on the
  option's lows (an overnight gap through the stop fills at that open). At
  15:15 the exit rules are read on the index; an exit fills at the next traded
  open.
* The position is sold at 15:15 on the last session allowed before expiry
  (``exit_dte`` sessions left), so nothing is held into expiry or settlement.
* A session missing from the contract's file is skipped (position carried); if
  the file ends first, the trade closes at its last traded price (``DATA_END``).

Contract: the nearest listed expiry with at least ``min_dte`` sessions left,
strike ``offset`` steps from the money (positive = out of the money).
Sizing: risk-based lots (stop loss within ``risk_rs``), at least one lot when
one lot fits the caps, one position at a time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date

import numpy as np

from research import data as D
from research.sim import Costs, Trade, first_traded, last_price

T_SIG = D.hm2m(15, 15)


@dataclass
class Daily:
    sym: str
    days: list
    c: np.ndarray       # 15:29 close
    c1515: np.ndarray   # 15:15 price
    h1515: np.ndarray   # high 09:15-15:15
    l1515: np.ndarray   # low 09:15-15:15
    h: np.ndarray       # full-session high (past days only)
    l: np.ndarray  # noqa: E741


_DL: dict = {}


def daily(sym: str, sig: int = T_SIG) -> Daily:
    """Daily series; the "today" fields (c1515, h1515, l1515) are taken at
    minute `sig` (15:15 by default; 15:00 for the end-of-day bhavcopy fills)."""
    if (sym, sig) not in _DL:
        idx = D.load_index(sym)
        days = sorted(idx)
        _DL[(sym, sig)] = Daily(sym, days,
                                np.array([idx[d].c[-1] for d in days]),
                                np.array([idx[d].c[sig] for d in days]),
                                np.array([np.max(idx[d].h[: sig + 1]) for d in days]),
                                np.array([np.min(idx[d].l[: sig + 1]) for d in days]),
                                np.array([np.max(idx[d].h) for d in days]),
                                np.array([np.min(idx[d].l) for d in days]))
    return _DL[(sym, sig)]


def series_today(dl: Daily, i: int) -> np.ndarray:
    """Closes of days < i, then day i's 15:15 price."""
    s = dl.c[: i + 1].copy()
    s[-1] = dl.c1515[i]
    return s


def rsi(x: np.ndarray, n: int) -> float:
    d = np.diff(x[-(n * 10 + 1):])
    if len(d) < n + 1:
        return float("nan")
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    au, ad = up[:n].mean(), dn[:n].mean()
    for u, v in zip(up[n:], dn[n:]):
        au, ad = (au * (n - 1) + u) / n, (ad * (n - 1) + v) / n
    return 100.0 if ad == 0 else 100 - 100 / (1 + au / ad)


def atr(dl: Daily, i: int, n: int = 14) -> float:
    """Average true range of the n sessions before day i."""
    if i < n + 1:
        return float("nan")
    tr = [max(dl.h[k], dl.c[k - 1]) - min(dl.l[k], dl.c[k - 1]) for k in range(i - n, i)]
    return float(np.mean(tr))


def sessions_left(days: list, i: int, exp: date) -> int:
    return sum(1 for x in days[i + 1: i + 70] if x <= exp)


def pick_expiry(exps: list[date], days: list, i: int, min_dte: int) -> tuple[date, int] | None:
    d = days[i]
    for e in exps:
        if e < d:
            continue
        left = sessions_left(days, i, e)
        if left >= min_dte:
            return e, left
    return None


def long_coverage_expiries(sym: str, min_days: int = 30) -> list[date]:
    """Expiries whose file covers at least min_days sessions (NIFTY's monthlies)."""
    import glob
    import os

    import pandas as pd
    out = []
    for f in sorted(glob.glob(os.path.join(D.TM, "options", sym, "*.parquet"))):
        n = pd.read_parquet(f, columns=["trading_day"]).trading_day.nunique()
        if n >= min_days:
            out.append(date.fromisoformat(os.path.basename(f)[:10]))
    return out


def _manage(dl: Daily, k: int, side: str, exp: date, i: int, em: int, raw: float,
            exit_rule, p: dict):
    from research.store import bars as sbars
    days = dl.days
    stop = raw * (1 - p["stop"])
    peak = raw
    jj = i
    last_seen = None
    exit_m = D.hm2m(*p["exit_at"]) if p.get("exit_at") else T_SIG
    while jj < len(days):
        dd = days[jj]
        if dd > exp:
            break
        bj = sbars(dl.sym, exp, k, side, dd)
        if bj is None:
            jj += 1
            continue
        last_seen = (jj, bj)
        final = sessions_left(days, jj, exp) <= p.get("exit_dte", 1)
        for m in range(em if jj == i else 0, D.N_MIN):
            traded = not math.isnan(bj["o"][m])
            if traded:
                if bj["l"][m] <= stop:
                    px = stop if (jj == i and m == em) else min(bj["o"][m], stop)
                    return px, ("STOP" if stop < raw else "TRAIL"), jj, m
                peak = max(peak, bj["h"][m])
                if p.get("trail_at") and peak >= raw * (1 + p["trail_at"]):
                    stop = max(stop, peak - p["trail_gap"] * raw)
            if m == exit_m and jj > i:
                held = jj - i
                why = ("EXPIRY_WINDOW" if final else
                       "TIME" if held >= p.get("hold", 5) else exit_rule(dl, jj, side, held, p))
                if why:
                    xm = first_traded(bj, exit_m + 1)
                    px = float(bj["o"][xm]) if xm is not None else last_price(bj, exit_m)
                    return px, why, jj, (xm if xm is not None else exit_m)
        jj += 1
    if last_seen is None:
        return float("nan"), "DATA_END", i, em
    j, bj = last_seen
    return last_price(bj, D.N_MIN - 1), "DATA_END", j, D.N_MIN - 1


def run_pos(sym: str, signal, exit_rule, p: dict, start: date | None = None, end: date | None = None,
            lot: int | None = None, costs: Costs | None = None, exps: list[date] | None = None) -> list[Trade]:
    from research.runner import LOT
    lot = lot or LOT[sym]
    costs = costs or Costs(exchange=D.EXCHANGE[sym], slip_pct=p.get("slip_pct", 0.005), slip_min=p.get("slip_min", 0.5))
    dl = daily(sym)
    days = dl.days
    exps = exps or D.expiries(sym)
    step = D.STRIKE_STEP[sym]
    cap = p.get("capital", 50_000) * p.get("cap_frac", 0.6)
    trades: list[Trade] = []
    i = 60
    while i < len(days):
        d = days[i]
        if end and d > end:
            break
        if (start and d < start) or not (side := signal(dl, i, p)):
            i += 1
            continue
        got = pick_expiry(exps, days, i, p.get("min_dte", 8))
        if got is None:
            i += 1
            continue
        exp, dte0 = got
        spot = dl.c1515[i]
        atm = int(math.floor(spot / step + 0.5) * step)
        k = atm + p.get("offset", 0) * step * (1 if side == "CE" else -1)
        from research.store import bars as sbars
        bars = sbars(sym, exp, k, side, d)
        em = first_traded(bars, T_SIG + 1) if bars is not None else None
        if em is None:
            i += 1
            continue
        raw = float(bars["o"][em])
        cost1 = raw * lot
        if raw <= 0 or cost1 > cap or cost1 * p["stop"] > p.get("hard_risk_rs", 9000):
            i += 1
            continue
        lots = max(1, min(int(p.get("risk_rs", 6000) // (cost1 * p["stop"])), int(cap // cost1), p.get("max_lots", 5)))
        px, why, j, xm = _manage(dl, k, side, exp, i, em, raw, exit_rule, p)
        entry = raw + costs.slip(raw)
        xpx = px - costs.slip(px)
        qty = lots * lot
        gross = (xpx - entry) * qty
        chg = costs.order_charges(entry, qty, "BUY") + costs.order_charges(max(xpx, 0.0), qty, "SELL")
        trades.append(Trade(d, side, k, lots, qty, em, xm, entry, xpx, why, gross, chg, gross - chg,
                            {"exit_day": days[j], "held": j - i, "dte0": dte0, "expiry": exp}))
        i = max(j, i) + 1
    return trades


# ── daily signal families ─────────────────────────────────────────────────────
def sig_donchian(dl, i, p):
    """P1 daily trend: 15:15 price beyond the prior n sessions' closes."""
    s = series_today(dl, i)
    n = p["n"]
    hi, lo = s[-(n + 1):-1].max(), s[-(n + 1):-1].min()
    if s[-1] > hi:
        return "CE"
    if p.get("both", True) and s[-1] < lo:
        return "PE"
    return None


def exit_donchian(dl, j, side, held, p):
    s = series_today(dl, j)
    m = p["m"]
    if side == "CE" and s[-1] < s[-(m + 1):-1].min():
        return "CHANNEL"
    if side == "PE" and s[-1] > s[-(m + 1):-1].max():
        return "CHANNEL"
    return None


def sig_pullback(dl, i, p):
    """P2 pullback in trend: above the trend average and RSI(2) washed out."""
    s = series_today(dl, i)
    sma = s[-p.get("trend", 50):].mean()
    r = rsi(s, 2)
    if s[-1] > sma and r < p["lo"]:
        return "CE"
    if p.get("both", True) and s[-1] < sma and r > 100 - p["lo"]:
        return "PE"
    return None


def exit_pullback(dl, j, side, held, p):
    s = series_today(dl, j)
    r = rsi(s, 2)
    if side == "CE" and (r > p.get("hi", 70) or s[-1] > s[-6:-1].mean()):
        return "REVERT"
    if side == "PE" and (r < 100 - p.get("hi", 70) or s[-1] < s[-6:-1].mean()):
        return "REVERT"
    return None


def sig_strongday(dl, i, p):
    """P3 short-term momentum: a big day (> k x ATR by 15:15) closing near its high."""
    a = atr(dl, i)
    if not math.isfinite(a):
        return None
    move = dl.c1515[i] - dl.c[i - 1]
    pos = (dl.c1515[i] - dl.l1515[i]) / max(dl.h1515[i] - dl.l1515[i], 1e-9)
    if move > p["k"] * a and pos > p.get("near", 0.8):
        return "CE"
    if p.get("both", True) and move < -p["k"] * a and pos < 1 - p.get("near", 0.8):
        return "PE"
    return None


def sig_always_call(dl, i, p):
    """P4 overnight drift: buy a call every session (exit next session)."""
    return "CE"


def exit_none(dl, j, side, held, p):
    return None


SIGNALS = {
    "P1": (sig_donchian, exit_donchian),
    "P2": (sig_pullback, exit_pullback),
    "P3": (sig_strongday, exit_none),
    "P4": (sig_always_call, exit_none),
}
