"""Round 2, area "signals that scale risk": continuous dials f for G3 (TQQQ vol target x f, rest in UUP).

Run from the repo root:  python -m research_loop.agents2.signals          (full search + robustness + report csv)
Import:                  from research_loop.agents2.signals import finalist_1, finalist_2, finalist_3
                         W = finalist_1();  r = g3_lab.run(W)

Rule family (fixed before the search, same skeleton as g3_lab.g3()):
    every decision day (Friday unless stated):  S = mean of the chosen component scores (each clipped to +-3)
    f = clip(1 + k * S + s * season, 0.5, 1.5);   TQQQ weight = min(1, base * f / vol20(TQQQ));   rest UUP.
    All windows end at the decision-day close; g3_lab.run() adds the one-day execution delay and 0.15% costs.
    Only inputs that exist back to 1990 are used (IWM_px/SPY_px, QQQ/SPY/IWM/SOXL/UUP/IEF/TLT/BIL returns, VIX).
    Rolling windows only (no full-sample normalisation). No metric is ever computed before 2010-03-12.

Components (sign fixed a priori, positive = risk-on; never flipped after seeing results):
    brd63    +z63(log IWM/SPY)                        small caps keeping up = broad risk appetite (G3's signal)
    brd_mh   mean of z21, z63, z126 of log IWM/SPY    same idea, no single window
    tsm_t    mean over h in {21,63,126,252} of clip(r_h / (sigma252 * sqrt h), +-3) on QQQ   (continuous TSMOM t-stat)
    tsm_s    mean over the same h of sign(r_h)       (continuous average-sign TSMOM, in [-1, 1])
    vrp      +z252(log(VIX / RV20 SPY))               implied above realised = fear premium being paid = benign
    vrp_d    +z252(VIX^2 - RV20^2)                     variance (not vol) premium
    vov      -z252(std21 of dlog VIX)                  volatility-of-volatility high = unstable = risk-off
    vixz     -z252(log VIX)                            control (VIX level failed in round 1)
    semi     +z63(log SOX/QQQ)                         semis leading = growth / capex cycle up (SOX ~ (SOXL + 2*BIL)/3)
    semi126  +z126(log SOX/QQQ)
    sbcorr   clip(-3 * corr63(QQQ, TLT), +-3)          positive stock-bond correlation = inflation regime = risk-off
    infl     -sqrt(max(0,-tQ63) * max(0,-tT63))        QQQ AND TLT both falling (t-stats of 63d returns) = inflation shock (<= 0)
    bond     +clip(tstat126(TLT), +-3)                 bonds rallying = falling yields = tailwind for long-duration tech
    dollar   -clip(tstat63(UUP), +-3)                  dollar surging = global tightening = risk-off
    narrow   -z63(log QQQ/SPY)                         mega-cap growth running far ahead of the index = narrow, fragile
    season   +1 Nov-Apr, -1 May-Oct (only as the additive tilt s)

PRE-REGISTERED composites (written down before any stage-A result was seen; brd63 is always kept as G3's core):
    B1 trend      : brd63, tsm_t
    B2 trend+fear : brd63, tsm_t, vrp
    B3 growth     : brd63, semi, tsm_t
    B4 broad6     : brd63, tsm_t, vrp, vov, semi, infl
    grid k in {0.5, 0.75, 1.0, 1.5} x season s in {0, 0.1}, base 0.30.
Stage C (data-driven, selection-biased, labelled as such): brd63 + the 2 best NON-breadth components of
    stage A "pair" mode, grid k {0.5, 0.75, 1.0, 1.5} x base {0.30, 0.35}.
Finalist rule (pre-registered): rank by objective(); take the best config of each distinct composite (component
    set), then keep up to 3 whose design neighbourhood (k and base one step away, all 5 weekdays) has a median
    objective that is finite and >= G3's neighbourhood median; ties broken by design objective.
    (Implementation note, fixed before the finalists were known: G3's neighbourhood median objective is -inf, so
    median Calmar is compared; within a set, configs within 0.01 of its best objective tie -> plainest setting.)
Result: 271 design evaluations; finalists frozen in FROZEN below (see reports/tqqq/agents2/signals.md).
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

from research_loop import g3_lab as g  # noqa: E402

OUT = os.path.join(ROOT, "reports", "tqqq", "agents2")
HS = (21, 63, 126, 252)
N_CONFIGS = 0          # honest counter of every configuration whose design metrics were computed


# ----------------------------------------------------------------------------- signal helpers
def P():
    return g.P()


def zs(x: pd.Series, n: int) -> pd.Series:
    m, s = x.rolling(n).mean(), x.rolling(n).std()
    return ((x - m) / s).replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)


def logpx(sym: str) -> pd.Series:
    return np.log(g.px(sym))


def tstat(sym: str, h: int, nvol: int = 252) -> pd.Series:
    lr = np.log1p(P()[sym].fillna(0.0))
    rh = lr.rolling(h).sum()
    sd = lr.rolling(nvol).std()
    return (rh / (sd * np.sqrt(h))).replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)


def sox_logpx() -> pd.Series:
    p = P()
    r = (p["SOXL"] + 2 * p["BIL"]) / 3          # de-levered semis proxy (exists from 1994)
    return np.log1p(r.fillna(0.0)).cumsum().where(p["SOXL"].notna())


def rv(sym: str, n: int = 20) -> pd.Series:
    return P()[sym].rolling(n).std() * np.sqrt(252) * 100


def comp(name: str) -> pd.Series:
    """Component score. Optional window override: "name@n" (used only for the neighbourhood checks)."""
    p = P()
    name, _, w = name.partition("@")
    w = int(w) if w else None
    brd = np.log(p["IWM_px"] / p["SPY_px"])
    if name == "brd63":
        s = zs(brd, w or 63)
    elif name == "brd_mh":
        s = (zs(brd, 21) + zs(brd, 63) + zs(brd, 126)) / 3
    elif name == "tsm_t":
        s = sum(tstat("QQQ", h) for h in HS) / len(HS)
    elif name == "tsm_s":
        lq = logpx("QQQ")
        s = sum(np.sign(lq - lq.shift(h)).fillna(0.0) for h in HS) / len(HS)
    elif name == "vrp":
        s = zs(np.log(p["VIX"] / rv("SPY")), w or 252)
    elif name == "vrp_d":
        s = zs(p["VIX"] ** 2 - rv("SPY") ** 2, w or 252)
    elif name == "vov":          # window override = z-score window (std window fixed at 21)
        s = -zs(np.log(p["VIX"]).diff().rolling(21).std(), w or 252)
    elif name == "vov_s":        # window override = std window (z window fixed at 252)
        s = -zs(np.log(p["VIX"]).diff().rolling(w or 21).std(), 252)
    elif name == "vixz":
        s = -zs(np.log(p["VIX"]), w or 252)
    elif name == "semi":
        s = zs(sox_logpx() - logpx("QQQ"), w or 63)
    elif name == "semi126":
        s = zs(sox_logpx() - logpx("QQQ"), w or 126)
    elif name == "sbcorr":
        s = (-3 * p["QQQ"].rolling(w or 63).corr(p["TLT"])).clip(-3, 3)
    elif name == "infl":
        n = w or 63
        s = -np.sqrt((-tstat("QQQ", n)).clip(lower=0) * (-tstat("TLT", n)).clip(lower=0))
    elif name == "bond":
        s = tstat("TLT", w or 126)
    elif name == "bond_ief":
        s = tstat("IEF", w or 126)
    elif name == "dollar":
        s = -tstat("UUP", w or 63)
    elif name == "narrow":
        s = -zs(logpx("QQQ") - logpx("SPY"), w or 63)
    else:
        raise KeyError(name)
    return s.replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)


_CACHE: dict = {}


def C(name: str) -> pd.Series:
    if name not in _CACHE:
        _CACHE[name] = comp(name)
    return _CACHE[name]


def season() -> pd.Series:
    idx = P().index
    return pd.Series(np.where(np.isin(idx.month, [11, 12, 1, 2, 3, 4]), 1.0, -1.0), index=idx)


def weekly_on(W, dow: int = 4):
    return W.where(pd.Series(W.index.dayofweek == dow, index=W.index), np.nan).ffill().fillna(0.0)


def dial(comps, k=0.5, s=0.0, base=0.30, dow=4, extra=None, k2=0.0) -> pd.DataFrame:
    """f = clip(1 + k * mean(comps) + k2 * mean(extra) + s * season, 0.5, 1.5)."""
    S = sum(C(c) for c in comps) / len(comps)
    if extra:
        S = S + (k2 / k) * sum(C(c) for c in extra) / len(extra)
    f = (1 + k * S + s * season()).clip(0.5, 1.5)
    w = weekly_on((base * f / g.vol("TQQQ")).clip(upper=1).fillna(0.0), dow)
    return pd.DataFrame({"TQQQ": w, "UUP": 1 - w})


# ----------------------------------------------------------------------------- evaluation
def trades_per_year(W: pd.DataFrame, a: str, b: str) -> float:
    W = W.reindex(g.R().index).fillna(0.0)
    ch = (W.diff().abs() > 0.03).any(axis=1)[a:b]
    return ch.sum() / (len(ch) / 252)


def evaluate(W, label, recent=False, count=True, **meta) -> dict:
    global N_CONFIGS
    if count:
        N_CONFIGS += 1
    r = g.run(W)
    d = g.design(r)
    row = {"config": label, **meta, "objective": g.objective(r)}
    row.update({f"d_{k}": v for k, v in d.items()})
    row["d_avg_tqqq"] = W["TQQQ"].reindex(r.index)[g.DESIGN[0]:g.DESIGN[1]].mean()
    if recent:
        rr = g.recent(r)
        row.update({f"r_{k}": v for k, v in rr.items()})
    return row


def label(comps, k, s, base, dow=4):
    d = "" if dow == 4 else f" dow{'MTWRF'[dow]}"
    return f"{'+'.join(comps)} k{k} s{s} b{base}{d}"


SINGLES = ["brd63", "brd_mh", "tsm_t", "tsm_s", "vrp", "vrp_d", "vov", "vixz", "semi", "semi126",
           "sbcorr", "infl", "bond", "dollar", "narrow"]
B_SETS = {"B1": ["brd63", "tsm_t"], "B2": ["brd63", "tsm_t", "vrp"], "B3": ["brd63", "semi", "tsm_t"],
          "B4": ["brd63", "tsm_t", "vrp", "vov", "semi", "infl"]}
KGRID = [0.5, 0.75, 1.0, 1.5]


def stage_a():
    rows = []
    for c in SINGLES:
        for k in (0.5, 1.0):
            rows.append(evaluate(dial([c], k), label([c], k, 0, 0.30), stage="A-single", comps=c, k=k, s=0.0, base=0.30))
            if c != "brd63":
                cc = ["brd63", c]
                rows.append(evaluate(dial(cc, k), label(cc, k, 0, 0.30), stage="A-pair", comps="+".join(cc),
                                     k=k, s=0.0, base=0.30))
    for s in (0.05, 0.1, 0.2):
        rows.append(evaluate(dial(["brd63"], 0.5, s), label(["brd63"], 0.5, s, 0.30), stage="A-season",
                             comps="brd63", k=0.5, s=s, base=0.30))
    return rows


def stage_a2():
    """Declared AFTER reading stage A: averaging halves breadth's weight, so also test each component as an
    overlay on unchanged G3:  f = clip(1 + 0.5*brd63 + k2*X, 0.5, 1.5),  k2 in {0.25, 0.5}."""
    rows = []
    for c in SINGLES:
        if c.startswith("brd"):
            continue
        for k2 in (0.25, 0.5):
            rows.append(evaluate(dial(["brd63"], 0.5, extra=[c], k2=k2), f"G3 + {k2}*{c}", stage="A2-overlay",
                                 comps=f"brd63|{c}", k=0.5, k2=k2, s=0.0, base=0.30))
    return rows


def stage_b():
    rows = []
    for nm, cc in B_SETS.items():
        for k in KGRID:
            for s in (0.0, 0.1):
                rows.append(evaluate(dial(cc, k, s), f"{nm} " + label(cc, k, s, 0.30), stage=f"B-{nm}",
                                     comps="+".join(cc), k=k, s=s, base=0.30))
    return rows


def stage_c(a_rows):
    a = pd.DataFrame(a_rows)
    a = a[a.stage == "A-pair"].copy()
    a["c2"] = a.comps.str.split("+").str[1]
    a = a[~a.c2.str.startswith("brd")]
    a["score"] = a[["objective", "d_calmar"]].apply(lambda x: x.iloc[0] if np.isfinite(x.iloc[0]) else -1 + 0 * x.iloc[1], axis=1)
    best = a.sort_values(["score", "d_calmar"], ascending=False).drop_duplicates("c2").c2.tolist()[:2]
    cc = ["brd63"] + best
    rows = []
    for k in KGRID:
        for base in (0.30, 0.35):
            rows.append(evaluate(dial(cc, k, 0.0, base), "C " + label(cc, k, 0.0, base), stage="C-top2",
                                 comps="+".join(cc), k=k, s=0.0, base=base))
    return rows, cc


THEMES = ["tsm_t", "vrp", "vov", "vixz", "semi", "sbcorr", "infl", "bond", "dollar", "narrow"]


def triple_scan():
    """Diagnostic for selection bias (run after stage C): brd63 + every pair of the 10 distinct-theme components,
    k = 1.0, base 0.30. Shows whether stage C's pick is an outlier or typical of 3-way composites."""
    from itertools import combinations
    rows = []
    for a, b in combinations(THEMES, 2):
        cc = ["brd63", a, b]
        rows.append(evaluate(dial(cc, 1.0), "T " + label(cc, 1.0, 0.0, 0.30), stage="T-triple",
                             comps="+".join(cc), k=1.0, s=0.0, base=0.30))
    return rows


