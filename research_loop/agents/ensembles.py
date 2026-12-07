"""Ensembles, parameter robustness and rebalancing mechanics for G1 / G2 Turbo.

Run end to end (design search -> robustness check -> finalists -> one holdout call per finalist -> report):
    cd /home/user/meridiancapital2 && python -m research_loop.agents.ensembles
Design work only (no holdout numbers are computed):
    python -m research_loop.agents.ensembles --design-only

Everything uses research_loop/g2_lab.py (data, engine, costs, stats, protocol). Two engines:
  * g2_lab.run(W): the shared engine. It holds the target weight as a constant mix between decisions (implicit,
    cost-free re-balancing of daily drift). All non-band configurations are scored with it.
  * run_drift(...): used only for no-trade bands and partial adjustment, which need real drifted weights. Holdings
    drift with each day's returns; on a decision day t the order is computed from the drifted weights at close t
    and the target decided at close t; it is filled at close t+1 (the same one-day delay as run()); cost is charged
    on the traded notional (including the BIL leg, as run() does). Drift-engine references without bands are
    included so band/partial results are compared like with like.

A configuration = a signal (daily target weights decided at the close) + a mechanic (how/when the targets are
traded). Each is described by a small spec so that "sibling" configurations (other calendar phase, adjacent grid
step) can be rebuilt for the robustness check.

Finalist functions at the bottom (`finalist_1`, `finalist_2`, `finalist_3`) return target-weight DataFrames for
g2_lab.run().
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

from research_loop import g2_lab as g

OUT_MD = "reports/tqqq/agents/ensembles.md"
OUT_CSV = "reports/tqqq/agents/ensembles_design.csv"
BASKET = ("TQQQ", "TECL", "SOXL", "UPRO")
G1BK = ("TQQQ",)

# Fixed ensemble grids (design choices, not tuned)
LOOKBACKS = (10, 20, 40, 60)
SMAS = (100, 150, 200)
W_LOOK = {10: 1.0, 20: 2.0, 40: 2.0, 60: 1.0}       # "WT" variant: triangular weights centred on usual values
W_SMA = {100: 1.0, 150: 2.0, 200: 1.0}


# ============================================================================ calendar masks
def idx():
    return g.close().index


def mask(name: str) -> pd.Series:
    """daily | dow:d | days:a,b | biweekly:phase | monthly | midmonth"""
    ix = idx()
    if name == "daily":
        return pd.Series(True, index=ix)
    if name.startswith("dow:"):
        return pd.Series(ix.dayofweek == int(name[4:]), index=ix)
    if name.startswith("days:"):
        return pd.Series(np.isin(ix.dayofweek, [int(x) for x in name[5:].split(",")]), index=ix)
    if name.startswith("biweekly:"):
        fri = pd.Series(ix.dayofweek == 4, index=ix)
        return fri & (fri.cumsum() % 2 == int(name[9:]))
    s = pd.Series(ix, index=ix)
    if name == "monthly":                                   # last trading day of the month
        return pd.Series(s.dt.month != s.shift(-1).dt.month, index=ix).fillna(True)
    if name == "midmonth":                                  # first trading day on/after the 15th
        d = s.dt.day >= 15
        return d & ~(d.shift(1, fill_value=False) & (s.dt.month == s.shift(1).dt.month))
    raise ValueError(name)


def sample(W: pd.DataFrame, m: pd.Series) -> pd.DataFrame:
    """Keep decisions only where m is True, hold them in between."""
    return W.where(m.reindex(W.index).fillna(False), np.nan).ffill().fillna(0.0)


def tranches(Wd: pd.DataFrame, per="weekly") -> pd.DataFrame:
    """Average of sub-portfolios that each re-decide on a different weekday (weekly: 5 tranches) or on a different
    weekday of alternating weeks (biweekly: 10 tranches). Removes day-of-week / phase timing luck."""
    ix = Wd.index
    parts = []
    if per == "weekly":
        for d in range(5):
            parts.append(sample(Wd, mask(f"dow:{d}")))
    else:
        wk = pd.Series(ix.to_period("W-FRI").astype("int64"), index=ix)
        for par in (0, 1):
            for d in range(5):
                parts.append(sample(Wd, pd.Series(ix.dayofweek == d, index=ix) & (wk % 2 == par)))
    return sum(parts) / len(parts)


# ============================================================================ signals (daily target weights)
def trend_target(und, n, up, down):
    u = g.close()[und]
    return pd.Series(np.where(u > u.rolling(n).mean(), up, down), index=u.index)


def sleeve_ensemble(sym, up, down, looks=LOOKBACKS, smas=SMAS, weighted=False, trend=True):
    """Weight for one 3x sleeve: (weighted) average over lookbacks x SMA lengths of min(1, target/vol).
    target = up if the sleeve's index > its SMA, else down (trend=False: target = up always)."""
    und = g.UND[sym]
    acc, wsum = 0.0, 0.0
    for n in looks:
        v = g.vol(sym, n)
        for m in (smas if trend else (None,)):
            t = trend_target(und, m, up, down) if trend else pd.Series(up, index=v.index)
            w = (t / v).clip(upper=1).fillna(0.0)
            wt = (W_LOOK.get(n, 1.0) * (W_SMA.get(m, 1.0) if trend else 1.0)) if weighted else 1.0
            acc = acc + wt * w
            wsum += wt
    return acc / wsum


def fam(bk, up, dn, looks=LOOKBACKS, smas=SMAS, weighted=False, trend=True) -> pd.DataFrame:
    return pd.DataFrame({a: sleeve_ensemble(a, up, dn, looks, smas, weighted, trend) / len(bk) for a in bk})


def tf2() -> pd.DataFrame:
    """Pure trend follower, 2x ETFs: half QLD if QQQ > 200d SMA, half SSO if SPY > 200d SMA, else BIL."""
    cl = g.close()
    return pd.DataFrame({"QLD": 0.5 * (cl["QQQ"] > cl["QQQ"].rolling(200).mean()).astype(float),
                         "SSO": 0.5 * (cl["SPY"] > cl["SPY"].rolling(200).mean()).astype(float)})


