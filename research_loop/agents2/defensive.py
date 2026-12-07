"""Round-2 agent: the DEFENSIVE / IDLE-MONEY SLEEVE of G3.

G3 holds TQQQ at min(1, 0.30 * f / vol20(TQQQ)) with f = clip(1 + 0.5 * breadth_z(63), 0.5, 1.5), decided every
Friday, and parks the rest (on average ~39% of the account on design) in UUP. This module keeps the TQQQ leg
exactly as in G3 and searches only what the idle money R = 1 - w_TQQQ holds.

Assets for the sleeve (g3_lab panel): UUP, BIL, IEF, TLT, GLD (NaN before Aug 2000 -> its share goes to BIL),
SPY / QQQ / IWM (1x equity, only in the "partial equity" family).

Protocol
  * every configuration is evaluated on DESIGN (2010-03-12 .. 2022-12-31) through g3_lab.run / g3_lab.objective
    and counted (see `search()`); nothing is ever computed on dates before 2010-01-01 (g3_lab.run returns history
    back to 1990 only because the engine needs it; all metrics here slice design or recent);
  * signals on day t use closes up to t only (rolling windows end at t; g3_lab.run adds the 1-day execution delay);
  * sleeve decisions are taken on the same Friday closes as G3's TQQQ weight (weekly);
  * stage 1 = families fixed a priori; stage 2 = combinations declared after reading stage-1 DESIGN results only;
  * finalists (<= 3) chosen on design objective only; RECENT (2023-26) is reported for finalists/baselines only.

Parameter count: G3's own constants (k=0.5, n=63, base 30%, clip 0.5..1.5, vol20) are inherited and not counted;
each sleeve rule counts its own choices (asset set, lookback, threshold, fraction, weighting) and must be <= 4.

Run:  cd /home/user/meridiancapital2 && python -m research_loop.agents2.defensive
Outputs: reports/tqqq/agents2/defensive_design.csv, reports/tqqq/agents2/defensive_summary.json
"""
from __future__ import annotations

import json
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
DES = L.DESIGN
REC = L.RECENT
SLEEVE = ["UUP", "BIL", "IEF", "TLT", "GLD", "SPY", "QQQ", "IWM"]


# ----------------------------------------------------------------------------- building blocks
@lru_cache(maxsize=1)
def tq() -> pd.Series:
    """G3's TQQQ weight, unchanged (weekly, Friday close)."""
    return L.g3()["TQQQ"]


def idx():
    return L.P().index


def weekly_df(M: pd.DataFrame) -> pd.DataFrame:
    """Sample a daily signal frame on Fridays and hold it to the next Friday (same rule as g3_lab.weekly)."""
    fri = M.index.dayofweek == 4
    return M[fri].reindex(M.index).ffill().fillna(0.0)


@lru_cache(maxsize=None)
def exmom(a: str, n: int) -> pd.Series:
    """n-day log return of asset a in excess of BIL (USD; INR cancels). NaN if a has missing data in the window."""
    p, b = L.px(a), L.px("BIL")
    m = np.log(p / p.shift(n)) - np.log(b / b.shift(n))
    ok = L.P()[a].notna().rolling(n).sum() >= n
    return m.where(ok)


def trend_on(a: str, lb) -> pd.Series:
    """Share of positive excess-momentum signals (lb = int or 'blend' = 63/126/252 vote). 0..1."""
    lbs = [63, 126, 252] if lb == "blend" else [lb]
    return sum((exmom(a, n) > 0).astype(float) for n in lbs) / len(lbs)


@lru_cache(maxsize=None)
def dvol(a: str, n: int = 63) -> pd.Series:
    return L.P()[a].rolling(n).std() * np.sqrt(252)


def avail(a: str) -> pd.Series:
    return L.P()[a].notna() & (L.P()[a].notna().rolling(63).sum() >= 63)


