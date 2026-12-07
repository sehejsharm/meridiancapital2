"""Universe and cross-asset allocation research for G1 / G2 Turbo (agent: universe_alloc).

Question: can a different set of sleeves (2x vs 3x, small caps, gold / bonds / dollar) or a different way of
weighting them (inverse-vol, risk budgeting, min-variance, HRP, relative-strength, dual momentum with a defensive
fallback, portfolio-level vol targeting) beat G1 on the design objective of research_loop/g2_lab.py?

Protocol (g2_lab.py): every configuration below is evaluated on DESIGN only (2010-03-12..2022-12-31) and counted.
Finalist rule: the 3 highest design objectives (see `select`). Each finalist and the two baselines are then run
once with `holdout()`. Nothing was re-tuned after the holdout numbers were seen (the finalist functions below are
frozen; main() asserts the design-only selection still picks exactly them).

No look-ahead: all signals use closes up to and including the decision Friday; `g2_lab.run` adds the one-day
execution delay. Momentum / SMA signals may use pre-2010 history of the underlying indices (data that existed at the
time) as warm-up for long lookbacks; volatility and covariance estimates use g2_lab's own return series, so no
config starts investing earlier than G1 does.

Run:  cd /home/user/meridiancapital2 && python research_loop/agents/universe_alloc.py
Outputs: reports/tqqq/agents/universe_alloc.md, reports/tqqq/agents/universe_alloc_grid.csv
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from research_loop import g2_lab as L  # noqa: E402

SQ = np.sqrt(252)
OUT_DIR = ROOT / "reports" / "tqqq" / "agents"


# ----------------------------------------------------------------------------- data helpers
@lru_cache(maxsize=1)
def _raw():
    """Raw adjusted closes on US trading days (SPY present), forward-filled; used for signal warm-up only."""
    c = pd.read_parquet(f"{L.D}/close.parquet")
    c = c[c["SPY"].notna()].ffill()
    return c, c.pct_change()


def idx():
    return L.close().index


def vol(a, n=20) -> pd.Series:
    """Same convention as g2_lab.vol (trading-day index of g2_lab.load), so sizing starts on the same day as G1."""
    return L.rets()[a].rolling(n).std() * SQ


def mom(a, n) -> pd.Series:
    c, _ = _raw()
    return (c[a] / c[a].shift(n) - 1).reindex(idx())


def xmom(a, n) -> pd.Series:
    """Excess momentum over T-bills (BIL)."""
    return mom(a, n) - mom("BIL", n)


def above_sma(a, n) -> pd.Series:
    c, _ = _raw()
    return (c[a] > c[a].rolling(n).mean()).reindex(idx())


def vt(a, tv, n=20) -> pd.Series:
    """Single-sleeve vol-target weight min(1, tv / vol)."""
    return (tv / vol(a, n)).clip(upper=1.0).fillna(0.0)


def fridays():
    i = idx()
    return i[i.dayofweek == 4]


def finish(cols: dict) -> pd.DataFrame:
    return L.weekly(pd.DataFrame(cols, index=idx()).fillna(0.0))


# ----------------------------------------------------------------------------- portfolio construction maths
def w_iv(S, b=None):
    s = np.sqrt(np.diag(S))
    b = np.ones(len(s)) if b is None else np.asarray(b, float)
    w = b / s
    return w / w.sum()


def w_rb(S, b=None, iters=300):
    """Risk budgeting (ERC when b is equal) by cyclical coordinate descent on 0.5 w'Sw - sum b log w."""
    n = len(S)
    b = np.ones(n) / n if b is None else np.asarray(b, float) / np.sum(b)
    w = w_iv(S, b)
    for _ in range(iters):
        for i in range(n):
            c = S[i] @ w - S[i, i] * w[i]
            w[i] = (-c + np.sqrt(c * c + 4 * S[i, i] * b[i])) / (2 * S[i, i])
    return w / w.sum()


def _proj_simplex(v):
    u = np.sort(v)[::-1]
    css = np.cumsum(u)
    rho = np.nonzero(u * np.arange(1, len(v) + 1) > (css - 1))[0][-1]
    th = (css[rho] - 1) / (rho + 1.0)
    return np.maximum(v - th, 0)