def vt2(tv=0.30) -> pd.DataFrame:
    """Vol target on 2x ETFs: half QLD, half SSO, each min(1, 30% / 20d vol)."""
    return pd.DataFrame({a: 0.5 * (tv / g.vol(a, 20)).clip(upper=1).fillna(0.0) for a in ("QLD", "SSO")})


def blend_frames(parts, weights) -> pd.DataFrame:
    cols = sorted(set().union(*[p.columns for p in parts]))
    out = pd.DataFrame(0.0, index=parts[0].index, columns=cols)
    for p, w in zip(parts, weights):
        pp = p.reindex(columns=cols, fill_value=0.0)
        out = out + (pp.mul(w, axis=0) if isinstance(w, pd.Series) else pp * w)
    return out


def inv_vol_weights(parts, lb=63):
    """Inverse 63d vol of each component's realised returns (weekly-traded component, known at close t)."""
    vols = [g.run(sample(p, mask("dow:4"))).reindex(idx()).fillna(0.0).rolling(lb).std() for p in parts]
    iv = pd.concat([1 / v.replace(0, np.nan) for v in vols], axis=1)
    iv = iv.div(iv.sum(axis=1), axis=0).fillna(1.0 / len(parts))
    return [iv[k] for k in iv.columns]


# signal specs: tuples, hashable
#   ("fam", bk, up, dn, looks, smas, weighted, trend)
#   ("tf2",) ("vt2",)
#   ("blend", (sig, sig, ...), (w, w, ...))       fixed weights
#   ("invvol", (sig, sig, ...))                    inverse-vol of component returns
SIG_G1 = ("fam", G1BK, 0.30, 0.30, (20,), (), False, False)
SIG_G2T = ("fam", BASKET, 0.45, 0.30, (20,), (150,), False, True)

_SIG_CACHE: dict = {}


def signal(spec) -> pd.DataFrame:
    if spec in _SIG_CACHE:
        return _SIG_CACHE[spec]
    k = spec[0]
    if k == "fam":
        _, bk, up, dn, looks, smas, wt, tr = spec
        W = fam(bk, up, dn, looks, smas, wt, tr)
    elif k == "tf2":
        W = tf2()
    elif k == "vt2":
        W = vt2()
    elif k == "blend":
        W = blend_frames([signal(s) for s in spec[1]], list(spec[2]))
    elif k == "invvol":
        parts = [signal(s) for s in spec[1]]
        W = blend_frames(parts, inv_vol_weights(parts))
    else:
        raise ValueError(spec)
    _SIG_CACHE[spec] = W
    return W


# ============================================================================ mechanics
#   ("sample", maskname) | ("tranche", "weekly"|"biweekly") | ("drift", maskname, band_abs, band_rel, k)
def weights(sig, mech) -> pd.DataFrame:
    Wd = signal(sig)
    if mech[0] == "sample":
        return sample(Wd, mask(mech[1]))
    if mech[0] == "tranche":
        return tranches(Wd, mech[1])
    raise ValueError("drift mechanics have no constant-mix weight frame; use returns()")


def returns(sig, mech, cost=g.COST) -> pd.Series:
    if mech[0] == "drift":
        _, mk, ba, br, kk = mech
        return run_drift(signal(sig), mask(mk), ba, br, kk, cost)
    return g.run(weights(sig, mech), cost)


def run_drift(T: pd.DataFrame, m: pd.Series, band_abs=0.0, band_rel=0.0, k=1.0, cost=g.COST) -> pd.Series:
    """Simulate holdings that drift with returns.

    On a decision day t, for each risky asset the gap d = target - drifted weight (both at close t) is traded only
    if |d| > band_abs and |d| > band_rel * target; the traded amount is k * d. The order is filled at close t+1.
    BIL takes the remainder. Returns INR daily returns over FULL (attrs['turnover'] = traded notional per day).
    """
    cl = g.close()
    T = T.reindex(cl.index).fillna(0.0).clip(lower=0.0)
    T = T.div(np.maximum(T.sum(axis=1), 1.0), axis=0).drop(columns=["BIL"], errors="ignore")
    cols = list(T.columns) + ["BIL"]
    R = cl[cols].pct_change().fillna(0.0).values
    Tv = T.values
    mk = m.reindex(cl.index).fillna(False).values
    n, nc = R.shape
    h = np.zeros(nc)
    h[-1] = 1.0
    usd, turn = np.zeros(n), np.zeros(n)
    pending = None
    for t in range(n):
        rp = float(h @ R[t])
        usd[t] = rp
        h = h * (1 + R[t]) / (1 + rp)
        if pending is not None:                     # fill yesterday's order at today's close
            tr = np.abs(pending - h).sum()
            turn[t] = tr
            usd[t] -= tr * cost
            h = pending
            pending = None
        if mk[t]:                                   # decide at today's close from today's drifted weights
            tgt, cur = Tv[t], h[:-1]
            d = tgt - cur
            trade = (np.abs(d) > band_abs + 1e-12) & (np.abs(d) > band_rel * tgt + 1e-12)
            if trade.any():
                new = cur.copy()
                new[trade] = cur[trade] + k * d[trade]
                new = np.clip(new, 0, None)
                if new.sum() > 1:
                    new = new / new.sum()
                pending = np.append(new, 1 - new.sum())
    usd = pd.Series(usd, index=cl.index)
    inr = (1 + usd) * (1 + cl["INR=X"].pct_change().fillna(0.0)) - 1
    inr.attrs["turnover"] = pd.Series(turn, index=cl.index)
    return inr[g.FULL[0]:g.FULL[1]]


# ============================================================================ registry
REG: dict[str, dict] = {}


