"""Day loop shared by the studies, with a compact per-symbol cache.

The cache keeps, for every trading day, the nearest weekly expiry's bars for
strikes within 12 steps of that day's index range: everything a premium-buying
strategy can choose, at a fraction of the memory of the full chain.
"""

from __future__ import annotations

import math
import os
import pickle
from datetime import date

import numpy as np

from research import data as D
from research.sim import Costs

CACHE_DIR = os.path.join(D.DATA, "cache")
LOT = {"SENSEX": 20, "NIFTY": 65, "BANKNIFTY": 30}


def build_cache(sym: str, source: str = "tm", skip: int = 0, width: int = 12, max_days: int = 7) -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"{sym}_{source}_s{skip}.pkl" if max_days == 7 or source == "tm" else
                        f"{sym}_{source}_s{skip}_m{max_days}.pkl")
    if os.path.exists(path):
        return path
    idx = D.load_index(sym)
    exps = D.expiries(sym, source)
    step = D.STRIKE_STEP[sym]
    out: dict[date, tuple[date, D.Chain]] = {}
    for d in sorted(idx):
        e = D.nearest_expiry(exps, d, max_days=max_days, skip=skip)
        if e is None:
            continue
        try:
            chains = D.load_expiry(sym, e, source)
        except FileNotFoundError:
            continue
        ch = chains.get(d)
        if ch is None:
            continue
        day = idx[d]
        lo, hi = np.min(day.l) - width * step, np.max(day.h) + width * step
        bars = {k: v for k, v in ch.bars.items() if lo <= k[0] <= hi}
        out[d] = (e, D.Chain(bars, sorted({k for (k, _) in bars})))
    with open(path, "wb") as f:
        pickle.dump(out, f, protocol=pickle.HIGHEST_PROTOCOL)
    return path


_CACHE: dict = {}


def chains(sym: str, source: str = "tm", skip: int = 0, max_days: int = 7):
    key = (sym, source, skip, max_days)
    if key not in _CACHE:
        with open(build_cache(sym, source, skip, max_days=max_days), "rb") as f:
            _CACHE[key] = pickle.load(f)
    return _CACHE[key]


def contexts(sym: str) -> dict[date, dict]:
    """Per-day facts known before the open: average daily range, trading DTE,
    and the noise-area sigma by minute (mean |close_t / open - 1| over the
    previous 14 sessions)."""
    idx = D.load_index(sym)
    days = sorted(idx)
    rng = np.array([(np.max(idx[d].h) - np.min(idx[d].l)) / idx[d].c[-1] for d in days])
    mv = np.stack([np.abs(idx[d].c / idx[d].o[0] - 1.0) for d in days])
    out = {}
    for i, d in enumerate(days):
        adr = float(np.mean(rng[max(0, i - 10): i])) if i >= 5 else float("nan")
        na = mv[i - 14: i].mean(axis=0) if i >= 14 else None
        out[d] = {"adr": adr, "i": i, "na_sigma": na}
    return out


def run(sym: str, fam, p: dict, start: date | None = None, end: date | None = None,
        source: str = "tm", costs: Costs | None = None, lot: int | None = None) -> list:
    costs = costs or Costs(exchange=D.EXCHANGE[sym])
    lot = lot or LOT[sym]
    idx = D.load_index(sym)
    ctxs = contexts(sym)
    ch = chains(sym, source)
    days = sorted(idx)
    pos = {d: i for i, d in enumerate(days)}
    trades = []
    for d in days:
        if (start and d < start) or (end and d > end):
            continue
        hit = ch.get(d)
        if hit is None:
            continue
        e, chain = hit
        # trading days left to expiry (0 on expiry day); the index calendar
        # holds every session, so a holiday is not counted
        dte = sum(1 for x in days[pos[d] + 1: pos[d] + 12] if x <= e)
        ctx = dict(ctxs[d], dte=dte, expiry=e)
        if not math.isfinite(ctx["adr"]):
            continue
        if "dte_ok" in p and dte not in p["dte_ok"]:
            continue
        trades.extend(fam(sym, idx[d], chain, ctx, p, costs, lot))
    return trades
