"""Compiled exit engine for the optimisation (same rules as gk_port._walk).

One call evaluates every exit setting on every stored trade path. Parameter
vector per setting (index: meaning):

 0 fill        0 = realistic (lows/highs, next-bar fills), 1 = minute-close
 1 stop        starting stop, fraction below entry
 2 arm         gain at which the stop goes to entry (>= 9: off)
 3 trail_on    gain at which the trail switches on (>= 9: off)
 4 trail_start trail distance (fraction of entry) at entry
 5 trail_end   trail distance after narrow_min minutes
 6 narrow_min  minutes over which the trail narrows (0: always trail_end)
 7 runner_at   gain from which the stop rides runner_gap behind (>= 9: off)
 8 runner_gap
 9 late_after  minutes held before the late take-profit switches on (>= 9999: off)
10 late_frac   late take-profit level
11 tp_frac     fixed take-profit from entry (>= 9: off)
12 failed_k    v19 failed-breakout sigma multiple (0: off)
13 reverse_on  v19 exit when the index closes back past the channel's far edge
14 max_hold    minutes held before selling at the next open (>= 9999: off)
15 force_bar   bar whose close is the forced exit (15:09 bar = 354)

Reason codes: 1 STOP, 2 BE, 3 TRAIL, 4 LATE_TP, 5 TP, 6 REVERSE_BRK,
7 FAILED_BRK, 8 HOLD, 9 EOD, 0 no trade (no fill).
"""

from __future__ import annotations

import math

import numpy as np
from numba import njit, prange

NP = 16


@njit(cache=True)
def _width(p, held):
    ts, te, nm = p[4], p[5], p[6]
    if nm <= 0:
        return te
    s = max(ts, te)
    f = min(1.0, max(0.0, held / nm))
    return s + (te - s) * f


@njit(cache=True)
def _level(p, peak, held):
    w = _width(p, held)
    lv = -p[1]
    if peak >= p[2]:
        lv = max(lv, 0.0)
    if peak >= p[3]:
        lv = max(lv, peak - w)
    if peak >= p[7]:
        lv = max(lv, peak - min(p[8], w))
    return lv


@njit(cache=True)
def walk(o, h, l, c, ic, sig_m, side, brk, far, sig, em, raw, p):
    """One trade under one setting -> (exit price, reason, exit bar)."""
    if em < 0 or raw <= 0:
        return 0.0, 0, -1
    real = p[0] < 0.5
    force = int(p[15])
    peak = 0.0
    stop_lv = -p[1]
    last_px = raw
    late_prev = False
    pending = 0
    start = em if real else em + 1
    tp_px = raw * (1.0 + p[11]) if p[11] < 9 else 1e18
    for m in range(start, force + 1):
        traded = not math.isnan(c[m])
        if pending > 0 and real and traded:
            return o[m], pending, m
        if traded:
            last_px = c[m]
            held = m - em
            # late take-profit
            if p[9] < 9999 and held >= p[9]:
                lvl = raw * (1.0 + p[10])
                if (not late_prev) and last_px >= lvl and m > start:
                    return last_px, 4, m
                late_prev = True
                him = h[m] if real else c[m]
                if him >= lvl:
                    return (max(o[m], lvl) if real else lvl), 4, m
            # fixed take-profit (resting)
            if m > em or not real:
                him = h[m] if real else c[m]
                if him >= tp_px and (m > em or not real):
                    return (max(o[m], tp_px) if real else tp_px), 5, m
            lv = _level(p, peak, held)
            if lv > stop_lv:
                stop_lv = lv
            stop_px = raw * (1.0 + stop_lv)
            lom = l[m] if real else c[m]
            if lom <= stop_px:
                code = 1 if stop_lv < -1e-9 else (2 if stop_lv <= 1e-9 else 3)
                if real:
                    return (min(o[m], stop_px) if m > em else stop_px), code, m
                return c[m], code, m
            hv = (h[m] if real else c[m]) / raw - 1.0
            if hv > peak:
                peak = hv
        if pending == 0 and m < force:
            held_i = m - sig_m
            # max hold
            if p[14] < 9999 and (m - em) >= p[14]:
                if real:
                    pending = 8
                else:
                    return (c[m] if traded else last_px), 8, m
            elif p[12] > 0 or p[13] > 0.5:
                x = ic[m]
                back = (x < far) if side > 0 else (x > far)
                failed = False
                if p[12] > 0 and sig > 0:
                    tol = p[12] * sig * math.sqrt(max(held_i, 1)) * brk
                    failed = (x < brk - tol) if side > 0 else (x > brk + tol)
                if (back and p[13] > 0.5) or failed:
                    code = 6 if (back and p[13] > 0.5) else 7
                    if real:
                        pending = code
                    else:
                        return (c[m] if traded else last_px), code, m
    for m in range(force, -1, -1):
        if not math.isnan(c[m]):
            return c[m], 9, force
    return last_px, 9, force