def ann_turnover(r):
    t = r.attrs.get("turnover")
    if t is None:
        return np.nan
    t = t[g.DESIGN[0]:g.DESIGN[1]]
    return float(t.sum() / (len(t) / 252))


def evaluate(name, family, sig, mech, nparams, desc):
    if name in REG:
        return REG[name]
    r = returns(sig, mech)
    d = g.design(r)
    REG[name] = {"family": family, "nparams": nparams, "desc": desc, "obj": g.objective(r),
                 "turnover": ann_turnover(r), **d, "sig": sig, "mech": mech}
    return REG[name]


def fam_sig(bk, up, dn, looks=LOOKBACKS, smas=SMAS, weighted=False, trend=True):
    return ("fam", bk, round(up, 4), round(dn, 4), tuple(looks), tuple(smas) if trend else (), weighted, trend)


def bname(sig):
    return {SIG_G1: "G1", SIG_G2T: "G2T"}.get(sig)


def mname(mech):
    if mech[0] == "sample":
        return {"daily": "daily", "dow:4": "weekly", "days:1,4": "2x/week", "biweekly:0": "biweekly",
                "monthly": "monthly"}.get(mech[1], mech[1])
    if mech[0] == "tranche":
        return f"tranches-{mech[1]}"
    _, mk, ba, br, kk = mech
    f = {"daily": "daily", "dow:4": "weekly"}.get(mk, mk)
    if ba == 0 and br == 0 and kk == 1:
        return f"drift ref {f}"
    if ba:
        return f"{f} band abs {ba:.2f}"
    if br:
        return f"{f} band rel {br:.2f}"
    return f"{f} partial k={kk:.2f}"


def sig_label(sig):
    if bname(sig):
        return bname(sig)
    if sig[0] == "fam":
        _, bk, up, dn, looks, smas, wt, tr = sig
        tag = "G1" if bk == G1BK else "G2"
        if not tr:
            lk = "" if looks == LOOKBACKS else f" L{list(looks)}"
            return f"{tag}-ens flat tv={up:.2f}{lk}"
        if looks == (20,) and smas == (150,):
            return f"{tag}-single L20 S150 up={up:.2f} dn={dn:.2f}"
        return f"{tag}-ens {'WT' if wt else 'EQ'} up={up:.2f} dn={dn:.2f}"
    if sig[0] in ("tf2", "vt2"):
        return sig[0].upper()
    if sig[0] == "blend":
        return "blend " + " + ".join(f"{w:.2f} {sig_label(s)}" for s, w in zip(sig[1], sig[2]))
    if sig[0] == "invvol":
        return "blend invvol " + "/".join(sig_label(s) for s in sig[1])
    return str(sig)


def cfg_name(sig, mech):
    return f"{sig_label(sig)} | {mname(mech)}"


def ev(family, sig, mech, nparams, desc):
    return evaluate(cfg_name(sig, mech), family, sig, mech, nparams, desc)


# ============================================================================ the design search
WEEKLY = ("sample", "dow:4")