def w_minvar(S, iters=2000):
    w = w_iv(S)
    step = 1.0 / np.linalg.eigvalsh(S).max()
    for _ in range(iters):
        w = _proj_simplex(w - step * (S @ w))
    return w


def w_hrp(S):
    """Hierarchical risk parity (Lopez de Prado): single-linkage order + recursive bisection."""
    sd = np.sqrt(np.diag(S))
    C = S / np.outer(sd, sd)
    D = np.sqrt(np.clip(0.5 * (1 - C), 0, None))
    clusters = {i: [i] for i in range(len(S))}
    nxt = len(S)
    while len(clusters) > 1:
        keys = list(clusters)
        best = None
        for a in range(len(keys)):
            for b in range(a + 1, len(keys)):
                d = min(D[i, j] for i in clusters[keys[a]] for j in clusters[keys[b]])
                if best is None or d < best[0]:
                    best = (d, keys[a], keys[b])
        _, ka, kb = best
        clusters[nxt] = clusters.pop(ka) + clusters.pop(kb)
        nxt += 1
    order = list(clusters.values())[0]
    w = np.ones(len(S))
    stack = [order]
    while stack:
        it = stack.pop()
        if len(it) < 2:
            continue
        h = len(it) // 2
        l, r = it[:h], it[h:]

        def cvar(ix):
            s = S[np.ix_(ix, ix)]
            iv = 1 / np.diag(s)
            iv /= iv.sum()
            return iv @ s @ iv
        vl, vr = cvar(l), cvar(r)
        a = 1 - vl / (vl + vr)
        w[l] *= a
        w[r] *= 1 - a
        stack += [l, r]
    return w / w.sum()


METHODS = {"iv": w_iv, "rb": w_rb, "erc": lambda S, b=None: w_rb(S), "minvar": lambda S, b=None: w_minvar(S),
           "hrp": lambda S, b=None: w_hrp(S)}


def cov_alloc(assets, method, n=60, tv=None, budget=None, tv_n=20) -> pd.DataFrame:
    """Weights from a trailing covariance on each Friday, then scaled to a portfolio vol target (cap 100%)."""
    X = L.rets()[list(assets)]
    pos = X.index
    A = X.to_numpy()
    out = {}
    for t in fridays():
        k = pos.searchsorted(t, side="right")
        win = A[max(0, k - n):k]
        if len(win) < n or np.isnan(win).any():
            continue
        S = np.cov(win, rowvar=False) * 252
        w = METHODS[method](S, budget)
        if tv is not None:
            wv = A[max(0, k - tv_n):k]
            Sv = np.cov(wv, rowvar=False) * 252
            sp = np.sqrt(max(w @ Sv @ w, 1e-12))
            w = w * min(1.0, tv / sp)
        out[t] = w
    W = pd.DataFrame(out, index=list(assets)).T.reindex(idx())
    return L.weekly(W)


def pick_best(cands, n):
    """Daily name of the candidate with the highest positive excess momentum (None -> cash)."""
    M = pd.DataFrame({d: xmom(d, n) for d in cands})
    best = M.idxmax(axis=1).where(M.max(axis=1) > 0)
    return best


# ----------------------------------------------------------------------------- strategy families
BASK = {"G2-4": ("TQQQ", "TECL", "SOXL", "UPRO"), "X5": ("TQQQ", "TECL", "SOXL", "UPRO", "TNA"),
        "TQQQ+UPRO": ("TQQQ", "UPRO"), "TQQQ+TNA": ("TQQQ", "TNA"), "2x4": ("QLD", "ROM", "USD", "SSO"),
        "QLD+SSO": ("QLD", "SSO")}
DEF = {"lev": ("UGL", "TMF", "UUP"), "unlev": ("GLD", "TLT", "UUP")}


def single_vt(asset, tv):
    return finish({asset: vt(asset, tv)})


def ew_sleeve_vt(basket, tv):
    b = BASK[basket]
    return finish({a: vt(a, tv) / len(b) for a in b})


