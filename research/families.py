"""Candidate strategy families, all different from Ganesh Kavach.

Ganesh Kavach (for contrast): NIFTY, 90-minute Donchian BREAKOUT, buys one
contract 2 strikes in the money with 2-6 days to expiry, entries 10:15-14:00.

Every family here buys premium only (risk = premium paid), because on Rs 50,000
a short index option leg needs more exposure margin than the account holds.

A  VWAP-reversion fade   counter-trend: index stretched far from its session
                          average, then turns -> buy the option the other way.
B  Gap fade              a large opening gap that fails in the first minutes ->
                          buy toward the previous close.
C  Expiry-day momentum   expiry day only (0 DTE, which Ganesh Kavach never
                          trades): a strong drift from the open by mid-afternoon
                          -> buy the option with the drift into the close.
E  Trend-day pullback    a trending morning -> buy the first pullback to the
                          session average in the trend's direction.
"""

from __future__ import annotations

import math

import numpy as np

from research.data import N_MIN, STRIKE_STEP, Day, hm2m
from research.sim import Costs, book, first_traded, manage_long


def twap(day: Day) -> np.ndarray:
    tp = (day.h + day.l + day.c) / 3.0
    return np.cumsum(tp) / np.arange(1, N_MIN + 1)


def pick(chain, sym: str, spot: float, right: str, offset: int) -> tuple[int, dict] | None:
    """Strike `offset` steps out of the money (negative = in the money)."""
    step = STRIKE_STEP[sym]
    atm = int(math.floor(spot / step + 0.5) * step)
    k = atm + offset * step if right == "CE" else atm - offset * step
    for kk in (k, k + step, k - step):
        b = chain.get(kk, right)
        if b is not None:
            return kk, b
    return None


