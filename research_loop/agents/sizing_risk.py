"""Position sizing & risk framework research for G1 / G2 Turbo (agent: sizing_risk).

Run:   cd /home/user/meridiancapital2 && python -m research_loop.agents.sizing_risk            # design search + holdout of finalists + report
       python -m research_loop.agents.sizing_risk --design-only                              # design search only (no holdout calls)

Everything is chosen on the DESIGN period (2010-03-12 .. 2022-12-31) with g2_lab.objective().
Every configuration that is evaluated goes through `Search.ev()` and is counted.
Finalist selection rule (fixed BEFORE any holdout call): rank all configs by design objective, walk down the list and
take a config only if its family differs from the families already taken; stop at 3.  holdout() is then called once
on each finalist (and on the two baselines, for reference).

No look-ahead: every signal is computed from data up to and including the decision-day close; g2_lab.run() adds the
1-day execution delay.  Overlays on the strategy's OWN equity are simulated step by step (`simulate_overlay`) and use
equity known through the close of t-1 for a decision at close t (one extra day of safety for the INR fix timing);
the result is cross-checked against g2_lab.run() on the produced weights.
"""
from __future__ import annotations

import json
import os
import sys
from functools import lru_cache

import numpy as np
import pandas as pd

from research_loop import g2_lab as L

ANN = np.sqrt(252)
BASKET = ("TQQQ", "TECL", "SOXL", "UPRO")


# ============================================================================ data helpers
def _f(field):
    return L.load()[field]


def _fri():
    idx = L.close().index
    return pd.Series(idx.dayofweek == 4, index=idx)


@lru_cache(maxsize=None)
def _ret(sym):
    return L.rets()[sym]


# ============================================================================ volatility estimators
# Each returns an annualised volatility forecast known at the close of t.
@lru_cache(maxsize=None)
def v_cc(sym, n=20):
    return _ret(sym).rolling(n, min_periods=min(n, 20)).std() * ANN


@lru_cache(maxsize=None)
def v_ewma(sym, hl=10):
    r = _ret(sym)
    return np.sqrt((r ** 2).ewm(halflife=hl, min_periods=20).mean()) * ANN


@lru_cache(maxsize=None)
def v_park(sym, n=20):
    h, l = _f("high")[sym], _f("low")[sym]
    x = np.log(h / l) ** 2 / (4 * np.log(2))
    return np.sqrt(x.rolling(n, min_periods=min(n, 20)).mean()) * ANN


@lru_cache(maxsize=None)
def v_gk(sym, n=20):
    o, h, l, c = (_f(k)[sym] for k in ("open", "high", "low", "close"))
    x = 0.5 * np.log(h / l) ** 2 - (2 * np.log(2) - 1) * np.log(c / o) ** 2
    return np.sqrt(x.rolling(n, min_periods=min(n, 20)).mean().clip(lower=0)) * ANN


@lru_cache(maxsize=None)
def v_yz(sym, n=20):
    o, h, l, c = (_f(k)[sym] for k in ("open", "high", "low", "close"))
    lo = np.log(o / c.shift(1))
    lc = np.log(c / o)
    rs = np.log(h / c) * np.log(h / o) + np.log(l / c) * np.log(l / o)
    k = 0.34 / (1.34 + (n + 1) / (n - 1))
    mp = min(n, 20)
    var = lo.rolling(n, min_periods=mp).var() + k * lc.rolling(n, min_periods=mp).var() + \
        (1 - k) * rs.rolling(n, min_periods=mp).mean()
    return np.sqrt(var.clip(lower=0)) * ANN


@lru_cache(maxsize=None)
def v_semi(sym, n=20):
    r = _ret(sym)
    return np.sqrt(2 * (np.minimum(r, 0) ** 2).rolling(n, min_periods=min(n, 20)).mean()) * ANN


@lru_cache(maxsize=None)
def v_und(sym, kind="ewma", p=10):
    """3 x the underlying index's vol (QQQ for TQQQ etc.)."""
    u = L.UND[sym]
    base = v_ewma(u, p) if kind == "ewma" else v_cc(u, p)
    return 3.0 * base


@lru_cache(maxsize=None)
def v_vix(sym):
    """Implied: VIX scaled by the trailing (252d median) ratio of the ETF's realised 20d vol to VIX 20 days earlier."""
    vix = L.close()["^VIX"] / 100.0
    ratio = (v_cc(sym, 20) / vix.shift(20)).rolling(252, min_periods=60).median()
    return vix * ratio


@lru_cache(maxsize=None)
def v_blend(sym, fast=10, slow=60):
    """Root-mean-square blend of a fast EWMA and a slow close-to-close vol."""
    return np.sqrt(0.5 * v_ewma(sym, fast) ** 2 + 0.5 * v_cc(sym, slow) ** 2)


@lru_cache(maxsize=None)
def v_max(sym, fast=10, slow=60):
    """Conservative: max(fast EWMA, slow close-to-close)."""
    return np.maximum(v_ewma(sym, fast), v_cc(sym, slow))


def _garch_ll(r, a, b, vl):
    """Gaussian log-lik of GARCH(1,1) with variance targeting, vectorised over parameter grid (a, b arrays)."""
    om = vl * (1 - a - b)
    s2 = np.full_like(a, vl)
    ll = np.zeros_like(a)
    for x in r:
        ll += -0.5 * (np.log(s2) + x * x / s2)
        s2 = om + a * x * x + b * s2
    return ll


