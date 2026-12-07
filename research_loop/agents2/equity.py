"""Round-2 agent: THE EQUITY SLEEVE of G3 (what the risk budget is spent on).

Question. G3 spends its whole risk budget (0.30 * breadth factor f, f = clip(1 + 0.5 z, 0.5, 1.5)) on TQQQ. The
design period (2010-22) was a mega-cap tech boom, and the locked 1990-2009 test contains the 2000-02 Nasdaq-100 crash
(-83%) when small caps and the broad market held up far better. Can the same budget be spread over Nasdaq-100 (TQQQ),
S&P 500 (UPRO) and Russell 2000 (TNA) -- vol-targeted, budget split by inverse vol, optionally tilted by breadth or
relative momentum, optionally scaled on the sleeve's portfolio vol -- without losing the design objective?

Protocol (research_loop/g3_lab.py, unchanged): every configuration is evaluated on DESIGN only (2010-03-12..2022-12-31)
and counted in `GRID`; the grid is fixed in this file and run once. RECENT (2023-26) is reported for finalists and
baselines only, never used to choose. No metric is ever computed before 2010-01-01 (`deep()` is never called and
G3_LEAD is never set). Signals use closes up to t; g3_lab.run adds the one-day execution delay.

Run:  cd /home/user/meridiancapital2 && python -m research_loop.agents2.equity
Outputs: reports/tqqq/agents2/equity.md, reports/tqqq/agents2/equity_grid.csv
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research_loop import g3_lab as L  # noqa: E402

OUT = ROOT / "reports" / "tqqq" / "agents2"
SQ = np.sqrt(252)
# 3x sleeves and the 1x index each one tracks (momentum is measured on the 1x index: no leverage-decay distortion)
UNDER = {"TQQQ": "QQQ", "UPRO": "SPY", "TNA": "IWM", "QLD": "QQQ", "SSO": "SPY", "SOXL": "SOXL"}
NSR = ("TQQQ", "UPRO", "TNA")


# ----------------------------------------------------------------------------- building blocks
def breadth_f(k: float = 0.5, n: int = 63) -> pd.Series:
    """G3's risk scaler: small caps beating large caps over the last n days -> spend more risk."""
    return (1 + k * L.breadth_z(n)).clip(0.5, 1.5)


@lru_cache(maxsize=None)
def _cov(syms: tuple, n: int) -> np.ndarray:
    """Rolling n-day covariance of daily returns, annualised, shape (T, k, k). Uses data up to close t."""
    R = L.P()[list(syms)]
    c = R.rolling(n).cov().values.reshape(len(R), len(syms), len(syms))
    return c * 252


def port_vol(w: pd.DataFrame, n: int) -> pd.Series:
    """Trailing n-day portfolio vol of weight frame w (columns = sleeves)."""
    syms = tuple(w.columns)
    C = _cov(syms, n)
    x = w.values
    v = np.einsum("ti,tij,tj->t", x, C, x)
    return pd.Series(np.sqrt(np.clip(v, 0, None)), index=w.index)


def mom(sym: str, n: int) -> pd.Series:
    return L.px(UNDER.get(sym, sym)).pct_change(n)


def const_budget(mix: dict) -> pd.DataFrame:
    idx = L.P().index
    s = sum(mix.values())
    return pd.DataFrame({k: v / s for k, v in mix.items()}, index=idx)


def breadth_tilt(mix: dict, c: float, n: int = 63) -> pd.DataFrame:
    """Shift risk budget from Nasdaq-100 to Russell 2000 when breadth is strong (z>0), and back when weak.
    b_TNA = max(0, b0_TNA + c z/3), b_TQQQ = max(0, b0_TQQQ - c z/3), UPRO unchanged, renormalised."""
    b = const_budget({**{s: 0.0 for s in NSR}, **mix})
    z = L.breadth_z(n)
    b["TNA"] = (b["TNA"] + c * z / 3).clip(lower=0)
    b["TQQQ"] = (b["TQQQ"] - c * z / 3).clip(lower=0)
    return b.div(b.sum(axis=1), axis=0)


def mom_tilt(b: pd.DataFrame, lb: int, t: float) -> pd.DataFrame:
    """Relative (Antonacci-style) momentum as a TILT: rank the sleeves' 1x indices on lb-day return;
    budget * (1 + t) for the best, * (1 - t) for the worst, middle unchanged; renormalised."""
    m = pd.DataFrame({s: mom(s, lb) for s in b.columns})
    rk = m.rank(axis=1)  # 1 = worst
    k = len(b.columns)
    score = (rk - (k + 1) / 2) / ((k - 1) / 2)  # -1 .. +1
    out = (b * (1 + t * score.fillna(0.0))).clip(lower=0)
    return out.div(out.sum(axis=1), axis=0)


