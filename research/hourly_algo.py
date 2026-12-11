"""Round 10: hourly VWAP and moving-average crossover rules on liquid, volatile NSE equities / ETFs.

Data: ``research.hourly`` (Yahoo hourly bars with real volume, 150 most-traded NSE symbols as of
Oct-Dec 2023 plus NIFTYBEES / BANKBEES, Dec 2023 - Dec 2026).

Execution (deliberately slow, so no fast logic is needed): every decision is taken on an hourly bar's
close and filled at the next bar's open (10:15, 11:15, ... ), plus slippage. Stops are checked on each
bar's high/low (a gap through the stop fills at the open). Intraday (MIS) trades are flat at the open of
the 15:15 bar; the last entry is at the 14:15 open.

Universe each day, from data known the previous evening: top N symbols by 20-day median turnover,
optionally only the more volatile half of those by 14-day ATR%, optionally only names "in play" today
(cumulative volume up to the signal bar >= rv x its 20-day average for the same bars).

Portfolio, Rs 50,000 account:
* intraday (MIS, long and short): at most 3 open positions of Rs 80,000 each (4.8x, inside the 5x MIS
  limit); when more signals arrive on one bar than there is room for, the highest relative volume wins.
* swing (delivery, long only, no shorting in cash equity overnight): at most 3 positions of Rs 16,666.

Charges: intraday brokerage min(Rs 20, 0.03%) per order, STT 0.025% on the sell, exchange 0.00297%,
SEBI 0.0001%, stamp 0.003% on the buy, GST 18% on brokerage + fees; delivery as round 8 (STT 0.1% each
side, stamp 0.015%, DP Rs 15.93). Slippage 0.05% per fill (sensitivity at 0.10%).
"""
from __future__ import annotations

import itertools
import sys
from dataclasses import dataclass
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import equity as E
from research import hourly as H

NB = H.NB
IS = ("2024-03-01", "2025-06-30")
OOS = ("2025-07-01", "2026-12-10")
SLIP = 0.0005
MIS_POS, MIS_MAX = 80_000.0, 3
DEL_POS, DEL_MAX = 50_000.0 / 3, 3


# ── per-symbol features on the flattened hourly timeline ─────────────────────────────────────────────
@dataclass
class F:
    sym: str
    days: np.ndarray        # (T,) datetime64[D]
    o: np.ndarray           # (T*7,) flattened
    h: np.ndarray
    l: np.ndarray           # noqa: E741
    c: np.ndarray
    slot: np.ndarray        # (T*7,) 0..6
    di: np.ndarray          # (T*7,) day index into days
    vwap: np.ndarray        # session VWAP at each bar's close
    rvol: np.ndarray        # cumulative volume to this bar / 20-day average of the same
    atr: np.ndarray         # (T,) 14-day ATR in Rs, known at the open (previous days only)
    atrp: np.ndarray        # (T,) ATR / previous close
    turn20: np.ndarray      # (T,) 20-day median turnover, previous days only
    sma50: np.ndarray       # (T,) 50-day SMA of daily closes, previous days only
    pclose: np.ndarray      # (T,) previous close
    tp: np.ndarray          # typical price, flattened
    v: np.ndarray           # volume, flattened


def _shift(a, k=1):
    out = np.full_like(a, np.nan, dtype=float)
    out[k:] = a[:-k]
    return out


@lru_cache(maxsize=None)
def feats(sym) -> F | None:
    y = H.load(sym)
    if y is None or len(y.days) < 60:
        return None
    T = len(y.days)
    tp = (y.h + y.l + y.c) / 3
    vwap = np.cumsum(tp * y.v, axis=1) / np.maximum(np.cumsum(y.v, axis=1), 1)
    cumv = np.cumsum(y.v, axis=1)
    avg = pd.DataFrame(cumv).rolling(20, min_periods=15).mean().shift(1).to_numpy()
    rvol = cumv / avg
    dh, dl, dc = y.h.max(1), y.l.min(1), y.c[:, -1]
    pc = _shift(dc)
    tr = np.maximum(dh - dl, np.maximum(np.abs(dh - pc), np.abs(dl - pc)))
    atr = _shift(pd.Series(tr).rolling(14, min_periods=10).mean().to_numpy())
    turn20 = _shift(pd.Series(y.dturn).rolling(20, min_periods=15).median().to_numpy())
    sma50 = _shift(pd.Series(dc).rolling(50, min_periods=40).mean().to_numpy())
    return F(sym, y.days, y.o.ravel(), y.h.ravel(), y.l.ravel(), y.c.ravel(), np.tile(np.arange(NB), T),
             np.repeat(np.arange(T), NB), vwap.ravel(), rvol.ravel(), atr, atr / pc, turn20, sma50, pc,
             tp.ravel(), y.v.ravel())


