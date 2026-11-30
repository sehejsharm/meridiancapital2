"""NIFTY 50 stock options: breakout entries x expiry window x strike x exits,
pooled across stocks, streamed one stock at a time.

* Data: TradeMarkk stocks_options (1-minute option bars, per monthly expiry;
  Jul 2021 - Mar 2024 and Sep 2025 - Jul 2026, ~30 sessions per contract).
  There is no stock price series, so each stock's minute price is rebuilt by
  put-call parity from its own options: F = K + C - P at the strike whose call
  and put are closest in price (both traded within the last 5 minutes), from
  the nearest expiry (the next one on expiry day). This is the forward, not the
  spot; carry over a month is a few tenths of a percent and does not change a
  breakout or the at-the-money strike.
* Trades: one per stock per day (the first qualifying breakout), sized at a
  fixed Rs 20,000 of premium so stocks of different prices and lot sizes weigh
  equally; charges per order as for index options (NSE), slippage 0.5% of
  price (min Rs 0.10) on every fill.
* Statistics are accumulated per (entry x contract, exit) without keeping
  every trade: wins, losses, count, the three best trades, and half-year sums.
"""
from __future__ import annotations

import glob
import itertools
import math
import os
from datetime import date

import numpy as np
import pandas as pd

from research import data as D
from research import gk_port as G
from research import opt_kernel as K
from research.opt_paths import PathSet

ROOT = os.path.join(D.DATA, "hf", "thetrademarkk", "stocks_options")
NSE = 0.0003503
PREMIUM_RS = 20_000.0


def stock_days(stock: str):
    """{date: (expiry chains sorted by expiry)} and the synthetic minute price per day."""
    files = sorted(glob.glob(os.path.join(ROOT, stock, "*.parquet")))
    by_day: dict = {}
    for f in files:
        e = date.fromisoformat(os.path.basename(f)[:10])
        try:
            x = pd.read_parquet(f, columns=["timestamp", "open", "high", "low", "close", "volume", "strike", "option_type"])
        except Exception:
            continue
        x["strike"] = x["strike"].round().astype(int)
        for d, ch in D._chains_from_frame(x).items():
            if d <= e:
                by_day.setdefault(d, []).append((e, ch))
    days = sorted(by_day)
    synth = {}
    for d in days:
        chs = sorted(by_day[d], key=lambda t: t[0])
        e, ch = chs[0]
        if e == d and len(chs) > 1:
            e, ch = chs[1]
        s = _parity(ch)
        if s is not None:
            synth[d] = s
    return by_day, synth


def _ffill_limit(a: np.ndarray, lim: int = 5) -> np.ndarray:
    out = a.copy()
    last, age = np.nan, 10 ** 9
    for i in range(len(out)):
        if not math.isnan(out[i]):
            last, age = out[i], 0
        else:
            age += 1
            out[i] = last if age <= lim else np.nan
    return out


def _parity(ch) -> np.ndarray | None:
    ks = [k for k in ch.strikes if ch.get(k, "CE") is not None and ch.get(k, "PE") is not None]
    if len(ks) < 2:
        return None
    C = np.stack([_ffill_limit(ch.get(k, "CE")["c"]) for k in ks])
    P = np.stack([_ffill_limit(ch.get(k, "PE")["c"]) for k in ks])
    F = np.array(ks)[:, None] + C - P
    gap = np.abs(C - P)
    gap = np.where(np.isnan(gap), np.inf, gap)
    best = gap.argmin(axis=0)
    f = F[best, np.arange(D.N_MIN)]
    ok = np.isfinite(gap.min(axis=0))
    f = np.where(ok, f, np.nan)
    if ok.sum() < 300:
        return None
    return pd.Series(f).ffill().bfill().to_numpy()


def strike_step(ch) -> int:
    ks = np.array(ch.strikes)
    if len(ks) < 3:
        return 0
    d = np.diff(ks)
    return int(np.median(d[d > 0]))