@lru_cache(maxsize=None)
def v_garch(sym):
    """GARCH(1,1), variance targeting, (alpha, beta) refit by grid-MLE at each year end on all data up to then
    (expanding window, past data only).  Output: average forecast variance over the next 5 days, annualised."""
    r = _ret(sym).fillna(0.0)
    x = r.values
    idx = r.index
    A, B = np.meshgrid(np.arange(0.02, 0.21, 0.02), np.arange(0.70, 0.99, 0.02))
    A, B = A.ravel(), B.ravel()
    ok = A + B < 0.995
    A, B = A[ok], B[ok]
    years = sorted(set(idx.year))
    params = {}
    for y in years:                         # params used during year y, fitted on data through y-1
        past = x[idx.year < y]
        if len(past) < 150:
            params[y] = (0.08, 0.90)
            continue
        vl = np.mean(past ** 2)
        ll = _garch_ll(past, A, B, vl)
        j = int(np.argmax(ll))
        params[y] = (A[j], B[j])
    out = np.full(len(x), np.nan)
    s2 = None
    csum = np.cumsum(x ** 2)
    for t in range(len(x)):
        a, b = params[idx[t].year]
        vl = csum[t] / (t + 1)              # expanding long-run variance (known at t)
        if s2 is None:
            s2 = vl
        s2 = vl * (1 - a - b) + a * x[t] ** 2 + b * s2     # sigma^2_{t+1 | t}
        if t >= 20:
            ph = a + b
            h = np.arange(5)
            out[t] = np.mean(vl + ph ** h * (s2 - vl))
    return pd.Series(np.sqrt(np.clip(out, 1e-12, None)) * ANN, index=idx)


EST = {
    "cc10": lambda s: v_cc(s, 10), "cc20": lambda s: v_cc(s, 20), "cc40": lambda s: v_cc(s, 40),
    "cc60": lambda s: v_cc(s, 60),
    "ew5": lambda s: v_ewma(s, 5), "ew10": lambda s: v_ewma(s, 10), "ew20": lambda s: v_ewma(s, 20),
    "ew40": lambda s: v_ewma(s, 40),
    "park20": lambda s: v_park(s, 20), "gk20": lambda s: v_gk(s, 20), "yz10": lambda s: v_yz(s, 10),
    "yz20": lambda s: v_yz(s, 20), "semi20": lambda s: v_semi(s, 20),
    "und_ew10": lambda s: v_und(s, "ewma", 10), "und_cc20": lambda s: v_und(s, "cc", 20),
    "vix": v_vix, "blend10_60": lambda s: v_blend(s, 10, 60), "max10_60": lambda s: v_max(s, 10, 60),
    "garch": v_garch,
}


# ============================================================================ weight construction helpers
def to_weekly(T: pd.DataFrame, mode="weekly", band=0.0, step=None, cutx=0.0) -> pd.DataFrame:
    """Turn a daily target-weight frame (decided at close t) into held decisions.

    mode='weekly'   : Friday decisions held all week (g2_lab.weekly).
    mode='cutdaily' : asymmetric - full re-set every Friday, but on any day the weight is cut immediately if the
                      daily target falls below the current weight (adds only on Fridays).
    band            : (weekly) only change a sleeve on Friday if |target - current| > band (absolute weight).
    step            : (weekly) slow add-back: weight can rise by at most `step` per week, cuts are immediate (Friday).
    cutx            : (cutdaily) intra-week cut only when target < current * (1 - cutx)  (hysteresis).
    mode='daily'    : full daily re-set in both directions (reference).
    """
    T = T.fillna(0.0)
    fri = _fri()
    if mode == "daily":
        return T
    if mode == "cutdaily" and cutx > 0:
        vals, fv = T.values, fri.values
        out = np.zeros_like(vals)
        cur = np.zeros(vals.shape[1])
        started = False
        for t in range(len(vals)):
            if fv[t]:
                cur = vals[t].copy()
                started = True
            elif started:
                cut = vals[t] < cur * (1 - cutx)
                cur[cut] = vals[t][cut]
            out[t] = cur
        return pd.DataFrame(out, index=T.index, columns=T.columns)
    if mode == "cutdaily":
        gid = fri.cumsum()
        out = T.groupby(gid.values).cummin()
        out[gid.values == 0] = 0.0
        return out
    if band <= 0 and step is None:
        return L.weekly(T)
    vals = T.values
    out = np.zeros_like(vals)
    cur = np.zeros(vals.shape[1])
    fv = fri.values
    for t in range(len(vals)):
        if fv[t]:
            tgt = vals[t]
            new = cur.copy()
            if step is not None:
                new = np.where(tgt < cur, tgt, np.minimum(tgt, cur + step))
            else:
                chg = np.abs(tgt - cur) > band
                new[chg] = tgt[chg]
                new[tgt == 0] = 0.0
            cur = new
        out[t] = cur
    return pd.DataFrame(out, index=T.index, columns=T.columns)


def g1_target(est="cc20", tv=0.30, sym="TQQQ") -> pd.DataFrame:
    v = EST[est](sym)
    return pd.DataFrame({sym: (tv / v).clip(upper=1.0)})


def g2_target(est="cc20", up=0.45, down=0.30, n=150, basket=BASKET) -> pd.DataFrame:
    c = L.close()
    cols = {}
    for a in basket:
        u = c[L.UND[a]]
        t = pd.Series(np.where(u > u.rolling(n).mean(), up, down), index=c.index)
        cols[a] = (t / EST[est](a)).clip(upper=1.0) / len(basket)
    return pd.DataFrame(cols)