@njit(parallel=True, cache=True)
def run_all(O, H, L, C, IC, day_of, sig_m, side, brk, far, sig, em_r, raw_r, em_c, raw_c, P):
    n, k = O.shape[0], P.shape[0]
    px = np.zeros((n, k))
    rs = np.zeros((n, k), dtype=np.int8)
    xm = np.zeros((n, k), dtype=np.int16)
    for t in prange(n):
        ic = IC[day_of[t]]
        for j in range(k):
            p = P[j]
            if p[0] < 0.5:
                a, b, cbar = walk(O[t], H[t], L[t], C[t], ic, sig_m[t], side[t], brk[t], far[t], sig[t], em_r[t], raw_r[t], p)
            else:
                a, b, cbar = walk(O[t], H[t], L[t], C[t], ic, sig_m[t], side[t], brk[t], far[t], sig[t], em_c[t], raw_c[t], p)
            px[t, j] = a
            rs[t, j] = b
            xm[t, j] = cbar
    return px, rs, xm


def net_per_lot(raw, exit_px, lot, exch_rate, slip_pct=0.005, slip_min=0.5, brokerage=20.0, stt=0.0015):
    """Net rupees per lot after slippage and charges, vectorised (raw: [n,1] or [n,k])."""
    slip_e = np.maximum(slip_min, slip_pct * raw)
    slip_x = np.maximum(slip_min, slip_pct * exit_px)
    e = raw + slip_e
    x = np.maximum(exit_px - slip_x, 0.0)
    gross = (x - e) * lot

    def ch(price, sell):
        turn = price * lot
        ex = turn * exch_rate
        sebi = turn * 1e-6
        tax = turn * stt if sell else turn * 3e-5
        return brokerage + ex + sebi + tax + 0.18 * (brokerage + ex + sebi)
    return gross - ch(e, False) - ch(x, True)


def default_params(**kw) -> np.ndarray:
    """GK v19.1 exits as a parameter vector."""
    p = dict(fill=0, stop=0.30, arm=0.20, trail_on=0.20, trail_start=0.275, trail_end=0.20, narrow_min=180,
             runner_at=0.90, runner_gap=0.10, late_after=180, late_frac=0.40, tp_frac=9.0, failed_k=1.0,
             reverse_on=1, max_hold=9999, force_bar=354)
    p.update(kw)
    keys = ["fill", "stop", "arm", "trail_on", "trail_start", "trail_end", "narrow_min", "runner_at", "runner_gap",
            "late_after", "late_frac", "tp_frac", "failed_k", "reverse_on", "max_hold", "force_bar"]
    return np.array([float(p[k]) for k in keys])


PARAM_KEYS = ["fill", "stop", "arm", "trail_on", "trail_start", "trail_end", "narrow_min", "runner_at", "runner_gap",
              "late_after", "late_frac", "tp_frac", "failed_k", "reverse_on", "max_hold", "force_bar"]