def neighbourhood(comps, k, s, base, include_center=True):
    """k one step either side (of a fixed ladder), base +-0.05, and the 5 decision weekdays."""
    ladder = [0.25, 0.5, 0.75, 1.0, 1.5, 2.0]
    i = ladder.index(k) if k in ladder else None
    ks = sorted({ladder[j] for j in (i - 1, i, i + 1) if i is not None and 0 <= j < len(ladder)} | {k})
    rows = []
    for kk in ks:
        for bb in (round(base - 0.05, 2), base, round(base + 0.05, 2)):
            if not include_center and kk == k and bb == base:
                continue
            rows.append(evaluate(dial(comps, kk, s, bb), label(comps, kk, s, bb), kind="param", k=kk, base=bb, dow=4))
    for dow in range(5):
        if dow == 4:
            continue
        rows.append(evaluate(dial(comps, k, s, base, dow), label(comps, k, s, base, dow), kind="weekday",
                             k=k, base=base, dow=dow))
    return rows


def search():
    a = stage_a()
    a2 = stage_a2()
    b = stage_b()
    c, ccomps = stage_c(a)
    t = triple_scan()
    allr = pd.DataFrame(a + a2 + b + c + t)
    return allr, ccomps


def rule_key(row):
    return "+".join(sorted(row["comps"].split("+"))) + (" +season" if row["s"] > 0 else "")


