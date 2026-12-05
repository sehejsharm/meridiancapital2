"""Intraday strategy search on NSE ETF 1-minute data (2022-2026).

Goal set by the user: >= 80-100 % gross a year, profit factor > 1.3, frequent trades.

Two parts
---------
1. **Pre-open fade** (``fade``): NSE ETFs clear the 09:00-09:08 pre-open call auction away from fair
   value (retail after-market / SIP buy orders meet few sellers, market makers mostly stay out), and the
   price snaps back once continuous trading starts at 09:15.  Each morning the strategy rests two
   limit orders per ETF in the pre-open: SELL at ``R x (1 + k)`` and BUY at ``R x (1 - k)``, where ``R``
   is the previous official close (VWAP 15:00-15:29, known the evening before).  When the auction
   clears beyond a limit the order is filled - and we book the fill at OUR LIMIT, the worst price a
   call auction can give a filled limit order (our own order can push the clearing price to it).
   The position is closed with an intraday (MIS) market order worked over 09:16-09:30 (VWAP) less
   0.10 % slippage.  Size per order = leverage / (2 x number of ETFs) of equity, because a broker
   blocks margin for every resting order; capped at 5 % of the 09:15 bar's volume.
2. **Conventional intraday families** (``scan``): opening-range breakout, intraday momentum, gap fade,
   VWAP reversion and NIFTYBEES -> JUNIORBEES/BANKBEES lead-lag, each on a small grid.

Protocol: every choice is made on the design period 2022-01-03 .. 2023-12-31; 2024-01-01 .. 2026-11-13
is a holdout that is run once with the frozen choices.

Usage:  python -m research_loop.intraday_study --cache <pickle written by research_loop.minute_study>
"""
from __future__ import annotations

import argparse
import json
import os
import pickle

import numpy as np
import pandas as pd

from backtest.costs import leg_charges

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports", "preopen_fade")
DESIGN = ("2022-01-01", "2023-12-31")
HOLDOUT = ("2024-01-01", "2026-12-31")
CAPITAL = 50_000.0
SLIP = 0.001          # 0.10 % per market-order leg (measured half-spreads are 0.005-0.04 %)
CAP = 0.05            # at most 5 % of the 09:15 bar's volume (auction + first minute)
KGRID = [0.003, 0.004, 0.005, 0.006, 0.0075, 0.01, 0.0125, 0.015, 0.02]
SYMS = ["BANKBEES", "GOLDBEES", "JUNIORBEES", "MON100", "NIFTYBEES"]


# --------------------------------------------------------------------------- data
def frames(m: pd.DataFrame, d: dict) -> dict:
    """Date x symbol matrices of every price the fade needs."""
    syms = sorted(d)
    piv = lambda col, hh: m[m.hhmm == hh].pivot(index="date", columns="symbol", values=col).reindex(columns=syms)
    first = m[~m.duplicated(["symbol", "date"])]
    fr = {
        "A": pd.DataFrame({s: d[s].Open for s in syms}),                    # auction (official open)
        "R": pd.DataFrame({s: d[s].Close for s in syms}).shift(1),          # previous official close
        "vwap": pd.DataFrame({s: d[s].VWAP_0916_0930 for s in syms}),       # exit: worked 09:16-09:30
        "o916": piv("open", 916), "c1000": piv("close", 1000), "c1515": piv("close", 1515),
        "V": first.pivot(index="date", columns="symbol", values="volume").reindex(columns=syms),
    }
    idx = fr["A"].index
    return {k: v.reindex(idx) for k, v in fr.items()}


