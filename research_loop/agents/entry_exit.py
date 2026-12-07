"""Entry / exit rules layered on top of volatility sizing (G1 = TQQQ, G2 = Turbo basket).

Run:  cd <repo> && python -m research_loop.agents.entry_exit
Writes reports/tqqq/agents/entry_exit.md and reports/tqqq/agents/entry_exit_design.csv.

Every rule produces a multiplier m in [0, 1] per sleeve (daily, decided at close t from data <= t). The final
weight is  base_vol_weight x m , where base_vol_weight is the baseline's own vol sizing (G1: min(1, tv/vol20);
G2: 1/4 * min(1, (45% if index > SMA150 else 30%) / vol20)). Warm-up (indicator not yet defined) -> m = 1,
i.e. fall back to the baseline. Execution delay is handled by g2_lab.run() (signal at t, position from t+1 close).

Timing modes
  W  : everything decided on Friday close (weekly(vol_weight * m)) -- same cadence as the baselines.
  D  : vol weight decided Fridays, multiplier m applied daily (exits AND entries any day).
  XF : "exit fast, enter slow": m may drop on any day, but may only rise on a Friday.

Finalist selection (pre-registered before any run): rank all configs by g2_lab.objective on design; walk down
the ranking and take a config only if its (family, basket) pair is not already taken; stop at 3. Then
holdout() is run exactly once per finalist. Nothing is re-tuned afterwards.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.chdir(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from research_loop import g2_lab as L  # noqa: E402

G1_BASKET = ("TQQQ",)
G2_BASKET = ("TQQQ", "TECL", "SOXL", "UPRO")
OUT_MD = "reports/tqqq/agents/entry_exit.md"
OUT_CSV = "reports/tqqq/agents/entry_exit_design.csv"


# ----------------------------------------------------------------------------- base vol sizing (daily, un-weeklied)
def base_g1(tv=0.30) -> pd.DataFrame:
    return pd.DataFrame({"TQQQ": (tv / L.vol("TQQQ")).clip(upper=1).fillna(0.0)})


def base_g2(up=0.45, down=0.30, n=150, basket=G2_BASKET) -> pd.DataFrame:
    c = L.close()
    cols = {}
    for a in basket:
        u = c[L.UND[a]]
        t = pd.Series(np.where(u > u.rolling(n).mean(), up, down), index=c.index)
        cols[a] = (t / L.vol(a)).clip(upper=1).fillna(0.0) / len(basket)
    return pd.DataFrame(cols)


def _fri() -> np.ndarray:
    return np.asarray(L.close().index.dayofweek == 4)


def exit_fast_enter_slow(m: pd.Series) -> pd.Series:
    """m may decrease any day; it may increase only on Fridays."""
    v = m.to_numpy(dtype=float)
    fri = _fri()
    out = np.empty_like(v)
    prev = v[0]
    for i, x in enumerate(v):
        if x < prev or fri[i]:
            prev = x
        out[i] = prev
    return pd.Series(out, index=m.index)


def combine(base: pd.DataFrame, M: pd.DataFrame, mode: str) -> pd.DataFrame:
    M = M[base.columns].fillna(1.0).clip(0.0, 1.0)
    if mode == "W":
        return L.weekly(base * M)
    if mode == "D":
        return L.weekly(base) * M
    if mode == "XF":
        return L.weekly(base) * M.apply(exit_fast_enter_slow)
    raise ValueError(mode)


# ----------------------------------------------------------------------------- signal primitives (Series -> m Series)
def _state_machine(enter: np.ndarray, exit_: np.ndarray, min_hold: int = 0) -> np.ndarray:
    """Start IN. Switch to OUT on exit, back IN on enter. Optional minimum holding period between switches."""
    st, last, out = 1.0, -10**9, np.empty(len(enter))
    for i in range(len(enter)):
        if i - last >= min_hold:
            if st == 1.0 and exit_[i]:
                st, last = 0.0, i
            elif st == 0.0 and enter[i]:
                st, last = 1.0, i
        out[i] = st
    return out


def sig_sma_band(u: pd.Series, n: int, band: float, min_hold: int = 0) -> pd.Series:
    """Enter when close > SMA*(1+band), exit when close < SMA*(1-band) (hysteresis)."""
    s = u.rolling(n).mean()
    ok = s.notna().to_numpy()
    enter = (u > s * (1 + band)).to_numpy() | ~ok
    exit_ = (u < s * (1 - band)).to_numpy() & ok
    return pd.Series(_state_machine(enter, exit_, min_hold), index=u.index)


def sig_ema_cross(u: pd.Series, f: int, s: int) -> pd.Series:
    ef = u.ewm(span=f, adjust=False).mean()
    es = u.ewm(span=s, adjust=False).mean()
    m = (ef > es).astype(float)
    m.iloc[:s] = 1.0                                             # warm-up
    return m


def sig_donchian(u: pd.Series, n_in: int, n_out: int) -> pd.Series:
    """Enter on a close at the n_in-day closing high, exit on a close at the n_out-day closing low."""
    hi, lo = u.rolling(n_in).max(), u.rolling(n_out).min()
    enter = (u >= hi).to_numpy()
    exit_ = (u <= lo).to_numpy() & hi.notna().to_numpy()
    return pd.Series(_state_machine(enter, exit_), index=u.index)


def sig_tsmom(u: pd.Series, looks: tuple, how: str) -> pd.Series:
    votes = pd.concat([(u / u.shift(k) - 1).gt(0).astype(float).where(u.shift(k).notna(), 1.0) for k in looks],
                      axis=1).mean(axis=1)
    return votes if how == "partial" else (votes > 0.5).astype(float)


def sig_trail(p: pd.Series, kind: str, x: float, k_reentry: int) -> pd.Series:
    """Trailing stop on the leveraged ETF's own daily closes.
    kind 'pct': exit when close < peak*(1-x); kind 'atr': exit when close < peak - x*ATR20 (close-to-close ATR).
    peak = highest close since entry. Re-enter when the close makes a new k_reentry-day closing high."""
    v = p.to_numpy(dtype=float)
    hik = p.rolling(k_reentry).max().to_numpy()
    atr = p.diff().abs().rolling(20).mean().to_numpy()
    st, peak, out = 1.0, v[0], np.empty(len(v))
    for i in range(len(v)):
        if st == 1.0:
            peak = max(peak, v[i])
            lvl = peak * (1 - x) if kind == "pct" else (peak - x * atr[i] if not np.isnan(atr[i]) else -np.inf)
            if v[i] < lvl:
                st = 0.0
        elif not np.isnan(hik[i]) and v[i] >= hik[i]:
            st, peak = 1.0, v[i]
        out[i] = st
    return pd.Series(out, index=p.index)


def sig_score_band(u: pd.Series, n: int, b: float) -> pd.Series:
    """Partial exposure: linear in distance to SMA; 0 at SMA*(1-b), 1 at SMA*(1+b)."""
    s = u.rolling(n).mean()
    return ((u / s - 1 + b) / (2 * b)).clip(0, 1).fillna(1.0)


def sig_score_multi(u: pd.Series, ns=(50, 100, 200)) -> pd.Series:
    return pd.concat([(u > u.rolling(n).mean()).astype(float).where(u.rolling(n).mean().notna(), 1.0)
                      for n in ns], axis=1).mean(axis=1)


def sig_loss_stop(p: pd.Series, k: int, x: float, cool: int) -> pd.Series:
    """If the k-day return of the leveraged ETF < -x, stay out for `cool` trading days (re-armed by new triggers)."""
    trig = (p / p.shift(k) - 1 < -x).to_numpy()
    out, left = np.empty(len(p)), 0
    for i in range(len(p)):
        if trig[i]:
            left = cool
        out[i] = 0.0 if left > 0 else 1.0
        left = max(left - 1, 0)
    return pd.Series(out, index=p.index)


def sig_vix_ts(thr: float) -> pd.Series:
    c = L.close()
    return (c["^VIX"] / c["^VIX3M"] <= thr).astype(float)


# ----------------------------------------------------------------------------- strategy builder
def build(family: str, basket: tuple, mode: str, tv: float | None = None, **p) -> pd.DataFrame:
    c = L.close()
    base = base_g1(tv) if basket == G1_BASKET else base_g2(basket=basket)
    M = {}
    for a in basket:
        u, px = c[L.UND[a]], c[a]
        if family == "sma_band":
            m = sig_sma_band(u, p["n"], p["band"], p.get("min_hold", 0))
        elif family == "sma_minhold":
            m = sig_sma_band(u, p["n"], p["band"], p["min_hold"])
        elif family == "ema_cross":
            m = sig_ema_cross(u, p["f"], p["s"])
        elif family == "donchian":
            m = sig_donchian(u, p["n_in"], p["n_out"])
        elif family == "tsmom":
            m = sig_tsmom(u, p["looks"], p["how"])
        elif family in ("trail_pct", "trail_atr"):
            m = sig_trail(px, family[6:], p["x"], p["k"])
        elif family == "score_band":
            m = sig_score_band(u, p["n"], p["b"])
        elif family == "score_multi":
            m = sig_score_multi(u)
        elif family == "loss_stop":
            m = sig_loss_stop(px, p["k"], p["x"], p["cool"])
        elif family == "vix_ts":
            m = sig_vix_ts(p["thr"])
        elif family == "ema_vix":                                   # EMA crossover AND VIX term-structure filter
            m = sig_ema_cross(u, p["f"], p["s"]) * sig_vix_ts(p["thr"])
        else:
            raise ValueError(family)
        M[a] = m
    return combine(base, pd.DataFrame(M), mode)


def grid() -> list[dict]:
    """The complete, pre-declared search grid (every entry is one configuration counted)."""
    G = []

    def add(family, basket, mode, tv=None, **p):
        G.append(dict(family=family, basket=basket, mode=mode, tv=tv, **p))

    for basket, tvs in ((G1_BASKET, (0.30, 0.40)), (G2_BASKET, (None,))):
        for tv in tvs:
            for n in (100, 150, 200):                                       # SMA with hysteresis buffer
                for band in (0.0, 0.02, 0.04):
                    for mode in ("W", "XF"):
                        add("sma_band", basket, mode, tv, n=n, band=band)
            for f, s in ((10, 50), (20, 100), (50, 200)):                   # dual EMA crossover
                for mode in ("W", "XF"):
                    add("ema_cross", basket, mode, tv, f=f, s=s)
            for ni, no in ((50, 20), (100, 20), (100, 50), (200, 50)):      # Donchian breakout
                for mode in ("D", "XF"):
                    add("donchian", basket, mode, tv, n_in=ni, n_out=no)
            for looks in ((21, 63, 126), (63, 126, 252), (126, 252), (252,)):  # time-series momentum vote
                for how in ("partial", "majority"):
                    add("tsmom", basket, "W", tv, looks=looks, how=how)
            for x in (0.20, 0.30, 0.40):                                    # % trailing stop, re-entry on k-day high
                for k in (10, 20):
                    add("trail_pct", basket, "D", tv, x=x, k=k)
            for x in (3.0, 5.0, 7.0):                                       # ATR (chandelier) trailing stop
                for k in (10, 20):
                    add("trail_atr", basket, "D", tv, x=x, k=k)
            for n in (100, 200):                                            # partial exposure trend score
                for b in (0.02, 0.05, 0.10):
                    for mode in ("W", "D"):
                        add("score_band", basket, mode, tv, n=n, b=b)
            for mode in ("W", "D"):
                add("score_multi", basket, mode, tv)
            for k, x in ((5, 0.15), (5, 0.25), (10, 0.20), (10, 0.30)):     # N-day loss stop + cooldown
                for cool in (10, 20):
                    add("loss_stop", basket, "D", tv, k=k, x=x, cool=cool)
            for h in (10, 20):                                              # minimum hold on SMA200 +-2%
                add("sma_minhold", basket, "D", tv, n=200, band=0.02, min_hold=h)
            for thr in (1.0, 1.05, 1.10):                                   # VIX term-structure exit
                add("vix_ts", basket, "XF", tv, thr=thr)
    # ---- round 2 (declared after reading round-1 DESIGN results only; holdout untouched). Extends grid edges
    # (VIX threshold, loss-stop cooldown), checks the XF timing for the VIX rule, and one 2-rule combination.
    for basket, tvs in ((G1_BASKET, (0.30, 0.40)), (G2_BASKET, (None,))):
        for tv in tvs:
            for thr in (1.15, 1.20):
                add("vix_ts", basket, "XF", tv, thr=thr)
            add("vix_ts", basket, "D", tv, thr=1.10)
            add("ema_vix", basket, "XF", tv, f=50, s=200, thr=1.10)
            for x in (0.20, 0.30):
                add("loss_stop", basket, "D", tv, k=10, x=x, cool=5)
    return G


def label(cfg: dict) -> str:
    b = "G1" if cfg["basket"] == G1_BASKET else "G2"
    ps = {k: v for k, v in cfg.items() if k not in ("family", "basket", "mode", "tv")}
    tv = f" tv={cfg['tv']:.2f}" if cfg["tv"] is not None else ""
    return f"{b} {cfg['family']} {cfg['mode']}{tv} " + " ".join(f"{k}={v}" for k, v in ps.items())


def _strategy(cfg):
    kw = {k: v for k, v in cfg.items() if k not in ("family", "basket", "mode", "tv")}
    return build(cfg["family"], cfg["basket"], cfg["mode"], cfg["tv"], **kw)


# ----------------------------------------------------------------------------- FINALISTS (frozen after design search)
# Filled from the design ranking with the pre-registered rule (see module docstring). main() asserts that a fresh
# run of the search selects exactly these, so the file stays honest if re-run.
FINALISTS = [
    # 1) G2 Turbo basket, each sleeve flat (100% BIL) when VIX/VIX3M > 1.10; exit any day, re-enter on Friday.
    dict(family="vix_ts", basket=G2_BASKET, mode="XF", tv=None, thr=1.10),
    # 2) G1 (TQQQ, 30% vol target), flat when VIX/VIX3M > 1.10; exit any day, re-enter on Friday.
    dict(family="vix_ts", basket=G1_BASKET, mode="XF", tv=0.30, thr=1.10),
    # 3) G1 (TQQQ, 30% vol target), in only while EMA50(QQQ) > EMA200(QQQ); exit any day, re-enter on Friday.
    dict(family="ema_cross", basket=G1_BASKET, mode="XF", tv=0.30, f=50, s=200),
]


def finalist_1() -> pd.DataFrame:
    return _strategy(FINALISTS[0])


def finalist_2() -> pd.DataFrame:
    return _strategy(FINALISTS[1])


def finalist_3() -> pd.DataFrame:
    return _strategy(FINALISTS[2])


# ----------------------------------------------------------------------------- research loop
def search() -> pd.DataFrame:
    rows = []
    for cfg in grid():
        r = L.run(_strategy(cfg))
        s = L.design(r)
        rows.append(dict(label=label(cfg), family=cfg["family"],
                         basket="G1" if cfg["basket"] == G1_BASKET else "G2", objective=L.objective(r),
                         turnover=r.attrs["turnover"][L.DESIGN[0]:L.DESIGN[1]].sum() / 12.8, **s, cfg=cfg))
    return pd.DataFrame(rows)


def pick_finalists(res: pd.DataFrame) -> list[dict]:
    ok = res[np.isfinite(res["objective"])].sort_values("objective", ascending=False)
    taken, out = set(), []
    for _, row in ok.iterrows():
        key = (row["family"], row["basket"])
        if key in taken:
            continue
        taken.add(key)
        out.append(row["cfg"])
        if len(out) == 3:
            break
    return out


FINALIST_RULES = [
    "**finalist_1 (G2 Turbo + VIX term-structure exit).** Sleeves TQQQ/TECL/SOXL/UPRO, each sized every Friday "
    "close at 1/4 x min(1, T/vol20) with T = 45% if its index (QQQ/XLK/SMH/SPY) > SMA150 else 30% (unchanged G2 "
    "Turbo). Overlay: if ^VIX/^VIX3M > 1.10 at any daily close, all sleeves go to 0 (100% BIL) from the next "
    "session; exposure is restored only at a Friday close on which ^VIX/^VIX3M <= 1.10. Params: thr=1.10 "
    "(+ timing mode XF).",
    "**finalist_2 (G1 + VIX term-structure exit).** TQQQ weight = min(1, 30%/vol20) set every Friday close. "
    "Overlay: if ^VIX/^VIX3M > 1.10 at any daily close, weight -> 0 (BIL) from the next session; re-enter only at a "
    "Friday close with ^VIX/^VIX3M <= 1.10. Params: tv=0.30, thr=1.10 (+ timing mode XF).",
    "**finalist_3 (G1 + EMA 50/200 crossover on QQQ).** TQQQ weight = min(1, 30%/vol20) set every Friday close. "
    "Overlay: if EMA50(QQQ) <= EMA200(QQQ) at any daily close, weight -> 0 (BIL) from the next session; re-enter "
    "only at a Friday close with EMA50 > EMA200 (EMAs: span, adjust=False). Params: tv=0.30, fast=50, slow=200 "
    "(+ timing mode XF).",
]

VERDICT = """\
**No. Nothing in this area beat the baseline on design AND held up on holdout. Recommendation: do not add an
entry/exit overlay; keep G1 / G2 Turbo vol sizing as is.**

