"""Round 9: intraday frameworks on the index itself, traded through index ETFs
(NIFTYBEES for NIFTY, BANKBEES for BANKNIFTY) on intraday margin.

Prices: the validated one-minute index series (the ETFs track their index with
daily-return correlation ~0.97-0.98). Long or short (MIS). Signal on a bar's
close, entry at the next bar's open; stops and targets checked on each bar's
high/low (stop assumed first if both inside one bar; a gap through fills at the
open); time exit at the 15:15 bar close unless stated.

Costs per trade, Rs 1,50,000 exposure (3x on Rs 50,000): brokerage min(Rs 20,
0.03%) per order, STT 0.025% on the sell side, exchange 0.00297%, SEBI
0.0001%, stamp 0.003% on the buy, GST 18% on brokerage+exchange+SEBI, and
slippage 0.03% per side (ETF spread and premium/discount allowance).
"""
from __future__ import annotations

import math

import numpy as np

from research import data as D
from research.data import hm2m

EXPO = 150_000.0
SLIP = 0.0003


def cost_rs(entry, exit_, side):
    q = EXPO / entry
    buy_px, sell_px = (entry, exit_) if side > 0 else (exit_, entry)
    tb, ts = buy_px * q, sell_px * q
    brk = min(20.0, 0.0003 * tb) + min(20.0, 0.0003 * ts)
    exch = (tb + ts) * 0.0000297
    sebi = (tb + ts) * 1e-6
    return brk + exch + sebi + ts * 0.00025 + tb * 0.00003 + 0.18 * (brk + exch + sebi)


def trade(day, side, m, p, spot_exit=None, d=None):
    """Enter at bar m+1 open; manage to exit. Returns dict or None."""
    em = m + 1
    if em >= D.N_MIN:
        return None
    e_raw = day.o[em]
    e = e_raw * (1 + SLIP * side)
    stop = e_raw * (1 - side * p["stop"]) if p.get("stop") else None
    if p.get("stop_px") is not None:
        stop = p["stop_px"]
    tgt = e_raw * (1 + side * p["tgt"]) if p.get("tgt") else (p.get("tgt_px"))
    best = e_raw
    force = hm2m(*p.get("force", (15, 15)))
    for mm in range(em, force + 1):
        o, h, l, c = day.o[mm], day.h[mm], day.l[mm], day.c[mm]
        adverse = l if side > 0 else h
        favour = h if side > 0 else l
        if stop is not None and (adverse - stop) * side <= 0:
            px = stop if mm == em or (o - stop) * side > 0 else o
            return _close(day, side, em, e, px, mm, "STOP", d)
        if tgt is not None and mm > em and (favour - tgt) * side >= 0:
            px = tgt if (o - tgt) * side < 0 else o
            return _close(day, side, em, e, px, mm, "TGT", d)
        best = max(best, h) if side > 0 else min(best, l)
        if p.get("trail") and stop is not None:
            new = best * (1 - side * p["trail"])
            stop = max(stop, new) if side > 0 else min(stop, new)
        if mm == force:
            return _close(day, side, em, e, c, mm, "TIME", d)
        if spot_exit is not None:
            r = spot_exit(mm)
            if r and mm + 1 < D.N_MIN:
                return _close(day, side, em, e, day.o[mm + 1], mm + 1, r, d)
    return _close(day, side, em, e, day.c[force], force, "TIME", d)


def _close(day, side, em, e, px_raw, xm, why, d):
    x = px_raw * (1 - SLIP * side)
    gross = side * (x / e - 1) * EXPO
    return {"d": d, "side": side, "em": em, "xm": xm, "e": e, "x": x, "why": why,
            "net": gross - cost_rs(e, x, side)}


def twap(day):
    return np.cumsum((day.h + day.l + day.c) / 3) / np.arange(1, D.N_MIN + 1)


# ── families ──────────────────────────────────────────────────────────────────
def f_orb(day, ctx, p):
    R = p["R"]
    hi, lo = day.h[:R].max(), day.l[:R].min()
    for m in range(R - 1, hm2m(*p.get("end", (12, 0))) + 1):
        if day.c[m] > hi:
            q = dict(p, stop_px=(lo if p["stop_at"] == "far" else (hi + lo) / 2))
            if p.get("tgt_r"):
                q["tgt_px"] = day.c[m] + p["tgt_r"] * (hi - lo)
            return [trade(day, 1, m, q, d=ctx["d"])]
        if day.c[m] < lo:
            q = dict(p, stop_px=(hi if p["stop_at"] == "far" else (hi + lo) / 2))
            if p.get("tgt_r"):
                q["tgt_px"] = day.c[m] - p["tgt_r"] * (hi - lo)
            return [trade(day, -1, m, q, d=ctx["d"])]
    return []


def f_donch(day, ctx, p):
    L = p["L"]
    closes = np.concatenate([ctx["prev_c"][-L:], day.c])
    off = len(closes) - D.N_MIN
    for m in range(hm2m(*p.get("start", (10, 14))), hm2m(*p.get("end", (13, 59))) + 1):
        w = closes[off + m - L: off + m]
        if day.c[m] > w.max():
            return [trade(day, 1, m, p, d=ctx["d"])]
        if day.c[m] < w.min():
            return [trade(day, -1, m, p, d=ctx["d"])]
    return []