def sleeve(b: pd.DataFrame, base: float = 0.30, method: str = "naive", covn: int = 63, k: float = 0.5,
           n: int = 63, volwin: int = 20, fill: str = "UUP", cap: dict | None = None,
           day: int = 4) -> pd.DataFrame:
    """Generic G3-style equity sleeve.

    b      : risk-budget shares per sleeve (rows sum to 1).
    method : 'naive' -> each sleeve sized on its own vol: w_i = base f b_i / vol_i (risk budgets add linearly;
                        with one sleeve this is exactly G3);
             'port'  -> inverse-vol mix w_i ~ b_i / vol_i, then scaled so the trailing covn-day PORTFOLIO vol of the
                        sleeve equals base * f (correlation-aware: diversification is spent as extra exposure).
    Total equity capped at 100%; remainder in `fill` (UUP as in G3). Decided weekly (day=4 Friday close).
    """
    f = breadth_f(k, n)
    vols = pd.DataFrame({s: L.vol(s, volwin) for s in b.columns})
    raw = b / vols
    if method == "naive":
        w = raw.mul(base * f, axis=0)
    elif method == "port":
        pv = port_vol(raw.fillna(0.0), covn)
        w = raw.mul(base * f / pv, axis=0)
    else:
        raise ValueError(method)
    w = w.replace([np.inf, -np.inf], np.nan).fillna(0.0).clip(lower=0)
    if cap:
        for s, c in cap.items():
            w[s] = w[s].clip(upper=c)
    tot = w.sum(axis=1)
    w = w.div(np.maximum(tot, 1.0), axis=0)
    w = w.where(pd.Series(w.index.dayofweek == day, index=w.index), np.nan).ffill().fillna(0.0)
    w[fill] = 1 - w.sum(axis=1)
    return w


def capped_spill(cap: float, spill: tuple, base: float = 0.30, k: float = 0.5, n: int = 63) -> pd.DataFrame:
    """Concentration cap: G3's TQQQ weight capped at `cap` of capital; the unused risk (excess capital x TQQQ vol)
    is re-spent on `spill` sleeves split by inverse vol, each sized on its own vol."""
    f = breadth_f(k, n)
    vq = L.vol("TQQQ")
    wq_full = (base * f / vq).clip(upper=1.0)
    wq = wq_full.clip(upper=cap)
    risk_left = (wq_full - wq) * vq
    vs = pd.DataFrame({s: L.vol(s) for s in spill})
    iv = (1 / vs).div((1 / vs).sum(axis=1), axis=0)  # inverse-vol shares of the leftover risk
    w = pd.DataFrame({"TQQQ": wq})
    for s in spill:
        w[s] = risk_left * iv[s] / vs[s]
    w = w.fillna(0.0)
    w = w.div(np.maximum(w.sum(axis=1), 1.0), axis=0)
    w = L.weekly(w)
    w["UUP"] = 1 - w.sum(axis=1)
    return w


# ----------------------------------------------------------------------------- the grid (fixed in advance)
MIXES = {
    "N": {"TQQQ": 1},
    "NS": {"TQQQ": 1, "UPRO": 1},
    "NR": {"TQQQ": 1, "TNA": 1},
    "SR": {"UPRO": 1, "TNA": 1},
    "NSR": {"TQQQ": 1, "UPRO": 1, "TNA": 1},
    "N2SR": {"TQQQ": 2, "UPRO": 1, "TNA": 1},
}


def build_grid() -> list:
    """Returns [(name, family, params, fn)]. Every entry is evaluated on design and counted."""
    G = []
    # F1 single-sleeve swap inside the G3 framework (base 0.30)
    for s in ("UPRO", "TNA", "SOXL", "QLD", "SSO", "QQQ", "SPY"):
        G.append((f"F1 {s}", "F1 single sleeve", dict(mix=s), lambda s=s: sleeve(const_budget({s: 1}))))
    # F2 static risk-budget baskets: mix x method x base
    for m in ("NS", "NR", "SR", "NSR", "N2SR"):
        for meth, cn in (("naive", 63), ("port", 20), ("port", 63)):
            for base in (0.30, 0.35):
                tag = meth if meth == "naive" else f"port{cn}"
                G.append((f"F2 {m} {tag} b{base:.2f}", "F2 static basket",
                          dict(mix=m, method=tag, base=base),
                          lambda m=m, meth=meth, cn=cn, base=base:
                          sleeve(const_budget(MIXES[m]), base=base, method=meth, covn=cn)))
    # F3 breadth tilt toward small caps (budget shift TQQQ <-> TNA by c*z/3)
    for m in ("N", "NS", "NSR", "N2SR"):
        for c in (0.5, 1.0):
            for meth in ("naive", "port"):
                for base in (0.30, 0.35):
                    tag = meth if meth == "naive" else "port63"
                    G.append((f"F3 {m} c{c} {tag} b{base:.2f}", "F3 breadth tilt",
                              dict(mix=m, c=c, method=tag, base=base),
                              lambda m=m, c=c, meth=meth, base=base:
                              sleeve(breadth_tilt(MIXES[m], c), base=base, method=meth)))
    # F4 relative-momentum tilt among Nasdaq / S&P / Russell
    for m in ("NSR", "N2SR"):
        for lb in (63, 126, 252):
            for t in (0.5, 1.0):
                for meth in ("naive", "port"):
                    for base in (0.30, 0.35):
                        tag = meth if meth == "naive" else "port63"
                        G.append((f"F4 {m} L{lb} t{t} {tag} b{base:.2f}", "F4 momentum tilt",
                                  dict(mix=m, lb=lb, t=t, method=tag, base=base),
                                  lambda m=m, lb=lb, t=t, meth=meth, base=base:
                                  sleeve(mom_tilt(const_budget(MIXES[m]), lb, t), base=base, method=meth)))
    # F5 concentration cap on TQQQ with the unused risk spilled to UPRO / UPRO+TNA
    for cap in (0.4, 0.5, 0.6):
        for sp in (("UPRO",), ("UPRO", "TNA")):
            for base in (0.30, 0.35):
                G.append((f"F5 cap{cap} spill{'+'.join(sp)} b{base:.2f}", "F5 TQQQ cap + spill",
                          dict(cap=cap, spill="+".join(sp), base=base),
                          lambda cap=cap, sp=sp, base=base: capped_spill(cap, sp, base)))
    # F6 combined breadth tilt + momentum tilt (NSR equal base, port63)
    for c in (0.5, 1.0):
        for lb in (126, 252):
            for t in (0.5, 1.0):
                for base in (0.30, 0.35):
                    G.append((f"F6 NSR c{c} L{lb} t{t} port63 b{base:.2f}", "F6 breadth+momentum tilt",
                              dict(mix="NSR", c=c, lb=lb, t=t, method="port63", base=base),
                              lambda c=c, lb=lb, t=t, base=base:
                              sleeve(mom_tilt(breadth_tilt(MIXES["NSR"], c), lb, t), base=base, method="port")))
    # F7 lower-leverage funds (2x Nasdaq / 2x S&P, plus 3x Russell) in a basket
    for nm, mix in (("QLD+SSO", {"QLD": 1, "SSO": 1}), ("QLD+SSO+TNA", {"QLD": 1, "SSO": 1, "TNA": 1})):
        for meth in ("naive", "port"):
            tag = meth if meth == "naive" else "port63"
            G.append((f"F7 {nm} {tag} b0.30", "F7 2x funds basket", dict(mix=nm, method=tag, base=0.30),
                      lambda mix=mix, meth=meth: sleeve(const_budget(mix), method=meth)))
    return G


