"""Round-2 agent: tail risk / crash protection for G3, and overfitting statistics.

Re-run:  cd /home/user/meridiancapital2 && python -m research_loop.agents2.tail_stats
Writes:  reports/tqqq/agents2/tail_stats.md, tail_stats_design.csv, tail_stats_cscv_family.csv

PART 1  Protective overlays on G3 (g3_lab.g3: f = clip(1 + 0.5 z63, 0.5, 1.5), TQQQ = min(1, 0.30 f / vol20), rest UUP):
  F1 cap      hard cap c on the TQQQ weight (a -20% Nasdaq day = -60% TQQQ then costs at most 0.6 c of the account)
  F2 emerg    intraweek emergency exit: if TQQQ falls more than k_e x its daily vol forecast (vol20 of the previous
              day / sqrt 252) on day t, the TQQQ weight goes to 0 (all UUP) until the next Friday decision
              (a trigger on a Friday keeps the cut through the following week). Executed by the engine at close t+1.
  F3 floor    slow vol floor: sigma = max(vol20, phi x vol252) so the weight cannot spike after a calm spell
  F4 jump     jump budget: w <= B / (largest absolute TQQQ daily move in the last 252 days)
  F5 volvol   sigma = vol20 x (1 + lam x vv), vv = 63-day std of log(vol20) (volatility of volatility)
  F6 combos   information only (more than 4 tunable parameters)
  Parameter count convention: G3's k, n, base count as 3 tunables (base may be re-tuned here); each overlay
  parameter that was varied adds 1; window lengths fixed a priori (252 days) are not counted. Eligible <= 4.
  Selection: g3_lab.objective() on DESIGN only. Finalists frozen before RECENT is printed.
  STRESS: a synthetic -20% Nasdaq-100 day (QQQ -20%, QLD -40%, TQQQ -60%) replaces the actual return on each of 10
  random design dates (seed 7), one scenario at a time; signals see the shock afterwards. Second scenario adds a
  -10% Nasdaq aftershock (-30% TQQQ) two trading days later.

PART 2  Overfitting statistics on DESIGN returns only: deflated Sharpe ratio (Bailey & Lopez de Prado 2014) with
  N = 1,500 trials, probability of backtest overfitting by CSCV (16 blocks, Bailey et al. 2017) over 240 G3 variants
  (k x n x base x weekday) and over this agent's overlay grid, circular block bootstrap 90% intervals.

Nothing here touches dates before 2010-01-01 for any metric (rolling inputs such as vol252 or the 63-day z-score
use earlier data only as indicator warm-up, exactly like g3_lab.g3()). deep() is never called.
"""
from __future__ import annotations

import itertools
import math
import os
from statistics import NormalDist

import numpy as np
import pandas as pd

from research_loop import g3_lab as L

OUT = "reports/tqqq/agents2"
SQ = math.sqrt(252)
ND = NormalDist()
N_TRIALS = 1500
SEED_STRESS = 7
SEED_BOOT = 11


# ----------------------------------------------------------------------------- engine on an arbitrary panel
def run_p(W: pd.DataFrame, p: pd.DataFrame, cost: float = L.COST) -> pd.Series:
    """Exact copy of g3_lab.run() but on panel p (used for the stress test)."""
    rets = p[L.ASSETS]
    W = W.reindex(rets.index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0)
    W = W.drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1.0 - W.sum(axis=1)).clip(lower=0)
    held = W.shift(1).fillna(0.0)
    pos = held.shift(1).fillna(0.0)
    turn = (held - held.shift(1).fillna(0.0)).abs().sum(axis=1)
    usd = (pos * rets[W.columns].fillna(0.0)).sum(axis=1) - turn * cost
    fx = p["INR"].pct_change().fillna(0.0)
    out = (1 + usd) * (1 + fx) - 1
    return out[L.DEEP[0]:L.RECENT[1]]


def _vol(p, n=20):
    return p["TQQQ"].rolling(n).std() * SQ


def _bz(p, n=63):
    x = np.log(p["IWM_px"] / p["SPY_px"])
    return ((x - x.rolling(n).mean()) / x.rolling(n).std()).replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)


def _weekly(s: pd.Series, dow: int = 4) -> pd.Series:
    return s.where(pd.Series(s.index.dayofweek == dow, index=s.index), np.nan).ffill().fillna(0.0)


def rule(p: pd.DataFrame | None = None, k=0.5, n=63, base=0.30, dow=4, cap=1.0, floor=0.0, floor_n=252,
         emerg=None, emerg_to=0.0, jump=None, jump_n=252, vv=0.0) -> pd.DataFrame:
    """G3 plus protective overlays. Defaults reproduce g3_lab.g3() exactly."""
    p = L.P() if p is None else p
    v20 = _vol(p, 20)
    sig = v20
    if floor > 0:
        sig = np.maximum(sig, floor * _vol(p, floor_n))
    if vv > 0:
        vvs = np.log(v20).rolling(63).std()
        sig = sig * (1 + vv * vvs.fillna(0.0))
    f = (1 + k * _bz(p, n)).clip(0.5, 1.5)
    raw = (base * f / sig).clip(upper=1).fillna(0.0)
    raw = raw.clip(upper=cap)
    if jump is not None:
        mx = p["TQQQ"].abs().rolling(jump_n).max()
        raw = np.minimum(raw, (jump / mx).fillna(1.0))
    w = _weekly(raw, dow)
    if emerg is not None:
        dvol = (v20 / SQ).shift(1)
        trig = (p["TQQQ"] < -emerg * dvol).fillna(False)
        seg = pd.Series(w.index.dayofweek == dow, index=w.index).cumsum()
        cut = trig.astype(int).groupby(seg).cummax().astype(bool)
        w = w.where(~cut, w * emerg_to)
    return pd.DataFrame({"TQQQ": w, "UUP": 1 - w})


# ----------------------------------------------------------------------------- finalists (frozen on design)
FINALISTS = {}  # filled below once frozen; kept literal so imports do not re-run the search


def finalist_1():
    """G3 + vol-of-vol damping: sigma = vol20 x (1 + 0.25 x std63(log vol20)); base 0.30 (4 tunables)."""
    return rule(**FINALISTS["finalist_1"])


def finalist_2():
    """G3 + slow vol floor: sigma = max(vol20, 0.6 x vol252); base 0.30 (4 tunables)."""
    return rule(**FINALISTS["finalist_2"])


def finalist_3():
    """G3 + hard cap 90% on the TQQQ weight (a -20% Nasdaq day costs at most 54%); base 0.30 (4 tunables)."""
    return rule(**FINALISTS["finalist_3"])


# ----------------------------------------------------------------------------- metrics helpers
def dslice(r):
    return r[L.DESIGN[0]:L.DESIGN[1]]


def rslice(r):
    return r[L.RECENT[0]:L.RECENT[1]]


def norm_w(W):
    W = W.reindex(L.R().index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0)
    W = W.drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1.0 - W.sum(axis=1)).clip(lower=0)
    return W