def norm_mix(M: pd.DataFrame) -> pd.DataFrame:
    """Make the sleeve mix sum to 1: unavailable assets (GLD before 2000) and any shortfall go to BIL."""
    M = M.copy().fillna(0.0).clip(lower=0.0)
    for a in M.columns:
        if a != "BIL":
            M[a] = M[a].where(avail(a), 0.0)
    if "BIL" not in M:
        M["BIL"] = 0.0
    s = M.sum(axis=1)
    over = s > 1
    M.loc[over] = M.loc[over].div(s[over], axis=0)
    M["BIL"] = M["BIL"] + (1 - M.sum(axis=1)).clip(lower=0)
    return M


def assemble(mix: pd.DataFrame) -> pd.DataFrame:
    """mix = daily sleeve weights (sum 1). Returns full weight frame for g3_lab.run: TQQQ as G3, R = 1-TQQQ in mix."""
    w = tq()
    m = weekly_df(norm_mix(mix.reindex(idx())))
    W = m.mul(1 - w, axis=0)
    W["TQQQ"] = w
    return W


def const(**wts) -> pd.DataFrame:
    return pd.DataFrame({a: float(v) for a, v in wts.items()}, index=idx())


# ----------------------------------------------------------------------------- sleeve rules
def static(assets, wt="ew", n=63):
    if wt == "ew":
        return const(**{a: 1 / len(assets) for a in assets})
    iv = pd.DataFrame({a: 1 / dvol(a, n) for a in assets})
    for a in assets:
        iv[a] = iv[a].where(avail(a))
    return iv.div(iv.sum(axis=1), axis=0)


def tsmom(assets, lb, wt="ew", fallback="BIL", n=63):
    """Each asset of the set gets its base weight (EW or inverse-vol over the set) times its trend score; what is
    switched off goes to `fallback` (BIL, or UUP for the 'UUP-core' variant)."""
    base = static(assets, wt, n)
    M = pd.DataFrame({a: base[a] * trend_on(a, lb) for a in assets})
    M[fallback] = M.get(fallback, 0.0) + (1 - M.sum(axis=1)).clip(lower=0)
    return M


def topk(assets, lb, k):
    """Relative momentum: hold the k defensive assets with the best n-day excess momentum, each only if > 0."""
    S = pd.DataFrame({a: exmom(a, lb) for a in assets})
    rk = S.rank(axis=1, ascending=False, method="first")
    M = pd.DataFrame({a: ((rk[a] <= k) & (S[a] > 0)).astype(float) / k for a in assets})
    return M


def corr_switch(bond, n, thr, other=("UUP",)):
    """Equity-bond correlation regime: n-day corr(SPY, IEF) daily returns < thr -> hold `bond` (bonds hedge equities),
    else hold `other` (dollar; bonds and stocks fall together, 2022-style)."""
    c = L.P()["SPY"].rolling(n).corr(L.P()["IEF"])
    neg = (c < thr).astype(float)
    bonds = bond if isinstance(bond, (list, tuple)) else (bond,)
    M = pd.DataFrame(index=idx())
    for a in bonds:
        M[a] = M.get(a, 0.0) + neg / len(bonds)
    for a in other:
        M[a] = M.get(a, 0.0) + (1 - neg) / len(other)
    return M


def with_equity(base: pd.DataFrame, asset, frac, cond) -> pd.DataFrame:
    """Put `frac` of the idle sleeve in 1x equity `asset` when `cond` (0/1 or 0..1 series) is on; scale base down."""
    c = cond.reindex(idx()).fillna(0.0).astype(float) * frac
    M = base.reindex(idx()).fillna(0.0).mul(1 - c, axis=0)
    M[asset] = M.get(asset, 0.0) + c
    return M


def cond_breadth(thr):
    return (L.breadth_z(63) > thr).astype(float)


def cond_trend(a="QQQ", n=200):
    p = L.px(a)
    return (p > p.rolling(n).mean()).astype(float)