def xs_mom(k, n, tv, universe=BASK["X5"]):
    """Top-k sleeves by n-day ETF return; each held at 1/k * min(1, tv/vol) if its excess momentum > 0."""
    M = pd.DataFrame({a: xmom(a, n) for a in universe})
    rk = M.rank(axis=1, ascending=False)
    cols = {a: ((rk[a] <= k) & (M[a] > 0)).astype(float) * vt(a, tv) / k for a in universe}
    return finish(cols)


def gtaa_mom(universe, k, n, tv):
    return xs_mom(k, n, tv, universe)


def ew_port_vt(basket, tv, n):
    """Equal-weight basket scaled so the basket's trailing n-day vol hits tv (portfolio-level, uses correlations)."""
    b = BASK[basket]
    X = L.rets()[list(b)]
    pv = X.mean(axis=1).rolling(n).std() * SQ                  # vol of the equal-weight basket
    s = (tv / pv).clip(upper=1.0).reindex(idx()).fillna(0.0)
    return finish({a: s / len(b) for a in b})


def risk_budget_mix(defs, b_eq, method, tv, eq="TQQQ"):
    assets = (eq,) + tuple(defs)
    bud = [b_eq] + [(1 - b_eq) / len(defs)] * len(defs)
    return cov_alloc(assets, method, n=60, tv=tv, budget=bud, tv_n=20)


def static_mix(mix: dict):
    return finish({a: pd.Series(w, index=idx()) for a, w in mix.items()})


def dual_mom(signal, tv, mode, dset):
    """TQQQ vol-targeted while QQQ's absolute momentum / trend is positive; otherwise (and, in 'fill' mode, also
    with the vol-target leftover) hold the defensive asset with the highest positive excess momentum."""
    if signal == "sma200":
        on, dn = above_sma("QQQ", 200).astype(float), 126
    else:
        n = int(signal[3:])
        on, dn = (xmom("QQQ", n) > 0).astype(float), n
    weq = on * vt("TQQQ", tv)
    best = pick_best(DEF[dset], dn)
    cols = {"TQQQ": weq}
    for d in DEF[dset]:
        wd = vt(d, tv) * (best == d)
        cols[d] = (1 - on) * wd if mode == "fallback" else np.minimum(1 - weq, wd)
    return finish(cols)


def leftover_fill(base, fill, tv=0.30):
    """Base equity weights (G1 or G2 Turbo); the uninvested remainder goes to a defensive sleeve instead of BIL."""
    W = L.g1(tv) if base.startswith("G1") else L.g2_turbo()
    left = (1 - W.sum(axis=1)).clip(lower=0)
    W = W.copy()
    if fill in ("mom_lev", "mom_unlev"):
        best = pick_best(DEF[fill[4:]], 126)
        for d in DEF[fill[4:]]:
            W[d] = L.weekly(pd.DataFrame({d: np.minimum(left, vt(d, 0.30)) * (best == d)}))[d]
    else:
        W[fill] = L.weekly(pd.DataFrame({fill: np.minimum(left, vt(fill, 0.30))}))[fill]
    return W


def abs_filter_sleeves(basket, filt, tv):
    b = BASK[basket]
    cols = {}
    for a in b:
        u = L.UND[a]
        on = (xmom(u, 126) > 0) if filt == "mom126" else above_sma(u, 200)
        cols[a] = on.astype(float) * vt(a, tv) / len(b)
    return finish(cols)


