"""Ganesh Kavach's rules, restated for the research harness, for any index.

Rules (v19.1 unless a RuleSet says otherwise), from the desk's exit_rules.py,
program_config.py tests and docs/PROGRAM_CHANGELOG.md in the meridiancapital repo:

* Signal: 90-minute Donchian breakout on one-minute index closes. The channel is
  the 90 closes before the signal bar, reaching into the previous session. A
  close above the channel buys a call, below it a put.
* Entries while the clock (bar close) is 10:15-14:00; one trade a day.
* Contract: the nearest weekly expiry 2-6 calendar days away (v11), strike
  `offset` steps in the money (v12: 2 on NIFTY).
* Exits: stop -30% of premium (v17); at +20% the stop goes to entry; from +20%
  the stop trails the best price by 27.5% of entry, narrowing in a straight
  line to 20% at 180 minutes held (v18); from +90% it rides 10% behind (v10);
  from 180 minutes held a resting sale at +40% (v9); v19: on a closed index
  minute (not the last), sell when the index has closed back past the far edge
  of the channel (REVERSE_BRK) or more than k x sigma x sqrt(minutes held) on
  the wrong side of the breakout level (FAILED_BRK), sigma = the option's entry
  implied volatility per trading minute; flat at the 15:09 bar's close.
* Sizing: one lot per Rs 50,000 of balance, at most 50% of balance in premium,
  premium x lots x stop within Rs 9,000, at most 10 lots.

Bars are labelled by their start time; a bar's close is the clock time one
minute later. Fill models, as in GK's own studies:
* "close": entry at the signal bar's close; a stop sells at the close of the
  minute that breaches it; index-based exits at that minute's close.
* "real":  entry at the next bar's open; a stop fills at the stop price, or the
  open if the option opened through it, when the minute's low reaches it;
  index-based exits at the next bar's open. Slippage applies in both.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from datetime import date

import numpy as np

from research import data as D
from research.sim import Costs, Trade

R_FREE = 0.065
TRADING_MIN_PER_YEAR = 252 * 375


@dataclass(frozen=True)
class Rules:
    name: str = "v19.1"
    lookback: int = 90
    entry_first_bar: int = D.hm2m(10, 14)   # bar closing at 10:15
    entry_last_bar: int = D.hm2m(13, 59)    # bar closing at 14:00
    eod_bar: int = D.hm2m(15, 9)            # closes at 15:10
    min_dte: int = 2
    max_dte: int = 6
    offset: int = 2                          # strikes in the money
    stop: float = 0.30
    arm: float = 0.20
    trail: float = 0.20
    trail_start: float | None = 0.275
    narrow_min: int | None = 180
    runner_at: float | None = 0.90
    runner_gap: float | None = 0.10
    late_after: int | None = 180
    late_frac: float | None = 0.40
    failed_k: float | None = 1.0
    capital_per_lot: float = 50_000.0
    equity_cap: float = 0.50
    risk_rs: float = 9_000.0
    max_lots: int = 10
    max_premium: float | None = None         # per unit; NIFTY build: 600

    def width(self, held: float) -> float:
        if self.trail_start is None or not self.narrow_min:
            return self.trail
        start = max(self.trail_start, self.trail)
        f = min(1.0, max(0.0, held / self.narrow_min))
        return start + (self.trail - start) * f

    def level(self, peak: float, held: float) -> float:
        w = self.width(held)
        lv = -self.stop
        if peak >= self.arm:
            lv = max(lv, 0.0)
        if peak >= self.trail:  # TRAIL_FRAC is both the switch-on gain and the final distance
            lv = max(lv, peak - w)
        if self.runner_at is not None and peak >= self.runner_at:
            lv = max(lv, peak - min(self.runner_gap, w))
        return lv


V19 = Rules()
# The rule set behind the owner's 2024-26 backtest markers (v10 era): one strike
# in the money, 2-8 days, -45% stop, fixed 20% trail, late TP, runner, no v19 exit.
V10 = Rules(name="v10", max_dte=8, offset=1, stop=0.45, trail_start=None, narrow_min=None, failed_k=None,
            capital_per_lot=1e12, equity_cap=0.60, max_premium=600.0)


def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(s, k, t, vol, right):
    if vol <= 0 or t <= 0:
        return max(s - k, 0.0) if right == "CE" else max(k - s, 0.0)
    d1 = (math.log(s / k) + (R_FREE + 0.5 * vol * vol) * t) / (vol * math.sqrt(t))
    d2 = d1 - vol * math.sqrt(t)
    if right == "CE":
        return s * _ncdf(d1) - k * math.exp(-R_FREE * t) * _ncdf(d2)
    return k * math.exp(-R_FREE * t) * _ncdf(-d2) - s * _ncdf(-d1)


def implied_vol(prem, s, k, t, right):
    """Bisection, as GK's greeks.py. None outside what any volatility gives."""
    t = max(t, 1.0 / (365 * 24 * 60))
    lo, hi = 1e-4, 5.0
    if prem < bs_price(s, k, t, lo, right) - 1e-6 or prem > bs_price(s, k, t, hi, right):
        return None
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if bs_price(s, k, t, mid, right) > prem:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def target_strike(spot: float, right: str, offset: int, step: int) -> int:
    atm = int(math.floor(spot / step + 0.5) * step)
    return atm - offset * step if right == "CE" else atm + offset * step