# ----------------------------------------------------------------------------- evaluation
def trades_per_year(W: pd.DataFrame, period=DES, thr=0.03) -> float:
    rets = L.R()
    W = W.reindex(rets.index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0).drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1 - W.sum(axis=1)).clip(lower=0)
    ch = (W.diff().abs() > thr).any(axis=1)[period[0]:period[1]]
    return ch.sum() / (len(ch) / 252)


def evaluate(W: pd.DataFrame) -> dict:
    r = L.run(W)
    s = L.design(r)
    d = r[DES[0]:DES[1]]
    yr = (1 + d).groupby(d.index.year).prod() - 1
    s.update({"objective": L.objective(r), "y2010": yr.get(2010, np.nan), "y2022": yr.get(2022, np.nan),
              "trades_yr": trades_per_year(W)})
    return s


def configs_stage1():
    """Families fixed before any result was seen. Yields (name, family, n_params, builder)."""
    C = []
    # S: static single assets and blends (EW, inverse-vol 'risk parity')
    for a in ["UUP", "BIL", "IEF", "TLT", "GLD"]:
        C.append((f"static {a}", "S static", 1, lambda a=a: static([a])))
    blends = [("UUP", "IEF"), ("UUP", "GLD"), ("UUP", "TLT"), ("UUP", "IEF", "GLD"), ("UUP", "TLT", "GLD"),
              ("UUP", "IEF", "TLT", "GLD")]
    for b in blends:
        C.append((f"static EW {'+'.join(b)}", "S static", 1, lambda b=b: static(b)))
    for b in [("UUP", "IEF"), ("UUP", "GLD"), ("UUP", "IEF", "GLD"), ("UUP", "IEF", "TLT", "GLD"), ("UUP", "TLT", "GLD")]:
        C.append((f"static IV63 {'+'.join(b)}", "S risk-parity", 2, lambda b=b: static(b, "iv")))
    # T: time-series momentum per defensive asset, switched-off share to BIL
    sets = [("UUP",), ("UUP", "IEF"), ("UUP", "GLD"), ("UUP", "IEF", "GLD"), ("UUP", "TLT", "GLD"),
            ("UUP", "IEF", "TLT", "GLD")]
    for s in sets:
        for lb in [63, 126, 252, "blend"]:
            for wt in (["ew"] if len(s) == 1 else ["ew", "iv"]):
                C.append((f"tsmom {wt} {'+'.join(s)} lb={lb} ->BIL", "T tsmom", 3 if wt == "iv" else 2,
                          lambda s=s, lb=lb, wt=wt: tsmom(s, lb, wt)))
    # TU: UUP as the carry core; IEF/TLT/GLD only when trending, switched-off share to UUP
    for s in [("IEF", "GLD"), ("TLT", "GLD"), ("IEF", "TLT", "GLD")]:
        for lb in [63, 126, 252, "blend"]:
            C.append((f"tsmom ew {'+'.join(s)} lb={lb} ->UUP", "TU tsmom UUP-core", 2,
                      lambda s=s, lb=lb: tsmom(s, lb, "ew", "UUP")))
    # TR: relative momentum top-k with absolute filter
    for s in [("UUP", "IEF", "GLD"), ("UUP", "IEF", "TLT", "GLD")]:
        for lb in [63, 126, 252]:
            for k in [1, 2]:
                C.append((f"top{k} {'+'.join(s)} lb={lb}", "TR top-k", 3, lambda s=s, lb=lb, k=k: topk(s, lb, k)))
    # C: equity-bond correlation switch (bond regime -> bonds, else UUP)
    for bond in ["IEF", "TLT", ("IEF", "UUP")]:
        for n in [63, 126]:
            for thr in [0.0, -0.2]:
                bn = bond if isinstance(bond, str) else "+".join(bond)
                C.append((f"corr n={n} thr={thr} bonds={bn} else UUP", "C corr-switch", 3,
                          lambda bond=bond, n=n, thr=thr: corr_switch(bond, n, thr)))
    for n in [63, 126]:
        C.append((f"corr n={n} thr=0.0 bonds=IEF else UUP+GLD", "C corr-switch", 3,
                  lambda n=n: corr_switch("IEF", n, 0.0, ("UUP", "GLD"))))
    # E: partial 1x equity in the idle sleeve (rest UUP)
    for a in ["SPY", "QQQ", "IWM"]:
        for thr in [0.0, 0.5, 1.0]:
            for fr in [0.25, 0.5]:
                C.append((f"equity {a} {fr:.2f} if z>{thr} else UUP", "E partial equity", 3,
                          lambda a=a, thr=thr, fr=fr: with_equity(static(["UUP"]), a, fr, cond_breadth(thr))))
    for a in ["SPY", "QQQ"]:
        for fr in [0.25, 0.5, 1.0]:
            C.append((f"equity {a} {fr:.2f} if QQQ>SMA200 else UUP", "E partial equity", 3,
                      lambda a=a, fr=fr: with_equity(static(["UUP"]), a, fr, cond_trend())))
    return C