# ----------------------------------------------------------------------------- the grid
def grid():
    G = []
    add = lambda fam, name, fn: G.append((fam, name, fn))
    for a in ("TQQQ", "QLD", "TECL", "ROM", "SOXL", "USD", "UPRO", "SSO", "TNA"):
        for tv in (0.3, 0.4, 0.5):
            add("F1 single sleeve vol-target", f"{a} tv={tv}", lambda a=a, tv=tv: single_vt(a, tv))
    for bk in ("G2-4", "X5", "TQQQ+UPRO", "TQQQ+TNA", "2x4", "QLD+SSO"):
        for tv in (0.3, 0.4, 0.5):
            add("F2 equal-weight sleeves vol-target", f"{bk} tv={tv}", lambda bk=bk, tv=tv: ew_sleeve_vt(bk, tv))
    for k in (1, 2, 3):
        for n in (63, 126):
            for tv in (0.3, 0.4, 0.5):
                add("F3 relative-strength top-k (3x equity)", f"X5 top{k} L={n} tv={tv}",
                    lambda k=k, n=n, tv=tv: xs_mom(k, n, tv))
    for defs in (("UGL", "TMF"), ("UGL",), ("TMF",), ("UGL", "TMF", "UUP")):
        for b in (0.6, 0.75, 0.9):
            for m in ("iv", "rb"):
                for tv in (0.3, 0.45):
                    add("F4 all-weather risk budget", f"TQQQ+{'/'.join(defs)} b_eq={b} {m} tv={tv}",
                        lambda defs=defs, b=b, m=m, tv=tv: risk_budget_mix(defs, b, m, tv))
    for nm, mix in (("UPRO55/TMF45", {"UPRO": .55, "TMF": .45}), ("TQQQ55/TMF45", {"TQQQ": .55, "TMF": .45}),
                    ("TQQQ50/UGL25/TMF25", {"TQQQ": .5, "UGL": .25, "TMF": .25}),
                    ("TQQQ60/UGL40", {"TQQQ": .6, "UGL": .4})):
        add("F4 all-weather risk budget", f"static {nm}", lambda mix=mix: static_mix(mix))
    U7 = ("TQQQ", "TECL", "SOXL", "UPRO", "TNA", "UGL", "TMF")
    for m in ("iv", "erc", "minvar", "hrp"):
        for n in (60, 126):
            for tv in (0.3, 0.45):
                add("F5 covariance allocators (7 sleeves)", f"U7 {m} n={n} tv={tv}",
                    lambda m=m, n=n, tv=tv: cov_alloc(U7, m, n=n, tv=tv))
    for sig in ("mom126", "mom252", "sma200"):
        for tv in (0.3, 0.4, 0.5):
            for mode in ("fallback", "fill"):
                for ds in ("lev", "unlev"):
                    add("F6 dual momentum + defensive", f"{sig} tv={tv} {mode} def={ds}",
                        lambda sig=sig, tv=tv, mode=mode, ds=ds: dual_mom(sig, tv, mode, ds))
    for base in ("G1 tv=0.3", "G1 tv=0.4", "G2 Turbo"):
        for fill in ("GLD", "UGL", "TLT", "UUP", "mom_unlev", "mom_lev"):
            tv = 0.4 if base == "G1 tv=0.4" else 0.3
            add("F7 baseline + defensive leftover", f"{base} fill={fill}",
                lambda base=base, fill=fill, tv=tv: leftover_fill(base, fill, tv))
    for bk in ("G2-4", "X5", "TQQQ+UPRO"):
        for f in ("mom126", "sma200"):
            for tv in (0.3, 0.4, 0.5, 0.6):
                add("F8 per-sleeve absolute filter", f"{bk} {f} tv={tv}",
                    lambda bk=bk, f=f, tv=tv: abs_filter_sleeves(bk, f, tv))
    for bk in ("G2-4", "X5", "2x4"):
        for tv in (0.3, 0.4, 0.5):
            for n in (20, 60):
                add("F9 portfolio-level vol target", f"{bk} EW port tv={tv} n={n}",
                    lambda bk=bk, tv=tv, n=n: ew_port_vt(bk, tv, n))
    for un, U in (("eq+def7", ("TQQQ", "SOXL", "UPRO", "TNA", "UGL", "TMF", "UUP")),
                  ("eq+def4", ("TQQQ", "UPRO", "UGL", "TMF"))):
        for k in (1, 2):
            for n in (63, 126):
                for tv in (0.3, 0.45):
                    add("F10 cross-asset relative strength", f"{un} top{k} L={n} tv={tv}",
                        lambda U=U, k=k, n=n, tv=tv: gtaa_mom(U, k, n, tv))
    return G


# ----------------------------------------------------------------------------- finalists (hard-coded after the
# design-only selection run; main() asserts they are exactly the configs the selection rule picks)
def finalist_1() -> pd.DataFrame:
    """G2 Turbo, with the uninvested remainder parked in the best leveraged defensive sleeve.
    Equity: G2 Turbo unchanged (1/4 each TQQQ/TECL/SOXL/UPRO, 1/4*min(1, tgt/vol20), tgt 45% if the sleeve's index
    > SMA150 else 30%). Remainder R = 1 - sum(equity). Defensive: among UGL, TMF, UUP take the one with the highest
    126-day return in excess of BIL's 126-day return, if that excess is > 0; hold min(R, 0.30/vol20(asset)) of it;
    if none is positive the remainder stays in BIL. Decided Friday close."""
    return leftover_fill("G2 Turbo", "mom_lev")