@lru_cache(maxsize=None)
def ewma_cov(hl=20, basket=BASKET):
    """EWMA covariance (zero-mean) of daily returns, annualised; returns a (T, k, k) array."""
    R = L.rets()[list(basket)].fillna(0.0).values
    lam = 0.5 ** (1.0 / hl)
    S = np.zeros((len(R), R.shape[1], R.shape[1]))
    s = np.outer(R[1], R[1])
    wsum = 0.0
    for t in range(len(R)):
        s = lam * s + (1 - lam) * np.outer(R[t], R[t])
        wsum = lam * wsum + (1 - lam)
        S[t] = s / wsum * 252
    S[:20] = np.nan
    return S


def g2_port_target(tv_up=0.40, tv_down=0.25, hl=20, n=150, basket=BASKET) -> pd.DataFrame:
    """Covariance-aware basket vol targeting.  Raw sleeve weights = 1/k each, scaled by tv_down/tv_up for sleeves whose
    index is below its n-day SMA; the whole basket is then scaled so its forecast (EWMA cov) vol equals tv_up,
    capped at 100% invested."""
    c = L.close()
    k = len(basket)
    m = np.column_stack([np.where(c[L.UND[a]] > c[L.UND[a]].rolling(n).mean(), 1.0, tv_down / tv_up)
                         for a in basket]) / k
    S = ewma_cov(hl, tuple(basket))
    pv = np.sqrt(np.einsum("ti,tij,tj->t", m, S, m))
    scale = tv_up / pv
    W = m * scale[:, None]
    tot = W.sum(axis=1)
    W = W / np.maximum(tot, 1.0)[:, None]
    W = np.nan_to_num(W)
    return pd.DataFrame(W, index=c.index, columns=list(basket))


def kelly_target(k=0.5, lb=252, hl=20, sym="TQQQ") -> pd.DataFrame:
    r = _ret(sym)
    mu = r.rolling(lb, min_periods=60).mean() * 252
    var = v_ewma(sym, hl) ** 2
    return pd.DataFrame({sym: (k * mu / var).clip(0.0, 1.0)})


def vov_target(est="ew10", tv=0.35, lam=1.0, sym="TQQQ") -> pd.DataFrame:
    """Vol-of-vol penalty: forecast vol inflated by (1 + lam * vov), vov = 60d std of weekly log-changes of vol."""
    v = EST[est](sym)
    vov = np.log(v).diff(5).rolling(60, min_periods=20).std()
    return pd.DataFrame({sym: (tv / (v * (1 + lam * vov))).clip(upper=1.0)})


# ============================================================================ equity-path overlays
def simulate_overlay(Wb: pd.DataFrame, scale_fn, mode="weekly", cost=L.COST):
    """Step-by-step replica of g2_lab.run() where the decision at close t is s_t * Wb_t and s_t = scale_fn(eq, t)
    uses the strategy's own INR equity through close t-1 (eq[:t]).  mode: 'weekly' (s updated Fridays) or
    'cutdaily' (s may fall on any day, rises only on Fridays).  Returns the final weight frame (no BIL)."""
    c = L.close()
    Wb = Wb.reindex(c.index).fillna(0.0)
    cols = list(Wb.columns)
    R = c[cols + ["BIL"]].pct_change().fillna(0.0).values
    fx = c["INR=X"].pct_change().fillna(0.0).values
    fri = _fri().values
    B = Wb.values
    n = len(B)
    W = np.zeros((n, len(cols) + 1))
    eq = np.ones(n)
    s = 1.0
    for t in range(n):
        if t >= 1:
            pos = W[t - 2] if t >= 2 else np.zeros(len(cols) + 1)
            prev = W[t - 2] if t >= 2 else np.zeros(len(cols) + 1)
            turn = np.abs(W[t - 1] - prev).sum()
            usd = pos @ R[t] - turn * cost
            eq[t] = eq[t - 1] * (1 + usd) * (1 + fx[t])
        new = scale_fn(eq[:t], t) if t >= 1 else 1.0
        if fri[t] or (mode == "cutdaily" and new < s):
            s = new
        w = s * B[t]
        tot = w.sum()
        if tot > 1:
            w = w / tot
        W[t, :-1] = w
        W[t, -1] = 1 - w.sum()
    out = pd.DataFrame(W[:, :-1], index=c.index, columns=cols)
    # cross-check against the official engine
    r_off = L.run(out)
    r_sim = pd.Series(eq, index=c.index).pct_change().fillna(0.0)[r_off.index]
    assert np.allclose(r_off.values, r_sim.values, atol=1e-10), "overlay simulator disagrees with g2_lab.run"
    return out


def dd_scale(d0=0.15, d1=0.35, smin=0.25, look=252):
    """Linear de-risking by distance from the trailing `look`-day equity high: s=1 above -d0, smin below -d1."""
    def f(eq, t):
        if t < 2:
            return 1.0
        e = eq[max(0, t - look):t]
        dd = e[-1] / e.max() - 1
        if dd >= -d0:
            return 1.0
        if dd <= -d1:
            return smin
        return 1.0 - (1.0 - smin) * (-dd - d0) / (d1 - d0)
    return f


def cppi_scale(floor=0.35, m=3.0, smin=0.2, look=252):
    """CPPI/Grossman-Zhou style: exposure = m * cushion, cushion = 1 - (1-floor)/(E/peak), peak = trailing high."""
    def f(eq, t):
        if t < 2:
            return 1.0
        e = eq[max(0, t - look):t]
        rel = e[-1] / e.max()
        cushion = 1 - (1 - floor) / rel
        return float(np.clip(m * cushion, smin, 1.0))
    return f