def tsmom_gated(assets, lb, n, thr=0.0, bonds=("IEF", "TLT")):
    """UUP-core trend sleeve (as `tsmom(.., fallback='UUP')`) where bond funds additionally need a hedging
    equity-bond regime: n-day corr(SPY, IEF) < thr."""
    c = L.P()["SPY"].rolling(n).corr(L.P()["IEF"])
    ok = (c < thr).astype(float)
    base = static(assets)
    M = pd.DataFrame({a: base[a] * trend_on(a, lb) * (ok if a in bonds else 1.0) for a in assets})
    M["UUP"] = M.get("UUP", 0.0) + (1 - M.sum(axis=1)).clip(lower=0)
    return M


def tsmom_core(assets, lb):
    """UUP + the assets, 1/(N+1) each; trend-off assets' share goes to UUP (UUP itself always held)."""
    k = 1 / (len(assets) + 1)
    M = pd.DataFrame({a: k * trend_on(a, lb) for a in assets})
    M["UUP"] = 1 - M.sum(axis=1)
    return M


def stress_corr(n=63, thr=0.0):
    """Equity-bond correlation regime: 1 when n-day corr(SPY, IEF) > thr (bonds no longer hedge stocks)."""
    return (L.P()["SPY"].rolling(n).corr(L.P()["IEF"]) > thr).astype(float)


def stress_tight(lb=63):
    """Tightening regime seen from the defensive assets: dollar trending up AND Treasuries trending down."""
    return ((exmom("UUP", lb) > 0) & (exmom("IEF", lb) < 0)).astype(float)


def assemble_scaled(mix: pd.DataFrame, stress: pd.Series, g: float, day: int = 4) -> pd.DataFrame:
    """Defensive-logic overlay on the TQQQ leg: when the defensive sleeve cannot hedge (stress = 1 at the decision
    close), TQQQ weight = g x G3 weight; the freed money goes to the sleeve mix."""
    st = stress.reindex(idx()).fillna(0.0)
    fri = idx().dayofweek == day
    stw = st[fri].reindex(idx()).ffill().fillna(0.0)
    w = tq() * (1 - (1 - g) * stw)
    m = weekly_df(norm_mix(mix.reindex(idx())))
    W = m.mul(1 - w, axis=0)
    W["TQQQ"] = w
    return W


def g3_day(day: int) -> pd.Series:
    """G3's TQQQ weight decided on weekday `day` (0=Mon .. 4=Fri) instead of Friday."""
    f = (1 + 0.5 * L.breadth_z(63)).clip(0.5, 1.5)
    raw = (0.30 * f / L.vol("TQQQ")).clip(upper=1).fillna(0.0)
    return raw.where(pd.Series(idx().dayofweek == day, index=idx())).ffill().fillna(0.0)