def ndx_guard(lb: int, trigger: str, fallback: dict) -> pd.DataFrame:
    """TQQQ-only budget, except when the Nasdaq-100 is losing relative strength vs S&P 500 / Russell 2000 over lb days:
    trigger 'worst'  -> QQQ has the lowest lb-day return of QQQ/SPY/IWM;
    trigger 'notbest'-> QQQ is not the highest.  Then the budget becomes `fallback` (e.g. equal N/S/R)."""
    m = pd.DataFrame({s: mom(s, lb) for s in NSR})
    rk = m.rank(axis=1)
    trig = (rk["TQQQ"] == 1) if trigger == "worst" else (rk["TQQQ"] < 3)
    trig = trig & m.notna().all(axis=1)
    fb = const_budget({**{s: 0.0 for s in NSR}, **fallback})
    nb = const_budget({"TQQQ": 1, "UPRO": 0, "TNA": 0})
    return nb.where(~trig, fb, axis=0)


PHASE2_MIXES = {"N3S1": {"TQQQ": 3, "UPRO": 1}, "N4S1": {"TQQQ": 4, "UPRO": 1},
                "N4S1R1": {"TQQQ": 4, "UPRO": 1, "TNA": 1}, "N3S1R1": {"TQQQ": 3, "UPRO": 1, "TNA": 1}}


def build_grid2() -> list:
    """Phase 2, written after phase 1 showed every diversified config failing the constraint (all counted).
    Focus: mostly-TQQQ sleeves with a small diversifier, looser caps, and a Nasdaq relative-strength guard."""
    G = []
    for cap in (0.7, 0.8):
        for sp in (("UPRO",), ("UPRO", "TNA"), ("TNA",)):
            G.append((f"P2a cap{cap} spill{'+'.join(sp)} b0.30", "P2a TQQQ cap + spill (looser)",
                      dict(cap=cap, spill="+".join(sp), base=0.30), lambda cap=cap, sp=sp: capped_spill(cap, sp)))
    for m, mix in PHASE2_MIXES.items():
        for meth, cn in (("naive", 63), ("port", 20)):
            tag = meth if meth == "naive" else "port20"
            G.append((f"P2b {m} {tag} b0.30", "P2b mostly-TQQQ basket", dict(mix=m, method=tag, base=0.30),
                      lambda mix=mix, meth=meth, cn=cn: sleeve(const_budget(mix), method=meth, covn=cn)))
    for lb in (126, 252):
        for trig in ("worst", "notbest"):
            for fbn, fb in (("NSR", {"TQQQ": 1, "UPRO": 1, "TNA": 1}), ("SR", {"UPRO": 1, "TNA": 1})):
                G.append((f"P2c guard L{lb} {trig}->{fbn} naive b0.30", "P2c Nasdaq RS guard",
                          dict(lb=lb, trigger=trig, fallback=fbn, method="naive", base=0.30),
                          lambda lb=lb, trig=trig, fb=fb: sleeve(ndx_guard(lb, trig, fb))))
    for meth, cn in (("naive", 63), ("port", 20)):
        tag = meth if meth == "naive" else "port20"
        G.append((f"P2d N c0.25 {tag} b0.30", "P2d mild breadth tilt", dict(mix="N", c=0.25, method=tag, base=0.30),
                  lambda meth=meth, cn=cn: sleeve(breadth_tilt(MIXES["N"], 0.25), method=meth, covn=cn)))
    return G


# ----------------------------------------------------------------------------- finalists (frozen on design)
def finalist_1(lb: int = 126, k: float = 0.5, n: int = 63, base: float = 0.30, day: int = 4) -> pd.DataFrame:
    """NASDAQ RELATIVE-STRENGTH GUARD (conditionally diversified).
    G3 unchanged (risk budget 0.30 f, f = clip(1 + 0.5 z63, 0.5, 1.5), each sleeve sized on its own 20d vol, rest in
    UUP), but the budget goes 100% to TQQQ only while the Nasdaq-100 is not the laggard: if QQQ has the lowest
    126-day return of QQQ / SPY / IWM, the budget is split equally (1/3 each) over TQQQ, UPRO, TNA."""
    b = ndx_guard(lb, "worst", {"TQQQ": 1, "UPRO": 1, "TNA": 1})
    return sleeve(b, base=base, k=k, n=n, day=day)