def eqma_scale(n=100, slow=0.5):
    """Equity-curve trend: s = slow when own equity < its n-day mean."""
    def f(eq, t):
        if t < n + 1:
            return 1.0
        return 1.0 if eq[t - 1] >= eq[t - n:t].mean() else slow
    return f


# ============================================================================ search bookkeeping
# Tuned-parameter counting convention: every numeric constant that is inherited from the baselines (tv, vol window,
# up/down targets, SMA length) or that was varied anywhere in this search counts; constants never varied (e.g. the
# 252-day look-back of the drawdown peak, the 0.5x de-risk level of the equity-MA overlay) are disclosed but not counted.
NP1 = {e: (3 if e in ("blend10_60", "max10_60", "vix") else 2) for e in EST}        # G1: tv + estimator constants
NP2 = {e: (3 if e == "garch" else 5 if e in ("blend10_60", "max10_60", "vix") else 4) for e in EST}  # G2: up, down, n + est


class Search:
    def __init__(self):
        self.rows = []
        self.cache = {}

    def ev(self, name, family, W, params, nparams):
        assert name not in self.cache, name
        r = L.run(W)
        d = L.design(r)
        obj = L.objective(r)
        row = dict(name=name, family=family, params=params, nparams=nparams, eligible=nparams <= 4, obj=obj, **d)
        self.rows.append(row)
        self.cache[name] = W
        return row

    def df(self):
        return pd.DataFrame(self.rows)

    def best(self, family_prefix, k=1):
        d = self.df()
        d = d[d.family.str.startswith(family_prefix)]
        return d.sort_values(["obj", "calmar"], ascending=False).head(k)