def build_stock(stock, entries, contracts, slip_min=0.1):
    """PathSet for one stock; days are (stock, date) and IC is the synthetic price."""
    by_day, synth = stock_days(stock)
    days = [d for d in sorted(synth)]
    if len(days) < 25:
        return None
    rec = {k: [] for k in ("O", "H", "L", "C", "day_of", "sig_m", "side", "brk", "far", "sig", "em_r", "raw_r", "em_c", "raw_c")}
    sets = {(en, con): np.full(len(days), -1, dtype=np.int32) for en in entries for con in contracts}
    uniq = {}
    maxL = max(e[0] for e in entries)
    for i in range(1, len(days)):
        d, dp = days[i], days[i - 1]
        if (d - dp).days > 5:          # a gap in the data: no previous session to read the channel from
            continue
        cur_all = synth[d]
        closes = np.concatenate([synth[dp][-maxL:], cur_all])
        off = len(closes) - D.N_MIN
        tw = np.cumsum(cur_all) / np.arange(1, D.N_MIN + 1)
        gap = cur_all[0] - synth[dp][-1]
        chs = sorted(by_day[d], key=lambda t: t[0])
        from numpy.lib.stride_tricks import sliding_window_view
        chan = {}
        for (Lb, clr, st, en, flt) in entries:
            if Lb not in chan:
                w = sliding_window_view(closes[off - Lb: off + D.N_MIN - 1], Lb)
                chan[Lb] = (w.max(axis=1), w.min(axis=1))
            hi_a, lo_a = chan[Lb]
            up = cur_all > hi_a * (1 + clr)
            dn = cur_all < lo_a * (1 - clr)
            ce = np.broadcast_to({"none": True, "twap": cur_all > tw, "gapdir": gap > 0}[flt], (D.N_MIN,))
            pe = np.broadcast_to({"none": True, "twap": cur_all < tw, "gapdir": gap < 0}[flt], (D.N_MIN,))
            ok = (up & ce) | (dn & pe)
            seg = ok[st: en + 1]
            if not np.any(seg):
                continue
            m = st + int(np.argmax(seg))
            side = 1 if (up[m] and ce[m]) else -1
            spot = float(cur_all[m])
            for con in contracts:
                (dmin, dmax), offn = con
                right = "CE" if side > 0 else "PE"
                pick = next(((e, ch) for e, ch in chs if dmin <= (e - d).days <= dmax), None)
                if pick is None:
                    continue
                e, ch = pick
                step = strike_step(ch)
                if step <= 0:
                    continue
                k0 = G.target_strike(spot, right, offn, step)
                hit = next(((kk, ch.get(kk, right)) for kk in (k0, k0 + step, k0 - step) if ch.get(kk, right) is not None), None)
                if hit is None:
                    continue
                kk, b = hit
                key = (i, m, side, e, kk)
                if key not in uniq:
                    em_r = next((mm for mm in range(m + 1, min(m + 4, D.N_MIN)) if not math.isnan(b["o"][mm])), -1)
                    raw_r = float(b["o"][em_r]) if em_r >= 0 else 0.0
                    em_c = m if not math.isnan(b["c"][m]) else -1
                    raw_c = float(b["c"][m]) if em_c >= 0 else 0.0
                    px_iv = raw_r or raw_c
                    mins_left = (e - d).days * 1440 + (D.hm2m(15, 30) - (m + 1))
                    iv = G.implied_vol(px_iv, spot, kk, mins_left / (365 * 1440), right) if px_iv > 0 else None
                    uniq[key] = len(rec["O"])
                    for nm, a in (("O", "o"), ("H", "h"), ("L", "l"), ("C", "c")):
                        rec[nm].append(b[a].astype(np.float32))
                    rec["day_of"].append(i); rec["sig_m"].append(m); rec["side"].append(side)
                    rec["brk"].append(float(hi_a[m] if side > 0 else lo_a[m])); rec["far"].append(float(lo_a[m] if side > 0 else hi_a[m]))
                    rec["sig"].append(iv / math.sqrt(G.TRADING_MIN_PER_YEAR) if iv else 0.0)
                    rec["em_r"].append(em_r); rec["raw_r"].append(raw_r); rec["em_c"].append(em_c); rec["raw_c"].append(raw_c)
                sets[((Lb, clr, st, en, flt), con)][i] = uniq[key]
    if not rec["O"]:
        return None
    IC = np.stack([synth[d] for d in days]).astype(np.float64)
    a = {k: np.array(v) for k, v in rec.items()}
    return PathSet(stock, [(stock, d) for d in days], IC, np.stack(a["O"]), np.stack(a["H"]), np.stack(a["L"]), np.stack(a["C"]),
                   a["day_of"].astype(np.int32), a["sig_m"].astype(np.int32), a["side"].astype(np.int32),
                   a["brk"].astype(np.float64), a["far"].astype(np.float64), a["sig"].astype(np.float64),
                   a["em_r"].astype(np.int32), a["raw_r"].astype(np.float64), a["em_c"].astype(np.int32),
                   a["raw_c"].astype(np.float64), sets)