def assemble_day(mix: pd.DataFrame, day: int, stress=None, g=1.0) -> pd.DataFrame:
    w = g3_day(day)
    if stress is not None:
        st = stress.reindex(idx()).fillna(0.0)
        w = w * (1 - (1 - g) * st.where(pd.Series(idx().dayofweek == day, index=idx())).ffill().fillna(0.0))
    M = norm_mix(mix.reindex(idx()))
    m = M[idx().dayofweek == day].reindex(idx()).ffill().fillna(0.0)
    W = m.mul(1 - w, axis=0)
    W["TQQQ"] = w
    return W


def configs_stage2():
    """Declared after reading stage-1 DESIGN results only. Findings that motivated it: (i) max DD is pinned at
    about -28.5% by Aug-Nov 2022, when UUP (G3's sleeve) was already the best defensive asset, so no sleeve choice
    alone can lower it; gains come from CAGR/Sharpe (bonds and gold in 2010, 2015-16, 2019-20); (ii) the
    UUP-core trend family (TU) is the most stable family across lookbacks; (iii) the correlation switch is top
    but its thr=0 neighbours collapse (TLT n=63: Calmar 1.37 at thr=-0.2 vs 1.00 at thr=0), so its neighbours
    are checked; (iv) partial 1x equity never helped.
    Families: A = TU variants; B = TQQQ cut when the sleeve cannot hedge (positive equity-bond correlation or
    dollar-up/bonds-down), the only sleeve-related lever on the 2022 drawdown; C = corr-switch neighbours."""
    C = []
    tu = ("TLT", "GLD")
    # A: TU variants
    for lb in [63, 126]:
        C.append((f"tsmom iv TLT+GLD lb={lb} ->UUP", "TU tsmom UUP-core", 3,
                  lambda lb=lb: tsmom(tu, lb, "iv", "UUP")))
        C.append((f"core thirds UUP+TLT+GLD lb={lb}", "TU tsmom UUP-core", 2, lambda lb=lb: tsmom_core(tu, lb)))
        C.append((f"core thirds UUP+IEF+GLD lb={lb}", "TU tsmom UUP-core", 2,
                  lambda lb=lb: tsmom_core(("IEF", "GLD"), lb)))
        for n in [63, 126]:
            C.append((f"tsmom ew TLT+GLD lb={lb} ->UUP, bonds need corr{n}<0", "TU+corr gate", 4,
                      lambda lb=lb, n=n: tsmom_gated(tu, lb, n)))
    # C: correlation-switch neighbours
    for thr in [-0.1, -0.3]:
        for bond in ["TLT", "IEF"]:
            C.append((f"corr n=63 thr={thr} bonds={bond} else UUP", "C corr-switch", 3,
                      lambda thr=thr, bond=bond: corr_switch(bond, 63, thr)))
    return C


def configs_stage2_overlay():
    """Stage 2 B: TQQQ x g while the sleeve cannot hedge. Uses assemble_scaled (sleeve, stress, g)."""
    C = []
    tu = ("TLT", "GLD")
    sleeves = {"UUP": lambda: static(["UUP"]), "TU63": lambda: tsmom(tu, 63, "ew", "UUP")}
    for sn, sf in sleeves.items():
        for g in [0.5, 0.67, 0.8]:
            for n in [63, 126]:
                C.append((f"{sn} sleeve, TQQQ x{g} if corr{n}(SPY,IEF)>0", "B hedge-quality cut",
                          (1 if sn == "UUP" else 2) + 2, lambda sf=sf, g=g, n=n: (sf(), stress_corr(n), g)))
            C.append((f"{sn} sleeve, TQQQ x{g} if dollar up & bonds down (63d)", "B hedge-quality cut",
                      (1 if sn == "UUP" else 2) + 2, lambda sf=sf, g=g: (sf(), stress_tight(63), g)))
    return C