@lru_cache(maxsize=1)
def calendar():
    """Cross-sectional turnover rank and ATR% rank per calendar day (previous-day information)."""
    syms = [s for s in H.symbols() if feats(s) is not None]
    alld = np.unique(np.concatenate([feats(s).days for s in syms]))
    TU = np.full((len(alld), len(syms)), np.nan)
    AP = np.full((len(alld), len(syms)), np.nan)
    for j, s in enumerate(syms):
        f = feats(s)
        ix = np.searchsorted(alld, f.days)
        TU[ix, j] = f.turn20
        AP[ix, j] = f.atrp
    trank = pd.DataFrame(TU).rank(axis=1, ascending=False).to_numpy()
    return syms, alld, TU, AP, trank


@lru_cache(maxsize=None)
def _uni(N, volhalf):
    syms, alld, TU, AP, trank = calendar()
    m = trank <= N
    if volhalf:
        with np.errstate(all="ignore"):
            med = np.nanmedian(np.where(m, AP, np.nan), axis=1)
        m &= AP >= med[:, None]
    return m


def universe_mask(sym, N, volhalf):
    """(T,) bool for this symbol's own days: in the top N by turnover (previous-day 20-day median), and
    optionally ATR% at or above the median ATR% of that top-N set."""
    syms, alld = calendar()[:2]
    f = feats(sym)
    return _uni(N, volhalf)[np.searchsorted(alld, f.days), syms.index(sym)] & np.isfinite(f.atr)


# ── indicators on the continuous hourly series ───────────────────────────────────────────────────────
def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def vwma(tp, v, n):
    return (pd.Series(tp * v).rolling(n, min_periods=n).sum() / pd.Series(v).rolling(n, min_periods=n).sum()).to_numpy()


def ma(f, kind, n):
    return ema(f.c, n) if kind == "EMA" else vwma(f.tp, f.v, n)