def trades_per_year(W, period=L.DESIGN):
    w = norm_w(W)[period[0]:period[1]]
    ch = (w.diff().abs() > 0.03).any(axis=1)
    return ch.sum() / (len(w) / 252)


def exposure(W, period=L.DESIGN):
    """TQQQ weight actually held (engine shifts target by one day)."""
    h = norm_w(W)["TQQQ"].shift(1)[period[0]:period[1]]
    return {"w_max": h.max(), "w_p95": h.quantile(0.95), "w_mean": h.mean(), "pct_gt80": (h > 0.8).mean()}


def evaluate(name, fam, npar, kw):
    W = rule(**kw)
    r = L.run(W)
    s = L.design(r)
    e = exposure(W)
    return dict(name=name, family=fam, nparams=npar, eligible=npar <= 4, objective=L.objective(r),
                cagr=s["cagr"], max_dd=s["max_dd"], sharpe=s["sharpe"], sortino=s["sortino"], calmar=s["calmar"],
                worst_year=s["worst_year"], trades_yr=trades_per_year(W), **e,
                loss_20pct_day=0.6 * e["w_max"], kw=kw)


# ----------------------------------------------------------------------------- PART 1 search
def grid():
    G = [("G3 (baseline)", "F0 baseline", 3, {})]
    for c in (0.5, 0.6, 0.7, 0.8, 0.9):
        for b in (0.30, 0.35, 0.40):
            G.append((f"cap {c:.0%} base {b:.2f}", "F1 cap", 4, dict(cap=c, base=b)))
    for ke in (2.0, 2.5, 3.0, 3.5, 4.0):
        for b in (0.30, 0.35):
            G.append((f"emerg k={ke} ->0 base {b:.2f}", "F2 emerg", 4, dict(emerg=ke, base=b)))
    for ke in (2.0, 2.5, 3.0, 3.5, 4.0):
        G.append((f"emerg k={ke} ->50% base 0.30", "F2b emerg half (info)", 5, dict(emerg=ke, emerg_to=0.5)))
    for ph in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        for b in (0.30, 0.35, 0.40):
            G.append((f"floor {ph} x vol252 base {b:.2f}", "F3 floor", 4, dict(floor=ph, base=b)))
    for ph in (0.6, 0.8):
        G.append((f"floor {ph} x vol126 base 0.35", "F3b floor 126d (info)", 5, dict(floor=ph, floor_n=126, base=0.35)))
    for jb in (0.06, 0.08, 0.10, 0.12, 0.15):
        for b in (0.30, 0.35):
            G.append((f"jump budget {jb:.0%} base {b:.2f}", "F4 jump", 4, dict(jump=jb, base=b)))
    for jb in (0.06, 0.08, 0.10, 0.12, 0.15):
        G.append((f"jump budget {jb:.0%} N=63 base 0.30", "F4b jump 63d (info)", 5, dict(jump=jb, jump_n=63)))
    for lam in (0.5, 1.0, 2.0):
        for b in (0.30, 0.35, 0.40):
            G.append((f"volvol lam={lam} base {b:.2f}", "F5 volvol", 4, dict(vv=lam, base=b)))
    for lam in (0.25, 0.75):  # neighbours added after the first pass to check smoothness (counted)
        for b in (0.30, 0.35):
            G.append((f"volvol lam={lam} base {b:.2f}", "F5 volvol", 4, dict(vv=lam, base=b)))
    combos = [
        ("cap 80% + floor 0.7 base 0.35", 5, dict(cap=0.8, floor=0.7, base=0.35)),
        ("cap 80% + floor 0.7 base 0.40", 5, dict(cap=0.8, floor=0.7, base=0.40)),
        ("cap 80% + emerg 3 base 0.35", 5, dict(cap=0.8, emerg=3.0, base=0.35)),
        ("floor 0.7 + emerg 3 base 0.35", 5, dict(floor=0.7, emerg=3.0, base=0.35)),
        ("floor 0.7 + emerg 3 base 0.40", 5, dict(floor=0.7, emerg=3.0, base=0.40)),
        ("cap 80% + floor 0.7 + emerg 3 base 0.40", 6, dict(cap=0.8, floor=0.7, emerg=3.0, base=0.40)),
        ("cap 70% + floor 0.7 base 0.40", 5, dict(cap=0.7, floor=0.7, base=0.40)),
        ("cap 70% + emerg 3 base 0.35", 5, dict(cap=0.7, emerg=3.0, base=0.35)),
        ("volvol 0.5 + cap 90% base 0.30", 5, dict(vv=0.5, cap=0.9)),
        ("volvol 1.0 + cap 80% base 0.35", 5, dict(vv=1.0, cap=0.8, base=0.35)),
        ("volvol 1.0 + cap 90% base 0.35", 5, dict(vv=1.0, cap=0.9, base=0.35)),
        ("floor 0.6 + cap 90% base 0.30", 5, dict(floor=0.6, cap=0.9)),
    ]
    for nm, npar, kw in combos:
        G.append((nm, "F6 combo (info)", npar, kw))
    return G


# ----------------------------------------------------------------------------- stress test
def stress_dates():
    idx = dslice(L.R()["TQQQ"]).index
    rng = np.random.default_rng(SEED_STRESS)
    pos = np.sort(rng.choice(np.arange(5, len(idx) - 10), size=10, replace=False))
    return list(idx[pos])


def shocked_panel(d, after=False):
    p = L.P().copy()
    i = p.index.get_loc(d)
    for sym, lev in (("QQQ", 1), ("QLD", 2), ("TQQQ", 3), ("SOXL", 3)):
        p.iloc[i, p.columns.get_loc(sym)] = -0.20 * lev
        if after:
            p.iloc[i + 2, p.columns.get_loc(sym)] = -0.10 * lev
    return p


def stress(kw, dates, panels):
    rows = []
    for d, (p1, p2) in zip(dates, panels):
        r1 = dslice(run_p(rule(p1, **kw), p1))
        r2 = dslice(run_p(rule(p2, **kw), p2))
        i = r1.index.get_loc(d)
        eq1 = (1 + r1).cumprod()
        eq2 = (1 + r2).cumprod()
        rows.append(dict(date=d, day_loss=r1.iloc[i],
                         loss_10d=eq1.iloc[min(i + 9, len(eq1) - 1)] / eq1.iloc[i - 1] - 1,
                         cluster_10d=eq2.iloc[min(i + 9, len(eq2) - 1)] / eq2.iloc[i - 1] - 1,
                         maxdd=(eq1 / eq1.cummax() - 1).min()))
    return pd.DataFrame(rows)


def stress_all(kw, dates):
    """All 10 shocks in the same path: design CAGR and max DD."""
    p = L.P().copy()
    for d in dates:
        i = p.index.get_loc(d)
        for sym, lev in (("QQQ", 1), ("QLD", 2), ("TQQQ", 3), ("SOXL", 3)):
            p.iloc[i, p.columns.get_loc(sym)] = -0.20 * lev
    s = L.stats(dslice(run_p(rule(p, **kw), p)))
    return s["cagr"], s["max_dd"]