def pick_contract(get_bars, exps: list[date], d: date, spot: float, right: str, r: Rules, step: int):
    k0 = target_strike(spot, right, r.offset, step)
    for e in [e for e in exps if r.min_dte <= (e - d).days <= r.max_dte]:
        for k in (k0, k0 + step, k0 - step):
            b = get_bars(e, k, right)
            if b is not None:
                return e, k, b
    return None


def size(balance: float, prem: float, lot: int, r: Rules) -> int:
    cost = prem * lot
    if prem <= 0 or balance <= 0 or (r.max_premium and prem > r.max_premium):
        return 0
    if cost > balance * r.equity_cap or cost * r.stop > r.risk_rs:
        return 0
    by_bal = int(balance // r.capital_per_lot) if r.capital_per_lot < 1e11 else r.max_lots
    return max(0, min(by_bal, int(balance * r.equity_cap // cost), int(r.risk_rs // (cost * r.stop)), r.max_lots))


def gk_day(sym: str, day: D.Day, prev_c: np.ndarray, exps: list[date], get_bars, r: Rules,
           fill: str, costs: Costs, lot: int, balance: float) -> Trade | None:
    """At most one GK trade on `day`. get_bars(expiry, strike, right) -> minute bars or None."""
    step = D.STRIKE_STEP[sym]
    closes = np.concatenate([prev_c[-r.lookback:], day.c])
    off = len(closes) - D.N_MIN          # index of day bar 0 in `closes`
    for m in range(r.entry_first_bar, r.entry_last_bar + 1):
        i = off + m
        if i < r.lookback:
            continue
        win = closes[i - r.lookback: i]
        hi, lo, cur = float(win.max()), float(win.min()), float(closes[i])
        right = "CE" if cur > hi else ("PE" if cur < lo else None)
        if right is None:
            continue
        got = pick_contract(get_bars, exps, day.d, cur, right, r, step)
        if got is None:
            return None
        exp, k, b = got
        if fill == "close":
            em, raw = m, b["c"][m]
            if math.isnan(raw):
                return None
        else:
            em = m + 1
            while em < min(m + 4, D.N_MIN) and math.isnan(b["o"][em]):
                em += 1
            if em >= min(m + 4, D.N_MIN):
                return None
            raw = b["o"][em]
        raw = float(raw)
        lots = size(balance, raw + costs.slip(raw), lot, r)
        if lots == 0:
            return None
        # entry implied volatility (calendar time to the 15:30 expiry close)
        mins_left = ((exp - day.d).days * 24 * 60) + (D.hm2m(15, 30) - (m + 1))
        iv = implied_vol(raw, cur, k, mins_left / (365 * 24 * 60), right) if r.failed_k else None
        sig_min = iv / math.sqrt(TRADING_MIN_PER_YEAR) if iv else None
        brk, far = (hi, lo) if right == "CE" else (lo, hi)
        px, why, xm = _walk(day, b, em, m, raw, right, brk, far, sig_min, r, fill)
        e = raw + costs.slip(raw)
        x = px - costs.slip(px)
        qty = lots * lot
        gross = (x - e) * qty
        ch = costs.order_charges(e, qty, "BUY") + costs.order_charges(max(x, 0.0), qty, "SELL")
        return Trade(day.d, right, k, lots, qty, em, xm, e, x, why, gross, ch, gross - ch,
                     {"expiry": exp, "sig_m": m, "dte": (exp - day.d).days, "iv": iv, "hi": hi, "lo": lo})
    return None


def _walk(day, b, em, sig_m, raw, right, brk, far, sig_min, r: Rules, fill):
    o, h, l, c = b["o"], b["h"], b["l"], b["c"]
    peak = 0.0
    stop_lv = -r.stop
    last_px = raw
    late_prev = None
    pending = None
    start = em + 1 if fill == "close" else em
    for m in range(start, r.eod_bar + 1):
        traded = not math.isnan(c[m])
        if pending is not None and fill == "real" and traded:
            return float(o[m]), pending, m
        if traded:
            last_px = float(c[m])
            held = m - em
            # late take-profit: a resting sale at its level once switched on
            late_on = r.late_after is not None and held >= r.late_after
            if late_on:
                lvl = raw * (1 + r.late_frac)
                if late_prev is None and last_px >= lvl and m > start:
                    late_prev = True
                    return last_px, "LATE_TP", m
                late_prev = True
                hi_m = h[m] if fill == "real" else c[m]
                if hi_m >= lvl:
                    return (max(float(o[m]), lvl) if fill == "real" else lvl), "LATE_TP", m
            # stop ladder: the level from the best price so far (before this minute)
            stop_lv = max(stop_lv, r.level(peak, held))
            stop_px = raw * (1 + stop_lv)
            lo_m = l[m] if fill == "real" else c[m]
            if lo_m <= stop_px:
                name = "STOP" if stop_lv < -1e-9 else ("BE" if stop_lv <= 1e-9 else "TRAIL")
                if fill == "real":
                    return min(float(o[m]), stop_px) if m > em else stop_px, name, m
                return float(c[m]), name, m
            peak = max(peak, (h[m] if fill == "real" else c[m]) / raw - 1)
        # v19 loser exits, on a closed index minute other than the last
        if sig_min is not None and m < r.eod_bar and pending is None:
            ic = day.c[m]
            held = m - sig_m
            back = ic < far if right == "CE" else ic > far
            tol = r.failed_k * sig_min * math.sqrt(max(held, 1)) * brk
            failed = ic < brk - tol if right == "CE" else ic > brk + tol
            if back or failed:
                why = "REVERSE_BRK" if back else "FAILED_BRK"
                if fill == "close":
                    return (float(c[m]) if traded else last_px), why, m
                pending = why
    # flat at the 15:09 bar's close (last traded price)
    for m in range(r.eod_bar, -1, -1):
        if not math.isnan(c[m]):
            return float(c[m]), "EOD", r.eod_bar
    return last_px, "EOD", r.eod_bar


def run(sym: str, r: Rules, fill: str = "real", start: date | None = None, end: date | None = None,
        source: str = "tm", lot: int | None = None, balance: float = 50_000.0, compound: bool = False,
        costs: Costs | None = None, bars_fn=None) -> list[Trade]:
    from research.runner import LOT
    lot = lot or LOT[sym]
    costs = costs or Costs(exchange=D.EXCHANGE[sym])
    idx = D.load_index(sym)
    days = sorted(idx)
    exps = D.expiries(sym)
    cache: dict = {}

    def default_bars(d):
        def get(e, k, right):
            key = (e, d)
            if key not in cache:
                try:
                    cache.clear() if len(cache) > 8 else None
                    cache[key] = D.load_expiry(sym, e, source).get(d)
                except FileNotFoundError:
                    cache[key] = None
            ch = cache[key]
            return ch.get(k, right) if ch is not None else None
        return get

    trades = []
    bal = balance
    for j in range(1, len(days)):
        d = days[j]
        if (start and d < start) or (end and d > end):
            continue
        get = bars_fn(d) if bars_fn else default_bars(d)
        t = gk_day(sym, idx[d], idx[days[j - 1]].c, exps, get, r, fill, costs, lot, bal if compound else balance)
        if t:
            trades.append(t)
            if compound:
                bal += t.net
    return trades


def with_(r: Rules, **kw) -> Rules:
    return replace(r, **kw)
