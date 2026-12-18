"""Round 10: the owner's two intraday equity ideas, on bars WITH volume.

1. VWAP trend: on ``bar``-minute candles, compare the last close with the
   volume-weighted average price of the last ``win`` minutes (rolling, so with
   5-minute bars and win=60 it is the last 12 bars). Close above VWAP (by more
   than ``band``) -> long; below -> short, or flat when shorting is off. The
   comparison is made every ``check`` minutes (5 = every bar, 30 = on the
   half-hour). Exit when the opposite signal appears (reverse if shorts are
   on), or on the first-loss stop, or the trailing stop, or the target, or at
   15:15.
2. Moving-average crossover: fast vs slow average of bar closes; fast crosses
   above slow -> long, below -> short/flat. Optional volume filter: enter only
   when the signal bar's volume is ``vol`` x its usual level for that time of
   day. Same exits.

Fill model (same conventions as rounds 1-9): a signal is read on a bar's close
and filled at the NEXT bar's open; stops and targets are checked on each bar's
high/low, the stop assumed first if both sit inside one bar, a gap through the
level fills at the open; the trailing stop moves on a bar's extreme and applies
from the next bar. Everything is closed by the close of the 15:10-15:15 bar.
No new entry from a signal after 14:45.

Product and costs: intraday (MIS), so shorts are allowed; whole shares; Rs
``pos`` of stock per trade (default Rs 50,000, no leverage). Charges: brokerage
min(Rs 20, 0.03%) per order, STT 0.025% on the sell side, exchange 0.00297%,
SEBI 0.0001%, stamp 0.003% on the buy, GST 18% on brokerage + exchange + SEBI;
slippage ``slip`` per side (0.05% default; use ~0.03% for NIFTYBEES/BANKBEES).
"""
from __future__ import annotations

import numpy as np

from research import minute_bars as M

try:
    from numba import njit
except ImportError:  # the kernel also runs (slowly) as plain Python
    def njit(*a, **k):
        return (lambda f: f) if not a or not callable(a[0]) else a[0]

R_SIGNAL, R_STOP, R_TRAIL, R_TGT, R_TIME = 1, 2, 3, 4, 5
REASONS = {R_SIGNAL: "SIGNAL", R_STOP: "STOP", R_TRAIL: "TRAIL", R_TGT: "TGT", R_TIME: "TIME"}