# ── signals: arrays over the flattened timeline, evaluated at each bar's close ──────────────────────
def signals(f, p):
    """Returns (enter_long, enter_short, exit_long, exit_short, stop_dist) arrays."""
    n = len(f.c)
    fam = p["fam"]
    atr = f.atr[f.di]
    zero = np.zeros(n, bool)
    stopd = np.full(n, np.nan)
    if p.get("stop"):
        stopd = p["stop"] * atr
    c, vw = f.c, f.vwap
    prev_c = np.r_[np.nan, c[:-1]]
    prev_vw = np.r_[np.nan, vw[:-1]]
    first = f.slot == 0
    if fam == "VWAP_TREND":
        d = p["d"] * atr
        above = c > vw + d
        below = c < vw - d
        if p["confirm"] == 2:
            el = above & np.r_[False, above[:-1]] & ~first
            es = below & np.r_[False, below[:-1]] & ~first
        else:   # fresh cross (or first bar of the day already on one side)
            el = above & (first | (prev_c <= prev_vw))
            es = below & (first | (prev_c >= prev_vw))
        xl, xs = c < vw, c > vw
        return el, es, xl, xs, stopd
    if fam == "VWAP_PULLBACK":
        o0 = f.o[f.di * NB]
        drift = (c - o0) / atr
        side_up = pd.Series((c > vw).astype(float)).groupby(f.di).cumsum().to_numpy() / (f.slot + 1)
        b = p["b"] * atr
        el = (drift > p["m"]) & (side_up >= 0.5) & (f.l <= vw + b) & (c > vw) & ~first
        es = (drift < -p["m"]) & (side_up <= 0.5) & (f.h >= vw - b) & (c < vw) & ~first
        xl, xs = c < vw - b, c > vw + b
        return el, es, xl, xs, np.full(n, np.nan) if not p.get("stop") else stopd
    if fam == "VWAP_FADE":
        dev = (c - vw) / atr
        rev_dn = c < f.o if p["rev"] else np.ones(n, bool)
        rev_up = c > f.o if p["rev"] else np.ones(n, bool)
        es = (dev > p["z"]) & rev_dn
        el = (dev < -p["z"]) & rev_up
        xl, xs = c >= vw, c <= vw           # target: back to VWAP
        return el, es, xl, xs, p["sz"] * atr
    if fam == "VWAP_EXT":   # follow-up (added after the grid): go WITH a fresh stretch beyond z x ATR from VWAP
        dev = (c - vw) / atr
        pdev = np.r_[np.nan, dev[:-1]]
        el = (dev > p["z"]) & (first | (pdev <= p["z"]))
        es = (dev < -p["z"]) & (first | (pdev >= -p["z"]))
        xl, xs = c < vw, c > vw
        return el, es, xl, xs, stopd
    if fam in ("MAX", "MAX_SWING"):
        fa, sl = ma(f, p["kind"], p["fast"]), ma(f, p["kind"], p["slow"])
        up = (fa > sl) & (np.r_[np.nan, fa[:-1]] <= np.r_[np.nan, sl[:-1]])
        dn = (fa < sl) & (np.r_[np.nan, fa[:-1]] >= np.r_[np.nan, sl[:-1]])
        el, es = up.copy(), dn.copy()
        if p.get("filt") == "VWAP":
            el &= c > vw
            es &= c < vw
        elif p.get("filt") == "TREND":
            el &= f.pclose[f.di] > f.sma50[f.di]
            es &= f.pclose[f.di] < f.sma50[f.di]
        if fam == "MAX_SWING":
            es = zero
        return el, es, dn, up, stopd
    raise ValueError(fam)


def trades_for(sym, p, start, end):
    """All candidate trades for one symbol (before the portfolio limit). One position per symbol."""
    f = feats(sym)
    if f is None:
        return []
    uni = universe_mask(sym, p["N"], p["volhalf"])
    el, es, xl, xs, stopd = signals(f, p)
    swing = p["fam"] == "MAX_SWING"
    rv = p.get("rv", 0)
    day_ok = (f.days >= np.datetime64(start)) & (f.days <= np.datetime64(end)) & uni
    ok = day_ok[f.di] & (f.slot <= (5 if swing else 4)) & (el | es)
    if rv:
        ok &= f.rvol >= rv
    n = len(f.c)
    ok[n - 1] = False
    O, Hh, L, C, DI, SL = f.o.tolist(), f.h.tolist(), f.l.tolist(), f.c.tolist(), f.di.tolist(), f.slot.tolist()
    XL, XS = xl.tolist(), xs.tolist()
    out = []
    busy_until = -1
    for g in np.flatnonzero(ok).tolist():
        if g < busy_until:
            continue
        side = 1 if el[g] else -1
        e_g = g + 1
        e_raw = O[e_g]
        stop = e_raw - side * stopd[g] if np.isfinite(stopd[g]) else None
        xg = None
        for h in range(e_g, n):
            if not swing and (DI[h] != DI[e_g] or SL[h] == 6):
                xg, xpx, why = h, O[h], "TIME"
                break
            if swing and DI[h] - DI[e_g] >= p["hold"]:
                xg, xpx, why = h, O[h], "TIME"
                break
            if stop is not None:
                adverse = L[h] if side > 0 else Hh[h]
                if (adverse - stop) * side <= 0:
                    xg, xpx, why = h, (O[h] if (O[h] - stop) * side <= 0 else stop), "STOP"
                    break
            if (XL[h] if side > 0 else XS[h]) and h + 1 < n:
                xg, xpx, why = h + 1, O[h + 1], "SIG"
                break
        if xg is None:
            break
        out.append((f.days[DI[e_g]], SL[e_g], f.days[DI[xg]], SL[xg], sym, side, e_raw, xpx, why,
                    float(f.rvol[g]) if np.isfinite(f.rvol[g]) else 0.0))
        busy_until = xg
    return out