def run_search(verbose=True):
    S = Search()
    # ---- baselines (counted)
    S.ev("G1 baseline", "baseline", L.g1(), "cc20 tv=0.30", 2)
    S.ev("G2 Turbo baseline", "baseline", L.g2_turbo(), "cc20 up=.45 down=.30 n=150", 4)

    # ---- Stage 1: G1 vol estimator x target vol (weekly)
    for est in EST:
        for tv in (0.25, 0.30, 0.35, 0.40):
            if est == "cc20" and tv == 0.30:
                continue                                     # == baseline
            S.ev(f"G1 {est} tv{tv:.2f}", "G1-est", to_weekly(g1_target(est, tv)), f"est={est} tv={tv}", NP1[est])

    # ---- Stage 2: asymmetric / turnover controls on the top G1 estimators (chosen on design)
    top = S.best("G1-est", 40).drop_duplicates(subset=None)
    top_est = []
    for p in top.params:
        e = p.split()[0].split("=")[1]
        if e not in top_est:
            top_est.append(e)
        if len(top_est) == 3:
            break
    for est in top_est + (["cc20"] if "cc20" not in top_est else []):
        for tv in (0.30, 0.35, 0.40):
            T = g1_target(est, tv)
            S.ev(f"G1 {est} tv{tv:.2f} cutdaily", "G1-asym", to_weekly(T, "cutdaily"), f"est={est} tv={tv} cut-daily/add-Fri", NP1[est])
            S.ev(f"G1 {est} tv{tv:.2f} band.10", "G1-asym", to_weekly(T, band=0.10), f"est={est} tv={tv} band=0.10", NP1[est] + 1)
            S.ev(f"G1 {est} tv{tv:.2f} step.25", "G1-asym", to_weekly(T, step=0.25), f"est={est} tv={tv} add<=0.25/wk", NP1[est] + 1)

    # ---- Stage 3: vol-of-vol penalty and Kelly (G1)
    for lam in (0.5, 1.0, 2.0):
        for tv in (0.35, 0.40):
            S.ev(f"G1 vov ew10 lam{lam} tv{tv:.2f}", "G1-vov", to_weekly(vov_target("ew10", tv, lam)), f"est=ew10 tv={tv} lam={lam}", 4)
    for k in (0.25, 0.5, 1.0):
        for lb in (126, 252):
            S.ev(f"G1 kelly k{k} lb{lb}", "G1-kelly", to_weekly(kelly_target(k, lb)), f"k={k} lookback={lb} hl=20", 3)

    # ---- Stage 4: equity-path overlays on G1 (baseline sizing and best sizing so far)
    g1_rows = S.df()
    g1_rows = g1_rows[g1_rows.family.isin(["G1-est", "G1-asym", "G1-vov"])].sort_values("obj", ascending=False)
    best_g1 = g1_rows.iloc[0]
    bases = {"G1": (L.g1(), "weekly", 2), "G1best": (S.cache[best_g1["name"]], "cutdaily" if "cutdaily" in best_g1["name"] else "weekly",
                                                     int(best_g1["nparams"]))}
    for bn, (Wb, md, npb) in bases.items():
        for d0, d1 in ((0.10, 0.30), (0.15, 0.35), (0.20, 0.40)):
            for smin in (0.25, 0.50):
                S.ev(f"{bn} ddlin {d0}/{d1} smin{smin}", "G1-overlay", simulate_overlay(Wb, dd_scale(d0, d1, smin), md),
                     f"base={bn}[{best_g1['name'] if bn=='G1best' else 'G1'}] dd-linear d0={d0} d1={d1} smin={smin}", npb + 3)
        for fl, m in ((0.30, 3.0), (0.40, 3.0), (0.40, 4.0)):
            S.ev(f"{bn} cppi f{fl} m{m}", "G1-overlay", simulate_overlay(Wb, cppi_scale(fl, m), md),
                 f"base={bn} cppi floor={fl} m={m} smin=0.2", npb + 2)
        for n in (50, 100, 200):
            S.ev(f"{bn} eqma{n}", "G1-overlay", simulate_overlay(Wb, eqma_scale(n, 0.5), md),
                 f"base={bn} equity<{n}d-mean -> 0.5x", npb + 1)

    # ---- Stage 5: G2 basket, per-sleeve estimator x regime targets
    for est in ("cc20", "ew10", "ew20", "yz20", "und_ew10", "garch", "max10_60"):
        for up, down in ((0.45, 0.30), (0.40, 0.25), (0.50, 0.30), (0.35, 0.25)):
            if est == "cc20" and (up, down) == (0.45, 0.30):
                continue
            S.ev(f"G2 {est} {up}/{down}", "G2-sleeve", to_weekly(g2_target(est, up, down)), f"est={est} up={up} down={down} n=150", NP2[est])
    top2 = S.best("G2-sleeve", 3)
    for _, row in top2.iterrows():
        p = dict(kv.split("=") for kv in row.params.split())
        T = g2_target(p["est"], float(p["up"]), float(p["down"]))
        S.ev(row["name"] + " cutdaily", "G2-sleeve-asym", to_weekly(T, "cutdaily"), row.params + " cut-daily/add-Fri", int(row.nparams))
        S.ev(row["name"] + " band.05", "G2-sleeve-asym", to_weekly(T, band=0.05), row.params + " band=0.05", int(row.nparams) + 1)
    T = g2_target("cc20", 0.45, 0.30)
    S.ev("G2 cc20 0.45/0.3 cutdaily", "G2-sleeve-asym", to_weekly(T, "cutdaily"), "est=cc20 up=0.45 down=0.30 cut-daily/add-Fri", 4)

    # ---- Stage 6: G2 covariance-aware basket vol targeting
    for hl in (10, 20, 40):
        for tu, td in ((0.30, 0.30), (0.35, 0.35), (0.35, 0.25), (0.40, 0.25), (0.40, 0.30), (0.45, 0.30)):
            S.ev(f"G2port hl{hl} {tu}/{td}", "G2-port", to_weekly(g2_port_target(tu, td, hl)), f"tv_up={tu} tv_down={td} hl={hl} n=150", 4)
    topp = S.best("G2-port", 3)
    for _, row in topp.iterrows():
        p = dict(kv.split("=") for kv in row.params.split())
        T = g2_port_target(float(p["tv_up"]), float(p["tv_down"]), int(p["hl"]))
        S.ev(row["name"] + " cutdaily", "G2-port-asym", to_weekly(T, "cutdaily"), row.params + " cut-daily/add-Fri", 4)

    # ---- Stage 7: equity overlays on G2 (Turbo and best G2 sizing)
    g2_rows = S.df()
    g2_rows = g2_rows[g2_rows.family.str.startswith("G2")].sort_values(["obj", "calmar"], ascending=False)
    best_g2 = g2_rows.iloc[0]
    bases = {"G2T": (L.g2_turbo(), "weekly", 4),
             "G2best": (S.cache[best_g2["name"]], "cutdaily" if "cutdaily" in best_g2["name"] else "weekly", int(best_g2["nparams"]))}
    for bn, (Wb, md, npb) in bases.items():
        for d0, d1 in ((0.10, 0.30), (0.15, 0.35), (0.20, 0.40)):
            S.ev(f"{bn} ddlin {d0}/{d1} smin0.5", "G2-overlay", simulate_overlay(Wb, dd_scale(d0, d1, 0.5), md),
                 f"base={bn}[{best_g2['name'] if bn=='G2best' else 'G2 Turbo'}] dd-linear d0={d0} (d1=d0+0.2, smin=0.5 fixed)", npb + 1)
        S.ev(f"{bn} cppi f0.4 m3.0", "G2-overlay", simulate_overlay(Wb, cppi_scale(0.4, 3.0), md), f"base={bn} cppi floor=0.4 (m=3 fixed)", npb + 1)
        for n in (100, 200):
            S.ev(f"{bn} eqma{n}", "G2-overlay", simulate_overlay(Wb, eqma_scale(n, 0.5), md), f"base={bn} equity<{n}d-mean -> 0.5x", npb + 1)

    # ---- Stage 8: refine the asymmetric (cut-daily / add-Friday) rule, which was the only consistent winner
    for est in ("cc20", "und_cc20"):
        for tv in (0.25, 0.275):
            S.ev(f"G1 {est} tv{tv:.3f} cutdaily", "G1-asym", to_weekly(g1_target(est, tv), "cutdaily"), f"est={est} tv={tv} cut-daily/add-Fri", 2)
        for x in (0.10, 0.20):
            S.ev(f"G1 {est} tv0.30 cutdaily x{x}", "G1-asym", to_weekly(g1_target(est, 0.30), "cutdaily", cutx=x),
                 f"est={est} tv=0.30 cut-daily if >{x:.0%} below, add-Fri", 3)
        S.ev(f"G1 {est} tv0.30 daily", "G1-asym", to_weekly(g1_target(est, 0.30), "daily"), f"est={est} tv=0.30 full daily rebalance", 2)
    S.ev("G2 cc20 0.45/0.3 daily", "G2-sleeve-asym", to_weekly(g2_target("cc20", 0.45, 0.30), "daily"), "est=cc20 up=0.45 down=0.30 full daily rebalance", 4)
    for up, down in ((0.45, 0.30), (0.40, 0.25)):
        for x in (0.10, 0.20):
            S.ev(f"G2 cc20 {up}/{down} cutdaily x{x}", "G2-sleeve-asym", to_weekly(g2_target("cc20", up, down), "cutdaily", cutx=x),
                 f"est=cc20 up={up} down={down} n=150 cut-daily if >{x:.0%} below", 5)
        for est in ("ew10", "und_ew10"):
            S.ev(f"G2 {est} {up}/{down} cutdaily", "G2-sleeve-asym", to_weekly(g2_target(est, up, down), "cutdaily"),
                 f"est={est} up={up} down={down} n=150 cut-daily/add-Fri", NP2[est])
    for est, up, down in (("cc20", 0.50, 0.30), ("garch", 0.45, 0.30), ("garch", 0.40, 0.25)):
        S.ev(f"G2 {est} {up}/{down} cutdaily", "G2-sleeve-asym", to_weekly(g2_target(est, up, down), "cutdaily"),
             f"est={est} up={up} down={down} n=150 cut-daily/add-Fri", NP2[est])
    Wb = to_weekly(g1_target("cc20", 0.30), "cutdaily")
    for d0 in (0.10, 0.15, 0.20):
        S.ev(f"G1cut ddlin {d0}/{d0+0.2:.2f} smin0.5", "G1-overlay", simulate_overlay(Wb, dd_scale(d0, d0 + 0.2, 0.5), "cutdaily"),
             f"base=G1 cc20 tv0.30 cutdaily; dd-linear d0={d0} (d1=d0+0.2, smin=0.5)", 4)
    S.ev("G1cut eqma200", "G1-overlay", simulate_overlay(Wb, eqma_scale(200, 0.5), "cutdaily"),
         "base=G1 cc20 tv0.30 cutdaily; equity<200d-mean -> 0.5x", 3)
    return S