@njit(cache=True)
def walk(o, h, l, c, k, want, evt, entry_ok, force_k, stop_f, trail_f, tgt_f,
         shorts, cross_only):
    """Bar-by-bar position walk for one symbol.

    want[i]: signal state read at bar i's close (+1 long, -1 short, 0 = no
    reading on this bar). evt[i]: True when that state just changed (a cross).
    entry_ok[i]: a new position may be opened from bar i's signal.
    stop_f / trail_f / tgt_f: per-bar fractions (value on the signal bar is
    used); 0 or NaN switches that exit off.
    Returns arrays: entry bar, exit bar, side, raw entry price, raw exit price, reason.
    """
    n = len(o)
    E = np.empty(n, np.int64); X = np.empty(n, np.int64); S = np.empty(n, np.int64)
    PE = np.empty(n); PX = np.empty(n); RS = np.empty(n, np.int64)
    nt = 0
    side = 0; ei = 0; ep = 0.0; stop = np.nan; tgt = np.nan; best = 0.0; trail = 0.0; init_stop = np.nan
    pend_exit = False; pend_side = 0
    p_stop = 0.0; p_trail = 0.0; p_tgt = 0.0
    for i in range(n):
        # 1. orders from the previous bar's signal, at this bar's open
        if pend_exit and side != 0:
            E[nt] = ei; X[nt] = i; S[nt] = side; PE[nt] = ep; PX[nt] = o[i]; RS[nt] = R_SIGNAL; nt += 1
            side = 0
        if pend_side != 0 and side == 0:
            side = pend_side; ei = i; ep = o[i]; best = o[i]
            stop = ep * (1 - side * p_stop) if p_stop > 0 else np.nan
            init_stop = stop
            tgt = ep * (1 + side * p_tgt) if p_tgt > 0 else np.nan
            trail = p_trail if p_trail > 0 else 0.0
        pend_exit = False; pend_side = 0
        # 2. stops and targets inside this bar
        if side != 0:
            adverse = l[i] if side > 0 else h[i]
            favour = h[i] if side > 0 else l[i]
            done = False
            if stop == stop and (adverse - stop) * side <= 0:
                px = o[i] if (i != ei and (o[i] - stop) * side < 0) else stop
                rs = R_STOP if stop == init_stop else R_TRAIL
                E[nt] = ei; X[nt] = i; S[nt] = side; PE[nt] = ep; PX[nt] = px; RS[nt] = rs; nt += 1
                side = 0; done = True
            elif tgt == tgt and (favour - tgt) * side >= 0:
                px = o[i] if (i != ei and (o[i] - tgt) * side > 0) else tgt
                E[nt] = ei; X[nt] = i; S[nt] = side; PE[nt] = ep; PX[nt] = px; RS[nt] = R_TGT; nt += 1
                side = 0; done = True
            if not done:
                if side > 0 and h[i] > best:
                    best = h[i]
                if side < 0 and l[i] < best:
                    best = l[i]
                if trail > 0:
                    ns = best * (1 - side * trail)
                    if stop != stop or (ns - stop) * side > 0:
                        stop = ns
        # 3. time exit
        if side != 0 and k[i] == force_k:
            E[nt] = ei; X[nt] = i; S[nt] = side; PE[nt] = ep; PX[nt] = c[i]; RS[nt] = R_TIME; nt += 1
            side = 0
        # 4. signal on this bar's close -> orders for the next open
        if k[i] >= force_k or want[i] == 0:
            continue
        w = want[i]
        if side != 0 and w == -side:
            pend_exit = True
        if side == 0 or pend_exit:
            fresh = evt[i] or not cross_only
            if fresh and entry_ok[i] and (w > 0 or shorts):
                pend_side = w
                p_stop = stop_f[i] if stop_f[i] == stop_f[i] else 0.0
                p_trail = trail_f[i] if trail_f[i] == trail_f[i] else 0.0
                p_tgt = tgt_f[i] if tgt_f[i] == tgt_f[i] else 0.0
    return E[:nt], X[:nt], S[:nt], PE[:nt], PX[:nt], RS[:nt]


# ── signals ───────────────────────────────────────────────────────────────────
def state_from_spread(spread: np.ndarray, band: float, read: np.ndarray):
    """Hysteresis state from (price - line)/line: +1 above +band, -1 below
    -band, unchanged inside the band. Read only on bars where ``read`` is True.
    Returns (want, evt) for ``walk``. The first reading of a segment is never
    an event (no cross has been seen yet)."""
    n = len(spread)
    want = np.zeros(n, np.int64); evt = np.zeros(n, np.bool_)
    _state(spread, band, read, want, evt)
    return want, evt


@njit(cache=True)
def _state(spread, band, read, want, evt):
    st = 0
    for i in range(len(spread)):
        x = spread[i]
        if x != x:          # indicator not warm yet (or a new segment): forget the state
            st = 0
            continue
        if not read[i]:
            continue
        new = st
        if x > band:
            new = 1
        elif x < -band:
            new = -1
        if new != 0:
            evt[i] = st != 0 and new != st
            st = new
            want[i] = st


def read_mask(b: M.Bars, check: int) -> np.ndarray:
    """Bars whose close falls on a ``check``-minute boundary from 09:15."""
    if check % b.bar:
        raise ValueError("check must be a multiple of the bar size")
    return ((b.k + 1) * b.bar) % check == 0


def window_mask(b: M.Bars, start=(9, 30), end=(14, 45)) -> np.ndarray:
    close_min = (b.k + 1) * b.bar          # minutes after 09:15 at the bar's close
    s = (start[0] - 9) * 60 + start[1] - 15
    e = (end[0] - 9) * 60 + end[1] - 15
    return (close_min >= s) & (close_min <= e)


def force_bar(b: M.Bars) -> int:
    """Last bar that closes at or before 15:15."""
    return 360 // b.bar - 1


def vwap_signal(b: M.Bars, win: int = 60, check: int = 5, band: float = 0.0, carry: bool = True):
    line = M.rolling_vwap(b, win, carry=carry)
    return state_from_spread(b.c / line - 1, band, read_mask(b, check))


def ma_signal(b: M.Bars, fast: int, slow: int, kind: str = "ema", band: float = 0.0, check: int | None = None):
    f, s = M.moving_average(b, fast, kind), M.moving_average(b, slow, kind)
    return state_from_spread(f / s - 1, band, read_mask(b, check or b.bar))