def finalist_2() -> pd.DataFrame:
    """G1 with the remainder in UUP instead of BIL: TQQQ = min(1, 0.30/vol20(TQQQ)); UUP = min(1 - TQQQ,
    0.30/vol20(UUP)) (in practice all of the remainder, UUP's vol is ~8%). Decided Friday close."""
    return leftover_fill("G1 tv=0.3", "UUP", 0.3)


def finalist_3() -> pd.DataFrame:
    """Leveraged all-weather, inverse-vol with an equity tilt: assets TQQQ, UGL, TMF; raw weights proportional to
    budget/vol60 with budgets 0.75 / 0.125 / 0.125, normalised to 100%; then scaled by min(1, 0.30 / portfolio vol)
    using the trailing 20-day covariance. Decided Friday close."""
    return risk_budget_mix(("UGL", "TMF"), 0.75, "iv", 0.3)


FINALISTS = {
    "finalist_1": ("F7 baseline + defensive leftover", "G2 Turbo fill=mom_lev", finalist_1),
    "finalist_2": ("F7 baseline + defensive leftover", "G1 tv=0.3 fill=UUP", finalist_2),
    "finalist_3": ("F4 all-weather risk budget", "TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3", finalist_3),
}
N_DIAGNOSTIC = 2   # extra design runs made while debugging (top-1 momentum on TQQQ alone, G1 replica check)


# ----------------------------------------------------------------------------- evaluation & report
def evaluate(G):
    rows, rets = [], {}
    for fam, name, fn in G:
        W = fn()
        r = L.run(W)
        d = L.design(r)
        y = L.yearly(r[L.DESIGN[0]:L.DESIGN[1]])
        turn = r.attrs.get("turnover", pd.Series(dtype=float))
        rows.append({"family": fam, "config": name, **d, "objective": L.objective(r), "y2022": y.get(2022, np.nan),
                     "y2020": y.get(2020, np.nan), "y2018": y.get(2018, np.nan),
                     "turnover_yr": float(turn[L.DESIGN[0]:L.DESIGN[1]].sum() / (len(y)))})
        rets[(fam, name)] = r
    return pd.DataFrame(rows), rets


def select(df):
    """Protocol rule: the 3 highest design objectives (constraints met). The originally intended 'best per family'
    variant was dropped before any holdout look because its 3rd pick was G1 itself (the F1 family's best is the
    baseline config) and the next family's best (F5, 0.763) is below G1's 0.771."""
    ok = df[np.isfinite(df["objective"])].sort_values("objective", ascending=False)
    return ok.head(3)


def _f(x, pct=True):
    return "n/a" if x is None or not np.isfinite(x) else (f"{x * 100:.1f}%" if pct else f"{x:.2f}")


def _row(name, s, extra=""):
    return (f"| {name} | {_f(s['cagr'])} | {_f(s['max_dd'])} | {_f(s['sharpe'], 0)} | {_f(s['sortino'], 0)} | "
            f"{_f(s['calmar'], 0)} | {_f(s['pf_weekly'], 0)} |{extra}")


def trades_per_year(W, thr=0.005):
    W = W.reindex(L.close().index).fillna(0.0)[L.DESIGN[0]:L.DESIGN[1]]
    ch = (W.diff().abs() > thr).sum().sum()
    return ch / (len(W) / 252)