def size(entry: float, lot: int, p: dict) -> int:
    """Risk-based lots (Ganesh Kavach style): as many lots as keep the stop's
    loss within risk_rs, at least one if one lot fits the hard caps (premium
    within cap_frac of capital, one lot's stop-loss within hard_risk_rs)."""
    cost = entry * lot
    if cost <= 0:
        return 0
    cap = p.get("capital", 50_000) * p.get("cap_frac", 0.5)
    if cost > cap or cost * p["stop"] > p.get("hard_risk_rs", 7_500):
        return 0
    by_risk = int(p.get("risk_rs", 5000) // (cost * p["stop"]))
    by_cap = int(cap // cost)
    return max(1, min(by_risk, by_cap, p.get("max_lots", 10)))


def _enter(sym, day, chain, right, m, p, costs, lot, ctx, spot_exit=None, **extra):
    got = pick(chain, sym, day.c[m], right, p.get("offset", 0))
    if got is None:
        return None
    k, bars = got
    em = first_traded(bars, m + 1)
    if em is None:
        return None
    raw = float(bars["o"][em])
    if raw < p.get("min_prem", 5) or raw > p.get("max_prem", 1e9):
        return None
    lots = size(raw + costs.slip(raw), lot, p)
    if lots == 0:
        return None
    leg = manage_long(bars, em, raw, costs, stop_frac=p["stop"], force_m=hm2m(*p.get("force", (15, 15))),
                      target_frac=p.get("target"), be_at=p.get("be"), trail_at=p.get("trail_at"),
                      trail_gap=p.get("trail_gap"), max_hold=p.get("hold"), spot_exit=spot_exit)
    return book(day.d, right, k, lots, lot, leg, costs, dte=ctx["dte"], sig_m=m, **extra)


# ── A: VWAP-reversion fade ────────────────────────────────────────────────────
def fam_a(sym, day, chain, ctx, p, costs: Costs, lot: int):
    adr = ctx["adr"]
    if not adr or not math.isfinite(adr):
        return []
    tw = twap(day)
    s, e = hm2m(*p.get("start", (10, 0))), hm2m(*p.get("end", (14, 30)))
    k, conf = p["k"], p.get("conf", 5)
    trades = []
    m = s
    while m <= e and len(trades) < p.get("max_trades", 1):
        dev = (day.c[m] - tw[m]) / (adr * tw[m])
        right = None
        if dev > k and day.c[m] < day.c[m - conf]:
            right = "PE"
        elif dev < -k and day.c[m] > day.c[m - conf]:
            right = "CE"
        if right:
            def spot_exit(mm, right=right):
                if right == "PE" and day.c[mm] <= tw[mm]:
                    return "VWAP"
                if right == "CE" and day.c[mm] >= tw[mm]:
                    return "VWAP"
                return None
            t = _enter(sym, day, chain, right, m, p, costs, lot, ctx, spot_exit=spot_exit, dev=round(dev, 3))
            if t:
                trades.append(t)
                m = t.exit_m + 1
                continue
        m += 1
    return trades


# ── B: Gap fade ───────────────────────────────────────────────────────────────
def fam_b(sym, day, chain, ctx, p, costs: Costs, lot: int):
    adr = ctx["adr"]
    pc = day.prev_close
    if not adr or not math.isfinite(pc):
        return []
    gap = (day.o[0] - pc) / (adr * pc)
    if abs(gap) < p["g"]:
        return []
    w = hm2m(*p.get("confirm", (9, 30)))
    hi, lo = np.max(day.h[: w + 1]), np.min(day.l[: w + 1])
    # the gap must be failing: the confirm-window close is back inside the
    # first minute's range toward the previous close
    if gap > 0 and not (day.c[w] < day.o[0]):
        return []
    if gap < 0 and not (day.c[w] > day.o[0]):
        return []
    right = "PE" if gap > 0 else "CE"

    def spot_exit(mm):
        if right == "PE" and day.l[mm] <= pc:
            return "GAPFILL"
        if right == "CE" and day.h[mm] >= pc:
            return "GAPFILL"
        return None

    t = _enter(sym, day, chain, right, w, p, costs, lot, ctx, spot_exit=spot_exit, gap=round(gap, 3),
               hi=hi, lo=lo)
    return [t] if t else []


# ── C: Expiry-day momentum ────────────────────────────────────────────────────
def fam_c(sym, day, chain, ctx, p, costs: Costs, lot: int):
    if ctx["dte"] != 0:
        return []
    adr = ctx["adr"]
    if not adr or not math.isfinite(adr):
        return []
    tw = twap(day)
    s, e = hm2m(*p.get("start", (13, 0))), hm2m(*p.get("end", (14, 30)))
    for m in range(s, e + 1):
        drift = (day.c[m] - day.o[0]) / (adr * day.o[0])
        right = None
        if drift > p["k"] and day.c[m] > tw[m] and day.c[m] >= np.max(day.c[m - p.get("lb", 30): m + 1]):
            right = "CE"
        elif drift < -p["k"] and day.c[m] < tw[m] and day.c[m] <= np.min(day.c[m - p.get("lb", 30): m + 1]):
            right = "PE"
        if right:
            t = _enter(sym, day, chain, right, m, p, costs, lot, ctx, drift=round(drift, 3))
            return [t] if t else []
    return []


# ── E: Trend-day pullback ─────────────────────────────────────────────────────
def fam_e(sym, day, chain, ctx, p, costs: Costs, lot: int):
    adr = ctx["adr"]
    if not adr or not math.isfinite(adr):
        return []
    tw = twap(day)
    s, e = hm2m(*p.get("start", (10, 30))), hm2m(*p.get("end", (14, 0)))
    for m in range(s, e + 1):
        drift = (day.c[m] - day.o[0]) / (adr * day.o[0])
        frac_above = np.mean(day.c[:m] > tw[:m])
        band = p.get("band", 0.1) * adr * tw[m]
        right = None
        if drift > p["k"] and frac_above > p.get("persist", 0.8) and day.l[m] <= tw[m] + band and day.c[m] > tw[m]:
            right = "CE"
        elif drift < -p["k"] and frac_above < 1 - p.get("persist", 0.8) and day.h[m] >= tw[m] - band and day.c[m] < tw[m]:
            right = "PE"
        if right:
            def spot_exit(mm, right=right):
                if right == "CE" and day.c[mm] < tw[mm] - band:
                    return "TREND_FAIL"
                if right == "PE" and day.c[mm] > tw[mm] + band:
                    return "TREND_FAIL"
                return None
            t = _enter(sym, day, chain, right, m, p, costs, lot, ctx,
                       spot_exit=spot_exit if p.get("fail_exit", True) else None, drift=round(drift, 3))
            return [t] if t else []
    return []


FAMILIES = {"A": fam_a, "B": fam_b, "C": fam_c, "E": fam_e}


# ── D: Volatility-squeeze straddle ────────────────────────────────────────────
def fam_d(sym, day, chain, ctx, p, costs: Costs, lot: int):
    """A quiet first stretch (range < q x ADR) -> buy the ATM straddle and sell
    both legs together on a combined target/stop, or at the forced close."""
    adr = ctx["adr"]
    if not adr or not math.isfinite(adr):
        return []
    w = hm2m(*p.get("window_end", (10, 15)))
    rng = (np.max(day.h[: w + 1]) - np.min(day.l[: w + 1])) / day.c[w]
    if rng > p["q"] * adr:
        return []
    step = STRIKE_STEP[sym]
    k = int(math.floor(day.c[w] / step + 0.5) * step)
    ce, pe = chain.get(k, "CE"), chain.get(k, "PE")
    if ce is None or pe is None:
        return []
    em = None
    for m in range(w + 1, w + 4):
        if not math.isnan(ce["o"][m]) and not math.isnan(pe["o"][m]):
            em = m
            break
    if em is None:
        return []
    from research.sim import Leg, last_price, book
    raw = ce["o"][em] + pe["o"][em]
    e = ce["o"][em] + costs.slip(ce["o"][em]) + pe["o"][em] + costs.slip(pe["o"][em])
    tgt, stp = raw * (1 + p["target"]), raw * (1 - p["stop"])
    force = hm2m(*p.get("force", (15, 15)))
    reason, xm = "TIME", force
    for m in range(em + 1, force + 1):
        v = last_price(ce, m) + last_price(pe, m)
        if v >= tgt:
            reason, xm = "TARGET", m
            break
        if v <= stp:
            reason, xm = "STOP", m
            break
    xm2 = min(xm + 1, N_MIN - 1) if reason != "TIME" else xm
    cx, px = last_price(ce, xm2), last_price(pe, xm2)
    x = cx - costs.slip(cx) + px - costs.slip(px)
    leg = Leg(entry_m=em, entry_px=e, exit_m=xm2, exit_px=x, reason=reason)
    t = book(day.d, "STRADDLE", k, 1, lot, leg, costs, dte=ctx["dte"], rng=round(rng / adr, 2))
    # two legs: two buy orders and two sell orders
    t.charges += costs.order_charges(e / 2, lot, "BUY") + costs.order_charges(max(x, 0) / 2, lot, "SELL")
    t.net = t.gross - t.charges
    return [t]


FAMILIES["D"] = fam_d


# ── G: Opening-range breakout ─────────────────────────────────────────────────
def fam_g(sym, day, chain, ctx, p, costs: Costs, lot: int):
    """First close beyond the opening range (first `orm` minutes), before
    `end`; exit if the index closes back past the range midpoint."""
    orm = p.get("orm", 15)
    hi, lo = np.max(day.h[:orm]), np.min(day.l[:orm])
    mid = (hi + lo) / 2
    adr = ctx["adr"]
    if p.get("max_or") and (hi - lo) / day.c[orm - 1] > p["max_or"] * adr:
        return []
    e = hm2m(*p.get("end", (11, 30)))
    for m in range(orm, e + 1):
        right = "CE" if day.c[m] > hi else ("PE" if day.c[m] < lo else None)
        if right:
            def spot_exit(mm, right=right):
                if right == "CE" and day.c[mm] < mid:
                    return "OR_FAIL"
                if right == "PE" and day.c[mm] > mid:
                    return "OR_FAIL"
                return None
            t = _enter(sym, day, chain, right, m, p, costs, lot, ctx,
                       spot_exit=spot_exit if p.get("fail_exit", True) else None)
            return [t] if t else []
    return []


FAMILIES["G"] = fam_g


# ── S: Intraday short iron fly (needs more margin than Rs 50k; reference only) ─
def fam_s(sym, day, chain, ctx, p, costs: Costs, lot: int):
    from research.sim import Trade, last_price
    step = STRIKE_STEP[sym]
    t0 = hm2m(*p.get("entry", (9, 30)))
    k = int(math.floor(day.c[t0] / step + 0.5) * step)
    w = p["wing"] * step
    legs = {"sc": chain.get(k, "CE"), "sp": chain.get(k, "PE"), "lc": chain.get(k + w, "CE"), "lp": chain.get(k - w, "PE")}
    if any(v is None for v in legs.values()):
        return []
    em = None
    for m in range(t0 + 1, t0 + 4):
        if all(not math.isnan(v["o"][m]) for v in legs.values()):
            em = m
            break
    if em is None:
        return []
    o = {n: legs[n]["o"][em] for n in legs}
    credit_raw = o["sc"] + o["sp"] - o["lc"] - o["lp"]
    if credit_raw <= 0:
        return []
    credit = (o["sc"] - costs.slip(o["sc"]) + o["sp"] - costs.slip(o["sp"])
              - o["lc"] - costs.slip(o["lc"]) - o["lp"] - costs.slip(o["lp"]))
    force = hm2m(*p.get("force", (15, 15)))
    reason, xm = "TIME", force
    for m in range(em + 1, force + 1):
        v = last_price(legs["sc"], m) + last_price(legs["sp"], m) - last_price(legs["lc"], m) - last_price(legs["lp"], m)
        if v >= credit_raw * (1 + p["sl"]):
            reason, xm = "STOP", min(m + 1, N_MIN - 1)
            break
        if p.get("tp") and v <= credit_raw * (1 - p["tp"]):
            reason, xm = "TARGET", min(m + 1, N_MIN - 1)
            break
    x = {n: last_price(legs[n], xm) for n in legs}
    debit = (x["sc"] + costs.slip(x["sc"]) + x["sp"] + costs.slip(x["sp"])
             - max(x["lc"] - costs.slip(x["lc"]), 0) - max(x["lp"] - costs.slip(x["lp"]), 0))
    gross = (credit - debit) * lot
    ch = sum(costs.order_charges(o[n], lot, "SELL" if n[0] == "s" else "BUY") for n in legs)
    ch += sum(costs.order_charges(x[n], lot, "BUY" if n[0] == "s" else "SELL") for n in legs)
    return [Trade(day.d, "IRONFLY", k, 1, lot, em, xm, credit, debit, reason, gross, ch, gross - ch,
                  {"dte": ctx["dte"], "max_loss": (w - credit_raw) * lot})]


FAMILIES["S"] = fam_s


# ── IM: market intraday momentum (Gao, Han, Li & Zhou 2018) ───────────────────
def fam_im(sym, day, chain, ctx, p, costs: Costs, lot: int):
    """First half-hour return (previous close -> 09:45) predicts the last
    half-hour: at `at` (default the 15:00 bar close) buy the ATM option in its
    direction, sell at `force` (default 15:25)."""
    pc = day.prev_close
    if not math.isfinite(pc):
        return []
    r1 = day.c[hm2m(9, 44)] / pc - 1.0
    if abs(r1) < p.get("k", 0.0) * (ctx["adr"] or 0):
        return []
    m = hm2m(*p.get("at", (14, 59)))
    if p.get("confirm_mid"):  # Gao et al.'s second predictor: the half-hour ending at the entry, same direction
        if (day.c[m] - day.c[m - 30]) * r1 <= 0:
            return []
    right = "CE" if r1 > 0 else "PE"
    t = _enter(sym, day, chain, right, m, dict(p, force=p.get("force", (15, 25))), costs, lot, ctx, r1=round(r1, 4))
    return [t] if t else []


# ── NA: "noise area" intraday momentum (Zarattini, Barbon & Aziz 2024) ────────
def fam_na(sym, day, chain, ctx, p, costs: Costs, lot: int):
    """Bands = max/min(open, previous close) x (1 +/- sigma_t), sigma_t = mean over
    the last 14 sessions of |close at minute t / that day's open - 1|. Checked
    every `every` minutes: above the upper band buys a call, below the lower a
    put; exit when the index closes back inside max(band, session average)
    (min for puts), or at `force`. One position at a time; re-entry allowed."""
    sig = ctx.get("na_sigma")
    pc = day.prev_close
    if sig is None or not math.isfinite(pc):
        return []
    up = max(day.o[0], pc) * (1 + p.get("mult", 1.0) * sig)
    dn = min(day.o[0], pc) * (1 - p.get("mult", 1.0) * sig)
    tw = twap(day)
    every = p.get("every", 30)
    s, e = hm2m(*p.get("start", (9, 45))), hm2m(*p.get("end", (14, 30)))
    trades = []
    m = s
    while m <= e and len(trades) < p.get("max_trades", 3):
        if (m + 1) % every != 0:   # bar closing on the half-hour / hour
            m += 1
            continue
        right = "CE" if day.c[m] > up[m] else ("PE" if day.c[m] < dn[m] else None)
        if right:
            def spot_exit(mm, right=right):
                if right == "CE" and day.c[mm] < max(up[mm], tw[mm]):
                    return "BAND"
                if right == "PE" and day.c[mm] > min(dn[mm], tw[mm]):
                    return "BAND"
                return None
            t = _enter(sym, day, chain, right, m, p, costs, lot, ctx, spot_exit=spot_exit)
            if t:
                trades.append(t)
                m = t.exit_m + 1
                continue
        m += 1
    return trades


FAMILIES["IM"] = fam_im
FAMILIES["NA"] = fam_na