# ── trades, costs, statistics ─────────────────────────────────────────────────
def charges(buy_val, sell_val):
    brk = np.minimum(20.0, 0.0003 * buy_val) + np.minimum(20.0, 0.0003 * sell_val)
    exch = (buy_val + sell_val) * 0.0000297
    sebi = (buy_val + sell_val) * 1e-6
    return brk + exch + sebi + sell_val * 0.00025 + buy_val * 0.00003 + 0.18 * (brk + exch + sebi)


def _cached(b, name, fn):
    store = b.__dict__.setdefault("_cache", {})
    if name not in store:
        store[name] = fn(b)
    return store[name]


def simulate(b: M.Bars, want, evt, *, stop=0.01, trail=0.0, tgt=0.0, shorts=True, cross_only=True,
             vol_min: float = 0.0, stop_atr: float = 0.0, pos: float = 50_000.0, slip: float = 0.0005,
             start=(9, 30), end=(14, 45)) -> dict:
    """Run one setting. ``stop``/``trail``/``tgt`` are fractions of the entry
    price; with ``stop_atr`` > 0 the first-loss stop is instead that multiple of
    the previous 14 sessions' average daily range (per security, per day)."""
    n = len(b.c)
    ok = window_mask(b, start, end)
    if vol_min > 0:
        ok &= np.nan_to_num(_cached(b, "rv", M.rel_volume)) >= vol_min
    stop_f = stop_atr * _cached(b, "atr", M.atr_pct) if stop_atr > 0 else np.full(n, float(stop or 0.0))
    E, X, S, PE, PX, RS = walk(b.o, b.h, b.l, b.c, b.k.astype(np.int64), want, evt, ok, force_bar(b),
                               stop_f, np.full(n, float(trail or 0.0)), np.full(n, float(tgt or 0.0)),
                               bool(shorts), bool(cross_only))
    e = PE * (1 + slip * S)
    x = PX * (1 - slip * S)
    q = np.floor(pos / e)
    keep = q > 0
    E, X, S, e, x, q, RS = E[keep], X[keep], S[keep], e[keep], x[keep], q[keep], RS[keep]
    buy = np.where(S > 0, e, x) * q
    sell = np.where(S > 0, x, e) * q
    gross = S * (x - e) * q
    net = gross - charges(buy, sell)
    raw_gross = S * (PX[keep] / PE[keep] - 1) * q * PE[keep]   # before slippage and charges
    return {"date": b.dates[E], "eb": E, "xb": X, "side": S, "entry": e, "exit": x, "qty": q,
            "why": RS, "gross": raw_gross, "net": net}


def stats(t: dict, mask=None) -> dict:
    net = t["net"] if mask is None else t["net"][mask]
    gro = t["gross"] if mask is None else t["gross"][mask]
    if len(net) == 0:
        return {"n": 0, "pf": 0.0, "gpf": 0.0, "ex3": 0.0, "win": 0.0, "net": 0.0, "dd": 0.0, "bps": 0.0, "gbps": 0.0}
    val = (t["entry"] * t["qty"]) if mask is None else (t["entry"] * t["qty"])[mask]

    def pf(z):
        w, l_ = z[z > 0].sum(), -z[z < 0].sum()
        return float(w / l_) if l_ > 0 else 99.0
    s = np.sort(net)[::-1][3:]
    eq = np.cumsum(net)
    return {"n": int(len(net)), "pf": round(pf(net), 3), "gpf": round(pf(gro), 3),
            "ex3": round(pf(s), 3) if len(s) else 0.0, "win": round(100 * float((net > 0).mean()), 1),
            "net": round(float(net.sum())), "dd": round(float((eq - np.maximum.accumulate(eq)).min())),
            "bps": round(1e4 * float((net / val).mean()), 2), "gbps": round(1e4 * float((gro / val).mean()), 2)}


def by_half_year(t: dict) -> dict:
    d = t["date"].astype("datetime64[M]").astype(int)
    yr, mo = d // 12 + 1970, d % 12
    lab = np.array([f"{y}H{1 + (m >= 6)}" for y, m in zip(yr, mo)])
    return {h: stats(t, lab == h)["pf"] for h in sorted(set(lab))}
