"""Round 12: monthly-momentum family rebuilt as a daily mark-to-market portfolio engine, Rs 50,000.

Targets (per the brief): trade profit factor > 1.2, Sharpe > 1, CAGR > 50%, max drawdown < 20%.

Engine (decisions on day t's close, orders at day t+1's open):
* universe: top N by 60-day median traded value known at t (survivorship-free, round 8 panel), price >= Rs 20
* entry score (one of): mom (C[t-skip] / C[t-L] - 1), ramom (mom / 63-day volatility), clenow (annualised
  90-day log-regression slope x R^2), hi52 (close / 52-week high), blend (average rank of mom126, mom252, hi52)
* filters: stock above its own SMA (optional), absolute momentum > 0 (optional)
* hold: top k, rebalanced monthly / every two weeks / weekly, a holding kept while it ranks within k x buffer
* sizing: equal or inverse-volatility weights of current equity (compounding), whole shares; holdings re-sized
  at rebalances when more than 30% off target
* risk management: market regime (NIFTYBEES above its SMA, or breadth of the top 200 above their 200-day SMA),
  checked at rebalances or daily; volatility targeting (exposure = min(1, target / 20-day NIFTYBEES vol));
  when risk-off, the capital goes to cash or GOLDBEES / LIQUIDBEES
* exits: rank (at rebalance), trailing stop from the highest close (percent or ATR multiple), close below SMA
* costs: delivery charges per order (Rs 20 brokerage, STT 0.1% each side, stamp 0.015% on buys, exchange,
  SEBI, GST, DP Rs 15.93 per sell) and slippage per fill
Metrics: CAGR and max drawdown on the daily equity curve; Sharpe from daily returns (x sqrt 248, risk-free 0);
trade PF from realised P&L per sell (partial sells included).
"""
from __future__ import annotations

import itertools
import json
import sys
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import equity as E

CAP = 50_000.0
START = "2018-07-01"          # first trading month once every lookback (252 days) is available
IS_END = "2022-12-31"
OOS = ("2023-01-01", "2026-08-05")
BASE = dict(N=200, score="mom", L=126, skip=21, k=5, reb="M", buf=2.0, sma_f=200, absmom=False,
            regime="sma200", regime_daily=False, off=None, sizing="eq", vt=None, stop=None, sma_exit=None,
            slip=0.001, brk=20.0, lev=1.0,
            # round 12b (drawdown / Calmar blocks); defaults reproduce round 12
            bthr=(0.5, 0.5), bsma=200, flip_reb=False, refill=False, gold_core=0.0, gold_trend=False,
            ddc=None, svt=None, vx=None, vx_band=0.0, vx_rebuy=False, ventry=None, cap=None, uni=None,
            # round 15 blocks (defaults reproduce round 14)
            reb_off=0, stocks_only=False,
            # round 16: where the safe money goes. safe=None keeps GOLDBEES (or `off`); "sma": gold only while
            # above its safe_n-day SMA, else LIQUIDBEES; "mom": gold only while its safe_n-day return beats the
            # liquid fund's; "dual": the best of gold / 10-year gilt ETF / liquid fund by safe_n-day return.
            # core_follow: the permanent gold core follows the same rule. safe_daily: re-check every day.
            safe=None, safe_n=200, safe_daily=False, core_follow=True, corr_cap=None, bexp=None, spare_off=False, id_max=None, volcap=None, off_liq=0.0)
MTF_RATE = 0.15               # interest on borrowed money (broker margin trading facility), per year


# ── data ─────────────────────────────────────────────────────────────────────────────────────────────
def _roll_sum(a, n):
    c = np.nancumsum(np.nan_to_num(a), axis=0)
    out = np.full_like(c, np.nan)
    out[n - 1:] = c[n - 1:] - np.vstack([np.zeros((1, c.shape[1])), c[:-n]])
    cnt = np.cumsum(np.isfinite(a), axis=0)
    cn = np.full_like(c, np.nan)
    cn[n - 1:] = cnt[n - 1:] - np.vstack([np.zeros((1, c.shape[1])), cnt[:-n]])
    out[cn < n] = np.nan
    return out