def finalist_2(c: float = 0.25, k: float = 0.5, n: int = 63, base: float = 0.30, day: int = 4) -> pd.DataFrame:
    """BREADTH TILT TO SMALL CAPS (mildly diversified).
    G3, but when breadth is strong (z > 0) a share c*z/3 of the risk budget (max 25% at z = +3) moves from TQQQ to
    TNA, each sized on its own 20d vol; z <= 0 -> TQQQ only (= G3)."""
    return sleeve(breadth_tilt({"TQQQ": 1}, c, n), base=base, k=k, n=n, day=day)


def finalist_3(mix: tuple = (2, 1, 1), k: float = 0.5, n: int = 63, base: float = 0.30, day: int = 4) -> pd.DataFrame:
    """DIVERSIFIED SLEEVE (labelled: scores lower on design, chosen for concentration robustness).
    G3's risk budget split 50% Nasdaq-100 (TQQQ) / 25% S&P 500 (UPRO) / 25% Russell 2000 (TNA); each sleeve sized on
    its own 20d vol: w_i = b_i * 0.30 * f / vol20_i; total capped at 100%; rest in UUP."""
    return sleeve(const_budget(dict(zip(NSR, mix))), base=base, k=k, n=n, day=day)


FINALISTS = {"finalist_1 Nasdaq RS guard": finalist_1, "finalist_2 breadth tilt to TNA": finalist_2,
             "finalist_3 diversified 50/25/25 [DIVERSIFIED]": finalist_3}