def f_pullback(day, ctx, p):
    adr = ctx["adr"]
    tw = twap(day)
    for m in range(hm2m(10, 30), hm2m(14, 0) + 1):
        drift = (day.c[m] - day.o[0]) / (adr * day.o[0])
        frac = np.mean(day.c[:m] > tw[:m])
        band = p["band"] * adr * tw[m]
        if drift > p["k"] and frac > p["per"] and day.l[m] <= tw[m] + band and day.c[m] > tw[m]:
            return [trade(day, 1, m, dict(p, stop_px=tw[m] - band), d=ctx["d"])]
        if drift < -p["k"] and frac < 1 - p["per"] and day.h[m] >= tw[m] - band and day.c[m] < tw[m]:
            return [trade(day, -1, m, dict(p, stop_px=tw[m] + band), d=ctx["d"])]
    return []


def f_fade(day, ctx, p):
    adr = ctx["adr"]
    tw = twap(day)
    for m in range(hm2m(10, 0), hm2m(14, 30) + 1):
        dev = (day.c[m] - tw[m]) / (adr * tw[m])
        if dev > p["k"] and day.c[m] < day.c[m - 5]:
            return [trade(day, -1, m, dict(p, tgt_px=tw[m]), d=ctx["d"])]
        if dev < -p["k"] and day.c[m] > day.c[m - 5]:
            return [trade(day, 1, m, dict(p, tgt_px=tw[m]), d=ctx["d"])]
    return []


def f_imom(day, ctx, p):
    pc = ctx["prev_c"][-1]
    r1 = day.c[hm2m(9, 44)] / pc - 1
    m = hm2m(*p.get("at", (14, 59)))
    if p.get("full"):
        r1 = day.c[m] / pc - 1
    if abs(r1) < p.get("thr", 0) * ctx["adr"]:
        return []
    return [trade(day, 1 if r1 > 0 else -1, m, dict(p, force=(15, 25)), d=ctx["d"])]


def f_noise(day, ctx, p):
    sig = ctx["na_sigma"]
    if sig is None:
        return []
    pc = ctx["prev_c"][-1]
    up = max(day.o[0], pc) * (1 + p["mult"] * sig)
    dn = min(day.o[0], pc) * (1 - p["mult"] * sig)
    tw = twap(day)
    out = []
    m = hm2m(9, 44)
    while m <= hm2m(14, 29) and len(out) < 3:
        if (m + 1) % p["every"] != 0:
            m += 1
            continue
        side = 1 if day.c[m] > up[m] else (-1 if day.c[m] < dn[m] else 0)
        if side:
            ex = (lambda mm, s=side: "BAND" if (s > 0 and day.c[mm] < max(up[mm], tw[mm])) or
                  (s < 0 and day.c[mm] > min(dn[mm], tw[mm])) else None)
            t = trade(day, side, m, p, spot_exit=ex, d=ctx["d"])
            if t:
                out.append(t)
                m = t["xm"] + 1
                continue
        m += 1
    return out


def f_gap(day, ctx, p):
    pc = ctx["prev_c"][-1]
    gap = day.o[0] / pc - 1
    if abs(gap) < p["g"] * ctx["adr"]:
        return []
    m = hm2m(*p.get("at", (9, 19)))
    if p["mode"] == "fade":
        side = -1 if gap > 0 else 1
        return [trade(day, side, m, dict(p, tgt_px=pc), d=ctx["d"])]
    side = 1 if gap > 0 else -1
    return [trade(day, side, m, p, d=ctx["d"])]


def f_drive(day, ctx, p):
    R = p["R"]
    mv = day.c[R - 1] / day.o[0] - 1
    if abs(mv) < p["k"] * ctx["adr"]:
        return []
    side = 1 if mv > 0 else -1
    stop_px = day.l[:R].min() if side > 0 else day.h[:R].max()
    return [trade(day, side, R - 1, dict(p, stop_px=stop_px), d=ctx["d"])]


FAMS = {"ORB": f_orb, "DONCH": f_donch, "PULLBACK": f_pullback, "FADE": f_fade, "IMOM": f_imom,
        "NOISE": f_noise, "GAP": f_gap, "DRIVE": f_drive}


def run(sym, fam, p, start, end):
    from research.runner import contexts
    idx = D.load_index(sym)
    ctxs = contexts(sym)
    days = sorted(idx)
    out = []
    for i in range(1, len(days)):
        d = days[i]
        if d < start or d > end:
            continue
        c = ctxs[d]
        if not math.isfinite(c["adr"]):
            continue
        ctx = dict(c, d=d, prev_c=idx[days[i - 1]].c)
        for t in FAMS[fam](idx[d], ctx, p):
            if t:
                out.append(t)
    return out


def stats(tr):
    if not tr:
        return {"n": 0, "pf": 0}
    x = np.array([t["net"] for t in tr])
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    s = np.sort(x)[::-1][3:]
    eq = np.cumsum(x)
    return {"n": len(x), "pf": round(w / l, 3) if l > 0 else 99, "ex3": round(s[s > 0].sum() / max(-s[s < 0].sum(), 1e-9), 3),
            "win": round(100 * (x > 0).mean(), 1), "net": round(x.sum()), "dd": round((eq - np.maximum.accumulate(eq)).min())}