VERDICT = """
**Short version: no universe or allocation change gives a convincing, robust improvement over G1 / G2 Turbo.
Do not switch on this evidence.** (Written after the single holdout run. Nothing was re-tuned.)

1. **The design gains are small and could be noise.** The best of 245 configs beats G1's design Calmar by only
   +0.03 to +0.07 (0.84 / 0.83 / 0.81 vs 0.77). After this many tries, a gap that size is about what luck alone
   would give.
2. **finalist_1 (G2 Turbo + best leveraged defensive in the remainder)** had the best holdout numbers: 2023-25 Calmar
   2.23 vs 1.35 for G2 Turbo; full-period Calmar 0.99 vs 0.86. But almost all of that edge is one trade: 2x gold (UGL)
   in 2024-25. UGL averaged ~22% of the portfolio in 2023-25, and the strategy beat G2 Turbo by +19 points in 2024 and
   +42 points in 2025. In the unseen 2026 it lagged G2 Turbo (21.0% vs 27.9%, Calmar 0.69 vs 0.90). It was also worse
   in 2022 (-36.3% vs -33.6%). With G2 Turbo's inherited constants it has 6 parameters, which breaks the 4-parameter
   budget. It also trades ~140 sleeve adjustments a year across up to 7 ETFs. Verdict: a gold bet in disguise, not
   proven.
3. **finalist_2 (G1 with the remainder in UUP instead of BIL)** is the only simple, economically sensible tweak.
   It has 2 parameters, and the idea is that a long-dollar position cushions equity crashes; for an INR investor it
   doubles up on USD. It improved the full period (Calmar 0.91 vs 0.86, max DD -34.9% vs -36.3%), 2022 (-25.3% vs
   -29.8%) and 2026 (16.9% vs 12.1%), but lost in 2023-25 (Calmar 1.55 vs 1.69) because the dollar fell in 2025.
   Evidence is mixed: at best a marginal candidate for further testing, not an upgrade.
4. **finalist_3 (TQQQ + UGL + TMF, inverse-vol tilted to equity, 30% portfolio vol)** was good in 2023-25 (Calmar
   1.84) but flat in 2026 (+0.1% vs G1 +12.1%). Full-period Calmar 0.85 is no better than G1's. Rejected.

**Robust negative findings (design, many configs agree):**
- Trend or momentum on/off filters and relative-strength rotation among leveraged ETFs hurt badly in 2010-22. Per-
  sleeve SMA200 / 126-day filters, top-k rotation and dual momentum mostly gave design CAGR of 9-25% vs 28% for G1.
  The few above 25% were 12-month dual momentum at 40-50% vol targets, and they had -46% to -52% drawdowns. Weekly
  whipsaws in 2011, 2015-16, 2018 and 2020 cost more than the crashes they avoided. The conservative variants did
  help in 2022 (about -4% to -15% vs -30% for G1).
- 2x ETFs (QLD, SSO, ROM, USD) did not beat 3x at the same vol target on Calmar (QLD 0.75 vs TQQQ 0.77; slightly
  better Sortino, lower CAGR). TNA (Calmar 0.14), SOXL, USD and UPRO alone are clearly worse than TQQQ. Equal-weight
  baskets of 3x sleeves (Calmar 0.61-0.73) diversify too little to beat TQQQ alone.
- Defensive sleeves: TMF/TLT made 2022 worse in every mix (TQQQ55/TMF45 static: max DD -73%). UUP was the only asset
  that helped in 2022. Gold helped in 2024-25. Min-variance and HRP over 7 sleeves drift into low-return defensives and
  fail the 25% CAGR constraint.
- Equal-risk mixes of TQQQ + UGL + TMF + UUP had very low design drawdowns (-12% to -22%, Calmar 1.1-1.3) but only
  15-21% CAGR, so they fail the return constraint. They were not holdout-tested. Worth a look only if the mandate ever
  relaxes the 25% CAGR floor.

**Small-account caveat:** the engine charges 0.15% of turnover. At Rs 50,000 (~$580), IBKR's per-order minimum
(about $0.35 tiered, $1 fixed) makes every extra sleeve and every small weekly re-size much more expensive than
modelled. Sleeve adjustments >0.5% per year in design: G1 ~41, G2 Turbo ~96, finalist_1 ~140. At $0.35 each, 140
orders is ~$49/yr, ~8% of the account. Any multi-sleeve rule needs a no-trade band, and that cost is a further reason
to stay with the simplest rule.
"""