def robustness(allr, n_sets=5):
    """Pre-registered finalist rule. Candidates: best config (by objective) of each of the n_sets best distinct
    component sets (overlay rows excluded: each is identical to a pair row). For each, the param+weekday
    neighbourhood; keep it if median neighbourhood Calmar >= G3's (G3's median objective is -inf because most of its
    neighbours miss the Sharpe floor, so Calmar is compared). Up to 3 finalists in objective order."""
    a = allr[(allr.stage != "A2-overlay") & np.isfinite(allr.objective)].copy()
    a["key"] = a.apply(rule_key, axis=1)
    # within a component set, configs within 0.01 of the set's best objective count as ties; ties go to the
    # plainer setting (lower base, then lower k, then higher objective)
    a["best"] = a.groupby("key").objective.transform("max")
    a = a[a.objective >= a.best - 0.01]
    a = a.sort_values(["key", "base", "k", "objective"], ascending=[True, True, True, False]).drop_duplicates("key")
    a = a.sort_values("best", ascending=False).head(n_sets)
    g3n = pd.DataFrame(neighbourhood(["brd63"], 0.5, 0.0, 0.30))
    g3_med = g3n.d_calmar.median()
    nb_rows, cands = [g3n.assign(cand="G3")], []
    for _, row in a.iterrows():
        cc = row.comps.split("+")
        nb = pd.DataFrame(neighbourhood(cc, row.k, row.s, row.base)).assign(cand=row.key)
        nb_rows.append(nb)
        cands.append({"key": row.key, "comps": cc, "k": row.k, "s": row.s, "base": row.base,
                      "objective": row.objective, "nb_med_calmar": nb.d_calmar.median(),
                      "nb_min_calmar": nb.d_calmar.min(), "nb_share_pass": np.isfinite(nb.objective).mean(),
                      "wk_med_calmar": nb[nb.kind == "weekday"].d_calmar.median(),
                      "keep": nb.d_calmar.median() >= g3_med})
    cands = pd.DataFrame(cands)
    return cands, pd.concat(nb_rows), g3_med