# --------------------------------------------------------------------------- the fade
def fade(fr: dict, k: dict, syms: list[str], lev: float = 1.0, start=None, end=None, fill: str = "limit",
         extra: float = 0.0, slip: float = SLIP, cost_mult: float = 1.0, cap: float = CAP,
         capital: float = CAPITAL, compound: bool = True, sides: str = "both", exit: str = "vwap",
         nofill: float = 0.0, one_side: bool = False, seed: int = 7, zvol: float = 0.0,
         concentrate: bool = False):
    """Daily pre-open fade.  Returns (trades DataFrame, daily equity Series).

    fill    'limit' = booked at our limit (worst case); 'auction' = at the printed auction price.
    extra   the auction must clear beyond the limit by this fraction to count as filled.
    nofill  probability that an order which should fill does not (random).
    zvol    widen each band to at least zvol x the trailing 20-day stdev of the real overnight gap (previous
            close -> 09:16 continuous open), measured on days up to t-1 only.  0 = fixed bands (v1).
    one_side  margin only the side the 09:07 indicative price points to (2x the size per order).
    concentrate  margin only the orders the 09:07 indicative prices show will fill: the day's leverage is split
            among them (an upside case: the indicative price can still move before the 09:08 match).
    """
    rng = np.random.default_rng(seed)
    A, R, X, V = (fr[c].loc[start:end, syms] for c in ("A", "R", exit, "V"))
    sig = (fr["o916"] / fr["R"] - 1).rolling(20, min_periods=10).std().shift(1).loc[start:end, syms]
    w = lev / (len(syms) * (1 if one_side else 2))
    E, eq, rows = capital, [], []
    for dt in A.index:
        base = E if compound else capital
        day = 0.0
        todo = []
        for s in syms:
            a, r, x, v = A.at[dt, s], R.at[dt, s], X.at[dt, s], V.at[dt, s]
            if not np.isfinite([a, r, x, v]).all():
                continue
            kk = max(k[s], zvol * sig.at[dt, s]) if zvol and np.isfinite(sig.at[dt, s]) else k[s]
            Ls, Lb = r * (1 + kk), r * (1 - kk)
            if sides != "long" and a > Ls * (1 + extra):
                side, lim = "SHORT", Ls
            elif sides != "short" and a < Lb * (1 - extra):
                side, lim = "LONG", Lb
            else:
                continue
            if nofill and rng.random() < nofill:
                continue
            todo.append((s, side, lim, a, r, x, v))
        for s, side, lim, a, r, x, v in todo:
            ww = lev / len(todo) if concentrate else w
            px = lim if fill == "limit" else a
            capped = cap * v * a < base * ww
            qty = int(min(base * ww, cap * v * a) // px)
            if qty <= 0:
                continue
            if side == "SHORT":
                xp = x * (1 + slip)
                gross = qty * (px - xp)
                ch = leg_charges(px, qty, "SELL", "MIS").total + leg_charges(xp, qty, "BUY", "MIS").total
            else:
                xp = x * (1 - slip)
                gross = qty * (xp - px)
                ch = leg_charges(px, qty, "BUY", "MIS").total + leg_charges(xp, qty, "SELL", "MIS").total
            ch *= cost_mult
            pnl = gross - ch
            day += pnl
            rows.append((dt, s, side, a, lim, px, xp, qty, qty * px, gross, ch, pnl, pnl / (qty * px), a / r - 1, capped))
        E += day
        eq.append((dt, E))
    tr = pd.DataFrame(rows, columns=["date", "symbol", "side", "auction", "limit", "fill", "exit", "qty", "notional",
                                     "gross", "charges", "pnl", "ret", "gap", "capped"])
    return tr, pd.Series(dict(eq), name="equity")


def stats(tr: pd.DataFrame, eq: pd.Series, capital: float = CAPITAL) -> dict:
    if eq.empty:
        return {}
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    full = pd.concat([pd.Series({eq.index[0] - pd.Timedelta(days=1): capital}), eq])
    dr = full.pct_change().dropna()
    dd = full / full.cummax() - 1
    win, loss = tr.pnl[tr.pnl > 0].sum(), -tr.pnl[tr.pnl < 0].sum()
    yearly = full.resample("YE").last().pct_change()
    yearly.iloc[0] = full.resample("YE").last().iloc[0] / capital - 1
    return {
        "start": str(eq.index[0].date()), "end": str(eq.index[-1].date()), "years": round(yrs, 2),
        "final": float(eq.iloc[-1]), "total_return": float(eq.iloc[-1] / capital - 1),
        "cagr": float((eq.iloc[-1] / capital) ** (1 / yrs) - 1) if eq.iloc[-1] > 0 else -1.0,
        "max_dd": float(dd.min()), "sharpe": float(dr.mean() / dr.std() * np.sqrt(250)) if dr.std() > 0 else 0.0,
        "trades": int(len(tr)), "trades_per_year": float(len(tr) / yrs), "days_traded": float(tr.date.nunique() / len(eq)),
        "pf": float(win / loss) if loss > 0 else float("inf"), "win_rate": float((tr.pnl > 0).mean()) if len(tr) else 0.0,
        "avg_ret": float(tr.ret.mean()) if len(tr) else 0.0, "avg_notional": float(tr.notional.mean()) if len(tr) else 0.0,
        "gross_pnl": float(tr.gross.sum()), "charges": float(tr.charges.sum()), "net_pnl": float(tr.pnl.sum()),
        "worst_day": float(dr.min()), "best_day": float(dr.max()), "pct_days_down": float((dr < 0).mean()),
        "yearly": {str(i.year): float(v) for i, v in yearly.items()},
        "worst_trade": float(tr.ret.min()) if len(tr) else 0.0,
    }


def choose_k(fr: dict) -> tuple[dict, pd.DataFrame]:
    """Design period only: per ETF, the k with the largest summed net return per trade, subject to PF >= 1.5 and
    >= 40 trades.  An ETF with no qualifying k is dropped."""
    rows = []
    for s in SYMS:
        for k in KGRID:
            tr, _ = fade(fr, {s: k}, [s], lev=1.0, start=DESIGN[0], end=DESIGN[1], compound=False)
            win, loss = tr.pnl[tr.pnl > 0].sum(), -tr.pnl[tr.pnl < 0].sum()
            rows.append({"symbol": s, "k": k, "n": len(tr), "pf": win / loss if loss else np.inf,
                         "sum_ret": tr.ret.sum(), "avg_ret": tr.ret.mean()})
    g = pd.DataFrame(rows)
    ok = g[(g.pf >= 1.5) & (g.n >= 40)]
    pick = ok.loc[ok.groupby("symbol").sum_ret.idxmax()].set_index("symbol").k.to_dict()
    return pick, g


def k_grid_both(fr: dict) -> pd.DataFrame:
    rows = []
    for per, (a, b) in (("design", DESIGN), ("holdout", HOLDOUT)):
        for s in SYMS:
            for k in KGRID:
                tr, _ = fade(fr, {s: k}, [s], lev=1.0, start=a, end=b, compound=False)
                win, loss = tr.pnl[tr.pnl > 0].sum(), -tr.pnl[tr.pnl < 0].sum()
                rows.append({"period": per, "symbol": s, "k": k, "n": len(tr), "pf": win / loss if loss else np.nan,
                             "avg_ret": tr.ret.mean()})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- conventional scan
def minute_cube(m: pd.DataFrame, sym: str):
    """days x 375 arrays (09:15 .. 15:29) of open/high/low/close/volume, forward-filled."""
    x = m[m.symbol == sym]
    hh = sorted(x.hhmm.unique())
    cube = {}
    for c in ("open", "high", "low", "close", "volume"):
        p = x.pivot(index="date", columns="hhmm", values=c).reindex(columns=hh)
        cube[c] = p.ffill(axis=1).to_numpy(float) if c != "volume" else p.fillna(0).to_numpy(float)
    return cube, x.date.drop_duplicates().sort_values().to_numpy(), np.array(hh)


def _rt_cost(slip: float) -> float:
    """Round-trip cost as a fraction of a Rs 50,000 notional: MIS charges + slippage both legs."""
    ch = leg_charges(100.0, 500, "BUY", "MIS").total + leg_charges(100.0, 500, "SELL", "MIS").total
    return ch / 50_000 + 2 * slip


def scan(m: pd.DataFrame, d: dict, slips=(0.0003, SLIP)) -> pd.DataFrame:
    """Per ETF and family: unlevered net return per trade at each slippage level.  Signals use only data up to
    the decision minute; entries are at the next minute's open."""
    costs = {f"{sl:.2%}": _rt_cost(sl) for sl in slips}
    out = []
    cubes = {s: minute_cube(m, s) for s in SYMS}
    prevc = {s: d[s].Close.shift(1) for s in SYMS}
    for s in SYMS:
        (cb, dates, hh) = cubes[s]
        O, H, L, C = cb["open"], cb["high"], cb["low"], cb["close"]
        T = len(hh)
        i = {h: int(np.where(hh == h)[0][0]) for h in (916, 930, 945, 1000, 1015, 1030, 1100, 1515)}
        R = prevc[s].reindex(pd.DatetimeIndex(dates)).to_numpy()
        yrs = pd.DatetimeIndex(dates).year.to_numpy()

        def rec(fam, prm, ret, mask):
            for (per, sel), (sl, cost) in ((p_, c_) for p_ in (("design", yrs <= 2023), ("holdout", yrs >= 2024))
                                           for c_ in costs.items()):
                r = ret[mask & sel & np.isfinite(ret)] - cost
                if len(r) < 20:
                    continue
                nyr = len(np.unique(yrs[sel]))
                out.append({"symbol": s, "family": fam, "params": prm, "period": per, "slip": sl, "n": len(r),
                            "trades_per_year": len(r) / nyr, "avg_ret": r.mean(),
                            "pf": r[r > 0].sum() / -r[r < 0].sum() if (r < 0).any() else np.inf,
                            "ann_ret_1x": r.sum() / nyr})

        # 1. opening-range breakout: range 09:16..09:15+N, break -> enter next open, stop = other side, exit 15:15
        for N in (15, 30, 60):
            end = int(np.where(hh == (915 + N if N < 45 else 1015))[0][0])
            hi, lo = H[:, 1:end + 1].max(1), L[:, 1:end + 1].min(1)
            ret = np.full(len(dates), np.nan)
            for t in range(len(dates)):
                for j in range(end + 1, i[1515]):
                    if C[t, j] > hi[t] or C[t, j] < lo[t]:
                        side = 1 if C[t, j] > hi[t] else -1
                        ent = O[t, j + 1]
                        stop = lo[t] if side == 1 else hi[t]
                        xp = C[t, i[1515]]
                        for q in range(j + 1, i[1515] + 1):
                            if (side == 1 and L[t, q] <= stop) or (side == -1 and H[t, q] >= stop):
                                xp = stop
                                break
                        ret[t] = side * (xp / ent - 1)
                        break
            rec("Opening-range breakout", f"range {N} min", ret, np.ones(len(dates), bool))
        # 2. intraday momentum: sign of (prev close -> T1) return, hold T1 -> 15:15
        for t1 in (945, 1015, 1100):
            sig = np.sign(C[:, i[t1]] / R - 1)
            ret = sig * (C[:, i[1515]] / O[:, i[t1] + 1] - 1)
            rec("Intraday momentum", f"signal to {t1}", ret, sig != 0)
        # 3. gap fade (continuous market): gap = 09:16 open vs prev close; fade 09:16 -> exit
        for th in (0.003, 0.006, 0.01):
            g = O[:, i[916]] / R - 1
            for ex in (1030, 1515):
                ret = -np.sign(g) * (C[:, i[ex]] / O[:, i[916]] - 1)
                rec("Gap fade (09:16 entry)", f"gap>{th:.1%}, exit {ex}", ret, np.abs(g) > th)
        # 4. VWAP reversion on 5-min closes: |price/VWAP-1| > z -> fade, exit at VWAP touch or 15:15
        tp = (H + L + C) / 3
        vol = cb["volume"]
        cv = np.cumsum(tp * vol, 1) / np.maximum(np.cumsum(vol, 1), 1)
        for z in (0.003, 0.005, 0.008):
            rets, days = [], []
            for t in range(len(dates)):
                j = i[945]
                while j < i[1515] - 5:
                    dev = C[t, j] / cv[t, j] - 1
                    if abs(dev) > z:
                        side = -np.sign(dev)
                        ent = O[t, j + 1]
                        q = j + 1
                        while q < i[1515] and np.sign(C[t, q] / cv[t, q] - 1) == np.sign(dev):
                            q += 1
                        rets.append(side * (C[t, q] / ent - 1))
                        days.append(t)
                        j = q + 1
                    else:
                        j += 5
            r = np.full(len(rets), np.nan) if not rets else np.array(rets)
            _yrs = yrs
            yrs = _yrs[np.array(days, int)] if days else _yrs[:0]
            rec("VWAP reversion", f"band {z:.1%}", r, np.ones(len(r), bool))
            yrs = _yrs
    # 5. lead-lag: 5-min NIFTYBEES return -> same-sign position in the laggard for the next 5 min
    cbN, datesN, hhN = cubes["NIFTYBEES"]
    for s in ("JUNIORBEES", "BANKBEES"):
        cbS, datesS, hhS = cubes[s]
        common = np.intersect1d(datesN, datesS)
        iN, iS = np.searchsorted(datesN, common), np.searchsorted(datesS, common)
        CN, CS, OS = cbN["close"][iN], cbS["close"][iS], cbS["open"][iS]
        yrs = pd.DatetimeIndex(common).year.to_numpy()
        for th in (0.001, 0.002, 0.003):
            rets, ys = [], []
            for j in range(35, 360, 5):
                rN = CN[:, j] / CN[:, j - 5] - 1
                sig = np.where(np.abs(rN) > th, np.sign(rN), 0)
                r = sig * (CS[:, j + 5] / OS[:, j + 1] - 1)
                rets.append(r[sig != 0]); ys.append(yrs[sig != 0])
            r, y = np.concatenate(rets), np.concatenate(ys)
            for (per, sel), (sl, cost) in ((p_, c_) for p_ in (("design", y <= 2023), ("holdout", y >= 2024))
                                           for c_ in costs.items()):
                rr = r[sel] - cost
                if len(rr) < 20:
                    continue
                nyr = len(np.unique(y[sel]))
                out.append({"symbol": s, "family": "Lead-lag from NIFTYBEES", "params": f"move>{th:.1%} in 5 min",
                            "period": per, "slip": sl, "n": len(rr), "trades_per_year": len(rr) / nyr, "avg_ret": rr.mean(),
                            "pf": rr[rr > 0].sum() / -rr[rr < 0].sum(), "ann_ret_1x": rr.sum() / nyr})
    return pd.DataFrame(out)


def scan_summary(sc: pd.DataFrame) -> pd.DataFrame:
    """Best design-period configuration per family (by design annual return), with its holdout."""
    des = sc[sc.period == "design"]
    best = des.loc[des.groupby("family").ann_ret_1x.idxmax()]
    rows = []
    for _, b in best.iterrows():
        h = sc[(sc.period == "holdout") & (sc.family == b.family) & (sc.symbol == b.symbol) & (sc.params == b.params)]
        h = h.iloc[0] if len(h) else None
        rows.append({"family": b.family, "symbol": b.symbol, "params": b.params,
                     "design_pf": b.pf, "design_ann": b.ann_ret_1x, "design_tpy": b.trades_per_year,
                     "holdout_pf": None if h is None else h.pf, "holdout_ann": None if h is None else h.ann_ret_1x,
                     "holdout_tpy": None if h is None else h.trades_per_year,
                     "lev_for_80": (0.8 / h.ann_ret_1x) if h is not None and h.ann_ret_1x > 0 else None})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- main study
PERIODS = {"full": ("2022-01-01", "2026-12-31"), "design": DESIGN, "holdout": HOLDOUT, "ytd2026": ("2026-01-01", "2026-12-31")}
LEVS = (1.0, 2.0, 3.0, 5.0)
ZVOL = 3.0     # v2 band: best of z = 2, 3, 4 on the design period
BASE = 1.0     # headline: concentrated margin with no leverage (gross exposure <= equity)
HEAD = {"zvol": ZVOL, "concentrate": True}


def runs_for(fr, k, syms, **kw) -> dict:
    out = {}
    for lev in LEVS:
        for per, (a, b) in PERIODS.items():
            t, e = fade(fr, k, syms, lev=lev, start=a, end=b, **kw)
            out[f"{per}_{lev:g}x"] = stats(t, e)
    return out


def study(cache: str) -> dict:
    # the cache is a local pickle written by research_loop.minute_study in this repo (never a downloaded file)
    m, d, qa = pickle.load(open(cache, "rb"))
    os.makedirs(OUT, exist_ok=True)
    fr = frames(m, d)
    res: dict = {"capital": CAPITAL, "slippage": SLIP, "cap": CAP, "design": DESIGN, "holdout": HOLDOUT,
                 "base_leverage": BASE, "zvol": ZVOL, "data": {k: qa[k] for k in ("first", "last", "sessions", "minute_rows")}}

    # auction behaviour
    gap = fr["A"] / fr["R"] - 1
    snap = fr["A"] / fr["vwap"] - 1
    yr = fr["A"].index.year
    res["auction"] = {
        "abs_dev_median": (snap.abs().median() * 100).round(3).to_dict(),
        "share_off_05": {s: {str(y): float((snap[s][yr == y].abs() > 0.005).mean()) for y in sorted(set(yr))} for s in SYMS},
        "share_off_1": {s: {str(y): float((snap[s][yr == y].abs() > 0.01).mean()) for y in sorted(set(yr))} for s in SYMS},
        "mean_dev": (snap.mean() * 100).round(3).to_dict(),
        "corr_gap_snap": {s: float(gap[s].corr(snap[s])) for s in SYMS},
        "auction_value_median": {s: float((fr["V"][s] * fr["A"][s]).median()) for s in SYMS},
    }
    snap.to_csv(os.path.join(OUT, "auction_dislocation.csv"))

    # parameter choice (design only) and the k grid on both periods
    pick, g = choose_k(fr)
    g.to_csv(os.path.join(OUT, "k_design_grid.csv"), index=False)
    k_grid_both(fr).to_csv(os.path.join(OUT, "k_grid_both.csv"), index=False)
    syms = sorted(pick)
    res.update({"k": pick, "universe": syms, "dropped": [s for s in SYMS if s not in pick]})

    # v1 (pre-registered), v2 (volatility-scaled bands), v2 with concentrated margin
    res["v1"] = runs_for(fr, pick, syms)
    res["v2"] = runs_for(fr, pick, syms, zvol=ZVOL)
    res["v2_conc"] = runs_for(fr, pick, syms, zvol=ZVOL, concentrate=True)
    zs = []
    for z in (0.0, 2.0, 3.0, 4.0):
        for per in ("design", "holdout", "ytd2026"):
            t, e = fade(fr, pick, syms, lev=BASE, start=PERIODS[per][0], end=PERIODS[per][1], zvol=z, concentrate=True)
            s_ = stats(t, e)
            zs.append({"z": z, "period": per, "cagr": s_["cagr"], "pf": s_["pf"], "dd": s_["max_dd"], "tpy": s_["trades_per_year"]})
    res["zvol_grid"] = zs

    for tag, lev, kw in (("v1_3x", 3.0, {}), ("v2_3x", 3.0, {"zvol": ZVOL}), ("head", BASE, HEAD), ("head_2x", 2.0, HEAD)):
        t, e = fade(fr, pick, syms, lev=lev, **kw)
        e.to_csv(os.path.join(OUT, f"equity_{tag}.csv"))
        if tag == "head":
            t.to_csv(os.path.join(OUT, "trades_head.csv"), index=False)

    # breakdowns of the headline case
    tr, eq = fade(fr, pick, syms, lev=BASE, **HEAD)
    tr["year"] = tr.date.dt.year
    br = []
    for (s, side), t in tr.groupby(["symbol", "side"]):
        win, loss = t.pnl[t.pnl > 0].sum(), -t.pnl[t.pnl < 0].sum()
        br.append({"symbol": s, "side": side, "n": len(t), "pf": win / loss if loss else float("inf"),
                   "avg_ret": t.ret.mean(), "pnl": t.pnl.sum(), "win": (t.pnl > 0).mean()})
    res["breakdown"] = br
    res["pnl_sym_year"] = {s: {str(y): float(v) for y, v in r.items()} for s, r in
                           tr.pivot_table(index="symbol", columns="year", values="pnl", aggfunc="sum").fillna(0).iterrows()}
    res["trades_sym_year"] = {s: {str(y): int(v) for y, v in r.items()} for s, r in
                              tr.pivot_table(index="symbol", columns="year", values="pnl", aggfunc="size").fillna(0).iterrows()}
    mon = eq.resample("ME").last()
    mon = pd.concat([pd.Series({mon.index[0] - pd.offsets.MonthEnd(1): CAPITAL}), mon]).pct_change().dropna()
    mon.to_csv(os.path.join(OUT, "monthly_head.csv"))
    res["head_trades"] = {"avg_ret": float(tr.ret.mean()), "median_ret": float(tr.ret.median()),
                          "avg_notional": float(tr.notional.mean()),
                          "cap_bound_share": float(tr.capped.mean()),
                          "cap_bound_by_year": {str(y): float(v) for y, v in tr.groupby("year").capped.mean().items()},
                          "fills_per_day_dist": {str(k): int(v) for k, v in tr.groupby("date").size().value_counts().sort_index().items()},
                          "avg_gap_abs": float(tr.gap.abs().mean())}
    res["monthly"] = {"positive_share": float((mon > 0).mean()), "worst": float(mon.min()), "best": float(mon.max()),
                      "median": float(mon.median()), "n": int(len(mon))}
    w = tr.nsmallest(10, "ret")[["date", "symbol", "side", "auction", "limit", "exit", "notional", "pnl", "ret", "gap"]]
    res["worst_trades"] = [{**r, "date": str(r["date"].date())} for r in w.to_dict("records")]
    nb = d["NIFTYBEES"].Close
    res["niftybees"] = {per: float(nb.loc[a:b].iloc[-1] / nb.loc[a:b].iloc[0] - 1) for per, (a, b) in PERIODS.items()}

    # stress battery on the headline case
    tests = {
        "Base (limit fill, 0.10% slip)": {},
        "Fill at printed auction price (optimistic)": {"fill": "auction"},
        "Auction must clear 0.10% beyond limit": {"extra": 0.001},
        "Auction must clear 0.25% beyond limit": {"extra": 0.0025},
        "Slippage 0.20% per exit": {"slip": 0.002},
        "Slippage 0.30% per exit": {"slip": 0.003},
        "All charges x2": {"cost_mult": 2.0},
        "30% of fills randomly missed": {"nofill": 0.3},
        "50% of fills randomly missed": {"nofill": 0.5},
        "Capacity 1% of 09:15 volume": {"cap": 0.01},
        "Exit at 09:16 open": {"exit": "o916"},
        "Exit at 10:00 close": {"exit": "c1000"},
        "Exit at 15:15 close": {"exit": "c1515"},
        "Short side only": {"sides": "short"},
        "Long side only": {"sides": "long"},
        "Bands k x 0.75": {"k": {s: v * 0.75 for s, v in pick.items()}},
        "Bands k x 1.25": {"k": {s: v * 1.25 for s, v in pick.items()}},
        "No compounding (fixed Rs 50k)": {"compound": False},
        "Domestic equity ETFs only": {"syms": ["BANKBEES", "JUNIORBEES", "NIFTYBEES"]},
        "Margin spread over all 10 orders (no indicative)": {"concentrate": False},
        "Combined: 0.10% beyond, 0.20% slip, 30% missed, charges x2": {"extra": 0.001, "slip": 0.002, "nofill": 0.3,
                                                                     "cost_mult": 2.0},
    }
    st = []
    for name, kw in tests.items():
        kk, ss = kw.pop("k", pick), kw.pop("syms", syms)
        row = {"test": name}
        for per in ("holdout", "ytd2026", "full"):
            t, e = fade(fr, kk, ss, lev=BASE, start=PERIODS[per][0], end=PERIODS[per][1], **{**HEAD, **kw})
            s_ = stats(t, e)
            row.update({f"{per}_cagr": s_["cagr"], f"{per}_pf": s_["pf"], f"{per}_dd": s_["max_dd"],
                        f"{per}_tpy": s_["trades_per_year"]})
        st.append(row)
    res["stress"] = st

    # all five ETFs with one common band (no per-ETF tuning)
    common = {}
    for kc in (0.0075, 0.01, 0.015):
        t, e = fade(fr, {s: kc for s in SYMS}, SYMS, lev=BASE, start=HOLDOUT[0], end=HOLDOUT[1], **HEAD)
        s_ = stats(t, e)
        common[f"{kc:.2%}"] = {"cagr": s_["cagr"], "pf": s_["pf"], "dd": s_["max_dd"], "tpy": s_["trades_per_year"]}
    res["common_k_holdout"] = common

    # conventional families
    sc = scan(m, d)
    sc.to_csv(os.path.join(OUT, "conventional_scan.csv"), index=False)
    res["conventional"] = {sl: scan_summary(sc[sc.slip == sl]).to_dict("records") for sl in sorted(sc.slip.unique())}

    json.dump(res, open(os.path.join(OUT, "results.json"), "w"), indent=1, default=float)
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    a = ap.parse_args()
    R = study(a.cache)
    print(json.dumps({k: R[k] for k in ("k", "universe", "dropped")}))
    for tag in ("v1", "v2", "v2_conc"):
        for k, v in R[tag].items():
            print(f"{tag:8s}{k:14s} CAGR {v['cagr']:8.1%}  PF {v['pf']:7.2f}  DD {v['max_dd']:7.2%}  trades/yr {v['trades_per_year']:5.0f}  "
                  f"Sharpe {v['sharpe']:5.2f}  final {v['final']:12,.0f}")