def net_rs(raw, exit_px, slip_pct=0.005, slip_min=0.1):
    """Net rupees of a Rs 20,000-premium position (fractional quantity)."""
    qty = PREMIUM_RS / np.maximum(raw, 0.05)
    e = raw + np.maximum(slip_min, slip_pct * raw)
    x = np.maximum(exit_px - np.maximum(slip_min, slip_pct * exit_px), 0.0)
    gross = (x - e) * qty

    def ch(price, sell):
        turn = price * qty
        ex = turn * NSE
        sebi = turn * 1e-6
        tax = turn * 0.0015 if sell else turn * 3e-5
        return 20.0 + ex + sebi + tax + 0.18 * (20.0 + ex + sebi)
    return gross - ch(e, False) - ch(x, True)


ENTRIES = list(itertools.product((30, 60, 90), (0.0, 0.001), (29, 59, 89), (284,), ("none", "twap", "gapdir")))
CONTRACTS = list(itertools.product(((0, 6), (7, 13), (14, 35)), (0, 1, 2)))
IS = (date(2021, 7, 1), date(2024, 3, 31))
OOS = (date(2025, 9, 1), date(2026, 7, 31))
HALVES = ["2021H2", "2022H1", "2022H2", "2023H1", "2023H2", "2024H1"]


def run_all(P, stocks=None, slip_pct=0.005):
    stocks = stocks or sorted(os.listdir(ROOT))
    stocks = [s for s in stocks if os.path.isdir(os.path.join(ROOT, s))]
    keys = [(en, con) for en in ENTRIES for con in CONTRACTS]
    S, J = len(keys), P.shape[0]
    acc = {f"{p}_{q}": np.zeros((S, J), np.float64) for p in ("is", "oos") for q in ("w", "l", "n")}
    top3 = {p: np.full((S, J, 3), -np.inf) for p in ("is", "oos")}
    hw = np.zeros((S, J, len(HALVES))); hl = np.zeros((S, J, len(HALVES)))
    for st in stocks:
        ps = build_stock(st, ENTRIES, CONTRACTS)
        if ps is None:
            continue
        px, rs, xm = K.run_all(ps.O, ps.H, ps.L, ps.C, ps.IC, ps.day_of, ps.sig_m, ps.side, ps.brk, ps.far, ps.sig,
                               ps.em_r, ps.raw_r, ps.em_c, ps.raw_c, P)
        net = np.where(rs > 0, net_rs(ps.raw_r[:, None], px, slip_pct), np.nan)
        dts = [d for _, d in ps.days]
        per = np.array(["is" if IS[0] <= d <= IS[1] else ("oos" if OOS[0] <= d <= OOS[1] else "") for d in dts])
        hk = np.array([f"{d.year}H{1 + (d.month > 6)}" for d in dts])
        for si, key in enumerate(keys):
            s = ps.sets[key]
            for pnm in ("is", "oos"):
                di = np.where((s >= 0) & (per == pnm))[0]
                if len(di) == 0:
                    continue
                nt = net[s[di]]
                valid = ~np.isnan(nt)
                ntz = np.where(valid, nt, 0.0)
                acc[f"{pnm}_w"][si] += np.where(ntz > 0, ntz, 0).sum(0)
                acc[f"{pnm}_l"][si] += -np.where(ntz < 0, ntz, 0).sum(0)
                acc[f"{pnm}_n"][si] += valid.sum(0)
                srt = -np.sort(-np.where(valid, nt, -np.inf), axis=0)[:3]
                merged = np.concatenate([top3[pnm][si].T, srt], axis=0)
                top3[pnm][si] = (-np.sort(-merged, axis=0)[:3]).T
                if pnm == "is":
                    for hi_, h in enumerate(HALVES):
                        m_ = hk[di] == h
                        if m_.any():
                            x = ntz[m_]
                            hw[si, :, hi_] += np.where(x > 0, x, 0).sum(0)
                            hl[si, :, hi_] += -np.where(x < 0, x, 0).sum(0)
        print(st, "paths", ps.O.shape[0], flush=True)
    return keys, acc, top3, hw, hl


def exit_subset():
    """384 exits: every exit dimension of the index grid, fewer levels."""
    from research.opt_stage2 import exit_grid
    G, P = exit_grid(0)
    m = (G.arm.isin([0.15, 9.0]) & G.trail.isin(["off", "gk", "wide"]) & G.late.isin(["off", "180_40"])
         & G.tp.isin([9.0, 0.8]) & G.brk.isin(["off", "gk"]) & G.hold.isin([9999, 120]) & (G.force == 354))
    return G[m].reset_index(drop=True), P[m.to_numpy()]