WINDOW_ALTS = {  # one-window-at-a-time perturbations of each component, for the frozen finalists only
    "brd63": ["brd63@42", "brd63@126"], "bond": ["bond@63", "bond@252", "bond_ief"],
    "vov": ["vov@126", "vov@504", "vov_s@10", "vov_s@42"], "semi": ["semi@42", "semi@126"],
    "sbcorr": ["sbcorr@42", "sbcorr@126"], "narrow": ["narrow@42", "narrow@126"],
}


def window_checks(f):
    rows = []
    for i, c in enumerate(f["comps"]):
        for alt in WINDOW_ALTS.get(c, []):
            cc = list(f["comps"])
            cc[i] = alt
            rows.append(evaluate(dial(cc, f["k"], f["s"], f["base"]), label(cc, f["k"], f["s"], f["base"]),
                                 kind="window"))
    return rows


# ----------------------------------------------------------------------------- frozen finalists
# Frozen from the design-only run of robustness() (the __main__ block asserts the rule still selects these).
FROZEN = {
    1: {"comps": ["brd63", "bond", "vov"], "k": 1.0, "s": 0.0, "base": 0.30},
    2: {"comps": ["brd63", "bond"], "k": 0.5, "s": 0.0, "base": 0.30},
    3: {"comps": ["brd63", "bond", "narrow"], "k": 1.0, "s": 0.0, "base": 0.30},
}