# ============================================================================ finalists (fixed from the design search)
def finalist_1() -> pd.DataFrame:
    """G2 basket, underlying-vol sizing, asymmetric rebalancing.
    Sleeves TQQQ/TECL/SOXL/UPRO, each weight = 1/4 * min(1, target / (3 x EWMA(halflife 10d) vol of its index)),
    index = QQQ/XLK/SMH/SPY, target = 40% if index > its 150-day SMA else 25%.  Full re-set every Friday close;
    on any other day a sleeve is cut at the close as soon as its target falls below the weight held (no adds intra-week).
    Tuned params (4): up=0.40, down=0.25, SMA n=150, EWMA halflife=10."""
    return to_weekly(g2_target("und_ew10", 0.40, 0.25, 150), "cutdaily")


def finalist_2() -> pd.DataFrame:
    """G1 with underlying-vol sizing, asymmetric rebalancing.
    TQQQ weight = min(1, 0.25 / (3 x 20-day close-to-close annualised vol of QQQ)); full re-set every Friday close,
    cut on any day the target falls below the weight held; rest BIL.  Tuned params (2): tv=0.25, window=20."""
    return to_weekly(g1_target("und_cc20", 0.25), "cutdaily")


def finalist_3() -> pd.DataFrame:
    """G1 (cut-daily variant) with an own-equity drawdown brake.
    Base: TQQQ weight = min(1, 0.30 / 20d vol of TQQQ), re-set Fridays, cut any day the target drops below the holding.
    Multiplier s from the strategy's own INR equity through the previous close: dd = equity / max(equity, last 252d) - 1;
    s = 1 if dd >= -15%, 0.5 if dd <= -35%, linear in between; s re-set on Fridays and may only fall intra-week.
    Tuned params (4): tv=0.30, window=20, d0=0.15, smin=0.5 (d1 = d0 + 0.20; 252d peak look-back fixed).
    Live use: compute dd on the real account equity (INR)."""
    return simulate_overlay(to_weekly(g1_target("cc20", 0.30), "cutdaily"), dd_scale(0.15, 0.35, 0.5), "cutdaily")


FINALISTS = {"G2 und_ew10 0.4/0.25 cutdaily": ("finalist_1", finalist_1),
             "G1 und_cc20 tv0.250 cutdaily": ("finalist_2", finalist_2),
             "G1cut ddlin 0.15/0.35 smin0.5": ("finalist_3", finalist_3)}

GROUPS = {"G2 basket sizing": ("G2-sleeve", "G2-port"),
          "G1 sizing": ("G1-est", "G1-asym", "G1-vov", "G1-kelly"),
          "Equity-path overlay": ("G1-overlay", "G2-overlay")}


def select_finalists(D: pd.DataFrame):
    """Rule fixed before any holdout call: best eligible (<= 4 tuned params, finite objective) config by design
    objective in each of three mechanism groups."""
    out = []
    for g, fams in GROUPS.items():
        d = D[D.family.str.startswith(fams) & D.eligible & np.isfinite(D.obj)]
        out.append((g, d.sort_values(["obj", "calmar"], ascending=False).iloc[0]))
    return out


# ============================================================================ reporting
def fmt_row(name, s):
    return (f"| {name} | {s['cagr']*100:.1f}% | {s['max_dd']*100:.1f}% | {s['sharpe']:.2f} | {s['sortino']:.2f} | "
            f"{s['calmar']:.2f} | {s['pf_weekly']:.2f} |")