CANDIDATES = {
    # the three rule families that lead stage 1+2 on design objective (one per family)
    "TU63": lambda: (tsmom(("TLT", "GLD"), 63, "ew", "UUP"), None, 1.0),
    "TU63+corr126 x0.8": lambda: (tsmom(("TLT", "GLD"), 63, "ew", "UUP"), stress_corr(126), 0.8),
    "corrTLT n63 thr-0.3": lambda: (corr_switch("TLT", 63, -0.3), None, 1.0),
}


def configs_stage3():
    """Robustness, declared after stage 2 (design only): decision weekday Mon..Thu for G3 and for the best rule
    of each leading family, plus the untested neighbours of each leader's own parameters."""
    C = []
    days = {0: "Mon", 1: "Tue", 2: "Wed", 3: "Thu"}
    for d, dn in days.items():
        C.append((f"G3 decide {dn}", "R weekday", 0, lambda d=d: (static(["UUP"]), d, None, 1.0)))
        for cn, cf in CANDIDATES.items():
            C.append((f"{cn} decide {dn}", "R weekday", 0, lambda d=d, cf=cf: (cf()[0], d, cf()[1], cf()[2])))
    C.append(("corr n=63 thr=-0.4 bonds=TLT else UUP", "C corr-switch", 3,
              lambda: (corr_switch("TLT", 63, -0.4), 4, None, 1.0)))
    C.append(("corr n=126 thr=-0.3 bonds=TLT else UUP", "C corr-switch", 3,
              lambda: (corr_switch("TLT", 126, -0.3), 4, None, 1.0)))
    for g in [0.8, 0.67]:
        C.append((f"TU126 sleeve, TQQQ x{g} if corr126(SPY,IEF)>0", "B hedge-quality cut", 4,
                  lambda g=g: (tsmom(("TLT", "GLD"), 126, "ew", "UUP"), 4, stress_corr(126), g)))
    C.append(("TU63 sleeve, TQQQ x0.8 if corr252(SPY,IEF)>0", "B hedge-quality cut", 4,
              lambda: (tsmom(("TLT", "GLD"), 63, "ew", "UUP"), 4, stress_corr(252), 0.8)))
    return C


def configs_stage4():
    """Declared after stage 3 (design only): the correlation switch was the most weekday-robust leader, so combine
    it with the hedge-quality cut using ONE correlation signal (n-day corr(SPY, IEF)): < thr -> TLT, else UUP;
    > 0 -> TQQQ x g. Parameters: bond fund, n, thr, g = 4. Each combo also on Mon..Thu."""
    C = []
    for n in [63, 126]:
        for g in [0.8, 0.67]:
            nm = f"corrTLT n{n} thr-0.3 + TQQQ x{g} if corr{n}>0"
            for d, dn in {4: "", 0: " decide Mon", 1: " decide Tue", 2: " decide Wed", 3: " decide Thu"}.items():
                if n == 126 and d != 4:
                    continue
                C.append((nm + dn, "C+B corr switch + cut" if d == 4 else "R weekday", 4 if d == 4 else 0,
                          lambda n=n, g=g, d=d: (corr_switch("TLT", n, -0.3), d, stress_corr(n), g)))
    return C


