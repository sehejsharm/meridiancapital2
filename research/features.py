"""Option-chain feature table (round 7): price, open interest, implied volatility.

At each decision bar (10:00 ... 14:30, every 15 minutes) for every session:

price      ret_5/15/30/60 (index log returns up to the bar), ret_open, gap,
           range_pos (0 = day low, 1 = day high so far), twap_dev, minute, dte
open int.  pcr (put OI / call OI, strikes within +/-band of spot), pcr_chg
           (change since 09:30), ce_oi_chg / pe_oi_chg (% since 09:30),
           d_maxce / d_maxpe (distance of spot to the largest call / put OI
           strike, % of spot)
volatility iv_atm (mean of ATM call and put implied vol), iv_chg (since
           09:30), skew (IV of the put ~1.5% below spot minus the call ~1.5%
           above)
labels     net rupees per lot of buying the ATM call / put at the next traded
           open and selling at the close of bar +30, +60 or 15:15
           (pnl_ce_30, pnl_pe_30, ... ; NaN if no fill)

Open interest is a snapshot (every 3 minutes in recent data); a zero means
no update and is carried forward. Everything at a bar uses only data up to
that bar's close.
"""
from __future__ import annotations

import math
import os
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import data as D
from research.opt_kernel import net_per_lot
from research.opt_eval import EXCH
from research.runner import LOT

DEC = list(range(D.hm2m(9, 59), D.hm2m(14, 29) + 1, 15))   # bars closing 10:00 ... 14:30
T0 = D.hm2m(9, 29)                                          # reference bar (closes 09:30)
EXIT_EOD = D.hm2m(15, 14)
BAND = {"SENSEX": 0.02, "NIFTY": 0.02, "BANKNIFTY": 0.03}


def _ncdf(x):
    from scipy.special import ndtr
    return ndtr(x)


def iv_vec(prem, s, k, t, is_call, r=0.065):
    """Vectorised Black-Scholes implied vol by bisection (NaN where impossible)."""
    prem, s, k, t = (np.asarray(a, float) for a in (prem, s, k, t))
    lo, hi = np.full(prem.shape, 1e-4), np.full(prem.shape, 5.0)
    t = np.maximum(t, 1 / (365 * 1440))

    def price(v):
        d1 = (np.log(s / k) + (r + 0.5 * v * v) * t) / (v * np.sqrt(t))
        d2 = d1 - v * np.sqrt(t)
        c = s * _ncdf(d1) - k * np.exp(-r * t) * _ncdf(d2)
        p = k * np.exp(-r * t) * _ncdf(-d2) - s * _ncdf(-d1)
        return np.where(is_call, c, p)
    ok = (prem > price(lo) - 1e-9) & (prem < price(hi)) & np.isfinite(prem) & (prem > 0)
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        up = price(mid) > prem
        hi = np.where(up, mid, hi)
        lo = np.where(up, lo, mid)
    return np.where(ok, 0.5 * (lo + hi), np.nan)


def _ffill(a):
    return pd.Series(a).ffill().to_numpy()


