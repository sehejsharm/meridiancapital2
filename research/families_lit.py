"""Hypotheses from the literature survey (round 5), as harness families.

H1v  Last-half-hour momentum with filters (Gao et al. 2018; Baltussen et al.
     2021; threshold and high-volatility conditioning per later studies):
     r = ln(index at the 15:00 bar close / previous close); trade only if
     |r| > z x std(r) over the previous 20 sessions and today's 09:15-15:00
     realised volatility is above the 2/3 quantile of the previous 60 sessions.
     Buy the ATM (or ITM) option in r's direction at the next bar; sell at 15:25.
H3v  Intraday-only long straddle when realised volatility has exceeded implied
     (Muravyev & Ni 2020; Bhat, Pandey & Rao 2024): at 09:20, yesterday's
     realised volatility (1-min returns, annualised) / the ATM straddle's
     implied volatility > thr -> buy the ATM straddle, sell at 15:20. Expiry
     day skipped by default.
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from research import data as D
from research import gk_port as G
from research.data import STRIKE_STEP, hm2m
from research.families import _enter
from research.sim import Costs, Leg, book, last_price


@lru_cache(maxsize=4)
def _daily_features(sym: str):
    idx = D.load_index(sym)
    days = sorted(idx)
    m15 = hm2m(14, 59)
    r = np.full(len(days), np.nan)
    rv = np.full(len(days), np.nan)
    rv_full = np.full(len(days), np.nan)
    for i in range(1, len(days)):
        d = idx[days[i]]
        r[i] = math.log(d.c[m15] / idx[days[i - 1]].c[-1])
        lr = np.diff(np.log(d.c[: m15 + 1]))
        rv[i] = math.sqrt(float(np.sum(lr * lr)))
        lr2 = np.diff(np.log(d.c))
        rv_full[i] = math.sqrt(float(np.sum(lr2 * lr2)) * 252)
    return {d: i for i, d in enumerate(days)}, r, rv, rv_full


def fam_h1v(sym, day, chain, ctx, p, costs: Costs, lot: int):
    pos, r, rv, _ = _daily_features(sym)
    i = pos.get(day.d)
    if i is None or i < 61:
        return []
    sd = np.nanstd(r[i - 20: i])
    if not (abs(r[i]) > p.get("z", 0.5) * sd):
        return []
    if p.get("vol_filter", True) and not (rv[i] > np.nanquantile(rv[i - 60: i], p.get("q", 2 / 3))):
        return []
    right = "CE" if r[i] > 0 else "PE"
    t = _enter(sym, day, chain, right, hm2m(14, 59), dict(p, force=p.get("force", (15, 25))), costs, lot, ctx)
    return [t] if t else []


def fam_h3v(sym, day, chain, ctx, p, costs: Costs, lot: int):
    if ctx["dte"] == 0 and p.get("skip_expiry", True):
        return []
    pos, _, _, rv_full = _daily_features(sym)
    i = pos.get(day.d)
    if i is None or i < 2:
        return []
    m = hm2m(*p.get("at", (9, 19)))
    step = STRIKE_STEP[sym]
    k = int(math.floor(day.c[m] / step + 0.5) * step)
    ce, pe = chain.get(k, "CE"), chain.get(k, "PE")
    if ce is None or pe is None:
        return []
    em = next((mm for mm in range(m + 1, m + 4) if not math.isnan(ce["o"][mm]) and not math.isnan(pe["o"][mm])), None)
    if em is None:
        return []
    mins_left = (ctx["expiry"] - day.d).days * 1440 + (hm2m(15, 30) - em)
    t_yr = mins_left / (365 * 1440)
    ivs = [G.implied_vol(float(b["o"][em]), float(day.c[m]), k, t_yr, r_) for b, r_ in ((ce, "CE"), (pe, "PE"))]
    ivs = [v for v in ivs if v]
    if not ivs:
        return []
    ratio = rv_full[i - 1] / float(np.mean(ivs))
    if ratio <= p.get("thr", 1.0):
        return []
    raw = ce["o"][em] + pe["o"][em]
    e = ce["o"][em] + costs.slip(ce["o"][em]) + pe["o"][em] + costs.slip(pe["o"][em])
    xm = hm2m(*p.get("force", (15, 20)))
    cx, px = last_price(ce, xm), last_price(pe, xm)
    x = cx - costs.slip(cx) + px - costs.slip(px)
    t = book(day.d, "STRADDLE", k, 1, lot, Leg(entry_m=em, entry_px=e, exit_m=xm, exit_px=x, reason="TIME"), costs,
             dte=ctx["dte"], ratio=round(ratio, 2), raw=raw)
    t.charges += costs.order_charges(e / 2, lot, "BUY") + costs.order_charges(max(x, 0) / 2, lot, "SELL")
    t.net = t.gross - t.charges
    return [t]


FAMILIES_LIT = {"H1v": fam_h1v, "H3v": fam_h3v}


def fam_rev(sym, day, chain, ctx, p, costs: Costs, lot: int):
    """Expiry-day last-half-hour reversal (India expiry-effects preprint; SEBI's
    2025 Jane Street order): on expiry day at the 15:00 bar close, if the index
    is more than k above (below) its open, buy the ATM put (call); sell at 15:25."""
    if ctx["dte"] != 0:
        return []
    m = hm2m(14, 59)
    mv = day.c[m] / day.o[0] - 1.0
    if abs(mv) < p["k"]:
        return []
    right = "PE" if mv > 0 else "CE"
    t = _enter(sym, day, chain, right, m, dict(p, force=p.get("force", (15, 25))), costs, lot, ctx, mv=round(mv, 4))
    return [t] if t else []


FAMILIES_LIT["REV"] = fam_rev