# ETFs for the cross-asset rotation sleeve (round 13)
ETFS = ("JUNIORBEES", "BANKBEES", "MON100", "N100", "HNGSNGBEES", "SILVERBEES", "MASPTOP50", "MID150BEES", "CPSEETF",
        "PSUBNKBEES", "ITBEES", "PHARMABEES", "MAHKTECH", "MAFANG")
ASSETS = ["NIFTYBEES", "JUNIORBEES", "BANKBEES", "MID150BEES", "GOLDBEES", "SILVERBEES", "MON100", "MASPTOP50", "HNGSNGBEES"]
ASSETS_SECT = ASSETS + ["CPSEETF", "PSUBNKBEES", "ITBEES", "PHARMABEES"]
DEEP = np.array([1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 6, 1 / 10, 1 / 20, 1 / 50, 1 / 100, 2 / 5, 1 / 1.5 / 2])


def _fix_splits(C, O, H, L):
    """Second split/bonus pass (round 12). The round-8 pass adjusts only when the open / previous close ratio is
    within 3% of 1/2 .. 1/10, 2/3, 3/4, 4/5, 3/5; bonuses and splits whose first print moved more than that
    (BSE 2:1 bonus 2022, ADANIPOWER 1:5 2025, NYKAA 5:1 bonus 2022, ...) and GOLDBEES' 1:100 unit split (2019)
    were left as fake crashes. Here any overnight fall below 0.6x whose open or close ratio is within 8% of a
    standard deep factor is adjusted. Demergers (no standard factor) stay as real moves."""
    pc = np.vstack([np.full((1, C.shape[1]), np.nan), C[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        ro, rc = O / pc, C / pc
    adj = np.ones_like(C)
    for t, j in np.argwhere((np.fmin(ro, rc) < 0.6)):
        best = None
        for r in (ro[t, j], rc[t, j]):
            if not np.isfinite(r):
                continue
            k = np.argmin(np.abs(DEEP - r))
            if abs(r / DEEP[k] - 1) < 0.08:
                best = DEEP[k]
                break
        if best is not None and E.SPLIT_CONFIRM and not abs(rc[t, j] / best - 1) < 0.15:
            best = None     # the close does not confirm the factor (see equity.SPLIT_CONFIRM)
        if best is not None:
            adj[:t, j] *= best
    return C * adj, O * adj, H * adj, L * adj


@lru_cache(maxsize=1)
def D():
    p = E.panel()
    keep = np.flatnonzero(np.nanmin(p.rank, axis=0) <= 300).tolist()
    for s in ("NIFTYBEES", "GOLDBEES", "LIQUIDBEES", "SETF10GILT") + ETFS:
        if s in p.syms and p.syms.index(s) not in keep:
            keep.append(p.syms.index(s))
    syms = [p.syms[j] for j in keep]
    C, O, H, L, rank = (a[:, keep].copy() for a in (p.C, p.O, p.H, p.L, p.rank))
    V = p.V[:, keep].copy()
    # Nasdaq-100 ETF: traded as N100 until 15 Jun 2021, then as MON100 (same fund); stitch into MON100
    if "N100" in syms and "MON100" in syms:
        a, b = syms.index("N100"), syms.index("MON100")
        first = np.flatnonzero(np.isfinite(C[:, b]))[0]
        last_old = np.flatnonzero(np.isfinite(C[:first, a]))[-1]
        k = C[first, b] / C[last_old, a] if np.isfinite(C[first, b]) else 1.0
        k = k if abs(np.log(k)) > np.log(1.5) else 1.0          # only rescale if the unit price differs
        for X in (C, O, H, L):
            X[:first, b] = X[:first, a] * k
            X[:, a] = np.nan
    C, O, H, L = _fix_splits(C, O, H, L)
    T = len(p.dates)
    lc = np.log(C)
    r = np.vstack([np.full((1, C.shape[1]), np.nan), np.diff(lc, axis=0)])
    d = {"dates": p.dates, "syms": syms, "C": C, "O": O, "H": H, "L": L, "rank": rank, "r": r}
    for n in (50, 100, 200):
        d[f"sma{n}"] = pd.DataFrame(C).rolling(n, min_periods=n).mean().to_numpy()
    d["vol63"] = pd.DataFrame(r).rolling(63, min_periods=50).std().to_numpy() * np.sqrt(248)
    pc = np.vstack([np.full((1, C.shape[1]), np.nan), C[:-1]])
    tr = np.fmax(H - L, np.fmax(np.abs(H - pc), np.abs(L - pc)))
    d["atr20"] = pd.DataFrame(tr).rolling(20, min_periods=15).mean().to_numpy()
    d["hi52"] = C / pd.DataFrame(H).rolling(252, min_periods=200).max().to_numpy()
    # 90-day log-regression slope and R^2 (vectorised with rolling sums)
    n = 90
    k = np.arange(T, dtype=float)[:, None]
    Sy, Sky, Syy = _roll_sum(lc, n), _roll_sum(lc * k, n), _roll_sum(lc * lc, n)
    kbar = k - (n - 1) / 2
    Sxx = n * (n * n - 1) / 12
    Sxy = Sky - kbar * Sy
    sst = Syy - Sy * Sy / n
    slope = Sxy / Sxx
    r2 = np.clip(Sxy * Sxy / (Sxx * np.where(sst > 1e-12, sst, np.nan)), 0, 1)
    d["clenow"] = (np.exp(248 * slope) - 1) * r2
    nb = syms.index("NIFTYBEES")
    m = C[:, nb]
    for n_ in (100, 200):
        d[f"mkt_up{n_}"] = m > pd.Series(m).rolling(n_, min_periods=n_).mean().to_numpy()
    mr = pd.Series(np.r_[np.nan, np.diff(np.log(m))])
    d["mkt_vol20"] = mr.rolling(20, min_periods=15).std().to_numpy() * np.sqrt(248)
    with np.errstate(invalid="ignore"):
        top = rank <= 200
        for n_ in (100, 200):
            sm = d[f"sma{n_}"]
            d[f"breadth{n_}"] = np.nansum((C > sm) & top, axis=1) / np.maximum(np.sum(top & np.isfinite(sm), axis=1), 1)
        d["breadth"] = d["breadth200"]
    g = syms.index("GOLDBEES")
    # rolling n-day VWAP from daily typical price x volume (round 14); a split inside the window only
    # shifts the weights between days, as the prices themselves are adjusted
    tp = (H + L + C) / 3.0
    Vf = np.where(np.isfinite(V) & np.isfinite(tp), V, 0.0)
    pv = np.where(Vf > 0, tp * Vf, 0.0)
    for n_ in (3, 5, 10, 20, 50):
        sv = pd.DataFrame(Vf).rolling(n_, min_periods=1).sum().to_numpy()
        d[f"vwap{n_}"] = np.where(sv > 0, pd.DataFrame(pv).rolling(n_, min_periods=1).sum().to_numpy() / np.where(sv > 0, sv, 1), np.nan)
    # ETFs and liquid funds that rank among the most traded "stocks" (found in round 15): by name, by
    # tracking an index / gold / silver ETF (daily-return correlation > 0.95), or by near-zero volatility
    import re
    pat = re.compile(r"(BEES|ETF|CASE|BETA)$|^(LIQUID|SILVER|GOLD1|GOLDIETF|HDFCGOLD|HDFCSILVER|SBISILVER|SETFGOLD|"
                     r"TATAGOLD|ICICIB22|ICICILIQ|MON100|MAFANG|MAHKTECH|N100|MASPTOP50|HNGSNG)")
    refs = [syms.index(x) for x in ("NIFTYBEES", "BANKBEES", "GOLDBEES", "SILVERBEES", "JUNIORBEES", "MON100")
            if x in syms]
    etf = np.array([bool(pat.search(x)) for x in syms])
    for j in np.flatnonzero(np.nanmin(rank, axis=0) <= 300):
        a = r[:, j]
        if np.nanmedian(np.abs(a)) < 0.001 and np.isfinite(a).sum() > 60:
            etf[j] = True
            continue
        for q in refs:
            f = np.isfinite(a) & np.isfinite(r[:, q])
            if q != j and f.sum() > 120 and np.corrcoef(a[f], r[f, q])[0, 1] > 0.95:
                etf[j] = True
                break
    d["etf"] = etf
    d["gold_up"] = C[:, g] > pd.Series(C[:, g]).ffill().rolling(200, min_periods=150).mean().to_numpy()
    return d


@lru_cache(maxsize=16)
def score_mat(score, L, skip):
    d = D()
    C = d["C"]
    sh = lambda a, s: np.vstack([np.full((s, a.shape[1]), np.nan), a[:-s]]) if s else a  # noqa: E731
    if score == "mom":
        return sh(C, skip) / sh(C, L) - 1
    if score == "ramom":
        return (sh(C, skip) / sh(C, L) - 1) / d["vol63"]
    if score == "clenow":
        return d["clenow"]
    if score == "hi52":
        return d["hi52"]
    if score == "resmom":
        # residual momentum: return over [t-L, t-skip] net of beta x market, over residual volatility;
        # beta and residual volatility from the trailing 252 days
        r = d["r"]
        m = r[:, d["syms"].index("NIFTYBEES")][:, None] * np.ones((1, r.shape[1]))
        m = np.where(np.isfinite(r), m, np.nan)
        n = 252
        Sr, Sm, Srm, Smm, Srr = (_roll_sum(x, n) for x in (r, m, r * m, m * m, r * r))
        vm = Smm / n - (Sm / n) ** 2
        beta = (Srm / n - Sr * Sm / n / n) / np.where(vm > 0, vm, np.nan)
        ve = np.maximum(Srr / n - (Sr / n) ** 2 - beta ** 2 * vm, 1e-10)
        w = L - skip
        cr, cm = sh(_roll_sum(r, w), skip), sh(_roll_sum(m, w), skip)
        return (cr - beta * cm) / np.sqrt(ve * w)
    if score == "ramom_ens":
        # average cross-sectional rank of ramom over 126, 189 and 252 days
        parts = [(sh(C, skip) / sh(C, n_) - 1) / d["vol63"] for n_ in (126, 189, 252)]
        ranks = [pd.DataFrame(np.where(d["rank"] <= 300, x, np.nan)).rank(axis=1, pct=True).to_numpy() for x in parts]
        return np.nanmean(np.stack(ranks), axis=0)
    if score == "blend":
        parts = [sh(C, 21) / sh(C, 126) - 1, sh(C, 21) / sh(C, 252) - 1, d["hi52"]]
        ranks = [pd.DataFrame(np.where(d["rank"] <= 300, x, np.nan)).rank(axis=1, pct=True).to_numpy() for x in parts]
        return np.nanmean(np.stack(ranks), axis=0)
    raise ValueError(score)


@lru_cache(maxsize=4)
def smooth_id(L, skip):
    """Information discreteness (Da, Gurun, Warachka): sign(return) x (share of down days - share of up
    days) over [t-L, t-skip]. Negative = the move came in many small steps (smooth)."""
    d = D()
    r, C = d["r"], d["C"]
    w = L - skip
    sh = lambda a, s: np.vstack([np.full((s, a.shape[1]), np.nan), a[:-s]]) if s else a  # noqa: E731
    fin = np.where(np.isfinite(r), 1.0, np.nan)
    up = sh(_roll_sum(np.where(r > 0, 1.0, 0.0) * fin, w), skip)
    dn = sh(_roll_sum(np.where(r < 0, 1.0, 0.0) * fin, w), skip)
    ret = sh(C, skip) / sh(C, L) - 1
    return np.sign(ret) * (dn - up) / w


def charges(turn, sell, brk):
    exch, sebi = turn * 0.0000297, turn * 1e-6
    return brk + exch + sebi + turn * 0.001 + (0 if sell else turn * 0.00015) + 0.18 * (brk + exch + sebi) + (15.93 if sell else 0)


def reb_days(dates, reb, off=0):
    if reb == "M":
        flag = np.r_[True, dates[1:].month != dates[:-1].month]
        if off:
            first = np.flatnonzero(flag)
            flag = np.zeros(len(dates), bool)
            flag[np.minimum(first + off, len(dates) - 1)] = True
    elif reb == "2W":
        wk = (dates - pd.Timestamp("2017-01-02")).days // 14
        flag = np.r_[True, wk[1:] != wk[:-1]]
    else:
        wk = (dates - pd.Timestamp("2017-01-02")).days // 7
        flag = np.r_[True, wk[1:] != wk[:-1]]
        if off % 5:
            # rebalance on the (off mod 5)-th trading day of the week (or the week's last day if shorter)
            wk = np.asarray(wk)
            pos = pd.Series(np.arange(len(dates))).groupby(wk).cumcount().to_numpy()
            size = pd.Series(np.ones(len(dates))).groupby(wk).transform("size").to_numpy()
            flag = pos == np.minimum(off % 5, size - 1)
    return flag


# ── simulator ────────────────────────────────────────────────────────────────────────────────────────
def sim(cfg, start=START, end=OOS[1]):
    c = dict(BASE, **cfg)
    d = D()
    dates, C, O = d["dates"], d["C"], d["O"]
    T = len(dates)
    S = score_mat(c["score"], c["L"], c["skip"])
    isreb = reb_days(dates, c["reb"], c["reb_off"])
    t0 = int(np.searchsorted(dates, pd.Timestamp(start)))
    t1 = int(np.searchsorted(dates, pd.Timestamp(end), side="right")) - 1
    off_j = d["syms"].index(c["off"]) if c["off"] else None
    liq_j = d["syms"].index("LIQUIDBEES")
    gold_j = d["syms"].index("GOLDBEES")
    prev_on, prev_m, freed = None, 1.0, False
    gilt_j = d["syms"].index("SETF10GILT") if "SETF10GILT" in d["syms"] else None
    safe_set = {x for x in (off_j, liq_j, gold_j, gilt_j) if x is not None}
    Cf = pd.DataFrame(C[:, [gold_j, liq_j] + ([gilt_j] if gilt_j is not None else [])]).ffill().to_numpy()
    n_ = c["safe_n"]
    if c["safe"] == "sma":
        sm = pd.Series(Cf[:, 0]).rolling(n_, min_periods=int(n_ * 0.8)).mean().to_numpy()
        g_ok = Cf[:, 0] > sm
    elif c["safe"] in ("mom", "dual"):
        lag = np.vstack([np.full((n_, Cf.shape[1]), np.nan), Cf[:-n_]])
        rr = Cf / lag - 1
        g_ok = rr[:, 0] > rr[:, 1]
    else:
        g_ok = None

    def safe_pick(t):
        """Index of the asset that takes the safe money on day t."""
        if c["safe"] is None or off_j != gold_j:
            if c["gold_trend"] and off_j == gold_j and not d["gold_up"][t]:
                return liq_j
            return off_j
        if c["safe"] == "dual" and gilt_j is not None and np.isfinite(rr[t, 2]):
            best = int(np.nanargmax(rr[t])) if np.isfinite(rr[t]).all() else 1
            return (gold_j, liq_j, gilt_j)[best]
        return gold_j if bool(g_ok[t]) else liq_j
    prev_safe = None
    uni_ix = [d["syms"].index(x) for x in (c["uni"] or []) if x in d["syms"]]
    sma_f = d[f"sma{c['sma_f']}"] if c["sma_f"] else None
    sma_x = d[f"sma{c['sma_exit']}"] if c["sma_exit"] else None
    vx = d[f"vwap{c['vx']}"] if c["vx"] else None          # sell a holding that closes below its n-day VWAP
    ven = d[f"vwap{c['ventry']}"] if c["ventry"] else None  # buy only names closing above their n-day VWAP
    absm = score_mat("mom", 126, 21) if c["absmom"] else None
    sid = smooth_id(c["L"], c["skip"]) if c["id_max"] is not None else None
    R = d["r"]
    slip, brk = c["slip"], c["brk"]

    br = d[f"breadth{c['bsma']}"]
    b_on, b_off = c["bthr"]
    state = {"on": True, "eb": 1.0}
    prev_eb = None

    def risk_on(t):
        if c["bexp"]:
            lo, hi = c["bexp"]
            x = (br[t] - lo) / (hi - lo)
            state["eb"] = float(np.clip(np.floor(x * 4 + 1e-9) / 4, 0.0, 1.0))  # steps of 25%
            return state["eb"] > 0
        if c["regime"] is None:
            return True
        if c["regime"] == "sma200":
            return bool(d["mkt_up200"][t])
        if c["regime"] == "sma100":
            return bool(d["mkt_up100"][t])
        if c["regime"] in ("breadth", "both"):
            # hysteresis: switch off below b_off, back on at or above b_on
            state["on"] = br[t] >= b_on if not state["on"] else br[t] >= b_off
            return state["on"] and (c["regime"] == "breadth" or bool(d["mkt_up200"][t]))
        raise ValueError(c["regime"])

    cash = c["cap"] or CAP
    cap0 = cash
    hold = {}            # j -> [qty, basis_rs, entry_t, peak_close]
    pend_sell = {}       # j -> qty to sell at next open
    pend_buy = {}        # j -> qty to buy at next open
    pnls, eq = [], np.full(T, np.nan)
    buys = []            # (date, symbol, rupees) of every buy, for checks
    sells = []           # (entry date, exit date, symbol, qty, cost basis, proceeds) of every sell
    blocked = set()      # stopped-out names, not re-bought until the next rebalance

    def last_px(j, t):
        b = t
        while b > 0 and not np.isfinite(C[b, j]):
            b -= 1
        return C[b, j]

    for t in range(t0, t1 + 1):
        if cash < 0 and t > t0:   # margin interest on borrowed cash, calendar-day accrual
            cash -= -cash * MTF_RATE * (dates[t] - dates[t - 1]).days / 365
        # 1. execute orders decided yesterday, at today's open: sells first, then buys within cash
        for j, q in list(pend_sell.items()):
            px = O[t, j]
            if not np.isfinite(px):
                if np.isfinite(C[t:min(t + 6, T), j]).any():
                    continue                              # suspended for a day: retry tomorrow
                px = last_px(j, t)                        # gone: out at the last price
            del pend_sell[j]
            h = hold[j]
            q = min(q, h[0])
            turn = q * px * (1 - slip)
            proceeds = turn - charges(turn, True, brk)
            basis = h[1] * q / h[0]
            cash += proceeds
            pnls.append(proceeds - basis)
            sells.append((dates[h[2]], dates[t], d["syms"][j], q, basis, proceeds))
            h[0] -= q
            h[1] -= basis
            if h[0] <= 0:
                del hold[j]
        for j, q in list(pend_buy.items()):
            del pend_buy[j]
            px = O[t, j]
            if not np.isfinite(px) or px <= 0:
                continue
            fpx = px * (1 + slip)
            room = cash + (c["lev"] - 1.0) * max(eq[t - 1] if t > t0 and np.isfinite(eq[t - 1]) else cap0, 0.0)
            q = int(min(q, (room - brk * 1.2) // (fpx * 1.0012)))
            if q < 1:
                continue
            turn = q * fpx
            cost = turn + charges(turn, False, brk)
            cash -= cost
            buys.append((dates[t], d["syms"][j], turn))
            if j in hold:
                hold[j][0] += q
                hold[j][1] += cost
            else:
                hold[j] = [q, cost, t, C[t, j] if np.isfinite(C[t, j]) else px]
        # 2. mark to market
        val = 0.0
        for j, h in hold.items():
            cpx = C[t, j] if np.isfinite(C[t, j]) else last_px(j, t)
            val += h[0] * cpx
            if np.isfinite(C[t, j]):
                h[3] = max(h[3], C[t, j])
        eq[t] = cash + val
        if t == t1:
            break
        # 3. decisions at today's close
        on = risk_on(t)
        stock_hold = [j for j in hold if j not in safe_set or (c["uni"] and j == gold_j)]
        # daily exits
        for j in stock_hold:
            if j in pend_sell or not np.isfinite(C[t, j]):
                continue
            why = None
            if c["stop"] is not None:
                kind, v = c["stop"]
                lvl = hold[j][3] * (1 - v) if kind == "pct" else hold[j][3] - v * d["atr20"][t, j]
                if C[t, j] < lvl:
                    why = "stop"
            if why is None and sma_x is not None and C[t, j] < sma_x[t, j]:
                why = "sma"
            if why is None and vx is not None and C[t, j] < vx[t, j] * (1 - c["vx_band"]):
                why = "vwap"
            if why is None and c["regime_daily"] and not on:
                why = "regime"
            if why:
                pend_sell[j] = hold[j][0]
                if why != "regime":
                    blocked.add(j)
                    freed = True
        # VWAP re-buy: a name sold on the VWAP exit is released once it closes back above its VWAP
        if vx is not None and c["vx_rebuy"] and on:
            back = [j for j in blocked if np.isfinite(C[t, j]) and C[t, j] > vx[t, j] * (1 + c["vx_band"])]
            for j in back:
                blocked.discard(j)
            rebuy_now = bool(back)
        else:
            rebuy_now = False
        # drawdown brake on the account's own equity
        m = 1.0
        if c["ddc"]:
            a, frac = c["ddc"]
            peak = np.nanmax(eq[t0:t + 1])
            m = frac if eq[t] / peak - 1 <= -a else 1.0
        trig = bool(isreb[t])
        if c["flip_reb"] and prev_on is not None and on != prev_on:
            trig = True
        if c["refill"] and freed and on:
            trig = True
        if rebuy_now:
            trig = True
        if c["ddc"] and m != prev_m:
            trig = True
        if c["bexp"] and prev_eb is not None and state["eb"] != prev_eb:
            trig = True
        if off_j is not None:
            sp = safe_pick(t)
            if c["safe_daily"] and prev_safe is not None and sp != prev_safe and any(j in safe_set for j in hold):
                trig = True
            prev_safe = sp
        prev_eb = state["eb"]
        prev_on, prev_m = on, m
        if not trig:
            continue
        if isreb[t]:
            blocked.clear()
        freed = False
        # rebalance
        equity = eq[t]
        expo = m * (1.0 - c["gold_core"])
        if c["bexp"]:
            expo *= state["eb"]
        if c["vt"]:
            mv = d["mkt_vol20"][t]
            expo *= min(1.0, c["vt"] / mv) if np.isfinite(mv) and mv > 0 else 1.0
        if c["svt"] and t - t0 > 25:
            rv = np.nanstd(np.diff(np.log(eq[t - 20:t + 1]))) * np.sqrt(248)
            expo *= min(1.0, c["svt"] / rv) if rv > 0 else 1.0
        sc = S[t]
        if c["uni"]:
            ok = np.zeros(len(sc), bool)
            ok[uni_ix] = True
            ok &= np.isfinite(sc) & np.isfinite(C[t])
        else:
            ok = (d["rank"][t] <= c["N"]) & np.isfinite(sc) & (C[t] >= 20)
            if c["stocks_only"]:
                ok &= ~d["etf"]
        if sma_f is not None:
            ok &= C[t] > sma_f[t]
        if absm is not None:
            ok &= absm[t] > 0
        if sid is not None:
            ok &= sid[t] <= c["id_max"]
        if c["volcap"]:
            ok &= ~(d["vol63"][t] > c["volcap"])
        if ven is not None:
            held = np.zeros(len(ok), bool)
            held[list(hold)] = True
            ok &= (C[t] > ven[t]) | held
        if off_j is not None:
            ok[off_j] = False
        if not c["uni"]:
            ok[d["syms"].index("NIFTYBEES")] = False
        order = np.argsort(-np.where(ok, sc, -np.inf))
        ranked = [int(j) for j in order[: max(int(c["k"] * c["buf"]) + c["k"], 1)] if ok[j]]
        ok[liq_j] = False
        if not c["uni"]:
            ok[gold_j] = False
        ranked = [j for j in ranked if ok[j]]
        target = []
        if on:
            zone = set(ranked[: int(round(c["k"] * c["buf"]))])
            target = [j for j in stock_hold if j in zone and j not in pend_sell]
            ranked = [j for j in ranked if j not in blocked]
            for j in ranked:
                if len(target) >= c["k"]:
                    break
                if j in target:
                    continue
                if c["corr_cap"] and target:
                    win = R[max(t - 125, 0):t + 1]
                    cc = []
                    for q in target:
                        a, b = win[:, j], win[:, q]
                        f = np.isfinite(a) & np.isfinite(b)
                        if f.sum() > 60:
                            cc.append(np.corrcoef(a[f], b[f])[0, 1])
                    if cc and max(cc) > c["corr_cap"]:
                        continue
                target.append(j)
        # weights
        w = {}
        if target:
            if c["sizing"] == "ivol":
                iv = np.array([1 / max(d["vol63"][t, j], 0.05) if np.isfinite(d["vol63"][t, j]) else 1 / 0.4 for j in target])
                iv = np.minimum(iv / iv.sum(), 2.0 / c["k"])
                iv = iv / iv.sum() * min(1.0, len(target) / c["k"]) if len(target) < c["k"] else iv / iv.sum()
                w = {j: x for j, x in zip(target, iv)}
            else:
                w = {j: 1.0 / c["k"] for j in target}
        tv = {j: equity * expo * c["lev"] * x for j, x in w.items()}
        if off_j is not None:
            oj = safe_pick(t)
            stock_rs = sum(tv.values())
            spare = max(0.0, equity * 0.98 - stock_rs)
            if on and not (c["vt"] or c["svt"] or c["ddc"] or c["bexp"] or c["spare_off"]):
                spare = 0.0
            core = equity * c["gold_core"]
            tot = max(spare, core)
            to_liq = max(0.0, tot - core) * c["off_liq"] if oj != liq_j else 0.0
            if c["core_follow"] or c["safe"] is None:
                tv[oj] = tv.get(oj, 0.0) + tot - to_liq
            else:                               # the core stays in gold; only the risk-off money follows the rule
                tv[gold_j] = tv.get(gold_j, 0.0) + core
                tv[oj] = tv.get(oj, 0.0) + tot - core - to_liq
            if to_liq > 0:
                tv[liq_j] = tv.get(liq_j, 0.0) + to_liq
        stock_hold = [j for j in hold if j not in safe_set or (c["uni"] and j == gold_j)]
        # orders
        for j in list(hold):
            if j in pend_sell:
                continue
            cur = hold[j][0] * C[t, j] if np.isfinite(C[t, j]) else 0
            want = tv.get(j, 0.0)
            if want <= 0:
                pend_sell[j] = hold[j][0]
            elif cur > want * 1.3 and np.isfinite(C[t, j]):
                q = int((cur - want) // C[t, j])
                if q >= 1:
                    pend_sell[j] = q
            elif cur < want * 0.7 and np.isfinite(C[t, j]):
                q = int((want - cur) // C[t, j])
                if q >= 1:
                    pend_buy[j] = q
        for j, want in tv.items():
            if j not in hold and want > 0 and np.isfinite(C[t, j]) and C[t, j] > 0:
                q = int(want // (C[t, j] * (1 + slip)))
                if q >= 1:
                    pend_buy[j] = q
    e = pd.Series(eq[t0:t1 + 1], index=dates[t0:t1 + 1])
    sim.buys = buys
    sim.sells = sells
    sim.last_book = {d["syms"][j]: (h[0], h[1], last_px(j, t1)) for j, h in hold.items()}   # for checks
    return e, np.array(pnls)


def metrics(e, pnls, a=None, b=None):
    if a is not None:
        e = e[(e.index >= pd.Timestamp(a)) & (e.index <= pd.Timestamp(b))]
        # trade P&L is not date-stamped in the series; recomputed per window by the caller when needed
    r = e.pct_change().dropna()
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    cagr = (e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1
    dd = (e / e.cummax() - 1).min()
    sh = r.mean() / r.std() * np.sqrt(248) if r.std() > 0 else 0
    out = {"cagr%": round(100 * cagr, 1), "sharpe": round(sh, 2), "maxdd%": round(100 * dd, 1),
           "calmar": round(cagr / -dd, 2) if dd < 0 else 0}
    if pnls is not None:
        w, l = pnls[pnls > 0].sum(), -pnls[pnls < 0].sum()
        out.update({"pf": round(w / l, 2) if l > 0 else 99.0, "trades": len(pnls)})
    return out


def evaluate(cfg):
    """IS and OOS metrics. Each period is simulated from scratch (fresh Rs 50,000) so PF is per period."""
    out = {}
    for tag, (a, b) in (("is", (START, IS_END)), ("oos", OOS)):
        e, p = sim(cfg, a, b)
        out.update({f"{tag}_{k}": v for k, v in metrics(e, p).items()})
    return out


def _job(cfg):
    try:
        return dict(cfg=json.dumps(cfg), **evaluate(cfg))
    except Exception as ex:  # noqa: BLE001
        return dict(cfg=json.dumps(cfg), err=str(ex)[:100])


def run_jobs(cfgs, name):
    D()
    with Pool(4) as pool:
        rows = pool.map(_job, cfgs, chunksize=2)
    df = pd.DataFrame(rows)
    df.to_csv(f"{E.D.DATA}/cache/{name}.csv", index=False)
    return df


if __name__ == "__main__":
    print(json.dumps(evaluate(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}), indent=1))