def cost_mis(e, x, side, pos):
    buy, sell = (e, x) if side > 0 else (x, e)
    q = pos / e
    tb, ts = buy * q, sell * q
    brk = min(20, 0.0003 * tb) + min(20, 0.0003 * ts)
    exch, sebi = (tb + ts) * 0.0000297, (tb + ts) * 1e-6
    return brk + exch + sebi + ts * 0.00025 + tb * 0.00003 + 0.18 * (brk + exch + sebi)


def run(p, start, end, slip=SLIP):
    swing = p["fam"] == "MAX_SWING"
    pos, mx = (DEL_POS, DEL_MAX) if swing else (MIS_POS, MIS_MAX)
    cand = []
    for s in calendar()[0]:
        cand += trades_for(s, p, start, end)
    if not cand:
        return []
    # portfolio limit, in time order (entry day, entry slot), highest relative volume first
    df = pd.DataFrame(cand, columns=["day", "eslot", "xday", "xslot", "sym", "side", "e", "x", "why", "rvol"])
    dnum = lambda c: (pd.to_datetime(c) - pd.Timestamp("2000-01-01")).dt.days * 10  # noqa: E731
    df["ekey"] = dnum(df.day) + df.eslot
    df["xkey"] = dnum(df.xday) + df.xslot
    df = df.sort_values(["ekey", "rvol"], ascending=[True, False])
    open_x = []
    keep = []
    for r in df.itertuples():
        open_x = [k for k in open_x if k > r.ekey]
        if len(open_x) < mx:
            open_x.append(r.xkey)
            keep.append(r.Index)
    t = df.loc[keep].copy()
    e = t.e * (1 + slip * t.side)
    x = t.x * (1 - slip * t.side)
    t["gross"] = t.side * (x / e - 1) * pos
    if swing:
        q = pos / e
        t["cost"] = [E.charges(a, b, qq) for a, b, qq in zip(e, x, q)]
    else:
        t["cost"] = [cost_mis(a, b, sd, pos) for a, b, sd in zip(e, x, t.side)]
    t["net"] = t.gross - t.cost
    t["bps"] = t.gross / pos * 1e4
    return t


def stats(t):
    if t is None or len(t) == 0:
        return {"n": 0, "pf": 0.0}
    x = t.net.to_numpy()
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    s5 = np.sort(x)[::-1][5:]
    g = t.gross.to_numpy()
    eq = np.cumsum(x)
    hy = t.groupby(pd.to_datetime(t.day).dt.year.astype(str) + "H" + np.where(pd.to_datetime(t.day).dt.month <= 6, "1", "2")).net
    hpf = hy.apply(lambda z: z[z > 0].sum() / max(-z[z < 0].sum(), 1e-9))
    return {"n": len(x), "pf": round(w / max(l, 1e-9), 3), "pf_ex5": round(s5[s5 > 0].sum() / max(-s5[s5 < 0].sum(), 1e-9), 3),
            "gpf": round(g[g > 0].sum() / max(-g[g < 0].sum(), 1e-9), 3), "win": round(100 * (x > 0).mean(), 1),
            "gbps": round(t.bps.mean(), 1), "net": round(x.sum()), "dd": round((eq - np.maximum.accumulate(eq)).min()),
            "hy_pos": int((hpf > 1).sum()), "hy_n": len(hpf), "short%": round(100 * (t.side < 0).mean())}


# ── grid (fixed before any result was looked at) ─────────────────────────────────────────────────────
UNIS = [dict(N=N, volhalf=vh, rv=rv) for N, vh, rv in itertools.product([40, 150], [False, True], [0, 1.5])]