# Written after the single holdout run (text only - nothing was re-tuned).
VERDICT = """**Short version: nothing here should replace G1 or G2 Turbo. The design gains did not hold up out of sample.**

1. **Better vol forecasts do not help.** Across 19 estimators the plain 20-day close-to-close vol is as good as
   anything on design (EWMA, Yang-Zhang, Garman-Klass, Parkinson, GARCH, VIX-implied, semivol, blends). For a given
   estimator, design Calmar depends far more on the *target level* (lower target, higher Calmar, because the 100% cap
   makes the sizing convex) than on how vol is forecast. Fractional Kelly (Calmar 0.40-0.60), covariance-aware basket
   targeting (0.54-0.68, worse than Turbo's per-sleeve sizing: the four sleeves are 0.83-0.98 correlated, so
   diversification adds little and the 100% cap binds) and the vol-of-vol penalty were all worse than the baseline.
2. **The only consistent design-period improvement was a rebalancing rule, not a forecast:** *cut-daily / add-Friday*
   (re-set every Friday, but cut the same day the vol target drops below the holding). On design it raised Sharpe by
   +0.03 to +0.07 and Calmar by +0.01 to +0.13 in all 25 estimator/target pairs where it was tried, at a cost of about
   1-2 extra turns a year. For G1, full daily rebalancing did about as well (Calmar 0.81 vs 0.81). For the G2 basket,
   cut-daily was clearly better than daily (0.87 vs 0.80).
3. **Equity-path overlays (drawdown brake, CPPI, equity MA)** lower max DD, but usually cost as much CAGR as they save.
   On the plain G1 baseline every overlay fails the 25% CAGR constraint. On cut-daily G1 the best brake added only
   +0.014 Calmar (finalist_3). On cut-daily G2 the brakes lowered Calmar. The best-looking result (Turbo+cut-daily+200d equity MA, Calmar 0.91) had 5
   tuned parameters and sat next to a 100d version at 0.69, which is a sign of fitting noise. It was not eligible.
4. **Holdout.** All three finalists kept their *drawdown* advantage out of sample (max DD lower than the matching
   baseline in 2023-25 and in 2026). But they gave up more return than risk, so Calmar and Sharpe were **worse than the
   baselines in both 2023-25 and 2026**:
   - finalist_1 vs G2 Turbo: Calmar 1.21 vs 1.35 (2023-25), 0.53 vs 0.90 (2026).
   - finalist_2 vs G1: 1.57 vs 1.69 and 0.41 vs 0.46.
   - finalist_3 vs G1: 1.53 vs 1.69 and 0.35 vs 0.46.

   Full-period (2010-26) Calmar is slightly higher for all three (0.88-0.90 vs 0.86), but that is driven by the design
   years they were chosen on. Average exposure is 3-11 points lower than the matching baseline, which costs return in the
   2023-26 bull market.
5. **What to keep.** finalist_2 (G1 with the target cut to 25%, 3 x QQQ vol, cut-daily) is a reasonable *lower-risk
   setting* of G1, not a better strategy. It has 2 parameters. In every period its drawdown is 4-6 points smaller and its
   CAGR is 2-12 points lower. The cut-daily rule is the one idea worth carrying into other agents' combinations, as an
   execution choice to test on design. It needs a daily check of the vol target, which is easy with IBKR. Its own
   out-of-sample effect was *not* isolated: every finalist also changed the target level, and testing the rule alone
   on holdout would have taken a 4th holdout call. Do not expect a Calmar improvement from it. On this evidence the
   sizing layer of G1/G2 is already about as good as simple vol targeting gets, and further gains have to come from
   the signal or the asset mix.
"""

HDR = "| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |\n|---|---|---|---|---|---|---|"


def turnover_py(W):
    r = L.run(W)
    t = r.attrs["turnover"][L.DESIGN[0]:L.DESIGN[1]]
    return t.sum() / (len(t) / 252)