def search(stages=(1, 2, 3, 4), verbose=True) -> pd.DataFrame:
    rows = []
    for st, cf, asm in ((1, configs_stage1, assemble), (2, configs_stage2, assemble),
                        (2, configs_stage2_overlay, lambda t: assemble_scaled(*t)),
                        (3, configs_stage3, lambda t: assemble_day(t[0], t[1], t[2], t[3])),
                        (4, configs_stage4, lambda t: assemble_day(t[0], t[1], t[2], t[3]))):
        if st not in stages:
            continue
        for name, fam, npar, fn in cf():
            s = evaluate(asm(fn()))
            s.update({"config": name, "family": fam, "n_params": npar, "stage": st})
            rows.append(s)
            if verbose:
                print(f"{st} {name:55s} cagr {s['cagr']:.3f} dd {s['max_dd']:.3f} sh {s['sharpe']:.2f} "
                      f"cal {s['calmar']:.2f} obj {s['objective']:.2f} 2022 {s['y2022']:.3f} tr {s['trades_yr']:.0f}",
                      flush=True)
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- frozen finalists (design only)
def finalist_1() -> pd.DataFrame:
    """CORR-SWITCH + HEDGE-QUALITY CUT. c = 63-day corr of daily SPY and IEF returns (Friday close).
    Idle sleeve: TLT if c < -0.3 (Treasuries are actively hedging equities), else UUP.
    TQQQ: G3 weight x 0.8 while c > 0 (stocks and bonds falling together: nothing in the sleeve hedges).
    Tunables: bond fund (TLT), n = 63, thr = -0.3, g = 0.8 (cut threshold 0 fixed a priori)."""
    return assemble_day(corr_switch("TLT", 63, -0.3), 4, stress_corr(63), 0.8)


def finalist_2() -> pd.DataFrame:
    """CORR-SWITCH SLEEVE ONLY. TQQQ exactly as G3; idle money in TLT when 63-day corr(SPY, IEF) < -0.3,
    else UUP. Tunables: bond fund, n = 63, thr = -0.3."""
    return assemble(corr_switch("TLT", 63, -0.3))


def finalist_3() -> pd.DataFrame:
    """TREND SLEEVE WITH UUP CORE + HEDGE-QUALITY CUT. Idle sleeve: TLT and GLD 50% each, each only while its
    63-day return beats BIL's; a switched-off half goes to UUP (GLD -> BIL fallback if no data).
    TQQQ: G3 weight x 0.8 while 126-day corr(SPY, IEF) > 0. Tunables: set {TLT, GLD}, lb 63, g 0.8, n 126."""
    return assemble_scaled(tsmom(("TLT", "GLD"), 63, "ew", "UUP"), stress_corr(126), 0.8)


FINALISTS = {"finalist_1": finalist_1, "finalist_2": finalist_2, "finalist_3": finalist_3}
BASELINES = {"G1": L.g1, "G3": L.g3}


def orders_per_year(W: pd.DataFrame, period=DES, thr=0.03) -> float:
    """Asset-level orders: (day, asset) target changes larger than thr (each costs >= USD 0.35 at IBKR)."""
    rets = L.R()
    W = W.reindex(rets.index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0).drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1 - W.sum(axis=1)).clip(lower=0)
    ch = (W.diff().abs() > thr)[period[0]:period[1]]
    return ch.values.sum() / (len(ch) / 252)


def broker(W: pd.DataFrame, start=DES[0], end=REC[1], band=0.03, min_comm=0.35, slip=0.0005,
           cap_inr=50_000.0) -> pd.Series:
    """Rs 50,000 at IBKR on the g3_lab panel (price index rebuilt from returns, USD -> INR): fractional shares,
    USD 0.35 per order, 0.05% slippage, a sleeve trades the session after a target change only if it is more than
    `band` away from target (exits always). BIL is treated as a tradable ETF. Returns the INR equity curve."""
    rets = L.R()
    W = W.reindex(rets.index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0).drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1 - W.sum(axis=1)).clip(lower=0)
    W = W[start:end]
    syms = list(W.columns)
    pxs = pd.DataFrame({a: L.px(a) for a in syms}).loc[W.index]
    fx = L.P()["INR"].loc[W.index].ffill()
    cash, sh, n, eq = cap_inr / fx.iloc[0], dict.fromkeys(syms, 0.0), 0, []
    changed = (W.diff().abs().sum(axis=1) > 1e-12)
    changed.iloc[0] = True
    for i in range(len(W)):
        px = pxs.iloc[i]
        if i > 0 and changed.iloc[i - 1]:
            tgt = W.iloc[i - 1]
            val = cash + sum(sh[a] * px[a] for a in syms)
            for a in sorted(syms, key=lambda a: tgt[a] * val - sh[a] * px[a]):
                gap = tgt[a] - sh[a] * px[a] / val
                if abs(gap) <= band and not (tgt[a] == 0 and sh[a] > 0):
                    continue
                dq = gap * val / px[a]
                if dq > 0:
                    dq = min(dq, max((cash - min_comm) / (px[a] * (1 + slip)), 0.0))
                if abs(dq * px[a]) < 1:
                    continue
                cash -= dq * px[a] * (1 + slip * np.sign(dq)) + min_comm
                sh[a] += dq
                n += 1
        eq.append((cash + sum(sh[a] * px[a] for a in syms)) * fx.iloc[i])
    e = pd.Series(eq, index=W.index)
    e.attrs["orders"] = n
    return e