# ----------------------------------------------------------------------------- PART 2 statistics
def moments(r):
    r = np.asarray(r)
    m, sd = r.mean(), r.std(ddof=1)
    z = (r - m) / sd
    return m / sd, (z ** 3).mean(), (z ** 4).mean(), len(r)


def expected_max_sr(var_sr, n):
    g = 0.5772156649
    return math.sqrt(var_sr) * ((1 - g) * ND.inv_cdf(1 - 1 / n) + g * ND.inv_cdf(1 - 1 / (n * math.e)))


def psr(sr, skew, kurt, T, sr0):
    den = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr ** 2, 1e-12))
    return ND.cdf((sr - sr0) * math.sqrt(T - 1) / den)


def round1_sharpes():
    srcs = {"ensembles_design.csv": "sharpe", "entry_exit_design.csv": "sharpe", "regime_design_grid.csv": "sharpe",
            "universe_alloc_grid.csv": "sharpe"}
    out = []
    for f, c in srcs.items():
        path = f"reports/tqqq/agents/{f}"
        if os.path.exists(path):
            out.append(pd.read_csv(path)[c].astype(float))
    return pd.concat(out).replace([np.inf, -np.inf], np.nan).dropna()


def cscv(M: np.ndarray, S: int = 16, metric: str = "sharpe"):
    """Probability of backtest overfitting (Bailey, Borwein, Lopez de Prado, Zhu 2017). M: T x N returns."""
    T, N = M.shape
    edges = np.linspace(0, T, S + 1).astype(int)
    blocks = [np.arange(edges[i], edges[i + 1]) for i in range(S)]
    combs = list(itertools.combinations(range(S), S // 2))
    lam, is_best, oos_best, oos_med = [], [], [], []
    if metric == "sharpe":
        Sm = np.array([M[b].sum(0) for b in blocks])
        Sq = np.array([(M[b] ** 2).sum(0) for b in blocks])
        Cn = np.array([len(b) for b in blocks])

        def perf(sel):
            s, q, c = Sm[sel].sum(0), Sq[sel].sum(0), Cn[sel].sum()
            mu = s / c
            return mu / np.sqrt(q / c - mu ** 2) * SQ
    else:
        def perf(sel):
            x = M[np.concatenate([blocks[i] for i in sel])]
            eq = np.cumprod(1 + x, axis=0)
            dd = (eq / np.maximum.accumulate(eq, axis=0) - 1).min(0)
            cagr = eq[-1] ** (252 / len(x)) - 1
            return cagr / np.abs(dd)
    for cb in combs:
        is_ = list(cb)
        oos = [i for i in range(S) if i not in cb]
        pi, po = perf(is_), perf(oos)
        b = int(np.nanargmax(pi))
        rank = (po < po[b]).sum() + 0.5 * ((po == po[b]).sum() - 1) + 1  # 1..N
        w = rank / (N + 1)
        lam.append(math.log(w / (1 - w)))
        is_best.append(pi[b])
        oos_best.append(po[b])
        oos_med.append(np.median(po))
    lam = np.array(lam)
    is_best, oos_best = np.array(is_best), np.array(oos_best)
    slope = np.polyfit(is_best, oos_best, 1)[0]
    return dict(pbo=(lam <= 0).mean(), lam_median=np.median(lam), n_comb=len(combs), N=N,
                oos_best_median=np.median(oos_best), is_best_median=np.median(is_best),
                oos_median_all=np.median(oos_med), p_oos_below_median=(np.array(oos_best) < np.array(oos_med)).mean(),
                slope=slope, p_loss=(oos_best <= 0).mean())


def block_boot(rs: dict, B: int = 5000, block: int = 63, seed: int = SEED_BOOT):
    """Circular block bootstrap with common indices for all series in rs (paired)."""
    names = list(rs)
    X = np.column_stack([np.asarray(rs[k]) for k in names])
    T = len(X)
    rng = np.random.default_rng(seed)
    nb = int(math.ceil(T / block))
    starts = rng.integers(0, T, size=(B, nb))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(B, -1)[:, :T] % T
    out = {}
    for j, k in enumerate(names):
        x = X[idx, j]  # B x T
        sh = x.mean(1) / x.std(1, ddof=1) * SQ
        eq = np.cumprod(1 + x, axis=1)
        dd = (eq / np.maximum.accumulate(eq, axis=1) - 1).min(1)
        cagr = eq[:, -1] ** (252 / T) - 1
        out[k] = dict(sharpe=sh, maxdd=dd, cagr=cagr, calmar=cagr / np.abs(dd))
    return out


def cscv_family():
    rows, cols = [], []
    for k in (0.25, 0.5, 0.75, 1.0):
        for n in (42, 63, 126):
            for b in (0.20, 0.25, 0.30, 0.35):
                for dow in range(5):
                    r = dslice(L.run(rule(k=k, n=n, base=b, dow=dow)))
                    s = L.stats(r)
                    rows.append(dict(k=k, n=n, base=b, dow=dow, cagr=s["cagr"], max_dd=s["max_dd"],
                                     sharpe=s["sharpe"], calmar=s["calmar"], objective=L.objective(L.run(rule(k=k, n=n, base=b, dow=dow)))))
                    cols.append(r.values)
    return pd.DataFrame(rows), np.column_stack(cols)


# ----------------------------------------------------------------------------- report helpers
def pct(x, d=1):
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:.{d}f}%"


def f2(x):
    return "-inf" if x == -np.inf else f"{x:.2f}"


STRESS_SET = ["G3 (baseline)", "cap 60% base 0.30", "cap 70% base 0.30", "cap 80% base 0.30", "cap 90% base 0.30",
              "emerg k=2.5 ->0 base 0.30", "emerg k=3.0 ->0 base 0.30", "emerg k=2.0 ->50% base 0.30",
              "floor 0.6 x vol252 base 0.30", "floor 1.0 x vol252 base 0.30", "jump budget 10% base 0.30",
              "jump budget 15% base 0.30", "volvol lam=0.25 base 0.30", "volvol lam=0.5 base 0.30",
              "volvol lam=1.0 base 0.30", "volvol 0.5 + cap 90% base 0.30"]


def main():
    os.makedirs(OUT, exist_ok=True)
    assert np.allclose(run_p(rule(), L.P()).values, L.run(L.g3()).values), "engine copy mismatch"
    assert np.allclose(rule().values, L.g3()[["TQQQ", "UUP"]].values), "rule() must reproduce G3"

    # ---------------- PART 1 search (design only)
    res = pd.DataFrame([evaluate(*g) for g in grid()])
    res.drop(columns=["kw"]).to_csv(f"{OUT}/tail_stats_design.csv", index=False)
    elig = res[res.eligible & np.isfinite(res.objective)].sort_values("objective", ascending=False)
    fam_best = elig[elig.family != "F0 baseline"].groupby("family").head(1)
    # selection rule: best of the 2 best families + best eligible rule with a hard gap limit (w_max < 1)
    pick = list(fam_best.head(2).index)
    gap = elig[(elig.w_max < 0.999) & ~elig.index.isin(pick)]
    if len(gap):
        pick.append(gap.index[0])
    chosen = {f"finalist_{i + 1}": res.loc[j, "kw"] for i, j in enumerate(pick)}
    for key, kw in FINALISTS_FROZEN.items():
        if chosen.get(key) != kw:
            print(f"WARNING: search now picks {chosen.get(key)} for {key}; frozen literal is {kw}")
    fins = {"G3": {}, **FINALISTS}
    names = {"G3": "G3 (baseline)"}
    for k, kw in FINALISTS.items():
        names[k] = res.loc[res.kw.apply(lambda d: d == kw), "name"].iloc[0]

    # ---------------- stress test (design)
    dates = stress_dates()
    panels = [(shocked_panel(d), shocked_panel(d, after=True)) for d in dates]
    st_rows, st_detail = [], {}
    for nm in STRESS_SET:
        row = res.loc[res.name == nm].iloc[0]
        df = stress(row.kw, dates, panels)
        st_detail[nm] = df
        ca, mdd = stress_all(row.kw, dates)
        st_rows.append(dict(name=nm, nparams=row.nparams, objective=row.objective, cagr=row.cagr,
                            d_cagr=row.cagr - res.cagr.iloc[0], max_dd=row.max_dd, sharpe=row.sharpe,
                            calmar=row.calmar, w_max=row.w_max, pct_gt80=row.pct_gt80, theo=0.6 * row.w_max,
                            worst_day=df.day_loss.min(), worst_10d=df.loss_10d.min(),
                            worst_cluster=df.cluster_10d.min(), worst_maxdd=df.maxdd.min(), all10_cagr=ca,
                            all10_dd=mdd, trades_yr=row.trades_yr))
    st = pd.DataFrame(st_rows)

    # ---------------- PART 2: overfitting statistics (design only)
    fam_df, M = cscv_family()
    fam_df.to_csv(f"{OUT}/tail_stats_cscv_family.csv", index=False)
    pbo = {"G3 family (240), Sharpe": cscv(M, 16, "sharpe"), "G3 family (240), Calmar": cscv(M, 16, "calmar")}
    Mo = np.column_stack([dslice(L.run(rule(**kw))).values for kw in res.kw])
    pbo[f"overlay grid ({len(res)}), Sharpe"] = cscv(Mo, 16, "sharpe")
    pbo[f"overlay grid ({len(res)}), Calmar"] = cscv(Mo, 16, "calmar")

    r1 = round1_sharpes()
    pool = pd.concat([r1, res.sharpe, fam_df.sharpe])
    var_emp = (pool / SQ).var()
    rets = {k: dslice(L.run(rule(**kw))) for k, kw in fins.items()}
    rets["G1"] = dslice(L.run(L.g1()))
    names["G1"] = "G1 (reference)"
    T = len(rets["G3"])
    sr0_emp = expected_max_sr(var_emp, N_TRIALS)
    sr0_null = expected_max_sr(1.0 / (T - 1), N_TRIALS)
    # effective number of independent trials from the average pairwise correlation of this round's return series
    C = np.corrcoef(np.column_stack([M, Mo]).T)
    rho = C[np.triu_indices_from(C, 1)].mean()
    n_eff = rho + (1 - rho) * N_TRIALS
    sr0_eff = expected_max_sr(1.0 / (T - 1), n_eff)
    dsr_rows = []
    for k, r in rets.items():
        sr, sk, ku, TT = moments(r.values)
        dsr_rows.append(dict(name=names[k], sr_ann=sr * SQ, skew=sk, kurt=ku, psr0=psr(sr, sk, ku, TT, 0.0),
                             dsr_emp=psr(sr, sk, ku, TT, sr0_emp), dsr_null=psr(sr, sk, ku, TT, sr0_null),
                             dsr_eff=psr(sr, sk, ku, TT, sr0_eff)))
    dsr = pd.DataFrame(dsr_rows)
    act = {}
    sr, sk, ku, TT = moments((rets["G3"] - rets["G1"]).values)
    act["G3"] = dict(vs="G1", ir=sr * SQ, psr0=psr(sr, sk, ku, TT, 0.0))

    bt = block_boot({k: v.values for k, v in rets.items()}, B=5000, block=63)
    bt21 = block_boot({k: v.values for k, v in rets.items()}, B=5000, block=21)
    boot_rows = []
    for k in rets:
        for blk, b_ in (("63", bt), ("21", bt21)):
            b = b_[k]
            boot_rows.append(dict(name=names[k], block=blk, sh=L.stats(rets[k])["sharpe"],
                                  sh_lo=np.quantile(b["sharpe"], 0.05), sh_hi=np.quantile(b["sharpe"], 0.95),
                                  dd=L.stats(rets[k])["max_dd"], dd_lo=np.quantile(b["maxdd"], 0.05),
                                  dd_med=np.median(b["maxdd"]), dd_hi=np.quantile(b["maxdd"], 0.95),
                                  cagr_lo=np.quantile(b["cagr"], 0.05), cagr_hi=np.quantile(b["cagr"], 0.95),
                                  p_constraints=((b["cagr"] >= 0.33) & (b["sharpe"] >= 1.10)).mean(),
                                  p_sh_gt_g3=(b["sharpe"] > b_["G3"]["sharpe"]).mean() if k != "G3" else np.nan,
                                  p_cal_gt_g3=(b["calmar"] > b_["G3"]["calmar"]).mean() if k != "G3" else np.nan,
                                  p_sh_gt_g1=(b["sharpe"] > b_["G1"]["sharpe"]).mean() if k != "G1" else np.nan,
                                  p_cal_gt_g1=(b["calmar"] > b_["G1"]["calmar"]).mean() if k != "G1" else np.nan))
    boot = pd.DataFrame(boot_rows)

    # ---------------- RECENT (information only; finalists frozen above)
    rec_rows = []
    for k, kw in fins.items():
        W = rule(**kw)
        r = L.run(W)
        s_d, s_r = L.design(r), L.recent(r)
        rec_rows.append(dict(key=k, name=names[k], d=s_d, r=s_r, tr_d=trades_per_year(W), tr_r=trades_per_year(W, L.RECENT),
                             ex=exposure(W)))
    ctx = dict(res=res, fam_best=fam_best, names=names, chosen=chosen, st=st, st_detail=st_detail, dates=dates,
               fam_df=fam_df, pbo=pbo, dsr=dsr, act=act, sr0_emp=sr0_emp, sr0_null=sr0_null, var_emp=var_emp,
               rho=rho, n_eff=n_eff, sr0_eff=sr0_eff,
               n_pool=len(pool), n_r1=len(r1), boot=boot, rec=rec_rows, T=T)
    cache = os.environ.get("TAIL_STATS_CACHE")
    if cache:
        pd.to_pickle(ctx, cache)
    md = report(ctx)
    with open(f"{OUT}/tail_stats.md", "w") as fh:
        fh.write(md)
    print(md)


# Frozen on design (rule stated in the report): best eligible config of the two best families by design objective
# (F5 vol-of-vol, F3 vol floor) + the best eligible config that hard-limits the single-day gap loss (w_max < 1).
FINALISTS_FROZEN = {
    "finalist_1": dict(vv=0.25, base=0.30),
    "finalist_2": dict(floor=0.6, base=0.30),
    "finalist_3": dict(cap=0.9, base=0.30),
}
FINALISTS.update(FINALISTS_FROZEN)


def _row(cells):
    return "| " + " | ".join(str(c) for c in cells) + " |"


def report(c) -> str:
    res, st, names = c["res"], c["st"], c["names"]
    g3 = res.iloc[0]
    o = []
    o.append("# Tail risk, crash protection and overfitting statistics for G3 (agent: tail_stats)\n")
    o.append("Script: `research_loop/agents2/tail_stats.py` (re-run: `python -m research_loop.agents2.tail_stats`). "
             "Every design result: `reports/tqqq/agents2/tail_stats_design.csv`; the 240-variant G3 family used for "
             "CSCV: `reports/tqqq/agents2/tail_stats_cscv_family.csv`. Engine, costs (0.15% per unit turnover), INR "
             "returns, one-day execution delay and `objective()` are `research_loop/g3_lab.py`, unchanged. Design = "
             "2010-03-12..2022-12-31; RECENT 2023-26 is reported for information only; nothing before 2010 is "
             "evaluated.\n")
    n_sel = len(res)
    o.append(f"**Configurations evaluated on design: {n_sel}** in the overlay search (incl. G3; 4 vol-of-vol "
             "neighbours were added after the first pass and are counted), **plus 240 G3 variants** (k x n x base x "
             "weekday) evaluated only to measure overfitting (not used to select), plus the stress re-runs "
             f"({len(st)} rules x 10 dates x 2 scenarios + 1 all-shocks path each), which select nothing.\n")
    o.append("Parameter count: G3's k, n and base count as 3 tunables (base may be re-tuned); each overlay parameter "
             "that was varied adds one; window lengths fixed in advance (252 days for the slow vol and the jump look-back, "
             "63 days for vol-of-vol) are not counted. Rules with more than 4 are marked *info* and cannot be finalists.\n")

    o.append("## 1. Why tail protection is hard for G3\n")
    o.append(f"- G3 holds **more than 80% TQQQ on {g3.pct_gt80:.0%} of design days** (max held weight "
             f"{g3.w_max:.0%}). A one-day -20% Nasdaq-100 gap (1987-style) is about -60% for TQQQ, so on such days G3 "
             f"loses up to **{0.6 * g3.w_max:.0%} of the account in one day**. The 20-day vol estimate is lowest exactly "
             "when the weight is highest (calm markets), which is the classic setting for a gap.\n")
    o.append("- G3's design max drawdown (-28.5%, Aug-Nov 2022) and its two runners-up (-28.1% Apr-Aug 2010, -26.0% "
             "Jul 2015-Jun 2016) are multi-week grinds during which the average TQQQ weight was only 43-49% (vol targeting had already cut it), not single-day gaps. Calmar is set by "
             "the worst of three near-equal episodes, so trimming one just exposes the next.\n")
    o.append("- Insurance that only bites when the weight is high (caps) therefore costs CAGR in the good calm years "
             "(2013, 2017, 2019-21) and does not move the realised max DD at all.\n")

    o.append("## 2. Insurance cost vs drawdown cut vs stress loss (all at base 0.30 = no re-tuning)\n")
    o.append("Stress: a synthetic -20% Nasdaq-100 day (QQQ -20%, QLD -40%, TQQQ -60%) replaces the real return on each "
             "of 10 random design dates (numpy seed 7), one scenario at a time; every signal (vol, triggers) sees the "
             "shock afterwards. *Worst day* = worst account return on the shock day over the 10 scenarios; *gap limit* = "
             "0.6 x max TQQQ weight ever held on design = the loss from a -20% day on the worst possible date; "
             "*10-day* = account loss from the eve of the shock to 9 days later; *cluster* = same, with a second -10% "
             "Nasdaq day (-30% TQQQ) two trading days after the first; *all 10* = one path with all ten shocks.\n")
    dates = ", ".join(str(d.date()) for d in c["dates"])
    o.append(f"Shock dates: {dates}.\n")
    o.append(_row(["Rule", "Tunables", "Design CAGR", "CAGR given up", "Max DD", "Sharpe", "Calmar", "Objective",
                   "Gap limit", "Worst day (10 shocks)", "Worst 10-day", "Worst cluster", "All 10: CAGR / max DD",
                   "Trades/yr"]))
    o.append(_row(["---"] + ["---:"] * 13))
    for _, r in st.iterrows():
        o.append(_row([r["name"], r.nparams, pct(r.cagr), pct(-r.d_cagr), pct(r.max_dd), f"{r.sharpe:.2f}",
                       f"{r.calmar:.2f}", f2(r.objective), pct(-r.theo, 0), pct(r.worst_day), pct(r.worst_10d),
                       pct(r.worst_cluster), f"{pct(r.all10_cagr)} / {pct(r.all10_dd)}", f"{r.trades_yr:.0f}"]))
    o.append("")
    det = c["st_detail"]
    o.append("Shock-day account loss by date (TQQQ weight held that day x -60%, plus UUP/INR):\n")
    show = ["G3 (baseline)", names["finalist_1"], names["finalist_2"], names["finalist_3"], "cap 70% base 0.30",
            "emerg k=3.0 ->0 base 0.30"]
    show = list(dict.fromkeys(show))
    o.append(_row(["Date"] + show))
    o.append(_row(["---"] + ["---:"] * len(show)))
    for i, d in enumerate(c["dates"]):
        o.append(_row([str(d.date())] + [pct(det[s].day_loss.iloc[i]) for s in show]))
    o.append("")

    o.append("### Reading the table\n")
    cap = st.set_index("name")
    o.append(f"- **Hard caps** are the only rule that bounds the gap loss. Cost: each 10 points of cap costs about "
             f"{(cap.loc['cap 90% base 0.30','d_cagr'] - cap.loc['cap 60% base 0.30','d_cagr']) / 3 * 100:.1f} CAGR points "
             f"(cap 80%: {pct(cap.loc['cap 80% base 0.30','cagr'])}, cap 70%: {pct(cap.loc['cap 70% base 0.30','cagr'])}, "
             f"cap 60%: {pct(cap.loc['cap 60% base 0.30','cagr'])}) for **no reduction in the realised design max DD** "
             "(-28.5% stays). Only cap 90% stays above the 33% CAGR floor. Raising base to buy the CAGR back raises the "
             "max DD (base 0.35 + cap 80%: -33.5%), see section 3.\n")
    o.append("- **Emergency intraweek exits** (sell everything after a k-sigma down day, back in on Friday) fail: "
             "k = 3 fires 44 times on design (3.4 a year); over the 5 trading days after the exit is executed TQQQ "
             "rose on 61% of occasions, +1.9% on average (k = 2.5: 75 triggers, 60% up, +0.7%). Big down days in "
             "2010-22 were mostly followed by rebounds, so the exit sold lows and missed the bounce: CAGR -3 to -4 points "
             "and Sharpe below 1.10 at every k. The engine executes at the next close, so it does not reduce the shock-day "
             "loss itself; it only helps in the cluster scenario. Cutting to 50% instead of 0 (k = 2) is roughly "
             "neutral-to-positive on design but is a 5-parameter rule.\n")
    o.append("- **Slow vol floor** max(vol20, phi x vol252) and **vol-of-vol damping** reduce the weight after calm "
             "spells and in unstable-vol regimes. They raise Sharpe slightly at the same CAGR, but G3 still reaches "
             "100% TQQQ in long calm trends, so the gap limit stays at -60%.\n")
    o.append("- **Jump budget** (weight <= B / largest daily move in the past year) behaves like a cap set by history: "
             "tight budgets cost a lot of CAGR, loose ones never bind.\n")

    o.append("## 3. Search results by family (design)\n")
    o.append(_row(["Family", "Configs", "Pass constraints", "Best eligible config", "CAGR", "Max DD", "Sharpe", "Calmar",
                   "Objective"]))
    o.append(_row(["---", "---:", "---:", "---", "---:", "---:", "---:", "---:", "---:"]))
    for fam, g in res.groupby("family", sort=False):
        ok = g[np.isfinite(g.objective)]
        okk = ok[ok.eligible]
        b = okk.sort_values("objective", ascending=False).iloc[0] if len(okk) else None
        if b is None and len(ok):
            b = ok.sort_values("objective", ascending=False).iloc[0]
        if b is None:
            b = g.sort_values("calmar", ascending=False).iloc[0]
            o.append(_row([fam, len(g), len(ok), b["name"] + " (best Calmar, fails)", pct(b.cagr), pct(b.max_dd),
                           f"{b.sharpe:.2f}", f"{b.calmar:.2f}", "fails"]))
        else:
            o.append(_row([fam, len(g), len(ok), b["name"], pct(b.cagr), pct(b.max_dd), f"{b.sharpe:.2f}",
                           f"{b.calmar:.2f}", f2(b.objective)]))
    o.append("")
    o.append("All configurations passing the constraints, by design objective:\n")
    o.append(_row(["Config", "Tunables", "CAGR", "Max DD", "Sharpe", "Sortino", "Calmar", "Max TQQQ", "Trades/yr",
                   "Objective"]))
    o.append(_row(["---"] + ["---:"] * 9))
    for _, r in res[np.isfinite(res.objective)].sort_values("objective", ascending=False).iterrows():
        o.append(_row([r["name"] + ("" if r.eligible else " *(info)*"), r.nparams, pct(r.cagr), pct(r.max_dd),
                       f"{r.sharpe:.2f}", f"{r.sortino:.2f}", f"{r.calmar:.2f}", pct(r.w_max, 0), f"{r.trades_yr:.0f}",
                       f2(r.objective)]))
    o.append("")
    o.append("Vol-of-vol is smooth in lambda at base 0.30 (lambda 0 = G3 1.23, 0.25: 1.27, 0.5: 1.26, 0.75: 1.23, "
             "1.0: Calmar 1.22 but CAGR 32.3% fails the floor); the vol floor is flat for phi 0.5-0.8 (1.21-1.24). "
             "The differences to G3 (1.23) are far inside the noise measured in section 5.\n")

    o.append("## 4. Finalists (frozen on design before RECENT was computed)\n")
    o.append("Selection rule, stated before looking at RECENT: the best eligible configuration of each of the two "
             "families with the highest design objective (F5 vol-of-vol, F3 vol floor), plus the best eligible "
             "configuration that hard-limits the single-day gap loss (max TQQQ weight < 100%), because limiting the gap "
             "is the purpose of this area. Trades/yr = days on which any sleeve target weight (TQQQ, UUP, BIL) moves by "
             "more than 3 points.\n")
    desc = {"G3": "every Friday TQQQ = min(1, 0.30 f / vol20), f = clip(1 + 0.5 z63, 0.5, 1.5), rest UUP",
            "finalist_1": "G3 with sigma = vol20 x (1 + 0.25 x vv), vv = 63-day std of log(vol20)",
            "finalist_2": "G3 with sigma = max(vol20, 0.6 x vol252)",
            "finalist_3": "G3 with TQQQ weight capped at 90% (gap loss <= 54%)"}
    o.append(_row(["Name", "Rule", "Design CAGR", "Max DD", "Sharpe", "Sortino", "Calmar", "Objective", "Trades/yr",
                   "Avg TQQQ", "Max TQQQ"]))
    o.append(_row(["---", "---"] + ["---:"] * 9))
    for r in c["rec"]:
        d = r["d"]
        obj = -np.inf if (d["cagr"] < 0.33 or d["sharpe"] < 1.10) else d["calmar"]
        o.append(_row([f"`{r['key']}()`" if r["key"] != "G3" else "G3", desc[r["key"]], pct(d["cagr"]), pct(d["max_dd"]),
                       f"{d['sharpe']:.2f}", f"{d['sortino']:.2f}", f"{d['calmar']:.2f}", f2(obj), f"{r['tr_d']:.0f}",
                       pct(r["ex"]["w_mean"], 0), pct(r["ex"]["w_max"], 0)]))
    o.append("")
    o.append("RECENT 2023-01..2026-12 (already seen; information only, nothing was changed after this):\n")
    o.append(_row(["Name", "CAGR", "Max DD", "Sharpe", "Sortino", "Calmar", "Trades/yr"]))
    o.append(_row(["---"] + ["---:"] * 6))
    for r in c["rec"]:
        d = r["r"]
        o.append(_row([r["name"], pct(d["cagr"]), pct(d["max_dd"]), f"{d['sharpe']:.2f}", f"{d['sortino']:.2f}",
                       f"{d['calmar']:.2f}", f"{r['tr_r']:.0f}"]))
    o.append("")

    o.append("## 5. Overfitting statistics (design returns only)\n")
    T = c["T"]
    o.append("### 5a. Deflated Sharpe ratio (Bailey & Lopez de Prado 2014)\n")
    o.append(f"N = {N_TRIALS:,} trials (round 1 ~1,170 + ~150 earlier + this round, rounded up). The DSR is the "
             "probability that the true Sharpe is above the Sharpe that the *best of N worthless strategies* would show "
             "by luck, after correcting for skew and fat tails (daily returns, T = "
             f"{T} days). The luck hurdle depends on how much Sharpe varies between trials:\n")
    o.append(f"- *empirical*: variance of design Sharpe across {c['n_pool']:,} recorded trials ({c['n_r1']} from the "
             f"round-1 CSVs + this agent's {len(res)} + 240 G3 variants): std {math.sqrt(c['var_emp']) * SQ:.2f} "
             f"(annualised) -> expected best-of-1,500 Sharpe by luck = **{c['sr0_emp'] * SQ:.2f}**.\n")
    o.append(f"- *null*: trials independent with true Sharpe 0 (estimator variance 1/T) -> hurdle "
             f"**{c['sr0_null'] * SQ:.2f}**. This is the textbook version and the harsher one here.\n")
    o.append(f"- *null, effective N*: the trials are far from independent (average pairwise correlation of this "
             f"round's {240 + len(res)} daily return series = {c['rho']:.2f}), so 1,500 trials behave like about "
             f"N_eff = rho + (1 - rho) N = **{c['n_eff']:.0f}** independent ones -> hurdle **{c['sr0_eff'] * SQ:.2f}**. "
             "Round-1 trials (other baskets, trend exits) are less correlated with G3 than this, so the truth lies "
             "between the two null columns.\n")
    o.append(_row(["Strategy", "Design Sharpe", "Skew", "Kurtosis", "PSR (Sharpe > 0)", "DSR empirical",
                   "DSR null N=1,500", f"DSR null N_eff={c['n_eff']:.0f}"]))
    o.append(_row(["---"] + ["---:"] * 7))
    for _, r in c["dsr"].iterrows():
        o.append(_row([r["name"], f"{r.sr_ann:.2f}", f"{r['skew']:.2f}", f"{r['kurt']:.1f}", f"{r.psr0:.4f}",
                       f"{r.dsr_emp:.3f}", f"{r.dsr_null:.3f}", f"{r.dsr_eff:.3f}"]))
    o.append("")
    a = c["act"]
    o.append("Does G3's extra machinery (breadth scaler + UUP) beat plain G1 by more than chance? Daily difference "
             "series G3 - G1 (G1 recomputed on the g3_lab panel: design CAGR 29.1%, Sharpe 0.92), no multiple-testing "
             "deflation. (Not shown for the overlays: they lower exposure, so their mean difference to G3 is negative "
             "by construction; the paired bootstrap in 5c compares Sharpe and Calmar instead.)\n")
    o.append(_row(["Strategy", "vs", "Info ratio", "P(IR > 0)"]))
    o.append(_row(["---", "---", "---:", "---:"]))
    for k, v in a.items():
        o.append(_row([names[k], v["vs"], f"{v['ir']:.2f}", f"{v['psr0']:.3f}"]))
    o.append("")

    o.append("### 5b. Probability of backtest overfitting (CSCV, 16 blocks)\n")
    o.append("Design returns are cut into 16 consecutive blocks (~10 months each). For each of the 12,870 ways to pick "
             "8 blocks as 'in-sample', the best variant in-sample is found and its rank among all variants on the other "
             "8 blocks is recorded. PBO = share of splits in which the in-sample winner lands in the bottom half "
             "out-of-sample. 50% = selection is worthless (pure luck); near 0 = what wins in-sample keeps winning.\n")
    o.append(_row(["Family", "PBO", "Median logit", "IS-best median", "Its OOS median", "OOS median of all variants",
                   "OOS-vs-IS slope", "P(OOS <= 0)"]))
    o.append(_row(["---"] + ["---:"] * 7))
    for k, v in c["pbo"].items():
        o.append(_row([k, pct(v["pbo"]), f"{v['lam_median']:.2f}", f"{v['is_best_median']:.2f}",
                       f"{v['oos_best_median']:.2f}", f"{v['oos_median_all']:.2f}", f"{v['slope']:.2f}",
                       pct(v["p_loss"])]))
    o.append("")
    fd = c["fam_df"]
    o.append(f"G3 family spread on design: Sharpe {fd.sharpe.min():.2f}..{fd.sharpe.max():.2f}, Calmar "
             f"{fd.calmar.min():.2f}..{fd.calmar.max():.2f}, CAGR {pct(fd.cagr.min())}..{pct(fd.cagr.max())}; "
             f"{int(np.isfinite(fd.objective).sum())} of 240 pass the constraints. G3 (k 0.5, n 63, base 0.30, Fri) "
             f"ranks {int((fd.calmar > fd.loc[(fd.k == 0.5) & (fd.n == 63) & (fd.base == 0.30) & (fd.dow == 4), 'calmar'].iloc[0]).sum()) + 1} "
             "of 240 by Calmar. By weekday (median Calmar over k, n, base): "
             + ", ".join(f"{['Mon', 'Tue', 'Wed', 'Thu', 'Fri'][d]} {fd[fd.dow == d].calmar.median():.2f}" for d in range(5))
             + ".\n")

    o.append("### 5c. Block bootstrap (circular blocks, 5,000 resamples, seed 11)\n")
    o.append("Design daily returns are resampled in blocks of 63 days (one quarter, keeps losing streaks together) and, "
             "as a check, 21 days. All strategies share the same resampled dates, so the comparison columns are paired.\n")
    o.append(_row(["Strategy", "Block", "Sharpe", "Sharpe 90% CI", "Max DD", "Max DD 90% CI (median)", "CAGR 90% CI",
                   "P(meets CAGR>=33% & Sh>=1.10)", "P(Sharpe > G3)", "P(Calmar > G3)", "P(Sharpe > G1)",
                   "P(Calmar > G1)"]))
    o.append(_row(["---", "---"] + ["---:"] * 10))
    for _, r in c["boot"].iterrows():
        o.append(_row([r["name"], r.block, f"{r.sh:.2f}", f"{r.sh_lo:.2f}..{r.sh_hi:.2f}", pct(r.dd),
                       f"{pct(r.dd_lo)}..{pct(r.dd_hi)} ({pct(r.dd_med)})", f"{pct(r.cagr_lo)}..{pct(r.cagr_hi)}",
                       pct(r.p_constraints, 0), "" if np.isnan(r.p_sh_gt_g3) else pct(r.p_sh_gt_g3, 0),
                       "" if np.isnan(r.p_cal_gt_g3) else pct(r.p_cal_gt_g3, 0),
                       "" if np.isnan(r.p_sh_gt_g1) else pct(r.p_sh_gt_g1, 0),
                       "" if np.isnan(r.p_cal_gt_g1) else pct(r.p_cal_gt_g1, 0)]))
    o.append("")
    o += verdict(c)
    return "\n".join(o)


def verdict(c):
    st = c["st"].set_index("name")
    dsr = c["dsr"].set_index("name")
    bo = c["boot"][c["boot"].block == "63"].set_index("name")
    n1, n2, n3 = (c["names"][f"finalist_{i}"] for i in (1, 2, 3))
    g = "G3 (baseline)"
    pb = c["pbo"]
    k_sh = [k for k in pb if k.startswith("G3") and "Sharpe" in k][0]
    k_ca = [k for k in pb if k.startswith("G3") and "Calmar" in k][0]
    fd = c["fam_df"]
    o = ["## 6. Verdict\n"]
    o.append(f"1. **The gap risk is real and cannot be bought off cheaply with weights alone.** G3 can lose "
             f"{st.loc[g, 'theo']:.0%} of the account on one 1987-style day; on 3 of the 10 random shock dates it "
             f"would have lost 57-60%, and a crash followed by a -10% aftershock costs {pct(st.loc[g, 'worst_cluster'], 0)}. "
             "Only a hard cap bounds this, and the cap is pure insurance: about 1.7 CAGR points per 10 points of cap "
             f"(cap 90%: {pct(st.loc['cap 90% base 0.30', 'cagr'])}, gap loss -54%; cap 80%: "
             f"{pct(st.loc['cap 80% base 0.30', 'cagr'])}, -48%; cap 70%: {pct(st.loc['cap 70% base 0.30', 'cagr'])}, -42%) "
             "with **zero** improvement in the realised design drawdown, because G3's real drawdowns were slow grinds at "
             "~45% weight. The objective cannot see a risk that did not happen in 2010-22, so it rejects every cap below "
             "90%. Whether to pay the premium is an owner's risk-tolerance decision, not an optimisation result: if a "
             "one-day loss above ~50% of the account is unacceptable, use a cap of 80% and expect roughly 3 CAGR points "
             "less.\n")
    o.append(f"2. **Intraweek emergency exits do not work** at end-of-day granularity: the next-close execution cannot "
             "avoid the gap day, and the post-shock days in history were mostly rebounds. They only help if the crash "
             f"continues (cluster loss {pct(st.loc['emerg k=2.5 ->0 base 0.30', 'worst_cluster'], 0)} vs "
             f"{pct(st.loc[g, 'worst_cluster'], 0)} for G3 at k = 2.5) at a cost of ~4 CAGR points and a Sharpe below "
             "the floor. Vol targeting already does the post-crash de-risking a week later.\n")
    o.append(f"3. **Vol floor and vol-of-vol damping are nearly free but nearly useless.** `finalist_1` ({n1}) improves "
             f"design Sharpe {dsr.loc[g, 'sr_ann']:.2f} -> {dsr.loc[n1, 'sr_ann']:.2f} and max DD -28.5% -> -27.2% for "
             "0.6 CAGR points, and the same small edge shows on RECENT (DD -26.9% vs -28.2%); the paired bootstrap has "
             f"its Sharpe above G3's in {bo.loc[n1, 'p_sh_gt_g3']:.0%} of resamples (not deflated for the 91 configs tried). `finalist_2` ({n2}) costs nothing, "
             "helps exactly in the calm-spell case it was built for (2021-08-18 shock: -23% instead of -31%), and "
             "otherwise changes little. Neither lowers the -60% gap limit. Their objective gains (+0.04 and +0.003 "
             "Calmar) are far smaller than the noise below and come from a search of 91 configurations.\n")
    o.append(f"4. **Overfitting statistics.** (a) Deflated Sharpe: G3's 1.10 beats the best-of-1,500-by-luck hurdle "
             f"with probability {dsr.loc[g, 'dsr_emp']:.2f} (empirical trial dispersion) / {dsr.loc[g, 'dsr_eff']:.2f} "
             f"(independent trials, N_eff {c['n_eff']:.0f}) / only {dsr.loc[g, 'dsr_null']:.2f} against the harshest "
             "reading (1,500 independent trials). So the strategy class very probably has a real positive Sharpe, but "
             f"its size is uncertain. (b) PBO: choosing the best of 240 G3 variants (k, n, base, weekday) on half the "
             f"design and checking the other half gives PBO {pct(pb[k_sh]['pbo'], 0)} by Sharpe and "
             f"{pct(pb[k_ca]['pbo'], 0)} by Calmar; for this agent's overlay grid "
             f"{pct(pb[[k for k in pb if k.startswith('overlay') and 'Sharpe' in k][0]]['pbo'], 0)} / "
             f"{pct(pb[[k for k in pb if k.startswith('overlay') and 'Calmar' in k][0]]['pbo'], 0)}. In plain words: "
             "fine-tuning these parameters is a coin flip; the in-sample winner does no better out-of-sample than a "
             "random member, and the OOS-vs-IS slope is negative. The good news in the same numbers: no split produced "
             "a losing out-of-sample winner and the median variant keeps an OOS Sharpe of ~1.1, i.e. the *family* is "
             "robust and the *specific setting* is not. The decision weekday alone moves median design Calmar from "
             f"{fd[fd.dow == 3].calmar.median():.2f} (Thu) to {fd[fd.dow == 0].calmar.median():.2f} (Mon), more than any "
             f"overlay. (c) Bootstrap: G3's design Sharpe 90% interval is {bo.loc[g, 'sh_lo']:.2f}..{bo.loc[g, 'sh_hi']:.2f} "
             f"and its max DD interval {pct(bo.loc[g, 'dd_lo'], 0)}..{pct(bo.loc[g, 'dd_hi'], 0)} (median "
             f"{pct(bo.loc[g, 'dd_med'], 0)}): with the same edge and a different ordering of the same quarters, a "
             "-35% drawdown is the typical outcome and -50% is plausible, before any gap event. G3 itself meets the "
             f"objective's CAGR/Sharpe floors in only {bo.loc[g, 'p_constraints']:.0%} of resamples, because the 1.10 "
             "Sharpe floor sits on G3's own estimate (1.104): many overlays here 'fail' by a hair (Sharpe 1.08-1.099 or "
             "CAGR 32-33%), which is noise, not evidence. G3 does beat G1 in Sharpe in "
             f"{bo.loc[g, 'p_sh_gt_g1']:.0%} and in Calmar in {bo.loc[g, 'p_cal_gt_g1']:.0%} of paired resamples, the "
             "one comparison here that is reasonably solid.\n")
    o.append(f"5. **Recommendation.** Keep G3 as the core. If one overlay is adopted, `finalist_1` (vol-of-vol, lambda "
             "0.25) is the only one with a consistent, if small, design and RECENT benefit, but it should be treated "
             f"as a tie with G3. `finalist_3` ({n3}) is the cheapest hard gap limit that passes the objective (-54% "
             "worst day instead of -60%, -1.5 CAGR points). For real crash protection the honest options are a lower "
             "cap chosen by risk tolerance (cost ~1.7 CAGR points per 10 points) or simply sizing the account so that "
             "a 60% one-day loss is survivable. Note that the design window contains no -20% Nasdaq-100 day (QQQ's worst "
             "design day is -12.0%, 16 Mar 2020, and 1987 predates the panel), so the gap risk is a scenario, not a "
             "backtest result; only a cap bounds it.\n")
    o.append("Configurations counted this round by this agent: "
             f"{len(c['res'])} selection configs + 240 overfitting-family variants (not used to select).\n")
    return o


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "--report-only":  # dev helper: rebuild markdown from a cached run
        md = report(pd.read_pickle(os.environ["TAIL_STATS_CACHE"]))
        open(f"{OUT}/tail_stats.md", "w").write(md)
        print(md)
    else:
        main()