def search():
    bases = {"G1": (SIG_G1, 1), "G2T": (SIG_G2T, 3)}
    # F1 decision frequency (shared engine)
    for nm, (sg, npar) in bases.items():
        for mk in ("daily", "days:1,4", "dow:4", "biweekly:0", "monthly"):
            ev("F1 frequency", sg, ("sample", mk), npar, f"{nm} decided {mname(('sample', mk))}")
    # F2 staggered tranches
    for nm, (sg, npar) in bases.items():
        for per in ("weekly", "biweekly"):
            ev("F2 tranches", sg, ("tranche", per), npar,
               f"{nm}, {5 if per == 'weekly' else 10} staggered {per} sub-portfolios averaged")
    # F3 bands, F4 partial adjustment (drift engine) + drift references
    for nm, (sg, npar) in bases.items():
        for mk in ("daily", "dow:4"):
            ev("F3 bands (drift)", sg, ("drift", mk, 0.0, 0.0, 1.0), npar, f"{nm}, full rebalance incl. drift")
            for b in (0.02, 0.05, 0.10, 0.20):
                ev("F3 bands (drift)", sg, ("drift", mk, b, 0.0, 1.0), npar + 1,
                   f"{nm}, trade a sleeve only if |gap| > {b:.0%} of account")
            for b in (0.10, 0.25, 0.50):
                ev("F3 bands (drift)", sg, ("drift", mk, 0.0, b, 1.0), npar + 1,
                   f"{nm}, trade only if |gap| > {b:.0%} of the sleeve target")
            for kk in (0.25, 0.50, 0.75):
                ev("F4 partial (drift)", sg, ("drift", mk, 0.0, 0.0, kk), npar + 1,
                   f"{nm}, move {kk:.0%} of the way to target")
    # F5 / F6 parameter ensembles (Friday decisions, shared engine)
    UPS, DNS = (0.35, 0.40, 0.45, 0.50), (0.15, 0.20, 0.25, 0.30)
    for tag, bk in (("G1", G1BK), ("G2", BASKET)):
        fm = "F5 G1 param-ensembles" if tag == "G1" else "F6 G2 param-ensembles"
        for tv in (0.25, 0.30, 0.35, 0.40):
            ev(fm, fam_sig(bk, tv, tv, trend=False), WEEKLY, 1,
               f"vol target {tv:.0%}, average over vol lookbacks 10/20/40/60, no trend switch")
        if tag == "G1":
            for looks in ((20, 40), (20, 40, 60), (10, 20), (40, 60)):
                ev(fm, fam_sig(bk, 0.30, 0.30, looks=looks, trend=False), WEEKLY, 1,
                   f"vol target 30%, average over lookbacks {looks}")
        for up in UPS:
            for dn in DNS:
                ev(fm, fam_sig(bk, up, dn, looks=(20,), smas=(150,)), WEEKLY, 2,
                   f"single params: 20d vol, 150d SMA, {up:.0%}/{dn:.0%}")
                ev(fm, fam_sig(bk, up, dn), WEEKLY, 2, f"equal-weight 4 lookbacks x 3 SMAs, {up:.0%}/{dn:.0%}")
                ev(fm, fam_sig(bk, up, dn, weighted=True), WEEKLY, 2,
                   f"triangular-weighted 4 lookbacks x 3 SMAs, {up:.0%}/{dn:.0%}")
    # F7 strategy ensembles (Friday decisions, shared engine)
    C = {"G1": SIG_G1, "G2T": SIG_G2T, "TF2": ("tf2",), "VT2": ("vt2",)}
    ev("F7 strategy-ensembles", C["TF2"], WEEKLY, 1, "QLD/SSO 50/50 when above 200d SMA")
    ev("F7 strategy-ensembles", C["VT2"], WEEKLY, 1, "QLD/SSO 50/50, 30% vol target")
    fixed = [(("G1", "G2T"), (0.75, 0.25)), (("G1", "G2T"), (0.5, 0.5)), (("G1", "G2T"), (0.25, 0.75)),
             (("G1", "G2T", "TF2"), (1 / 3,) * 3), (("G1", "G2T", "VT2"), (1 / 3,) * 3),
             (("G1", "G2T", "TF2", "VT2"), (0.25,) * 4), (("G1", "TF2"), (0.7, 0.3)), (("G1", "TF2"), (0.5, 0.5)),
             (("G2T", "TF2"), (0.7, 0.3)), (("G2T", "TF2"), (0.5, 0.5)), (("G1", "VT2"), (0.5, 0.5)),
             (("G2T", "VT2"), (0.5, 0.5))]
    for names, ws in fixed:
        ev("F7 strategy-ensembles", ("blend", tuple(C[n] for n in names), tuple(round(w, 4) for w in ws)), WEEKLY,
           len(ws) - 1, "fixed weight-level blend, Fridays")
    for names in (("G1", "G2T"), ("G1", "G2T", "TF2"), ("G1", "G2T", "VT2"), ("G1", "G2T", "TF2", "VT2")):
        ev("F7 strategy-ensembles", ("invvol", tuple(C[n] for n in names)), WEEKLY, 0,
           "inverse-vol (63d) blend of component returns, Fridays")

    # F8 combinations: best parameter ensembles x mechanics (picked on design)
    def best_updn(tag, kind):
        cand = {k: v for k, v in REG.items() if k.startswith(f"{tag}-ens {kind} up=") and k.endswith("| weekly")}
        kb = max(cand, key=lambda k: (cand[k]["obj"], cand[k]["calmar"]))
        return cand[kb]["sig"][2], cand[kb]["sig"][3]

    for tag, bk in (("G1", G1BK), ("G2", BASKET)):
        for kind, wtd in (("EQ", False), ("WT", True)):
            up, dn = best_updn(tag, kind)
            sg = fam_sig(bk, up, dn, weighted=wtd)
            ev("F8 combos", sg, ("tranche", "weekly"), 2, "best ensemble, 5 weekday tranches")
            ev("F8 combos", sg, ("sample", "daily"), 2, "best ensemble, decided daily")
            ev("F8 combos", sg, ("drift", "dow:4", 0.0, 0.25, 1.0), 3, "best ensemble, Fridays, 25% relative band")
    for kind, wtd in (("EQ", False), ("WT", True)):
        up, dn = best_updn("G1", kind)
        sg = famblend_sig(up, dn, wtd)
        ev("F8 combos", sg, WEEKLY, 2, "50/50 TQQQ-ensemble + basket-ensemble (same up/dn), Fridays")
        ev("F8 combos", sg, ("tranche", "weekly"), 2, "50/50 TQQQ-ensemble + basket-ensemble, 5 weekday tranches")


def famblend_sig(up, dn, weighted, wa=0.5):
    return ("blend", (fam_sig(G1BK, up, dn, weighted=weighted), fam_sig(BASKET, up, dn, weighted=weighted)),
            (wa, round(1 - wa, 4)))


# ============================================================================ robustness check (design only)
def siblings(sig, mech):
    """Configurations that differ only by an arbitrary calendar phase or by one adjacent grid step."""
    out = []
    # calendar phase
    if mech[0] == "sample":
        mk = mech[1]
        if mk.startswith("dow:"):
            out += [(sig, ("sample", f"dow:{d}")) for d in range(5) if f"dow:{d}" != mk]
        elif mk.startswith("biweekly:"):
            out.append((sig, ("sample", f"biweekly:{1 - int(mk[9:])}")))
        elif mk == "days:1,4":
            out += [(sig, ("sample", "days:0,3")), (sig, ("sample", "days:2,4"))]
        elif mk == "monthly":
            out.append((sig, ("sample", "midmonth")))
    if mech[0] == "drift":
        _, mk, ba, br, kk = mech
        if mk.startswith("dow:"):
            out += [(sig, ("drift", f"dow:{d}", ba, br, kk)) for d in range(5) if f"dow:{d}" != mk]
        for grid, pos in (((0.01, 0.02, 0.05, 0.10, 0.20, 0.30), 2), ((0.05, 0.10, 0.25, 0.50, 0.75), 3),
                          ((0.25, 0.50, 0.75, 1.0), 4)):
            val = mech[pos]
            if (pos == 4 and (ba or br or val == 1.0)) or (pos != 4 and not val) or val not in grid:
                continue
            i = grid.index(val)
            for j in (i - 1, i + 1):
                if 0 <= j < len(grid):
                    mm = list(mech)
                    mm[pos] = grid[j]
                    out.append((sig, tuple(mm)))
    # adjacent parameter step in the signal
    def sig_neighbours(s):
        res = []
        if s[0] == "fam" and s not in (SIG_G1, SIG_G2T):
            _, bk, up, dn, looks, smas, wt, tr = s
            steps = [(0.05, 0), (-0.05, 0)] + ([(0, 0.05), (0, -0.05)] if tr else [])
            for du, dd in steps:
                u2, d2 = round(up + du, 4), round((up + du) if not tr else dn + dd, 4)
                if u2 > 0 and d2 > 0 and (not tr or d2 <= u2):
                    res.append(("fam", bk, u2, d2, looks, smas, wt, tr))
        if s[0] == "blend":
            parts, ws = s[1], s[2]
            if all(p[0] == "fam" and p not in (SIG_G1, SIG_G2T) for p in parts):    # shared up/dn ensembles
                for n0 in sig_neighbours(parts[0]):
                    res.append(("blend", (n0, ("fam", parts[1][1]) + n0[2:]), ws))
            elif len(parts) == 2:                                                   # blend weight +-25 points
                for dw in (0.25, -0.25):
                    w0 = round(ws[0] + dw, 4)
                    if 0 < w0 < 1:
                        res.append(("blend", parts, (w0, round(1 - w0, 4))))
        return res
    out += [(s2, mech) for s2 in sig_neighbours(sig)]
    return out