* Design edges were small and fragile. The best G1 overlays lift design Calmar from 0.771 to 0.80 (+0.03); that is
  well inside what picking the best of 255 configs on one 13-year path produces by chance. The VIX rule peaks
  sharply at thr = 1.10 (1.05 -> 0.63, 1.15 -> 0.77) and its whole design gain comes from two events (Aug 2011,
  Mar 2020); in most other years it costs return. The EMA 50/200 gain comes from 2018 and 2022 and is paid for in
  2011, 2016 and 2019.
* Holdout, validation 2023-25: all three finalists trail their baseline. finalist_1 44.6% CAGR / -45.4% DD vs
  G2 Turbo 53.6% / -39.7%; finalist_2 44.5% / -33.0% vs G1 52.0% / -30.8%; finalist_3 35.7% / -30.8% (it missed
  most of the early-2023 rally while the 2022 death cross was still in force, then the April-2025 rebound).
  The VIX exit fired during the Aug-2024 and Apr-2025 panics, sold near the low and re-entered only on the
  next Friday, after the V-shaped rebound (e.g. TQQQ's 9-Apr-2025 jump). For G2 that also made drawdown worse.
* Lockbox 2026: finalist_2 6.7% vs G1 13.2% (the VIX exit in Nov 2026 again whipsawed); finalist_1 22.4% vs
  G2 Turbo 30.5%; finalist_3 is identical to G1 (no EMA cross in 2026).
* Full period: G1 Calmar 0.86, G2 Turbo 0.86 vs finalists 0.75 / 0.84 / 0.82.
* Takeaway for other agents: with weekly 20-day vol targeting already cutting exposure in turbulent markets, on/off
  timing rules on 3x ETFs mostly add whipsaw and turnover. The extra losses come from missing sharp rebounds,
  which is exactly when vol sizing has already shrunk the position. Any further work on timing should be judged
  by whether it avoids selling into V-bottoms, not only by whether it trims slow bear markets."""


def _fmt(s):
    return (f"{s['cagr']*100:.1f}% | {s['max_dd']*100:.1f}% | {s['sharpe']:.2f} | {s['sortino']:.2f} | "
            f"{s['calmar']:.2f} | {s['pf_weekly']:.2f}")


def write_report(res: pd.DataFrame, picked: list[dict]) -> None:
    H = "| CAGR | max DD | Sharpe | Sortino | Calmar | PF wk |"
    S = "|---:|---:|---:|---:|---:|---:|"
    base = {"G1 (baseline)": L.g1(), "G2 Turbo (baseline)": L.g2_turbo()}
    fins = {"finalist_1": finalist_1(), "finalist_2": finalist_2(), "finalist_3": finalist_3()}
    R = {k: L.run(W) for k, W in {**base, **fins}.items()}
    ho = {k: L.holdout(r) for k, r in R.items()}          # the ONE holdout evaluation per finalist
    n1 = len(grid()) - 18
    out = ["# Entry / exit rules on top of vol sizing (G1 / G2 Turbo)", "",
           "Script: `research_loop/agents/entry_exit.py` (re-runnable: `python -m research_loop.agents.entry_exit`). "
           "Full design table: `reports/tqqq/agents/entry_exit_design.csv`. Engine, costs (0.15%/turnover), INR "
           "conversion and protocol from `research_loop/g2_lab.py`.", "",
           "## Search", "",
           f"* **Configurations tested on design: {len(res)}** ({n1} in round 1 + 18 in round 2; round 2 was declared "
           "after reading round-1 design results only: it extended grid edges of the VIX threshold and loss-stop "
           "cooldown, tested daily vs exit-fast/enter-slow timing for the VIX rule, and one 2-rule combination).",
           "* Families (each applied to G1 at tv 30% and 40%, and to the G2 Turbo basket per sleeve with the sleeve's own "
           "index): SMA with hysteresis band (n 100/150/200, band 0/2/4%), dual-EMA crossover, Donchian breakout, "
           "time-series-momentum vote (on/off or partial), % trailing stop and ATR (chandelier) stop on the ETF's "
           "own closes with k-day-high re-entry, partial trend score (distance to SMA, or share of 50/100/200 SMAs), "
           "N-day-loss stop with cooldown, minimum-hold SMA200 +-2%, VIX/VIX3M term-structure exit, EMA+VIX combo.",
           "* Timing modes: W (all Friday), D (exit/entry any day, vol size weekly), XF (exit any day, enter Fridays).",
           f"* Only **{int(np.isfinite(res.objective).sum())} of {len(res)}** configs pass the objective's constraints "
           "(design CAGR >= 25% and Sortino >= G1's 1.249). Every SMA-band, Donchian, TSMOM, trailing-stop (% and ATR), "
           "trend-score and min-hold variant fails: on 3x ETFs that are already vol-scaled, trend exits whipsaw "
           "(2011, 2015-16, 2018-19) and cost more CAGR than they save in drawdown. Only the VIX term-structure "
           "exit, short-window loss stops and the slow EMA 50/200 cross survive the constraints.",
           "", "Best design objective (Calmar, constrained) by family:", "",
           "| family | basket | n configs | n passing | best Calmar (unconstrained) | best objective |",
           "|---|---|---:|---:|---:|---:|"]
    for (fam, b), g in res.groupby(["family", "basket"]):
        bo = g.objective.max()
        out.append(f"| {fam} | {b} | {len(g)} | {int(np.isfinite(g.objective).sum())} | {g.calmar.max():.3f} | "
                   f"{bo:.3f} |" if np.isfinite(bo) else
                   f"| {fam} | {b} | {len(g)} | 0 | {g.calmar.max():.3f} | fails |")
    out += ["", "## Top 10 on design (2010-03-12 .. 2022-12-31), ranked by objective", "",
            "| config | objective " + H, "|---|---:" + S]
    for k in base:
        out.append(f"| **{k}** | {L.objective(R[k]):.3f} | " + _fmt(L.design(R[k])) + " |")
    top = res.sort_values(["objective", "calmar"], ascending=False).head(10)
    for _, row in top.iterrows():
        out.append(f"| {row.label} | {row.objective:.3f} | " + _fmt(row) + " |")
    out += ["", "(G2 Turbo itself fails the constraint: design Sortino 1.217 < 1.249.)", "",
            "## Finalists (pre-registered rule: best objective per distinct (family, basket); max 3)", ""]
    out += [f"{i+1}. {t}" for i, t in enumerate(FINALIST_RULES)]
    out += ["", "Design neighbourhood (same family/basket, one parameter step away) -- fragility check:", ""]
    for i, f in enumerate(picked):
        fam = f["family"]; bk = "G1" if f["basket"] == G1_BASKET else "G2"
        g = res[(res.family == fam) & (res.basket == bk)]
        if fam == "vix_ts":
            g = g[[c["tv"] == f["tv"] for c in g.cfg]]
            txt = ", ".join(f"thr {c['thr']:.2f} {c['mode']}: {cal:.3f}" for c, cal in zip(g.cfg, g.calmar))
        else:
            g = g[[c["tv"] == f["tv"] for c in g.cfg]]
            txt = ", ".join(f"{c['f']}/{c['s']} {c['mode']}: {cal:.3f}" for c, cal in zip(g.cfg, g.calmar))
        out.append(f"* finalist_{i+1} design Calmar across its grid: {txt}")
    out += ["", "## Holdout (run once per finalist, after selection; nothing re-tuned)", ""]
    for per, nm in (("validation_2023_25", "Validation 2023-2025"), ("lockbox_2026", "Lockbox 2026 (to 2026-12-04)"),
                    ("full", "Full 2010-03-12 .. 2026-12-04")):
        out += [f"### {nm}", "", "| strategy " + H, "|---" + S]
        for k in R:
            out.append(f"| {k} | " + _fmt(ho[k][per]) + " |")
        out.append("")
    out += ["Design-period rows for the same five strategies are in the top-10 table above.", "",
            "## Verdict", "", VERDICT, ""]
    open(OUT_MD, "w").write("\n".join(out))
    for k in R:
        print(k, {p: {m: round(v, 3) for m, v in ho[k][p].items() if m in ("cagr", "max_dd", "sortino", "calmar")}
                  for p in ho[k]})


if __name__ == "__main__":
    res = search()
    print(f"configs tested: {len(res)}")
    res.drop(columns="cfg").to_csv(OUT_CSV, index=False)
    cols = ["label", "objective", "cagr", "max_dd", "sharpe", "sortino", "calmar", "pf_weekly", "turnover"]
    with pd.option_context("display.width", 250, "display.max_colwidth", 80):
        print(res.sort_values("objective", ascending=False)[cols].head(12).round(3).to_string(index=False))
    picked = pick_finalists(res)
    assert picked == FINALISTS, f"search no longer selects the frozen finalists: {picked}"
    write_report(res, picked)