def _fin(i, dow=4):
    f = FROZEN[i]
    return dial(f["comps"], f["k"], f["s"], f["base"], dow)


def finalist_1(dow=4):
    """breadth + bond trend + vol-of-vol: f = clip(1 + 1.0*mean(z63 IWM/SPY, tstat126 TLT, -z252 volvol21 VIX))."""
    return _fin(1, dow)


def finalist_2(dow=4):
    """breadth + bond trend: f = clip(1 + 0.5*mean(z63 IWM/SPY, tstat126 TLT), 0.5, 1.5)."""
    return _fin(2, dow)


def finalist_3(dow=4):
    """breadth + bond trend + anti-narrowness: f = clip(1 + 1.0*mean(z63 IWM/SPY, tstat126 TLT, -z63 QQQ/SPY))."""
    return _fin(3, dow)


def summary_rows():
    rows = []
    extra = dial(["brd63"], 0.5, 0.1)          # best non-bond rule (G3 + Halloween tilt), shown for reference only
    for nm, W in (("G1", g.g1()), ("G3", g.g3()), ("finalist_1", finalist_1()), ("finalist_2", finalist_2()),
                  ("finalist_3", finalist_3()), ("ref G3+season0.1", extra)):
        row = evaluate(W, nm, recent=True, count=False)
        row["trades_yr_design"] = trades_per_year(W, *g.DESIGN)
        row["trades_yr_recent"] = trades_per_year(W, *g.RECENT)
        rows.append(row)
    return pd.DataFrame(rows)


