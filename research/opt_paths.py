"""Trade paths for the optimisation: every entry setting x contract choice.

Entry settings (signal): Donchian lookback, breakout clearance, entry window,
direction filter. Contract choices: days-to-expiry window, strikes in the
money. GK semantics: the first qualifying breakout of the day is the trade; if
its contract has no data or no fill, there is no trade that day.

Identical trades (same day, signal minute, side, contract) are stored once.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np

from research import data as D
from research import gk_port as G
from research import runner

FILTERS = ("none", "twap", "daydir", "gapdir", "trend20")


@dataclass
class PathSet:
    sym: str
    days: list
    IC: np.ndarray
    O: np.ndarray
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    day_of: np.ndarray
    sig_m: np.ndarray
    side: np.ndarray
    brk: np.ndarray
    far: np.ndarray
    sig: np.ndarray
    em_r: np.ndarray
    raw_r: np.ndarray
    em_c: np.ndarray
    raw_c: np.ndarray
    sets: dict          # (entry_key, contract_key) -> int array [ndays] of path index (-1 none)


def signal_table(sym: str, lookbacks, clearances, starts, ends, filters):
    """For each day and entry setting: (minute, side, hi, lo, spot) of the first qualifying breakout."""
    from numpy.lib.stride_tricks import sliding_window_view
    idx = D.load_index(sym)
    days = sorted(idx)
    dclose = np.array([idx[d].c[-1] for d in days])
    combos = list(itertools.product(lookbacks, clearances, starts, ends, filters))
    out = {}
    maxL = max(lookbacks)
    for i in range(21, len(days)):
        day = idx[days[i]]
        prev = idx[days[i - 1]].c
        closes = np.concatenate([prev[-maxL:], day.c])
        off = len(closes) - D.N_MIN
        cur = day.c
        tw = np.cumsum((day.h + day.l + day.c) / 3.0) / np.arange(1, D.N_MIN + 1)
        gap = day.o[0] - prev[-1]
        trend = dclose[i - 1] - dclose[i - 21:i - 1].mean()
        fmask = {
            "none": (np.ones(D.N_MIN, bool), np.ones(D.N_MIN, bool)),
            "twap": (cur > tw, cur < tw),
            "daydir": (cur > day.o[0], cur < day.o[0]),
            "gapdir": (np.full(D.N_MIN, gap > 0), np.full(D.N_MIN, gap < 0)),
            "trend20": (np.full(D.N_MIN, trend > 0), np.full(D.N_MIN, trend < 0)),
        }
        for Lb in lookbacks:
            win = sliding_window_view(closes[off - Lb: off + D.N_MIN - 1], Lb)
            hi_a, lo_a = win.max(axis=1), win.min(axis=1)
            for clr in clearances:
                up = cur > hi_a * (1 + clr)
                dn = cur < lo_a * (1 - clr)
                for flt in filters:
                    ce, pe = fmask[flt]
                    ok = (up & ce) | (dn & pe)
                    for st in starts:
                        for en in ends:
                            seg = ok[st: en + 1]
                            if not seg.any():
                                continue
                            m = st + int(np.argmax(seg))
                            side = 1 if (up[m] and ce[m]) else -1
                            out[(i, (Lb, clr, st, en, flt))] = (m, side, float(hi_a[m]), float(lo_a[m]), float(cur[m]))
    return days, combos, out


def build(sym: str, lookbacks=(90,), clearances=(0.0,), starts=(59,), ends=(284,), filters=("none",),
          dte_windows=((2, 6),), offsets=(3,), use_next: bool = True, source: str = "tm",
          max_days: int = 7) -> PathSet:
    idx = D.load_index(sym)
    days, combos, sig = signal_table(sym, lookbacks, clearances, starts, ends, filters)
    ch0 = runner.chains(sym, source, 0, max_days)
    ch1 = runner.chains(sym, source, 1, max_days) if use_next else {}
    step = D.STRIKE_STEP[sym]
    contracts = list(itertools.product(dte_windows, offsets))
    uniq: dict = {}
    rec = {k: [] for k in ("O", "H", "L", "C", "day_of", "sig_m", "side", "brk", "far", "sig", "em_r", "raw_r", "em_c", "raw_c")}
    sets = {}
    for combo in combos:
        for con in contracts:
            sets[(combo, con)] = np.full(len(days), -1, dtype=np.int32)
    for (i, combo), (m, side, hi, lo, cur) in sig.items():
        d = days[i]
        cands = []
        for ch in (ch0, ch1):
            hit = ch.get(d)
            if hit is not None and all(hit[0] != e for e, _ in cands):
                cands.append(hit)
        for con in contracts:
            (dmin, dmax), offn = con
            right = "CE" if side > 0 else "PE"
            k0 = G.target_strike(cur, right, offn, step)
            chosen = None
            for e, chain in sorted(cands, key=lambda x: x[0]):
                if not (dmin <= (e - d).days <= dmax):
                    continue
                for kk in (k0, k0 + step, k0 - step):
                    b = chain.get(kk, right)
                    if b is not None:
                        chosen = (e, kk, b)
                        break
                break  # GK: the first qualifying expiry only
            if chosen is None:
                continue
            e, kk, b = chosen
            key = (i, m, side, e, kk)
            if key not in uniq:
                em_r = -1
                for mm in range(m + 1, min(m + 4, D.N_MIN)):
                    if not math.isnan(b["o"][mm]):
                        em_r = mm
                        break
                raw_r = float(b["o"][em_r]) if em_r >= 0 else 0.0
                em_c = m if not math.isnan(b["c"][m]) else -1
                raw_c = float(b["c"][m]) if em_c >= 0 else 0.0
                px_iv = raw_r if raw_r > 0 else raw_c
                mins_left = (e - d).days * 1440 + (D.hm2m(15, 30) - (m + 1))
                iv = G.implied_vol(px_iv, cur, kk, mins_left / (365 * 1440), right) if px_iv > 0 else None
                uniq[key] = len(rec["O"])
                rec["O"].append(b["o"].astype(np.float32)); rec["H"].append(b["h"].astype(np.float32))
                rec["L"].append(b["l"].astype(np.float32)); rec["C"].append(b["c"].astype(np.float32))
                rec["day_of"].append(i); rec["sig_m"].append(m); rec["side"].append(side)
                rec["brk"].append(hi if side > 0 else lo); rec["far"].append(lo if side > 0 else hi)
                rec["sig"].append(iv / math.sqrt(G.TRADING_MIN_PER_YEAR) if iv else 0.0)
                rec["em_r"].append(em_r); rec["raw_r"].append(raw_r); rec["em_c"].append(em_c); rec["raw_c"].append(raw_c)
            sets[(combo, con)][i] = uniq[key]
    IC = np.stack([idx[d].c for d in days]).astype(np.float64)
    arr = {k: np.array(v) for k, v in rec.items()}
    return PathSet(sym, days, IC,
                   np.stack(arr["O"]) if len(arr["O"]) else np.zeros((0, D.N_MIN), np.float32),
                   np.stack(arr["H"]) if len(arr["H"]) else np.zeros((0, D.N_MIN), np.float32),
                   np.stack(arr["L"]) if len(arr["L"]) else np.zeros((0, D.N_MIN), np.float32),
                   np.stack(arr["C"]) if len(arr["C"]) else np.zeros((0, D.N_MIN), np.float32),
                   arr["day_of"].astype(np.int32), arr["sig_m"].astype(np.int32), arr["side"].astype(np.int32),
                   arr["brk"].astype(np.float64), arr["far"].astype(np.float64), arr["sig"].astype(np.float64),
                   arr["em_r"].astype(np.int32), arr["raw_r"].astype(np.float64),
                   arr["em_c"].astype(np.int32), arr["raw_c"].astype(np.float64), sets)


def build_cross(sig_sym: str, inst_sym: str, offsets=(3,), dte_windows=((2, 6),), **entry) -> PathSet:
    """Signal from one index (e.g. NIFTY), options on another (e.g. SENSEX), same day.

    The strike is set from the instrument index at the signal minute; the
    failed-breakout exit reads the signal index (its levels and closes)."""
    entry = {**dict(lookbacks=(90,), clearances=(0.0,), starts=(59,), ends=(284,), filters=("none",)), **entry}
    sdays, combos, sig = signal_table(sig_sym, entry["lookbacks"], entry["clearances"], entry["starts"], entry["ends"], entry["filters"])
    iidx = D.load_index(inst_sym)
    sidx = D.load_index(sig_sym)
    ch0 = runner.chains(inst_sym, "tm", 0)
    ch1 = runner.chains(inst_sym, "tm", 1)
    step = D.STRIKE_STEP[inst_sym]
    contracts = list(itertools.product(dte_windows, offsets))
    uniq, sets = {}, {}
    rec = {k: [] for k in ("O", "H", "L", "C", "day_of", "sig_m", "side", "brk", "far", "sig", "em_r", "raw_r", "em_c", "raw_c")}
    for combo in combos:
        for con in contracts:
            sets[(combo, con)] = np.full(len(sdays), -1, dtype=np.int32)
    for (i, combo), (m, side, hi, lo, cur_sig) in sig.items():
        d = sdays[i]
        if d not in iidx:
            continue
        cur = float(iidx[d].c[m])
        cands = []
        for ch in (ch0, ch1):
            hit = ch.get(d)
            if hit is not None and all(hit[0] != e for e, _ in cands):
                cands.append(hit)
        for con in contracts:
            (dmin, dmax), offn = con
            right = "CE" if side > 0 else "PE"
            k0 = G.target_strike(cur, right, offn, step)
            chosen = None
            for e, chain in sorted(cands, key=lambda x: x[0]):
                if not (dmin <= (e - d).days <= dmax):
                    continue
                for kk in (k0, k0 + step, k0 - step):
                    b = chain.get(kk, right)
                    if b is not None:
                        chosen = (e, kk, b)
                        break
                break
            if chosen is None:
                continue
            e, kk, b = chosen
            key = (i, m, side, e, kk)
            if key not in uniq:
                em_r = next((mm for mm in range(m + 1, min(m + 4, D.N_MIN)) if not math.isnan(b["o"][mm])), -1)
                raw_r = float(b["o"][em_r]) if em_r >= 0 else 0.0
                em_c = m if not math.isnan(b["c"][m]) else -1
                raw_c = float(b["c"][m]) if em_c >= 0 else 0.0
                px_iv = raw_r if raw_r > 0 else raw_c
                mins_left = (e - d).days * 1440 + (D.hm2m(15, 30) - (m + 1))
                iv = G.implied_vol(px_iv, cur, kk, mins_left / (365 * 1440), right) if px_iv > 0 else None
                uniq[key] = len(rec["O"])
                for nm, arr in (("O", "o"), ("H", "h"), ("L", "l"), ("C", "c")):
                    rec[nm].append(b[arr].astype(np.float32))
                rec["day_of"].append(i); rec["sig_m"].append(m); rec["side"].append(side)
                rec["brk"].append(hi if side > 0 else lo); rec["far"].append(lo if side > 0 else hi)
                rec["sig"].append(iv / math.sqrt(G.TRADING_MIN_PER_YEAR) if iv else 0.0)
                rec["em_r"].append(em_r); rec["raw_r"].append(raw_r); rec["em_c"].append(em_c); rec["raw_c"].append(raw_c)
            sets[(combo, con)][i] = uniq[key]
    IC = np.stack([sidx[d].c for d in sdays]).astype(np.float64)
    arr = {k: np.array(v) for k, v in rec.items()}
    return PathSet(inst_sym, sdays, IC, np.stack(arr["O"]), np.stack(arr["H"]), np.stack(arr["L"]), np.stack(arr["C"]),
                   arr["day_of"].astype(np.int32), arr["sig_m"].astype(np.int32), arr["side"].astype(np.int32),
                   arr["brk"].astype(np.float64), arr["far"].astype(np.float64), arr["sig"].astype(np.float64),
                   arr["em_r"].astype(np.int32), arr["raw_r"].astype(np.float64), arr["em_c"].astype(np.int32),
                   arr["raw_c"].astype(np.float64), sets)