def grid():
    G = []
    for u, d, cf, st in itertools.product(UNIS, [0.0, 0.25], [1, 2], [None, 0.5]):
        G.append(dict(fam="VWAP_TREND", d=d, confirm=cf, stop=st, **u))
    for u, m, b in itertools.product(UNIS, [0.3, 0.6], [0.05, 0.15]):
        G.append(dict(fam="VWAP_PULLBACK", m=m, b=b, **u))
    for u, z, rev, sz in itertools.product(UNIS, [0.5, 0.75, 1.0], [False, True], [0.5]):
        G.append(dict(fam="VWAP_FADE", z=z, rev=rev, sz=sz, **u))
    for u, kind, (fa, sl), filt, st in itertools.product(UNIS, ["EMA", "VWMA"], [(3, 8), (5, 13), (8, 21), (13, 34)],
                                                          [None, "VWAP"], [None, 1.0]):
        G.append(dict(fam="MAX", kind=kind, fast=fa, slow=sl, filt=filt, stop=st, **u))
    for (N, vh), kind, (fa, sl), filt, hold in itertools.product([(40, False), (40, True), (150, False), (150, True)],
                                                                  ["EMA", "VWMA"], [(5, 13), (8, 21), (13, 34), (21, 55)],
                                                                  [None, "VWAP", "TREND"], [5, 20]):
        G.append(dict(fam="MAX_SWING", kind=kind, fast=fa, slow=sl, filt=filt, hold=hold, stop=None, N=N, volhalf=vh, rv=0))
    return G


def split(t):
    d = pd.to_datetime(t.day)
    return t[d <= pd.Timestamp(IS[1])], t[d >= pd.Timestamp(OOS[0])]


def grid_ext():
    """Follow-up grid, fixed after seeing VWAP_FADE lose ~50 bps gross per trade: the mirror rule."""
    return [dict(fam="VWAP_EXT", z=z, stop=st, **u) for u, z, st in itertools.product(UNIS, [0.5, 0.75, 1.0], [None, 0.5])]


def _one(p):
    calendar()
    out = {"p": p}
    t = run(p, IS[0], OOS[1])
    for tag, part in zip(("is", "oos"), split(t) if len(t) else ([], [])):
        out.update({f"{tag}_{k}": v for k, v in stats(part).items()})
    return out


def study(G=None, name="round10_grid"):
    G = G or grid()
    print(len(G), "settings", flush=True)
    calendar()
    with Pool(4) as pool:
        rows = pool.map(_one, G, chunksize=4)
    df = pd.DataFrame(rows)
    pp = pd.json_normalize(df.p)
    df = pd.concat([pp, df.drop(columns="p")], axis=1)
    out = f"{H.ROOT}/{name}.csv"
    df.to_csv(out, index=False)
    report(df)


def passes(df):
    return (df.is_n >= 150) & (df.is_pf >= 1.3) & (df.is_pf_ex5 >= 1.2) & (df.is_hy_pos >= 2)


def report(df):
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
    df = df.assign(ok=passes(df))
    print("\nFamily summary (median over settings; 'pass' = in-sample rule; held-back figures of the passers)")
    rows = []
    for fam, d in df.groupby("fam"):
        ok = d[d.ok]
        rows.append({"family": fam, "settings": len(d), "IS PF med": d.is_pf.median(), "IS gross PF med": d.is_gpf.median(),
                     "IS gross bps/trade": d.is_gbps.median(), "OOS PF med": d.oos_pf.median(), "pass IS": len(ok),
                     "passers OOS PF med": ok.oos_pf.median() if len(ok) else np.nan,
                     "passers OOS>1.3": int((ok.oos_pf > 1.3).sum()), "both>1.3 (any)": int(((d.is_pf > 1.3) & (d.oos_pf > 1.3)).sum())})
    print(pd.DataFrame(rows).round(2).to_string(index=False))
    cols = ["fam", "kind", "fast", "slow", "filt", "hold", "d", "confirm", "m", "b", "z", "rev", "stop", "N", "volhalf", "rv",
            "is_n", "is_pf", "is_pf_ex5", "is_gbps", "is_hy_pos", "oos_n", "oos_pf", "oos_pf_ex5", "oos_gbps", "oos_net", "oos_dd"]
    cols = [c for c in cols if c in df.columns]
    print("\nTop 25 by in-sample PF (n >= 150)")
    print(df[df.is_n >= 150].sort_values("is_pf", ascending=False).head(25)[cols].to_string(index=False))


if __name__ == "__main__":
    if sys.argv[1:] == ["study"]:
        study()
    elif sys.argv[1:] == ["ext"]:
        study(grid_ext(), "round10_ext")
    elif sys.argv[1:] == ["report"]:
        report(pd.read_csv(f"{H.ROOT}/round10_grid.csv"))