def yearly(Ws: dict) -> pd.DataFrame:
    out = {}
    for nm, W in Ws.items():
        r = g.run(W)[g.DESIGN[0]:g.RECENT[1]]
        out[nm] = (1 + r).groupby(r.index.year).prod() - 1
    return pd.DataFrame(out)


if __name__ == "__main__":
    pd.set_option("display.width", 250)
    pd.set_option("display.max_rows", 300)
    cols = ["config", "objective", "d_cagr", "d_max_dd", "d_sharpe", "d_sortino", "d_calmar", "d_pf_weekly", "d_avg_tqqq"]
    allr, ccomps = search()
    n_search = N_CONFIGS
    allr.to_csv(os.path.join(OUT, "signals_design.csv"), index=False)
    print("search configs:", n_search, "| stage C components:", ccomps)
    print(allr.sort_values(["objective", "d_calmar"], ascending=False)[cols].head(25).round(3).to_string())
    print("\ntriple scan Calmar:", allr[allr.stage == "T-triple"].d_calmar.describe().round(3).to_dict())

    cands, nb, g3_med = robustness(allr)
    nb.to_csv(os.path.join(OUT, "signals_neighbourhood.csv"), index=False)
    print("\nG3 neighbourhood median Calmar", round(g3_med, 3))
    print(cands.round(3).to_string())
    chosen = cands[cands.keep].head(3)
    for i, (_, c) in enumerate(chosen.iterrows(), 1):
        f = FROZEN[i]
        assert c.comps == f["comps"] and c.k == f["k"] and c.s == f["s"] and c.base == f["base"], (i, c.key)
    print("neighbourhood configs:", N_CONFIGS - n_search)

    n0 = N_CONFIGS
    wrows = []
    for i in (1, 2, 3):
        wrows += [dict(r, finalist=i) for r in window_checks(FROZEN[i])]
    wdf = pd.DataFrame(wrows)
    wdf.to_csv(os.path.join(OUT, "signals_windows.csv"), index=False)
    print(wdf[["finalist"] + cols[:7]].round(3).to_string())
    print("window configs:", N_CONFIGS - n0, "| TOTAL configs evaluated on design:", N_CONFIGS)

    summ = summary_rows()
    summ.to_csv(os.path.join(OUT, "signals_summary.csv"), index=False)
    print(summ.round(3).T.to_string())
    yr = yearly({"G1": g.g1(), "G3": g.g3(), "F1": finalist_1(), "F2": finalist_2(), "F3": finalist_3()})
    print(yr.round(3).to_string())
    wk = []
    for nm, fn in (("G3", lambda d: dial(["brd63"], 0.5, dow=d)), ("F1", finalist_1), ("F2", finalist_2),
                   ("F3", finalist_3)):
        for d in range(5):
            r = g.run(fn(d))
            dd, rr = g.design(r), g.recent(r)
            wk.append({"rule": nm, "dow": "MTWRF"[d], "d_cagr": dd["cagr"], "d_max_dd": dd["max_dd"],
                       "d_sharpe": dd["sharpe"], "d_calmar": dd["calmar"], "r_cagr": rr["cagr"],
                       "r_max_dd": rr["max_dd"], "r_calmar": rr["calmar"]})
    wk = pd.DataFrame(wk)
    wk.to_csv(os.path.join(OUT, "signals_weekday.csv"), index=False)
    print(wk.round(3).to_string())
    json.dump({"frozen": {str(k): v for k, v in FROZEN.items()}, "n_configs": N_CONFIGS},
              open(os.path.join(OUT, "signals_finalists.json"), "w"), indent=1)