def _expiry_rows(args):
    sym, exp, days_for = args
    f = os.path.join(D.TM, "options", sym, f"{exp.isoformat()}.parquet")
    x = pd.read_parquet(f, columns=["timestamp", "open", "close", "open_interest", "strike", "option_type"])
    x["ts"] = D._naive_ist(x["timestamp"])
    x["m"] = D.minute_index(x["ts"])
    x = x[(x.m >= 0) & (x.m < D.N_MIN)].drop_duplicates(["ts", "strike", "option_type"], keep="last")
    x["d"] = x["ts"].dt.date
    idx = D.load_index(sym)
    days = sorted(idx)
    pos = {d: i for i, d in enumerate(days)}
    step = D.STRIKE_STEP[sym]
    lot, exr = LOT[sym], EXCH[D.EXCHANGE[sym]]
    rows = []
    for d, g in x.groupby("d"):
        if d not in days_for or d not in pos or pos[d] == 0:
            continue
        day = idx[d]
        prev = idx[days[pos[d] - 1]]
        lo_k, hi_k = day.o[0] * (1 - BAND[sym] * 1.5), day.o[0] * (1 + BAND[sym] * 1.5)
        g = g[(g.strike >= lo_k) & (g.strike <= hi_k)]
        if g.empty:
            continue
        arr = {}
        for (k, rt), gg in g.groupby(["strike", "option_type"]):
            o = np.full(D.N_MIN, np.nan); c = np.full(D.N_MIN, np.nan); oi = np.full(D.N_MIN, np.nan)
            mm = gg.m.to_numpy()
            o[mm] = gg.open.to_numpy(float); c[mm] = gg.close.to_numpy(float)
            v = gg.open_interest.to_numpy(float); v[v <= 0] = np.nan; oi[mm] = v
            arr[(int(k), rt)] = (o, _ffill(c), _ffill(oi), c)
        strikes = sorted({k for k, _ in arr})
        dte = sum(1 for z in days[pos[d] + 1: pos[d] + 10] if z <= exp)
        tw = np.cumsum((day.h + day.l + day.c) / 3) / np.arange(1, D.N_MIN + 1)
        mins_to_exp = lambda m: (exp - d).days * 1440 + (D.hm2m(15, 30) - (m + 1))
        for m in DEC:
            s = float(day.c[m])
            band = [k for k in strikes if abs(k - s) <= BAND[sym] * s]
            ce_oi = np.array([arr[(k, "CE")][2][m] if (k, "CE") in arr else np.nan for k in band])
            pe_oi = np.array([arr[(k, "PE")][2][m] if (k, "PE") in arr else np.nan for k in band])
            ce0 = np.array([arr[(k, "CE")][2][T0] if (k, "CE") in arr else np.nan for k in band])
            pe0 = np.array([arr[(k, "PE")][2][T0] if (k, "PE") in arr else np.nan for k in band])
            sce, spe, sce0, spe0 = np.nansum(ce_oi), np.nansum(pe_oi), np.nansum(ce0), np.nansum(pe0)
            atm = int(math.floor(s / step + 0.5) * step)
            r = {"sym": sym, "d": d, "m": m, "dte": dte, "expiry": exp}
            lc = day.c
            ext = np.concatenate([prev.c, day.c])   # reaches into the previous session; never past bar m
            me = len(prev.c) + m
            for h in (5, 15, 30, 60):
                assert me - h >= 0
                r[f"ret_{h}"] = math.log(ext[me] / ext[me - h])
            r["ret_open"] = math.log(lc[m] / day.o[0])
            r["gap"] = math.log(day.o[0] / prev.c[-1])
            hi_, lo_ = np.max(day.h[: m + 1]), np.min(day.l[: m + 1])
            r["range_pos"] = (lc[m] - lo_) / max(hi_ - lo_, 1e-9)
            r["twap_dev"] = math.log(lc[m] / tw[m])
            r["pcr"] = spe / sce if sce > 0 else np.nan
            r["pcr_chg"] = r["pcr"] - (spe0 / sce0) if sce0 > 0 and sce > 0 else np.nan
            r["ce_oi_chg"] = sce / sce0 - 1 if sce0 > 0 else np.nan
            r["pe_oi_chg"] = spe / spe0 - 1 if spe0 > 0 else np.nan
            if len(band) and np.isfinite(ce_oi).any():
                r["d_maxce"] = (band[int(np.nanargmax(ce_oi))] - s) / s
            if len(band) and np.isfinite(pe_oi).any():
                r["d_maxpe"] = (band[int(np.nanargmax(pe_oi))] - s) / s
            # implied vols
            t_yr = mins_to_exp(m) / (365 * 1440)
            tz = mins_to_exp(T0) / (365 * 1440)
            ivs = {}
            for nm, k, rt, mm, ss, tt in (("ce", atm, "CE", m, s, t_yr), ("pe", atm, "PE", m, s, t_yr),
                                          ("ce0", atm, "CE", T0, float(lc[T0]), tz), ("pe0", atm, "PE", T0, float(lc[T0]), tz)):
                if (k, rt) in arr:
                    ivs[nm] = float(iv_vec([arr[(k, rt)][1][mm]], [ss], [k], [tt], [rt == "CE"])[0])
            r["iv_atm"] = np.nanmean([ivs.get("ce", np.nan), ivs.get("pe", np.nan)])
            iv0 = np.nanmean([ivs.get("ce0", np.nan), ivs.get("pe0", np.nan)])
            r["iv_chg"] = r["iv_atm"] - iv0
            kp = int(math.floor(s * 0.985 / step + 0.5) * step); kc = int(math.floor(s * 1.015 / step + 0.5) * step)
            if (kp, "PE") in arr and (kc, "CE") in arr:
                ivp = iv_vec([arr[(kp, "PE")][1][m]], [s], [kp], [t_yr], [False])[0]
                ivc = iv_vec([arr[(kc, "CE")][1][m]], [s], [kc], [t_yr], [True])[0]
                r["skew"] = ivp - ivc
            # labels: buy ATM call / put at the next traded open, sell at +30, +60, 15:15 bar close
            for rt in ("CE", "PE"):
                if (atm, rt) not in arr:
                    continue
                o, cf, _, craw = arr[(atm, rt)]
                em = next((z for z in range(m + 1, min(m + 4, D.N_MIN)) if not math.isnan(o[z])), None)
                if em is None:
                    continue
                raw = o[em]
                r[f"prem_{rt.lower()}"] = raw
                for hn, xb in (("30", min(m + 30, EXIT_EOD)), ("60", min(m + 60, EXIT_EOD)), ("eod", EXIT_EOD)):
                    xp = cf[xb]
                    if np.isfinite(xp):
                        r[f"pnl_{rt.lower()}_{hn}"] = float(net_per_lot(np.array([raw]), np.array([xp]), lot, exr)[0])
            rows.append(r)
    return rows


def build(sym: str) -> pd.DataFrame:
    path = os.path.join(D.DATA, "cache", f"features_{sym}.parquet")
    if os.path.exists(path):
        return pd.read_parquet(path)
    exps = D.expiries(sym)
    idx = D.load_index(sym)
    by_exp: dict = {}
    for d in sorted(idx):
        e = D.nearest_expiry(exps, d, max_days=7)
        if e is not None:
            by_exp.setdefault(e, set()).add(d)
    jobs = [(sym, e, ds) for e, ds in by_exp.items()]
    with Pool(4) as pool:
        out = pool.map(_expiry_rows, jobs, chunksize=1)
    df = pd.DataFrame([r for rows in out for r in rows])
    df.to_parquet(path)
    return df


if __name__ == "__main__":
    for s in sys.argv[1:] or ["SENSEX", "NIFTY"]:
        df = build(s)
        print(s, df.shape, df.d.min(), df.d.max())
        print(df.describe().T[["count", "mean", "std"]].round(4).to_string())