def robust_score(name):
    """Worst design Calmar over the config and its siblings (siblings must also meet the CAGR/Sortino
    constraints, else -inf)."""
    row = REG[name]
    sibs = siblings(row["sig"], row["mech"])
    worst, detail = row["calmar"], []
    for s, m in sibs:
        nm = cfg_name(s, m)
        rr = evaluate(nm, "F9 robustness siblings" if nm not in REG else REG[nm]["family"], s, m,
                      row["nparams"], "sibling for robustness check")
        detail.append((nm, rr["calmar"], rr["obj"]))
        worst = min(worst, rr["obj"] if np.isfinite(rr["obj"]) else -np.inf)
    return worst, detail


ROBUST_MIN = None   # set to G1 baseline design Calmar


def select_finalists(verbose=True):
    """Design-only rule: walk down the ranking by design objective; accept a config if (i) its family is not
    already represented and (ii) its robust score (worst objective over itself and its phase / adjacent-step
    siblings) is >= the G1 baseline's design Calmar. Stop at 3."""
    global ROBUST_MIN
    ROBUST_MIN = g.design(g.run(g.g1()))["calmar"]
    base_names = [k for k in REG if REG[k]["family"] != "F9 robustness siblings"]
    ranked = sorted([k for k in base_names if np.isfinite(REG[k]["obj"])],
                    key=lambda k: (REG[k]["obj"], REG[k]["calmar"]), reverse=True)
    chosen, fams, log = [], set(), []
    for k in ranked:
        if REG[k]["family"] in fams:
            continue
        rs, det = robust_score(k)
        ok = rs >= ROBUST_MIN
        log.append((k, REG[k]["obj"], rs, ok, det))
        if verbose:
            print(f"  check {k}: obj {REG[k]['obj']:.3f} robust {rs:.3f} -> {'ACCEPT' if ok else 'reject'}")
            for d in det:
                print(f"      sibling {d[0]}: calmar {d[1]:.3f} obj {d[2]:.3f}")
        if ok:
            chosen.append(k)
            fams.add(REG[k]["family"])
        if len(chosen) == 3:
            break
    return chosen, log


def diagnostics():
    """Day-of-week sensitivity of the two baselines (design only; counted as configurations)."""
    for sg in (SIG_G1, SIG_G2T):
        for d in range(5):
            evaluate(cfg_name(sg, ("sample", f"dow:{d}")), "F9 robustness siblings", sg, ("sample", f"dow:{d}"),
                     1 if sg == SIG_G1 else 3, "weekday sibling")


# ============================================================================ finalists (importable)
# Filled in from the design-only selection; report() asserts they reproduce the selected configs exactly.
def finalist_1() -> pd.DataFrame:
    """Rule: 50% "G1 ensemble" + 50% "G2 basket ensemble", both with the same trend-switched vol targets, traded
    in 5 staggered weekday tranches.
    * For each 3x ETF a (TQQQ for the G1 half; TQQQ, TECL, SOXL, UPRO for the basket half) and each of the 12
    members (vol lookback n in 10/20/40/60 days x SMA length m in 100/150/200 days on its index QQQ/XLK/SMH/SPY):
    member weight = min(1, T / annualised n-day vol of a), with T = 35% if index close > its m-day SMA else 25%.
    * Sleeve weight = triangular-weighted average of the 12 members (lookback weights 1:2:2:1, SMA weights 1:2:1).
    * Daily target = 0.5 x TQQQ sleeve + 0.5 x (1/4 of each basket sleeve). So TQQQ gets 0.5 + 0.125 of its sleeve
    weight, TECL/SOXL/UPRO 0.125 each. Rest in BIL. Max 100% invested.
    * Execution: 5 sub-portfolios of 20% each; sub-portfolio d re-sets to the target decided at the close of weekday
    d (Mon..Fri) and holds it for a week; the account holds the average (so ~1/5 of the book is re-set each day).
    Orders are placed at the next close (g2_lab.run's one-day delay).
    Tunables: up target 35%, down target 25% (2). Fixed design choices: member grid and its weights, 50/50 blend,
    5 weekday tranches."""
    a = fam(G1BK, 0.35, 0.25, weighted=True)
    b = fam(BASKET, 0.35, 0.25, weighted=True)
    return tranches(blend_frames([a, b], [0.5, 0.5]), "weekly")


def finalist_2() -> pd.DataFrame:
    """Rule: G1 unchanged (TQQQ weight = min(1, 30% / 20-day annualised vol of TQQQ), rest BIL) but decided at
    EVERY close instead of only on Fridays; order at the next close (g2_lab.run's one-day delay).
    Tunables: vol target 30% (inherited from G1, not re-tuned), decision frequency = daily (1 mechanics choice)."""
    return sample(pd.DataFrame({"TQQQ": (0.30 / g.vol("TQQQ", 20)).clip(upper=1).fillna(0.0)}), mask("daily"))