def report_rows():
    """Design / recent / per-year / trading statistics for baselines and finalists."""
    out = {}
    for nm, fn in {**BASELINES, **FINALISTS}.items():
        W = fn()
        r = L.run(W)
        d, rc = L.design(r), L.recent(r)
        yrs = r[DES[0]:REC[1]]
        yr = (1 + yrs).groupby(yrs.index.year).prod() - 1
        e = broker(W)
        br = e.pct_change().dropna()
        yrs_b = (e.index[-1] - e.index[0]).days / 365.25
        dd22 = (1 + r["2022"]).cumprod()
        out[nm] = {"design": d, "recent": rc, "objective": L.objective(r), "years": yr.to_dict(),
                   "dd_2022": float((dd22 / dd22.cummax() - 1).min()),
                   "trade_days_yr_design": trades_per_year(W, DES), "trade_days_yr_recent": trades_per_year(W, REC),
                   "orders_yr_design": orders_per_year(W, DES), "orders_yr_recent": orders_per_year(W, REC),
                   "broker": {"final_rs": float(e.iloc[-1]), "orders_yr": e.attrs["orders"] / yrs_b,
                              "commission_usd": e.attrs["orders"] * 0.35,
                              "design": L.stats(br[DES[0]:DES[1]]), "recent": L.stats(br[REC[0]:REC[1]])}}
    return out


def _f(s):
    return (f"{s['cagr']:.1%} | {s['max_dd']:.1%} | {s['sharpe']:.2f} | {s['sortino']:.2f} | {s['calmar']:.2f} | "
            f"{s['pf_weekly']:.2f}")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    df = search(verbose=False)
    df.to_csv(OUT / "defensive_design.csv", index=False)
    n_cfg = len(df)
    print(f"configurations evaluated on design: {n_cfg}")
    sel = df[np.isfinite(df["objective"]) & (df["family"] != "R weekday")]  # weekday siblings = robustness only
    top = sel.sort_values("objective", ascending=False).head(10)
    print("| Config | Family | Params | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | 2022 | Trade days/yr |")
    for _, x in top.iterrows():
        print(f"| {x['config']} | {x['family']} | {x['n_params']} | {_f(x)} | {x['y2022']:.1%} | {x['trades_yr']:.0f} |")
    rows = report_rows()
    for nm, x in rows.items():
        print(f"| {nm} | design | {_f(x['design'])} | recent | {_f(x['recent'])} | 2022 {x['years'][2022]:.1%} "
              f"dd22 {x['dd_2022']:.1%} | trade days/yr {x['trade_days_yr_design']:.0f}/{x['trade_days_yr_recent']:.0f}"
              f" | orders/yr {x['orders_yr_design']:.0f}/{x['orders_yr_recent']:.0f} | broker Rs {x['broker']['final_rs']:,.0f}"
              f" orders/yr {x['broker']['orders_yr']:.0f} comm ${x['broker']['commission_usd']:.0f}"
              f" | b-design {_f(x['broker']['design'])} | b-recent {_f(x['broker']['recent'])}")
    with open(OUT / "defensive_summary.json", "w") as fh:
        json.dump({"n_configs": n_cfg, "rows": rows}, fh, indent=1, default=float)