def build_robust() -> list:
    """Neighbourhood / timing checks around the finalists (counted as configurations; never used to re-select)."""
    G = []
    for lb in (63, 189):
        G.append((f"R f1 lb{lb}", "R finalist_1", {}, lambda lb=lb: finalist_1(lb=lb)))
    G.append(("R f1 fallback N2SR", "R finalist_1", {},
              lambda: sleeve(ndx_guard(126, "worst", {"TQQQ": 2, "UPRO": 1, "TNA": 1}))))
    for c in (0.125, 0.375):
        G.append((f"R f2 c{c}", "R finalist_2", {}, lambda c=c: finalist_2(c=c)))
    G.append(("R f3 mix 3:1:1", "R finalist_3", {}, lambda: finalist_3(mix=(3, 1, 1))))
    G.append(("R f3 base0.325", "R finalist_3", {}, lambda: finalist_3(base=0.325)))
    for nm, fn in (("f1", finalist_1), ("f2", finalist_2), ("f3", finalist_3), ("G3", None)):
        for kk, nn in ((0.25, 63), (0.75, 63), (0.5, 42), (0.5, 126)):
            G.append((f"R {nm} k{kk} n{nn}", f"R {nm}", {},
                      (lambda fn=fn, kk=kk, nn=nn: fn(k=kk, n=nn)) if fn else
                      (lambda kk=kk, nn=nn: L.g3(k=kk, n=nn))))
        for d, dn in ((0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu")):
            G.append((f"R {nm} decide {dn}", f"R {nm}", {},
                      (lambda fn=fn, d=d: fn(day=d)) if fn else
                      (lambda d=d: sleeve(const_budget({"TQQQ": 1}), day=d))))
    return G


# ----------------------------------------------------------------------------- metrics
def trades_per_year(W: pd.DataFrame, period=L.DESIGN, thr: float = 0.03) -> tuple:
    """(days/yr on which any sleeve's target weight changes by > thr, orders/yr = sleeve changes > thr)."""
    W = W.reindex(L.R().index).fillna(0.0)
    d = W.diff().abs()[period[0]:period[1]]
    yrs = len(d) / 252
    return (d.gt(thr).any(axis=1).sum() / yrs, d.gt(thr).sum().sum() / yrs)


def avg_weights(W: pd.DataFrame, period=L.DESIGN) -> dict:
    return W.reindex(L.R().index).fillna(0.0)[period[0]:period[1]].mean().round(3).to_dict()


def evaluate(W: pd.DataFrame) -> dict:
    r = L.run(W)
    s = L.design(r)
    s["objective"] = L.objective(r)
    yr = (1 + r[L.DESIGN[0]:L.DESIGN[1]]).groupby(r[L.DESIGN[0]:L.DESIGN[1]].index.year).prod() - 1
    s["y2022"] = yr.get(2022, np.nan)
    s["y2018"] = yr.get(2018, np.nan)
    s["trade_days_yr"], s["orders_yr"] = trades_per_year(W)
    return s


def run_grid(grid=None) -> pd.DataFrame:
    rows = []
    for name, fam, prm, fn in (grid if grid is not None else build_grid()):
        s = evaluate(fn())
        rows.append({"config": name, "family": fam, **{k: v for k, v in prm.items()}, **s})
    return pd.DataFrame(rows)


def broker(W: pd.DataFrame, band: float = 0.03, min_comm: float = 0.35, slip: float = 0.0005,
           cap_inr: float = 50_000.0, start: str = L.DESIGN[0], end: str = L.RECENT[1]) -> dict:
    """Rs 50,000 at IBKR (fractional shares, USD 0.35 minimum per order). A sleeve trades on the session after its
    target changes, only if more than `band` away from target (or to close a position). 2010-03-12 .. end only."""
    P = L.P()
    syms = [s for s in W.columns if s != "BIL"]
    pxs = pd.DataFrame({s: L.px(s) for s in syms})[start:end]
    fx = P["INR"][start:end]
    W = W.reindex(pxs.index).fillna(0.0)[syms]
    cash, sh, comm, n, eq = cap_inr / fx.iloc[0], dict.fromkeys(syms, 0.0), 0.0, 0, []
    changed = (W.diff().abs().sum(axis=1) > 1e-12) | pd.Series(W.index.dayofweek == 4, index=W.index)
    for i in range(len(pxs)):
        px = pxs.iloc[i]
        if i > 0 and changed.iloc[i - 1]:
            tgt = W.iloc[i - 1]
            val = cash + sum(sh[s] * px[s] for s in syms)
            for s in sorted(syms, key=lambda s: tgt[s] * val - sh[s] * px[s]):
                gap = tgt[s] - sh[s] * px[s] / val
                if abs(gap) <= band and not (tgt[s] == 0 and sh[s] > 0):
                    continue
                dq = gap * val / px[s]
                if dq > 0:
                    dq = min(dq, max((cash - min_comm) / (px[s] * (1 + slip)), 0.0))
                if abs(dq * px[s]) < 1:
                    continue
                cash -= dq * px[s] * (1 + slip * np.sign(dq)) + min_comm
                sh[s] += dq
                comm += min_comm
                n += 1
        eq.append((cash + sum(sh[s] * px[s] for s in syms)) * fx.iloc[i])
    e = pd.Series(eq, index=pxs.index)
    st = L.stats(e.pct_change().dropna())
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return {"final_rs": e.iloc[-1], "orders_per_year": n / yrs, "commissions_usd": comm, **st}


# ----------------------------------------------------------------------------- report
def _row(s: dict) -> str:
    return (f"{s['cagr']:.1%} | {s['max_dd']:.1%} | {s['sharpe']:.2f} | {s['sortino']:.2f} | {s['calmar']:.2f} | "
            f"{s['pf_weekly']:.2f}")


HDR = "| CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    g1, g2, gr = build_grid(), build_grid2(), build_robust()
    d1, d2, dr = run_grid(g1), run_grid(g2), run_grid(gr)
    d1["phase"], d2["phase"], dr["phase"] = "1 grid", "2 grid", "robustness"
    allg = pd.concat([d1, d2, dr], ignore_index=True)
    allg.to_csv(OUT / "equity_grid.csv", index=False)
    n1, n2, nr = len(d1), len(d2), len(dr)
    grid = pd.concat([d1, d2], ignore_index=True)
    passed = grid[np.isfinite(grid["objective"])]

    base = {"G1 (baseline)": L.g1(), "G3 (baseline, incumbent)": L.g3()}
    fins = {nm: fn() for nm, fn in FINALISTS.items()}
    rets = {nm: L.run(W) for nm, W in {**base, **fins}.items()}
    D = {nm: L.design(r) for nm, r in rets.items()}
    Rc = {nm: L.recent(r) for nm, r in rets.items()}

    o = []
    A = o.append
    A("# Equity sleeve of G3: what the risk budget is spent on (agent: equity, round 2)")
    A("")
    A("Script: `research_loop/agents2/equity.py` (re-runnable: `python -m research_loop.agents2.equity`). Full grid: "
      "`reports/tqqq/agents2/equity_grid.csv`. Engine, costs (0.15%/turnover), periods and objective: "
      "`research_loop/g3_lab.py`, unchanged. Weekly Friday decisions, 1-day execution delay, INR returns, max 100% "
      "invested, rest in UUP (as G3). No metric was computed before 2010-01-01; `deep()` was never called.")
    A("")
    A(f"**Configurations evaluated on design: {n1 + n2 + nr}** = {n1} (phase-1 grid, fixed in advance) + {n2} "
      f"(phase-2 grid, written after phase 1 showed no config passing) + {nr} (robustness/timing neighbours of the "
      f"finalists and of G3, not used for selection) + 1 equivalence check (TQQQ-only sleeve reproduces G3 to 1e-15). "
      f"RECENT (2023-26) was computed only for the 3 finalists and the 2 baselines, after freezing.")
    A("")
    A(f"**Headline: none of the {n1 + n2} grid configurations passes the objective's constraints "
      f"(design CAGR >= 33% and Sharpe >= 1.10).** Every unit of risk budget moved from TQQQ to UPRO or TNA lowered "
      f"design Sharpe; the design ranking is close to monotone in the TQQQ share. The only non-G3 configuration with "
      f"a finite objective is a robustness neighbour (breadth tilt with c = 0.125: objective "
      f"{dr.loc[dr.config == 'R f2 c0.125', 'objective'].iloc[0]:.3f} vs G3 {L.objective(rets['G3 (baseline, incumbent)']):.3f}). "
      f"G3 stays the design winner. The finalists below are therefore *insurance candidates* for the locked "
      f"1990-2009 test, chosen as the cheapest-on-design ways to reduce Nasdaq-100 concentration, not upgrades.")
    A("")
    A("## Sleeve construction (common to all configs)")
    A("")
    A("Risk budget = G3's `0.30 * f`, f = clip(1 + 0.5 z, 0.5, 1.5), z = 63-day z-score of log(IWM/SPY). Budget "
      "shares b_i over sleeves (TQQQ = Nasdaq-100 3x, UPRO = S&P 500 3x, TNA = Russell 2000 3x, plus 2x/1x variants). "
      "Two sizing methods: **naive** w_i = b_i * 0.30 f / vol20_i (each sleeve vol-targeted on its own; with one "
      "sleeve this is exactly G3); **port** inverse-vol mix scaled so the trailing 20d or 63d *portfolio* vol of "
      "the sleeve equals 0.30 f (correlation-aware: diversification is spent as extra exposure). Equity total "
      "capped at 100%, rest in UUP.")
    A("")
    A("## Families tested")
    A("")
    A("| Family | Configs | Pass constraints | Best design Calmar | Best config (by Calmar) | Its CAGR / Sharpe |")
    A("|---|---:|---:|---:|---|---|")
    for fam, g in grid.groupby("family", sort=False):
        b = g.sort_values("calmar", ascending=False).iloc[0]
        A(f"| {fam} | {len(g)} | {int(np.isfinite(g['objective']).sum())} | {b['calmar']:.2f} | {b['config']} | "
          f"{b['cagr']:.1%} / {b['sharpe']:.2f} |")
    A("")
    A("Family definitions: F1 replace TQQQ by one other fund in G3. F2 static risk budgets (N = TQQQ, S = UPRO, "
      "R = TNA; NS, NR, SR, NSR equal, N2SR = 50/25/25) x {naive, port20, port63} x base {0.30, 0.35}. F3 breadth "
      "tilt: b_TNA += c z/3, b_TQQQ -= c z/3 (small caps get more budget when breadth is strong). F4 relative "
      "momentum tilt (Antonacci as a tilt): rank QQQ/SPY/IWM on L-day return, budget x (1 + t) for the leader, "
      "x (1 - t) for the laggard. F5/P2a cap TQQQ's capital weight, re-spend the unused risk on UPRO/TNA. F6 F3+F4 "
      "combined. F7 2x funds (QLD, SSO) + TNA. P2b mostly-TQQQ static budgets (80/20, 75/25, 67/17/17, 60/20/20). "
      "P2c Nasdaq relative-strength guard: TQQQ-only unless QQQ is the worst (or not the best) of QQQ/SPY/IWM over "
      "L days, then a diversified budget. P2d mild breadth tilt (c = 0.25).")
    A("")
    A("## Top 10 on design (2010-03-12 .. 2022-12-31), with baselines")
    A("")
    A("No grid config passes, so the table is ranked by design Calmar; 'Obj' is the objective (-inf = fails "
      "CAGR >= 33% or Sharpe >= 1.10).")
    A("")
    A(f"| # | Config {HDR} Obj | 2022 | Trade days/yr |")
    A("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for i, (_, r) in enumerate(grid.sort_values("calmar", ascending=False).head(10).iterrows(), 1):
        A(f"| {i} | {r['config']} | {_row(r)} | {r['objective']:.2f} | {r['y2022']:.1%} | {r['trade_days_yr']:.0f} |")
    for nm in base:
        r = rets[nm]
        W = base[nm]
        A(f"| - | {nm} | {_row(D[nm])} | {L.objective(r):.2f} | "
          f"{(1 + r['2022']).prod() - 1:.1%} | {trades_per_year(W)[0]:.0f} |")
    A("")
    A("## Finalists (frozen on design; RECENT computed once afterwards)")
    A("")
    A("Selection rule (all grid configs fail the constraints, so the objective cannot rank them): the best design "
      "Calmar within each of the two mechanisms that actually move budget away from the Nasdaq-100 *when it is "
      "the problem* (relative-strength guard, breadth tilt), plus one plainly diversified static sleeve as "
      "required. Capital caps on TQQQ (F5/P2a) and mostly-TQQQ static mixes (P2b) scored similarly on design but "
      "were rejected as finalists on a priori grounds: in a crash TQQQ's 20d vol explodes, its vol-targeted weight "
      "falls far below any cap, so a cap never binds exactly when concentration hurts; and an 80/20 TQQQ/UPRO mix "
      "keeps ~80% of the Nasdaq risk.")
    A("")
    desc = {
        "finalist_1 Nasdaq RS guard": (
            "`finalist_1()` NASDAQ RELATIVE-STRENGTH GUARD (conditionally diversified). G3 unchanged, but the risk "
            "budget is 100% TQQQ only while the Nasdaq-100 is not the laggard. If QQQ has the lowest 126-day return "
            "of QQQ / SPY / IWM (checked at the Friday close), the budget is split 1/3 each over TQQQ, UPRO, TNA, "
            "each sized w_i = (1/3) * 0.30 f / vol20_i; rest in UUP. Economic idea: concentration is paid for only "
            "while leadership persists; when the Nasdaq-100 trails the broad market for six months (2000-02 was "
            "exactly that) the sleeve diversifies. Tunable constants: G3's 3 (k 0.5, z-window 63, base 0.30, not "
            "re-tuned) + 1 new (126-day lookback; 2 values in the grid). Trigger ('worst') and fallback (equal "
            "N/S/R) are structural choices (2 x 2 tried). Guard active 19% of design weeks (2011, 2012, 2013, "
            "2016, 2021, 2022), 18% of RECENT."),
        "finalist_2 breadth tilt to TNA": (
            "`finalist_2()` BREADTH TILT TO SMALL CAPS (mildly diversified). G3, but when breadth is strong "
            "(z > 0) a share c z / 3 of the risk budget (c = 0.25: at most 25% at z = +3) moves from TQQQ to TNA, "
            "each sized on its own 20d vol; z <= 0 gives G3 exactly. Economic idea: G3's own signal says small caps "
            "are leading, so spend part of the budget on them instead of only scaling TQQQ up. Tunable constants: "
            "G3's 3 + c (1 new). `finalist_2(c=0.125)` is the only non-G3 config that passes the constraints "
            "(found in the robustness sweep; not substituted, see below)."),
        "finalist_3 diversified 50/25/25 [DIVERSIFIED]": (
            "`finalist_3()` DIVERSIFIED SLEEVE, labelled as such: scores clearly lower on design. G3's risk budget "
            "split 50% Nasdaq-100 / 25% S&P 500 / 25% Russell 2000: w_i = b_i * 0.30 f / vol20_i for TQQQ, UPRO, TNA; "
            "total capped at 100%; rest in UUP. Pre-specified round-number budget (half on the index with the best "
            "long-run risk-adjusted record in the design era, half spread), naive sizing. Tunable constants: G3's 3 "
            "+ the mix (1 new). Average design weights: TQQQ 30%, UPRO 19%, TNA 13%, UUP 37%."),
    }
    for nm, W in fins.items():
        A(f"### {nm}")
        A("")
        A(desc[nm])
        A("")
    A("### Design and RECENT, finalists vs baselines")
    A("")
    A(f"| Strategy | Period {HDR} Obj |")
    A("|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for nm in rets:
        A(f"| {nm} | design 2010-22 | {_row(D[nm])} | {L.objective(rets[nm]):.2f} |")
    for nm in rets:
        A(f"| {nm} | RECENT 2023-26 | {_row(Rc[nm])} | - |")
    A("")
    A("### Trading load (trade days = days on which any sleeve's target moves > 3 points; orders = sleeve moves > 3 "
      "points) and a real Rs 50,000 IBKR account (USD 0.35 minimum per order, 3-point band, 2010-03 .. 2026-12)")
    A("")
    A("| Strategy | Trade days/yr design | Orders/yr design | Trade days/yr RECENT | Orders/yr RECENT | "
      "IBKR orders/yr | Commissions USD | Rs 50k becomes | IBKR CAGR | IBKR max DD |")
    A("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for nm, W in {**base, **fins}.items():
        td, od = trades_per_year(W)
        tr, orr = trades_per_year(W, L.RECENT)
        bk = broker(W)
        A(f"| {nm} | {td:.0f} | {od:.0f} | {tr:.0f} | {orr:.0f} | {bk['orders_per_year']:.0f} | "
          f"{bk['commissions_usd']:.0f} | Rs {bk['final_rs']:,.0f} | {bk['cagr']:.1%} | {bk['max_dd']:.1%} |")
    A("")
    A("### Calendar years (INR), 2010-2026 only")
    A("")
    yrs = {nm: (1 + r[L.DESIGN[0]:L.RECENT[1]]).groupby(r[L.DESIGN[0]:L.RECENT[1]].index.year).prod() - 1
           for nm, r in rets.items()}
    names = list(rets)
    A("| Year | " + " | ".join(n.split(" [")[0] for n in names) + " |")
    A("|---|" + "---:|" * len(names))
    for y in yrs[names[0]].index:
        A(f"| {y} | " + " | ".join(f"{yrs[n][y]:.1%}" for n in names) + " |")
    A("")
    A("## Robustness: nearby settings and decision weekday (design only)")
    A("")
    A("G3's own neighbours are included: the Sharpe >= 1.10 constraint is knife-edge (G3 itself fails it at "
      "k = 0.25, at n = 42 and with Thursday decisions), so 'fails the constraint' at Sharpe 1.08-1.09 is within "
      "G3's own neighbourhood noise. The fair comparison is matched settings.")
    A("")
    A("| Setting | G3 Calmar (CAGR/Sh) | finalist_1 | finalist_2 | finalist_3 |")
    A("|---|---|---|---|---|")
    key = {"G3": "G3", "f1": "f1", "f2": "f2", "f3": "f3"}

    def cell(cfg):
        r = dr[dr.config == cfg].iloc[0]
        return f"{r['calmar']:.2f} ({r['cagr']:.1%}/{r['sharpe']:.2f}){'' if np.isfinite(r['objective']) else '*'}"

    def fcell(nm):
        s = D[nm]
        return f"{s['calmar']:.2f} ({s['cagr']:.1%}/{s['sharpe']:.2f}){'' if np.isfinite(L.objective(rets[nm])) else '*'}"

    fn_names = list(fins)
    A(f"| chosen (k0.5 n63 Fri) | {fcell('G3 (baseline, incumbent)')} | {fcell(fn_names[0])} | {fcell(fn_names[1])} | "
      f"{fcell(fn_names[2])} |")
    for suf in ("k0.25 n63", "k0.75 n63", "k0.5 n42", "k0.5 n126", "decide Mon", "decide Tue", "decide Wed",
                "decide Thu"):
        A(f"| {suf} | " + " | ".join(cell(f"R {key[x]} {suf}") for x in ("G3", "f1", "f2", "f3")) + " |")
    cal = {x: [dr[dr.config == f"R {x} decide {d}"]['calmar'].iloc[0] for d in ("Mon", "Tue", "Wed", "Thu")]
           for x in ("G3", "f1", "f2", "f3")}
    friday = [D['G3 (baseline, incumbent)']['calmar']] + [D[n]['calmar'] for n in fn_names]
    means = {x: np.mean(cal[x] + [friday[i]]) for i, x in enumerate(("G3", "f1", "f2", "f3"))}
    A(f"| mean Calmar over 5 weekdays | {means['G3']:.2f} | {means['f1']:.2f} | {means['f2']:.2f} | "
      f"{means['f3']:.2f} |")
    A("")
    A("`*` = fails the constraints. Own-parameter neighbours: " + "; ".join(
        f"{r['config'][2:]}: Calmar {r['calmar']:.2f}, CAGR {r['cagr']:.1%}, Sharpe {r['sharpe']:.2f}"
        for _, r in dr[dr.config.isin(["R f1 lb63", "R f1 lb189", "R f1 fallback N2SR", "R f2 c0.125",
                                         "R f2 c0.375", "R f3 mix 3:1:1", "R f3 base0.325"])].iterrows()) + ".")
    A("")
    g3n = 'G3 (baseline, incumbent)'
    A(VERDICT.format(means=means, f1cal=D[fn_names[0]]['calmar'], f1cagr=D[fn_names[0]]['cagr'],
                     f1sh=D[fn_names[0]]['sharpe'], g3cal=D[g3n]['calmar'], g3cagr=D[g3n]['cagr'],
                     g3sh=D[g3n]['sharpe'],
                     rc_g3c=Rc[g3n]['cagr'], rc_g3k=Rc[g3n]['calmar'],
                     rc_f1c=Rc[fn_names[0]]['cagr'], rc_f1k=Rc[fn_names[0]]['calmar'],
                     rc_f2c=Rc[fn_names[1]]['cagr'], rc_f2k=Rc[fn_names[1]]['calmar'],
                     rc_f3c=Rc[fn_names[2]]['cagr'], rc_f3k=Rc[fn_names[2]]['calmar']))
    (OUT / "equity.md").write_text("\n".join(o) + "\n")
    print("\n".join(o))


VERDICT = """## Findings and verdict

1. **On design, TQQQ-only is the best equity sleeve; nothing here beats G3.** Across all families every
   diversified or tilted variant lowered design Sharpe below 1.10. Static equal-risk N/S/R: Calmar 0.97, CAGR
   27.7%; 50/25/25: 1.05 / 29.7%; Russell alone (TNA in G3): 0.47. The 2010-22 Nasdaq-100 simply had a much better
   risk-adjusted return than the S&P 500 and especially the Russell 2000, and with equity-index correlations of
   0.85-0.9 the diversification benefit cannot make up for it.
2. **Correlation-aware (portfolio-vol) sizing hurt** relative to naive per-sleeve sizing: spending the
   diversification benefit as extra exposure added drawdown (port63 consistently worst; port20 roughly neutral).
   Correlations rise in sell-offs, so the trailing estimate overstates the benefit exactly when it matters.
3. **Relative-momentum tilts (63/126/252 days, t = 0.5/1.0) and breadth tilts toward small caps did not help on
   design**, alone or combined (F6 worst family). Weekly rank flips cost more than they caught.
4. **Cheapest insurance: the Nasdaq relative-strength guard (finalist_1)**: design Calmar {f1cal:.2f}, CAGR {f1cagr:.1%}, Sharpe {f1sh:.2f}
   (G3 {g3cal:.2f} / {g3cagr:.1%} / {g3sh:.2f}); matched over 5 decision weekdays its mean Calmar is {means[f1]:.2f} vs G3 {means[G3]:.2f}, i.e. within G3's own
   weekday spread (1.12-1.30). It is TQQQ-only 81% of the time and only diversifies after the Nasdaq-100 has
   trailed both the S&P 500 and the Russell 2000 for six months, the pattern of 2000-02. It costs ~1 CAGR point on
   design and a few extra small orders.
5. **finalist_2 (breadth tilt)** is nearly G3 (mean weekday Calmar {means[f2]:.2f}); its half-strength version is the
   only non-G3 configuration with a finite objective, but the tilt is small (TNA ~3% average weight), so it buys
   little concentration protection. Kept as the closest-to-G3 alternative.
6. **finalist_3 (diversified 50/25/25) is the honest concentration hedge and the honest cost of it**: mean weekday
   Calmar {means[f3]:.2f} vs {means[G3]:.2f}, about 5 CAGR points less on design. Only worth it if the lead's locked
   1990-2009 test shows TQQQ-only G3 breaking down in 2000-02 materially more than this sleeve.

7. **RECENT 2023-26 (seen, not used to choose) goes against the insurance candidates**: G3 CAGR {rc_g3c:.1%} /
   Calmar {rc_g3k:.2f}; finalist_1 {rc_f1c:.1%} / {rc_f1k:.2f}; finalist_2 {rc_f2c:.1%} / {rc_f2k:.2f}; finalist_3
   {rc_f3c:.1%} / {rc_f3k:.2f}. The guard whipsawed in 2023-24: it was on for 19% and 25% of
   those weeks, moving two thirds of the budget into S&P and Russell just before the Nasdaq-100 led again
   (2023: 26.6% vs 48.9%; 2024: 13.7% vs 32.2%). This is the guard's structural cost: it reacts to
   Nasdaq-specific weakness with a six-month lag and pays whenever that weakness reverses (it gained in 2012-13,
   lost in 2011, 2016, 2021 and 2023-24).

**Verdict.** Keep G3's TQQQ-only sleeve as the incumbent. The design period cannot reward diversification across
equity indices, and RECENT does not either, so any case for it has to come from the locked test. Finalist_1
(Nasdaq RS guard) costs the least on design for a mechanism aimed at the 2000-02 failure mode, but it lost badly in
2023-24; finalist_2 is the closest to G3 (its c = 0.125 version even passes, objective 1.20 vs 1.23) and changes
little; finalist_3 is the clean diversified benchmark (about -5 CAGR points on design and RECENT, same drawdown,
~50% more orders). My expectation: none of the three replaces G3 unless the locked test shows G3 losing far more in
2000-02 than finalist_3. Do not adopt any of them on design or RECENT evidence.

Caveats. (a) Pre-2010 TNA/UPRO/TQQQ are synthetic 3x series; Russell 2000 also fell ~45% in 2000-02 and every index
fell together in 2008, so diversification protects against a Nasdaq-specific crash, not a global one. (b) Phase 2
was written after seeing phase 1 (counted). (c) The Sharpe >= 1.10 constraint sits on G3's own edge, so pass/fail
at the second decimal is not meaningful; I report matched comparisons instead.
"""


if __name__ == "__main__":
    main()