def finalist_3() -> pd.DataFrame:
    """Rule: G1 unchanged (TQQQ weight = min(1, 30% / 20-day annualised vol of TQQQ), rest BIL) traded as 10
    staggered bi-weekly tranches: sub-portfolio (p, d) for week parity p in {0,1} and weekday d in Mon..Fri re-sets
    to the target decided at the close of weekday d of weeks with parity p and holds it for two weeks; the account
    holds the average of the 10 (about 1/10 of the book re-set each day). Orders at the next close.
    Tunables: vol target 30% (inherited from G1, not re-tuned), holding period = 2 weeks (1 mechanics choice)."""
    return tranches(pd.DataFrame({"TQQQ": (0.30 / g.vol("TQQQ", 20)).clip(upper=1).fillna(0.0)}), "biweekly")


FINALISTS: dict = {
    "blend 0.50 G1-ens WT up=0.35 dn=0.25 + 0.50 G2-ens WT up=0.35 dn=0.25 | tranches-weekly": finalist_1,
    "G1 | daily": finalist_2,
    "G1 | tranches-biweekly": finalist_3,
}


# ============================================================================ reporting
def table_df():
    df = pd.DataFrame({k: {kk: vv for kk, vv in v.items() if kk not in ("sig", "mech")} for k, v in REG.items()}).T
    for col in ("obj", "cagr", "max_dd", "sharpe", "sortino", "calmar", "pf_weekly", "vol", "turnover",
                "worst_year", "best_year"):
        df[col] = df[col].astype(float)
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--design-only", action="store_true")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
    search()
    n_search = len(REG)
    print(f"search configs: {n_search}")
    fin, log = select_finalists()
    diagnostics()
    df = table_df()
    df.sort_values(["obj", "calmar"], ascending=False).to_csv(OUT_CSV)
    print(f"configs evaluated on design (incl. robustness siblings): {len(df)}")
    print("FINALISTS (design-only selection):", fin)
    if a.design_only:
        return
    report(df, n_search, fin, log)


def disp(name):
    return name.replace(" | ", " @ ")


def fmt(s):
    return (f"{s['cagr']:.1%} | {s['max_dd']:.1%} | {s['sharpe']:.2f} | {s['sortino']:.2f} | {s['calmar']:.2f} | "
            f"{s['pf_weekly']:.2f}")