if __name__ == "__main__":
    design_only = "--design-only" in sys.argv
    S = run_search()
    D = S.df()
    n_cfg = len(D)
    print("configs evaluated:", n_cfg)
    pd.set_option("display.width", 250, "display.max_colwidth", 80, "display.max_rows", 400)
    show = D.sort_values(["obj", "calmar"], ascending=False)
    print(show[["name", "family", "nparams", "eligible", "obj", "cagr", "max_dd", "sharpe", "sortino", "calmar",
                "pf_weekly"]].head(40).round(3).to_string())
    sel = select_finalists(D)
    for g, row in sel:
        print("finalist", g, "->", row["name"], round(row.obj, 3))
        assert row["name"] in FINALISTS, f"search picked {row['name']} - update FINALISTS before any holdout"
        Wf = FINALISTS[row["name"]][1]()
        assert np.allclose(L.run(Wf).values, L.run(S.cache[row["name"]]).values), "finalist function != search config"
    if design_only:
        sys.exit(0)

    # ---------------- holdout: once per finalist (+ baselines for reference)
    os.makedirs("reports/tqqq/agents", exist_ok=True)
    runs = {"G1 baseline": L.run(L.g1()), "G2 Turbo baseline": L.run(L.g2_turbo())}
    for g, row in sel:
        runs[FINALISTS[row["name"]][0] + ": " + row["name"]] = L.run(FINALISTS[row["name"]][1]())
    H = {k: L.holdout(r) for k, r in runs.items()}
    Dz = {k: L.design(r) for k, r in runs.items()}

    md = []
    md.append("# Position sizing & risk framework (agent: sizing_risk)\n")
    md.append(f"Script: `research_loop/agents/sizing_risk.py` (re-run: `python -m research_loop.agents.sizing_risk`). "
              f"Engine, costs (0.15%/turnover), INR conversion and protocol: `research_loop/g2_lab.py`.\n")
    md.append(f"**Configurations evaluated on design (2010-03-12..2022-12-31): {n_cfg}** (incl. the 2 baselines). "
              "Every evaluation is counted; holdout() was called only after the 3 finalists were fixed, once each.\n")
    md.append("## What was tested\n")
    md.append("- 19 volatility forecasts for G1 x target vol 25/30/35/40%: close-to-close 10/20/40/60d, EWMA half-life "
              "5/10/20/40, Parkinson, Garman-Klass, Yang-Zhang 10/20, downside semivol, 3 x underlying (QQQ) vol, VIX-implied "
              "(VIX x trailing realised/implied ratio), RMS blend and max of fast/slow vol, GARCH(1,1) refit yearly on an "
              "expanding window (grid-MLE, variance targeting, 5-day-ahead forecast).\n"
              "- Rebalancing/response rules: asymmetric *cut-daily / add-Friday*, hysteresis on the daily cut (10/20%), "
              "no-trade bands, slow add-back (+25%/wk), full daily rebalance.\n"
              "- Vol-of-vol penalty, fractional Kelly (trailing mean / EWMA variance).\n"
              "- G2 basket: per-sleeve estimator x regime targets, covariance-aware basket vol targeting (EWMA covariance, "
              "half-life 10/20/40, regime-tilted sleeve mix).\n"
              "- Equity-path overlays simulated step by step on the strategy's own INR equity (decision at t uses equity "
              "through t-1; cross-checked against g2_lab.run): linear drawdown brake vs trailing-252d high, CPPI-style "
              "cushion, equity-curve moving-average filter; applied to G1, G2 Turbo and the best G1/G2 sizing rules.\n")
    md.append("Parameter-count convention: inherited constants (target vol, vol window, up/down targets, SMA length) and "
              "anything varied in the search count as tuned; rules with > 4 are marked ineligible.\n")
    md.append("## Top 10 design results (by objective)\n")
    md.append("| # | Config | Family | Params | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk | Eligible |\n"
              "|---|---|---|---|---|---|---|---|---|---|---|")
    top = show.head(10)
    for i, (_, r) in enumerate(top.iterrows(), 1):
        md.append(f"| {i} | {r['name']} | {r.family} | {r.nparams} | {r.cagr*100:.1f}% | {r.max_dd*100:.1f}% | "
                  f"{r.sharpe:.2f} | {r.sortino:.2f} | {r.calmar:.2f} | {r.pf_weekly:.2f} | {'yes' if r.eligible else 'no'} |")
    for nm in ("G1 baseline", "G2 Turbo baseline"):
        r = D[D.name == nm].iloc[0]
        md.append(f"| ref | {nm} | baseline | {r.nparams} | {r.cagr*100:.1f}% | {r.max_dd*100:.1f}% | {r.sharpe:.2f} | "
                  f"{r.sortino:.2f} | {r.calmar:.2f} | {r.pf_weekly:.2f} | {'fails Sortino constraint' if nm.startswith('G2') else 'reference'} |")
    md.append("")
    # family summary
    md.append("## Best design result per idea family\n")
    md.append("| Family | Configs | Best config | Design Calmar | CAGR | Sortino |\n|---|---|---|---|---|---|")
    for fam, d in D.groupby("family"):
        b = d.sort_values(["obj", "calmar"], ascending=False).iloc[0]
        md.append(f"| {fam} | {len(d)} | {b['name']} | {b.calmar:.3f}{'' if np.isfinite(b.obj) else ' (fails constraint)'} | "
                  f"{b.cagr*100:.1f}% | {b.sortino:.2f} |")
    md.append("")
    md.append("## Finalists (selection rule fixed before holdout: best eligible config by design objective in each of "
              "three mechanism groups: G2 basket sizing / G1 sizing / equity-path overlay)\n")
    for g, row in sel:
        fn, f = FINALISTS[row["name"]]
        md.append(f"**{fn}()** - group *{g}* - `{row['name']}` (design objective {row.obj:.3f}, design turnover "
                  f"{turnover_py(f()):.1f}x/yr)\n")
        md.append("```\n" + f.__doc__.strip() + "\n```\n")
    md.append("## Holdout (called once per finalist)\n")
    for per, key in (("Design 2010-03-12..2022", None), ("Validation 2023-2025", "validation_2023_25"),
                     ("Lockbox 2026 (to 2026-12-04)", "lockbox_2026"), ("Full 2010-2026", "full")):
        md.append(f"### {per}\n")
        md.append(HDR)
        for k in runs:
            md.append(fmt_row(k, Dz[k] if key is None else H[k][key]))
        md.append("")
    md.append("### Calendar-year returns (INR)\n")
    Y = pd.DataFrame({k: L.yearly(r) for k, r in runs.items()})
    md.append("| Year | " + " | ".join(Y.columns) + " |\n|---|" + "---|" * len(Y.columns))
    for y, row in Y.iterrows():
        md.append(f"| {y} | " + " | ".join(f"{v*100:.1f}%" for v in row) + " |")
    md.append("")
    md.append("## Verdict\n")
    md.append(VERDICT)
    open("reports/tqqq/agents/sizing_risk.md", "w").write("\n".join(md))
    json.dump({"n_configs": n_cfg, "design": {k: v for k, v in Dz.items()}, "holdout": H}, open(
        "reports/tqqq/agents/sizing_risk.json", "w"), indent=1, default=float)
    for k in runs:
        print(k)
        print("  design ", {a: round(b, 3) for a, b in Dz[k].items()})
        for p_, v in H[k].items():
            print("  ", p_, {a: round(b, 3) for a, b in v.items()})