def report(df, fin, hold, base_hold, rets_fin, rets_base):
    H = ["| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |", "|---|---|---|---|---|---|---|"]
    n_cfg = len(df)
    n_ok = int(np.isfinite(df["objective"]).sum())
    out = ["# Universe and cross-asset allocation (agent: universe_alloc)", "",
           "Script: `research_loop/agents/universe_alloc.py` (re-runnable end to end; full grid in "
           "`reports/tqqq/agents/universe_alloc_grid.csv`). Engine, costs, periods and objective: "
           "`research_loop/g2_lab.py` unchanged. Returns in INR, weekly (Friday close) decisions, 1-day execution "
           "delay, 0.15% per unit turnover, max 100% invested, remainder in BIL.", "",
           f"**Configurations evaluated on design: {n_cfg}** (+{N_DIAGNOSTIC} debugging runs, total "
           f"{n_cfg + N_DIAGNOSTIC}). {n_ok} met both constraints (design CAGR >= 25% and Sortino >= G1's 1.25). "
           "Holdout was run only on the 3 finalists and the 2 baselines.", "",
           "## Families tested (design 2010-03-12 .. 2022-12-31)", "",
           "| Family | Configs | Pass constraints | Best objective | Best config | 2022 of best-objective config |",
           "|---|---|---|---|---|---|"]
    for fam, g in df.groupby("family", sort=False):
        okg = g[np.isfinite(g["objective"])]
        b = (okg if len(okg) else g).sort_values("calmar" if not len(okg) else "objective", ascending=False).iloc[0]
        out.append(f"| {fam} | {len(g)} | {len(okg)} | {_f(b['objective'], 0) if len(okg) else '-inf'} | "
                   f"{b['config']}{'' if len(okg) else ' (best Calmar, fails constraints)'} | {_f(b['y2022'])} |")
    g1d, g2d = L.design(rets_base["G1"]), L.design(rets_base["G2 Turbo"])
    y22 = lambda r: L.yearly(r).get(2022, np.nan)
    out += ["", "## Top 10 design results", "",
            "| # | Config | Family | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | 2022 | Turnover/yr |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    top = df[np.isfinite(df["objective"])].sort_values("objective", ascending=False).head(10)
    for i, (_, r) in enumerate(top.iterrows(), 1):
        out.append(f"| {i} | {r['config']} | {r['family']} | {_f(r['cagr'])} | {_f(r['max_dd'])} | "
                   f"{_f(r['sharpe'], 0)} | {_f(r['sortino'], 0)} | {_f(r['calmar'], 0)} | {_f(r['pf_weekly'], 0)} | "
                   f"{_f(r['y2022'])} | {r['turnover_yr']:.1f}x |")
    for nm, d, r in (("G1 (baseline)", g1d, rets_base["G1"]), ("G2 Turbo (baseline)", g2d, rets_base["G2 Turbo"])):
        out.append(f"| - | {nm} | - | {_f(d['cagr'])} | {_f(d['max_dd'])} | {_f(d['sharpe'], 0)} | "
                   f"{_f(d['sortino'], 0)} | {_f(d['calmar'], 0)} | {_f(d['pf_weekly'], 0)} | {_f(y22(r))} | "
                   f"{r.attrs['turnover'][L.DESIGN[0]:L.DESIGN[1]].sum() / 12.8:.1f}x |")
    out += ["", "G2 Turbo's design objective is -inf (its Sortino 1.22 < G1's 1.25), shown for reference only.", "",
            "## 2022 (stocks and bonds both down) by idea", "",
            "Best 2022 return among configs that pass the constraints, per family, vs the family's top-objective "
            "config. G1 2022: " + _f(y22(rets_base['G1'])) + "; G2 Turbo 2022: " + _f(y22(rets_base['G2 Turbo'])) + ".",
            "", "| Family | Top-objective config 2022 | Best 2022 (any config in family) | Config |", "|---|---|---|---|"]
    for fam, g in df.groupby("family", sort=False):
        okg = g[np.isfinite(g["objective"])]
        topo = _f(okg.sort_values("objective").iloc[-1]["y2022"]) if len(okg) else "(none pass)"
        b = g.sort_values("y2022").iloc[-1]
        out.append(f"| {fam} | {topo} | {_f(b['y2022'])} | {b['config']} |")
    out += ["", "## Finalists (selected on design only)", "",
            "Selection rule: the 3 highest design objectives. (I had intended 'best config per family, top 3 "
            "families'; before any holdout run that rule turned out to pick G1 itself as #3 and the next family's "
            "best was below G1 on design, so I fell back to the protocol's plain top-3.)", ""]
    for k, (fam, cfg, fn) in FINALISTS.items():
        d = df[(df["family"] == fam) & (df["config"] == cfg)].iloc[0]
        out += [f"### `{k}()` = {cfg}  (design objective {d['objective']:.3f})", "",
                " ".join(fn.__doc__.split()), "",
                f"Design trades/yr (sleeve weight changes > 0.5%): {trades_per_year(fn()):.0f} (G1 "
                f"{trades_per_year(L.g1()):.0f}, G2 Turbo {trades_per_year(L.g2_turbo()):.0f}); "
                f"turnover {d['turnover_yr']:.1f}x/yr.", ""]
    out += ["Tunable parameters: finalist_1 adds 3 constants to G2 Turbo (defensive set UGL/TMF/UUP, 126-day "
            "lookback, 0.30 fill vol target; only the set was searched, 126/0.30 were fixed a priori) on top of G2 "
            "Turbo's own 3 inherited constants (45%/30%/150d), so 6 in total: over the 4-parameter budget if the "
            "inherited ones count. finalist_2: 2 (G1's 30% target, the fill asset UUP). finalist_3: 4 (asset list, "
            "equity budget 0.75, inverse-vol method, 30% portfolio target; the 60d/20d lookbacks were fixed a priori).", "",
            "## Holdout (run once per finalist, no re-tuning)", ""]
    for per, lab in (("validation_2023_25", "Validation 2023-2025"), ("lockbox_2026", "Unseen 2026 (to 2026-12-04)"),
                     ("full", "Full 2010-03-12 .. 2026-12-04")):
        out += [f"### {lab}", ""] + H
        for nm in ("G1", "G2 Turbo"):
            out.append(_row(f"{nm} (baseline)", base_hold[nm][per]))
        for k in FINALISTS:
            out.append(_row(f"{k} ({FINALISTS[k][1]})", hold[k][per]))
        out.append("")
    out += ["### Calendar-year returns (INR)", "", "| Strategy | 2018 | 2020 | 2022 | 2023 | 2024 | 2025 | 2026 YTD |",
            "|---|---|---|---|---|---|---|---|"]
    allr = {**{f"{k} (baseline)": v for k, v in rets_base.items()}, **rets_fin}
    for nm, r in allr.items():
        y = L.yearly(r)
        out.append(f"| {nm} | " + " | ".join(_f(y.get(yy, np.nan)) for yy in (2018, 2020, 2022, 2023, 2024, 2025, 2026))
                   + " |")
    out += ["", "## Verdict", "", VERDICT.strip(), ""]
    (OUT_DIR / "universe_alloc.md").write_text("\n".join(out))


def main():
    G = grid()
    print(f"configs on design: {len(G)}")
    df, _ = evaluate(G)
    df.to_csv(OUT_DIR / "universe_alloc_grid.csv", index=False)
    fin = select(df)
    print(df.sort_values("objective", ascending=False).head(12).to_string())
    picked = list(zip(fin["family"], fin["config"]))
    assert picked == [(f, c) for f, c, _ in FINALISTS.values()], f"finalists changed: {picked}"
    rets_base = {"G1": L.run(L.g1()), "G2 Turbo": L.run(L.g2_turbo())}
    base_hold = {k: L.holdout(v) for k, v in rets_base.items()}
    hold, rets_fin = {}, {}
    for k, (fam, cfg, fn) in FINALISTS.items():
        r = L.run(fn())
        assert abs(L.objective(r) - fin[fin["config"] == cfg]["objective"].iloc[0]) < 1e-12
        hold[k] = L.holdout(r)                                    # the single holdout look per finalist
        rets_fin[k] = r
    for k in hold:
        print(k, {p: {m: round(v, 3) for m, v in s.items() if m in ("cagr", "max_dd", "sortino", "calmar")}
                  for p, s in hold[k].items()})
    for k in base_hold:
        print(k, {p: {m: round(v, 3) for m, v in s.items() if m in ("cagr", "max_dd", "sortino", "calmar")}
                  for p, s in base_hold[k].items()})
    report(df, fin, hold, base_hold, rets_fin, rets_base)
    return df, hold


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    main()