def report(df, n_search, fin, log):
    assert list(FINALISTS) == fin, f"hard-coded finalists {list(FINALISTS)} != selected {fin}"
    for k, fn in FINALISTS.items():
        dd = g.design(g.run(fn()))
        assert abs(dd["calmar"] - df.loc[k, "calmar"]) < 1e-9, (k, dd["calmar"], df.loc[k, "calmar"])
    n_cfg = len(df)
    b1, b2 = g.run(g.g1()), g.run(g.g2_turbo())
    L = []
    P = L.append
    P("# Ensembles, parameter robustness and rebalancing mechanics (G1 / G2 Turbo)\n")
    P("Generated by `python -m research_loop.agents.ensembles` (data to 2026-12-04). INR returns, 0.15% cost per unit "
      "turnover unless stated, no margin, max 100% invested, one-day execution delay (g2_lab.run). Script: "
      "`research_loop/agents/ensembles.py`; every design result: `reports/tqqq/agents/ensembles_design.csv`.\n")
    P(f"**Configurations evaluated on design (2010-03-12..2022-12-31): {n_cfg}** ({n_search} in the main search + "
      f"{n_cfg - n_search} phase/adjacent-step siblings for the robustness check). Objective = design Calmar subject "
      f"to design CAGR >= 25% and design Sortino >= G1's ({g.baseline_design()['sortino']:.3f}).\n")
    P(SELECTION_NOTE)
    P("## Families tested\n")
    for fm, grp in df.groupby("family"):
        P(f"- {fm}: {len(grp)} configs ({int(np.isfinite(grp.obj).sum())} meet the CAGR/Sortino constraints)")
    P("\nFixed ensemble grids (design choices, not tuned): vol lookbacks 10/20/40/60 days x SMA lengths 100/150/200 "
      "days on the sleeve's index (12 members). EQ = equal weights; WT = triangular weights (lookbacks 1:2:2:1, SMAs "
      "1:2:1). Each member's sleeve weight is min(1, target/vol); the ensemble weight is the weighted average. "
      "Tunables of an ensemble rule: up-trend target and down-trend target (2). TF2 = half QLD when QQQ > 200d SMA + "
      "half SSO when SPY > 200d SMA; VT2 = half QLD + half SSO each at min(1, 30%/20d vol).\n")

    P("## Top 10 design results (main search, ranked by objective)\n")
    P("Names read `signal @ mechanics`.\n")
    P("| Config | Family | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | Turnover/yr | Objective |")
    P("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for nm, r in (("Baseline G1 (TQQQ 30%, Fri)", b1), ("Baseline G2 Turbo (Fri)", b2)):
        o = g.objective(r)
        P(f"| {nm} | baseline | {fmt(g.design(r))} | {ann_turnover(r):.1f} | {o:.3f} |")
    main_df = df[df.family != "F9 robustness siblings"]
    for k, s in main_df.sort_values(["obj", "calmar"], ascending=False).head(10).iterrows():
        P(f"| {disp(k)} | {s['family']} | {fmt(s)} | {s['turnover']:.1f} | {s['obj']:.3f} |")

    P("\n## Robustness check of the leading candidates (design only)\n")
    P("Walked down the ranking; robust score = worst objective over the config and its siblings (other calendar "
      f"phase / weekday, adjacent band or k, adjacent target +-5 points or blend weight +-25 points). Accept if >= "
      f"G1's design Calmar ({ROBUST_MIN:.3f}) and family not yet represented.\n")
    P("| Candidate | Objective | Robust score | Decision | Siblings (Calmar / objective) |")
    P("|---|---:|---:|---|---|")
    for k, o, rs, ok, det in log:
        sib = "; ".join(f"{d[0].split(' | ')[-1] if d[0].split(' | ')[0] == k.split(' | ')[0] else d[0]}: "
                        f"{d[1]:.2f}/{d[2]:.2f}" for d in det) or "none (no arbitrary phase/step)"
        P(f"| {disp(k)} | {o:.3f} | {rs:.3f} | {'ACCEPT' if ok else 'reject'} | "
          f"{disp(sib).replace('-inf', 'infeasible')} |")

    P("\n## Day-of-week timing luck (design, G1 and G2 Turbo decided on one weekday)\n")
    P("| Rule | Mon | Tue | Wed | Thu | Fri | 5 tranches | daily |")
    P("|---|---:|---:|---:|---:|---:|---:|---:|")
    for nm, sg in (("G1", SIG_G1), ("G2T", SIG_G2T)):
        vals = []
        for d in range(5):
            vals.append(evaluate(cfg_name(sg, ("sample", f"dow:{d}")), "F9 robustness siblings", sg,
                                 ("sample", f"dow:{d}"), 1, "weekday sibling")["calmar"])
        vals.append(REG[cfg_name(sg, ("tranche", "weekly"))]["calmar"])
        vals.append(REG[cfg_name(sg, ("sample", "daily"))]["calmar"])
        P(f"| {nm} Calmar | " + " | ".join(f"{v:.2f}" for v in vals) + " |")
    assert len(REG) == n_cfg, "timing-luck table must not add unreported configs"

    P("\n## Parameter robustness: single parameter set vs ensemble (design, same 16 up/down pairs, Fridays)\n")
    P("| Basket | Variant | median Calmar | min | max | median CAGR | median Max DD | median Sortino | # feasible |")
    P("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for tag in ("G1", "G2"):
        for kind, pref in (("single 20d/150d", f"{tag}-single "), ("ensemble EQ", f"{tag}-ens EQ up"),
                           ("ensemble WT", f"{tag}-ens WT up")):
            sub = main_df[[i.startswith(pref) and i.endswith("| weekly") for i in main_df.index]]
            P(f"| {tag} | {kind} | {sub.calmar.median():.2f} | {sub.calmar.min():.2f} | {sub.calmar.max():.2f} | "
              f"{sub.cagr.median():.1%} | {sub.max_dd.median():.1%} | {sub.sortino.median():.2f} | "
              f"{int(np.isfinite(sub.obj).sum())} |")

    P("\n## Rebalancing mechanics (design)\n")
    P("| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | Turnover/yr |")
    P("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k, s in main_df[main_df.family.isin(["F1 frequency", "F2 tranches", "F3 bands (drift)",
                                             "F4 partial (drift)"])].iterrows():
        P(f"| {disp(k)} | {fmt(s)} | {s['turnover']:.1f} |")

    P("\n## Strategy ensembles (design)\n")
    P("| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |")
    P("|---|---:|---:|---:|---:|---:|---:|")
    for k, s in main_df[main_df.family == "F7 strategy-ensembles"].sort_values("calmar", ascending=False).iterrows():
        P(f"| {disp(k)} | {fmt(s)} |")

    P("\n## Cost robustness (design period; reported only, not used for selection)\n")
    P("| Rule | Calmar @0.10% | @0.15% | @0.30% | CAGR @0.10% | @0.15% | @0.30% | Turnover/yr |")
    P("|---|---:|---:|---:|---:|---:|---:|---:|")
    rules = [("G1", g.g1()), ("G2 Turbo", g.g2_turbo())] + [(f"finalist_{i + 1}", fn())
                                                             for i, fn in enumerate(FINALISTS.values())]
    for nm, W in rules:
        ss = [g.design(g.run(W, cst)) for cst in (0.0010, 0.0015, 0.0030)]
        P(f"| {nm} | " + " | ".join(f"{s['calmar']:.2f}" for s in ss) + " | "
          + " | ".join(f"{s['cagr']:.1%}" for s in ss) + f" | {ann_turnover(g.run(W)):.1f} |")

    P("\n## Practical frictions (design period; reported only, not used for selection)\n")
    P("g2_lab charges a proportional 0.15%. Two frictions it ignores: (1) run() holds a constant mix between "
      "decisions, i.e. drift is re-balanced for free; the drift engine charges for it. (2) IBKR minimum commissions "
      "(about USD 0.35/order tiered, USD 1 fixed) on a ~USD 600 account. Orders/yr counts (day, ETF) pairs with a "
      "weight change (BIL legs excluded: cash can stay as cash).\n")
    P("| Rule | Calmar run() | Calmar drift engine | CAGR drift engine | Orders/yr | Min-fee drag/yr @USD0.35 | @USD1 |")
    P("|---|---:|---:|---:|---:|---:|---:|")
    for nm, W in rules:
        cal = g.design(g.run(W))["calmar"]
        Wn = W.reindex(idx()).fillna(0.0).drop(columns=["BIL"], errors="ignore")
        rd = g.design(run_drift(Wn, Wn.diff().abs().sum(axis=1) > 1e-9))
        ch = (Wn.diff().abs() > 1e-6)[g.DESIGN[0]:g.DESIGN[1]]
        opy = ch.values.sum() / (len(ch) / 252)
        P(f"| {nm} | {cal:.2f} | {rd['calmar']:.2f} | {rd['cagr']:.1%} | {opy:.0f} | {opy * 0.35 / 600:.1%} | "
          f"{opy * 1.0 / 600:.1%} |")
    P("\n(Drift engine here = holdings drift with returns and are traded back to the rule's target only on days when "
      "the target changes: Fridays for weekly rules, every day for daily/tranche rules. Min-fee drag is for a USD 600 "
      "account; it shrinks as the account grows.)\n")

    P("\n## Finalists (exact rules)\n")
    for i, (k, fn) in enumerate(FINALISTS.items()):
        P(f"### finalist_{i + 1}: `research_loop.agents.ensembles.finalist_{i + 1}()`\n")
        P(f"Registry name `{disp(k)}` ({df.loc[k, 'family']}). Design: CAGR {df.loc[k, 'cagr']:.1%}, max DD "
          f"{df.loc[k, 'max_dd']:.1%}, Sortino {df.loc[k, 'sortino']:.2f}, Calmar {df.loc[k, 'calmar']:.2f}.\n")
        P("\n".join(line.strip() for line in (fn.__doc__ or "").strip().splitlines()) + "\n")

    P("## Holdout (holdout() called once per finalist; baselines for reference)\n")
    hold = {"G1 baseline": g.holdout(b1), "G2 Turbo baseline": g.holdout(b2)}
    for i, fn in enumerate(FINALISTS.values()):
        hold[f"finalist_{i + 1}"] = g.holdout(g.run(fn()))
    for per, lab in (("validation_2023_25", "Validation 2023-2025"), ("lockbox_2026", "2026 (unseen, to 2026-12-04)"),
                     ("full", "Full 2010-03-12..2026-12-04")):
        P(f"### {lab}\n")
        P("| Rule | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |")
        P("|---|---:|---:|---:|---:|---:|---:|")
        for nm, h in hold.items():
            P(f"| {nm} | {fmt(h[per])} |")
        P("")
    with open("reports/tqqq/agents/ensembles_holdout.json", "w") as f:
        json.dump({k: {p: {m: float(x) for m, x in v.items()} for p, v in h.items()} for k, h in hold.items()},
                  f, indent=1)
    P(VERDICT)
    with open(OUT_MD, "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


SELECTION_NOTE = """**How finalists were chosen (design only, before any holdout call).** The plain rule "top 3 by design
objective from 3 different families" would have picked `G1 | biweekly` (0.840), `G1-ens flat tv=0.25 | weekly`
(0.833) and `G1 | daily band rel 0.50` (0.829). Inspecting design results showed each of these rests on an arbitrary
choice: bi-weekly on the other week-parity has Calmar 0.69 (fails the constraints); the 50% band's neighbours are
0.77 (25%) and 0.44 (75%); the 25% flat target sits on the CAGR constraint (26.1%) and its 20% neighbour fails it.
Because this agent's brief is parameter robustness, the selection rule was tightened on design data before any
holdout run: walk down the ranking and accept a config only if its worst objective over its phase / weekday /
adjacent-step siblings is >= G1's design Calmar (0.771), one per family, max 3. This added the sibling evaluations
to the count. holdout() was then called exactly once per finalist and nothing was changed afterwards.
"""
VERDICT = """## Verdict

**No finalist beats the baselines out of sample. Keep G1 (or G2 Turbo) as they are, decided weekly; do not adopt
any rule from this study.**

1. *The design gains were the size of timing luck.* The best design configs improved G1's Calmar from 0.77 to
0.81-0.84. Simply moving G1's decision day changes its design Calmar from 0.75 (Wed) to 0.85 (Tue), and bi-weekly
G1 goes from 0.84 to 0.69 when you switch week parity. An improvement of +0.04 to +0.06 is inside that range.
2. *Holdout confirms it.* All three finalists fell behind G1 in validation 2023-25 (Calmar 1.48 / 1.48 / 1.59
vs 1.69; CAGR 48-51% vs 52%) and in 2026 (CAGR 8-10% vs 13%; G2 Turbo +30.5% was best in 2026). Over the full
period they come out level with G1 (Calmar 0.87-0.88 vs 0.86; CAGR 31.0-31.7% vs 31.1%): no edge, no harm. In
2023-26 Friday happened to be a good decision day, which is the reverse of 2010-22. That is what timing luck means.
3. *Parameter ensembles did not help.* On the same 16 up/down pairs, the 12-member ensembles (4 vol lookbacks x
3 SMAs) have the same median design Calmar as the single 20d/150d rule (G1 0.69 vs 0.69; G2 0.72-0.73 vs 0.74) and
a similar spread. G1/G2 are already insensitive to lookback and SMA length, so ensembling adds no protection. What
matters is the *level* of the vol target, and that is a leverage choice, not robustness.
4. *Strategy ensembles dilute rather than diversify.* All the candidate rules are long US large-cap/tech beta. G1+G2
blends land between the two (design Calmar 0.79-0.80, Sortino just under the G1 bar). Adding a 2x trend follower
(TF2) or a 2x vol target (VT2) cuts CAGR toward or below 25% and does not improve Calmar.
5. *Rebalancing mechanics.* Daily, twice-weekly or tranche decisions raise design Calmar by about 0.03 and turn
over more; out of sample that gain did not hold up. Wide no-trade bands (>=5% absolute, >=25% relative) and slow
partial adjustment (k=0.25 weekly) make drawdowns deeper because de-risking lags vol spikes (G1 weekly k=0.25:
max DD -44.8%; G2T band abs 0.20: -50.8% to -59.8%). Small bands (about 2% absolute) cost nothing and save a little
turnover. The live 3-point band in turbo_signal.py fits this.
6. *Costs.* At 0.30% per unit of turnover, G1 daily (10.6 turnover/yr) loses 2 points of CAGR versus 1.4 for weekly
G1. The bigger practical problem is minimum commissions: on a ~USD 600 account, tranche and daily rules mean 200-900
small orders a year (finalist_1: about 920). At IBKR minimums that costs 13-54% a year at USD 0.35/order, against
about 2.6% for weekly G1. Tranching is not practical at this account size.

What is worth keeping: (a) treat any proposed G1/G2 "improvement" below about 0.05 design Calmar as noise. That is
the day-of-week spread found here. (b) Weekly decisions with a small (~2-3%) band are the right mechanics for a
Rs 50,000 account. (c) The drift-aware engine (`run_drift`) and the sibling/phase robustness check in this script
are reusable for vetting other agents' candidates.
"""

if __name__ == "__main__":
    sys.exit(main())
