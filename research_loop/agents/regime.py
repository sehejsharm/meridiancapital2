"""Regime / macro risk signals as continuous vol-target scalers for G1 (TQQQ) and the G2 Turbo basket.

Run from the repo root:   python research_loop/agents/regime.py            (design grid + finalists + holdout + report)
                          python research_loop/agents/regime.py --design   (design grid only, no holdout)
Import:                   from research_loop.agents.regime import finalist_1, finalist_2, finalist_3

Every signal is turned into a "benign" score (positive = risk-on, negative = stress), using data up to and
including the close of the decision day only (rolling windows end at t; g2_lab.run() adds the one-day delay).
Signs are fixed a priori from economics, never flipped after looking at results:
    credit_ief  +z(log HYG/IEF)   high yield outperforming duration-matched Treasuries = benign
    credit_lqd  +z(log HYG/LQD)   high yield outperforming investment grade = benign
    breadth_rsp +z(log RSP/SPY)   equal weight keeping up with cap weight = broad participation = benign
    breadth_iwm +z(log IWM/SPY)   small caps keeping up = benign
    rates       -z(^TNX)          10y yield rising fast vs its window = headwind for long-duration tech
    curve       +z(^TNX - ^IRX)   steepening / positive slope = benign, inversion = stress
    dollar      -z(log UUP)       dollar spike = global risk-off
    commod      -z(log DBC)       commodity surge = inflation / rate pressure on tech
    vrp         log(VIX / SPY 20d realised vol)  implied above realised = normal; realised > implied = stress
    term        log(VIX3M / VIX)  contango = benign, backwardation = stress (continuous, not a binary exit)
    vixlvl      -z(log VIX)       VIX high relative to its own recent history = stress
    season      +1 Nov-Apr, -1 May-Oct (Halloween), used only as a small additive tilt
Score -> scaler:  f = clip(1 + k * score + s * season, 0.5, 1.5);  vol target = base * f.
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
if not os.path.isdir("data/cache/g2"):          # g2_lab uses a path relative to the repo root
    os.chdir(ROOT)

import research_loop.g2_lab as L  # noqa: E402

REPORT = os.path.join(ROOT, "reports/tqqq/agents/regime.md")
RESULTS_CSV = os.path.join(ROOT, "reports/tqqq/agents/regime_design_grid.csv")
BASKET = ("TQQQ", "TECL", "SOXL", "UPRO")

# ----------------------------------------------------------------------------- signal construction


def _c():
    return L.close()


def _z(x: pd.Series, n: int) -> pd.Series:
    """Rolling z-score over the last n days (window ends at t, inclusive)."""
    m = x.rolling(n, min_periods=n).mean()
    s = x.rolling(n, min_periods=n).std()
    return (x - m) / s


def _scaled(x: pd.Series, n: int) -> pd.Series:
    """Keep the sign/level of x (meaningful zero) and scale by its rolling std."""
    return x / x.rolling(n, min_periods=n).std()


def _finish(x: pd.Series) -> pd.Series:
    return x.replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)


def _spy_rv(n=20) -> pd.Series:
    return L.rets()["SPY"].rolling(n).std() * np.sqrt(252) * 100


def raw_signal(name: str, variant) -> pd.Series:
    """Unclipped benign score. variant = lookback n (int) for trend signals, 'z'/'abs' for vol signals."""
    c = _c()
    if name == "credit_ief":
        return _z(np.log(c["HYG"] / c["IEF"]), variant)
    if name == "credit_lqd":
        return _z(np.log(c["HYG"] / c["LQD"]), variant)
    if name == "breadth_rsp":
        return _z(np.log(c["RSP"] / c["SPY"]), variant)
    if name == "breadth_iwm":
        return _z(np.log(c["IWM"] / c["SPY"]), variant)
    if name == "rates":
        return -_z(c["^TNX"], variant)
    if name == "curve":
        return _z(c["^TNX"] - c["^IRX"], variant)
    if name == "dollar":
        return -_z(np.log(c["UUP"]), variant)
    if name == "commod":
        return -_z(np.log(c["DBC"]), variant)
    if name in ("vrp", "term", "vixlvl"):
        if name == "vrp":
            x = np.log(c["^VIX"] / _spy_rv(20))
        elif name == "term":
            x = np.log(c["^VIX3M"] / c["^VIX"])
        else:
            x = -np.log(c["^VIX"])
        if name == "vixlvl":
            return _z(x, variant)                      # variant = lookback (126 or 252)
        return _z(x, 126) if variant == "z" else _scaled(x, 126)
    raise KeyError(name)


def signal(name: str, variant) -> pd.Series:
    return _finish(raw_signal(name, variant))


def season() -> pd.Series:
    idx = _c().index
    return pd.Series(np.where(np.isin(idx.month, [11, 12, 1, 2, 3, 4]), 1.0, -1.0), index=idx)


def composite(parts: list[tuple[str, object]]) -> pd.Series:
    """Equal-weight average of clipped component scores, rescaled by its own rolling 252d std (no demeaning)."""
    m = pd.concat([signal(n, v) for n, v in parts], axis=1).mean(axis=1)
    sd = m.rolling(252, min_periods=63).std()
    return _finish(m / sd)


TREND_SIGNALS = ["credit_ief", "credit_lqd", "breadth_rsp", "breadth_iwm", "rates", "curve", "dollar", "commod"]
VOL_SIGNALS = ["vrp", "term", "vixlvl"]
VARIANTS = {**{s: (63, 126) for s in TREND_SIGNALS}, "vrp": ("z", "abs"), "term": ("z", "abs"),
            "vixlvl": (126, 252)}
DEFAULT_VARIANT = {**{s: 126 for s in TREND_SIGNALS}, "vrp": "abs", "term": "abs", "vixlvl": 252}

# ----------------------------------------------------------------------------- weight builders


def scaler(score: pd.Series, k: float, s: float = 0.0, lo=0.5, hi=1.5) -> pd.Series:
    return (1 + k * score + s * season()).clip(lo, hi)


def g1_scaled(f: pd.Series, base: float = 0.30) -> pd.DataFrame:
    tv = base * f
    return L.weekly(pd.DataFrame({"TQQQ": (tv / L.vol("TQQQ")).clip(upper=1).fillna(0.0)}))


def g2_scaled(f: pd.Series, mult: float = 1.0, up=0.45, down=0.30, n=150) -> pd.DataFrame:
    c = _c()
    cols = {}
    for a in BASKET:
        u = c[L.UND[a]]
        t = pd.Series(np.where(u > u.rolling(n).mean(), up, down), index=c.index) * mult * f
        cols[a] = (t / L.vol(a)).clip(upper=1).fillna(0.0) / len(BASKET)
    return L.weekly(pd.DataFrame(cols))


def g1_switch(score: pd.Series, hi: float, lo: float) -> pd.DataFrame:
    return g1_scaled(pd.Series(np.where(score > 0, hi, lo), index=score.index), base=1.0)


def g2_switch(score: pd.Series, m_hi: float, m_lo: float) -> pd.DataFrame:
    return g2_scaled(pd.Series(np.where(score > 0, m_hi, m_lo), index=score.index), mult=1.0)


# ----------------------------------------------------------------------------- grid bookkeeping
ROWS: list[dict] = []


def evaluate(cfg: dict, W: pd.DataFrame) -> dict:
    r = L.run(W)
    d = L.design(r)
    row = {**cfg, **{k: d[k] for k in ("cagr", "max_dd", "sharpe", "sortino", "calmar", "pf_weekly")},
           "objective": L.objective(r), "avg_invested": float(W.sum(axis=1)[L.DESIGN[0]:L.DESIGN[1]].mean()),
           "turnover_yr": float(r.attrs["turnover"][L.DESIGN[0]:L.DESIGN[1]].sum() / 12.8)}
    ROWS.append(row)
    return row


def stage_a():
    """Single signals, each as a continuous scaler on G1 (base 30%) and on G2 Turbo (mult 1)."""
    for sig in TREND_SIGNALS + VOL_SIGNALS:
        for v in VARIANTS[sig]:
            sc = signal(sig, v)
            for k in (0.25, 0.5):
                f = scaler(sc, k)
                evaluate({"stage": "A", "strategy": "G1", "rule": "scale", "signals": f"{sig}:{v}", "k": k,
                          "base": 0.30, "season": 0.0}, g1_scaled(f, 0.30))
                evaluate({"stage": "A", "strategy": "G2", "rule": "scale", "signals": f"{sig}:{v}", "k": k,
                          "base": 1.0, "season": 0.0}, g2_scaled(f, 1.0))
    for k in (0.1, 0.2):                                         # seasonality alone, as a mild tilt
        f = scaler(pd.Series(0.0, index=_c().index), 0.0, s=k)
        evaluate({"stage": "A", "strategy": "G1", "rule": "scale", "signals": "season", "k": 0.0, "base": 0.30,
                  "season": k}, g1_scaled(f, 0.30))
        evaluate({"stage": "A", "strategy": "G2", "rule": "scale", "signals": "season", "k": 0.0, "base": 1.0,
                  "season": k}, g2_scaled(f, 1.0))


def top_signals(n=4) -> list[tuple[str, object]]:
    """Best n distinct signals from stage A, ranked by the mean design Calmar over G1 and G2 (design only)."""
    a = pd.DataFrame([r for r in ROWS if r["stage"] == "A" and r["signals"] != "season"])
    a["sig"] = a["signals"].str.split(":").str[0]
    a["var"] = a["signals"].str.split(":").str[1]
    g = a.groupby(["sig", "var"])["calmar"].mean().reset_index().sort_values("calmar", ascending=False)
    out, seen = [], set()
    for _, r in g.iterrows():
        if r["sig"] in seen:
            continue
        seen.add(r["sig"])
        v = r["var"]
        out.append((r["sig"], int(v) if v.isdigit() else v))
        if len(out) == n:
            break
    return out


def composite_sets() -> dict[str, list]:
    d = DEFAULT_VARIANT
    return {
        "macro": [(s, d[s]) for s in ("credit_ief", "breadth_rsp", "rates", "curve", "dollar")],
        "volatility": [(s, d[s]) for s in ("vrp", "term", "vixlvl")],
        "all": [(s, d[s]) for s in TREND_SIGNALS + VOL_SIGNALS],
        "top4": top_signals(4),
    }


def stage_b(sets):
    """Composite scores as continuous scalers."""
    for nm, parts in sets.items():
        sc = composite(parts)
        for k in (0.25, 0.5, 0.75):
            for s in (0.0, 0.1):
                f = scaler(sc, k, s)
                for base in (0.30, 0.35):
                    evaluate({"stage": "B", "strategy": "G1", "rule": "scale", "signals": nm, "k": k, "base": base,
                              "season": s}, g1_scaled(f, base))
                for mult in (1.0, 1.15):
                    evaluate({"stage": "B", "strategy": "G2", "rule": "scale", "signals": nm, "k": k, "base": mult,
                              "season": s}, g2_scaled(f, mult))


def stage_c(sets):
    """Two-target regime switch on the sign of the composite (composite > 0 -> high target)."""
    g1_pairs = ((0.40, 0.25), (0.45, 0.30), (0.50, 0.30), (0.40, 0.20))
    g2_pairs = ((1.2, 0.8), (1.3, 0.7), (1.2, 0.6), (1.4, 0.9))
    for nm, parts in sets.items():
        sc = composite(parts)
        for hi, lo in g1_pairs:
            evaluate({"stage": "C", "strategy": "G1", "rule": "switch", "signals": nm, "k": np.nan, "base": np.nan,
                      "season": 0.0, "hi": hi, "lo": lo}, g1_switch(sc, hi, lo))
        for hi, lo in g2_pairs:
            evaluate({"stage": "C", "strategy": "G2", "rule": "switch", "signals": nm, "k": np.nan, "base": np.nan,
                      "season": 0.0, "hi": hi, "lo": lo}, g2_switch(sc, hi, lo))


def build(row: dict, sets: dict) -> pd.DataFrame:
    """Rebuild the weights for a grid row."""
    sig = row["signals"]
    if row["rule"] == "switch":
        sc = composite(sets[sig])
        return (g1_switch if row["strategy"] == "G1" else g2_switch)(sc, row["hi"], row["lo"])
    if sig == "season":
        sc = pd.Series(0.0, index=_c().index)
    elif sig in sets:
        sc = composite(sets[sig])
    else:
        n, v = sig.split(":")
        sc = signal(n, int(v) if v.isdigit() else v)
    f = scaler(sc, row["k"], row["season"])
    return g1_scaled(f, row["base"]) if row["strategy"] == "G1" else g2_scaled(f, row["base"])


def pick_finalists(df: pd.DataFrame, n=3) -> pd.DataFrame:
    """Top n by design objective, at most one per (strategy, signal set, rule) family (pre-registered)."""
    ok = df[np.isfinite(df["objective"])].sort_values("objective", ascending=False)
    return ok.drop_duplicates(subset=["strategy", "signals", "rule"]).head(n)


# ----------------------------------------------------------------------------- finalists (frozen after design)
# Filled in from the design grid; these exact rules were frozen BEFORE holdout() was called.
FINALISTS: dict = {}


def _frozen(i: int) -> pd.DataFrame:
    if not FINALISTS:
        _load_frozen()
    row = FINALISTS[i]
    sets = {row["signals"]: [tuple(p) for p in row["parts"]]} if row.get("parts") else {}
    return build(row, sets)


def _load_frozen():
    p = os.path.join(ROOT, "reports/tqqq/agents/regime_finalists.json")
    with open(p) as fh:
        for i, row in enumerate(json.load(fh), 1):
            FINALISTS[i] = row


def finalist_1() -> pd.DataFrame:
    return _frozen(1)


def finalist_2() -> pd.DataFrame:
    return _frozen(2)


def finalist_3() -> pd.DataFrame:
    return _frozen(3)


# ----------------------------------------------------------------------------- main
def main(design_only=False):
    ROWS.clear()
    base = {"G1 (30% vt)": L.g1(), "G2 Turbo": L.g2_turbo()}
    for nm, W in base.items():
        evaluate({"stage": "0", "strategy": nm, "rule": "baseline", "signals": "-", "k": np.nan, "base": np.nan,
                  "season": 0.0}, W)
    stage_a()
    sets = composite_sets()
    stage_b(sets)
    stage_c(sets)
    df = pd.DataFrame(ROWS)
    df.to_csv(RESULTS_CSV, index=False)
    n_cfg = len(df) - 2
    print(f"configs evaluated on design (excl. 2 baselines): {n_cfg}")
    print("top4 set from stage A:", sets["top4"])
    cols = ["stage", "strategy", "rule", "signals", "k", "base", "season", "hi", "lo", "cagr", "max_dd", "sharpe",
            "sortino", "calmar", "pf_weekly", "objective"]
    pd.set_option("display.width", 250)
    print(df.sort_values("objective", ascending=False)[cols].head(20).round(3).to_string())
    fin = pick_finalists(df)
    print("\nFINALISTS (frozen):")
    print(fin[cols].round(3).to_string())
    frozen = []
    for _, r in fin.iterrows():
        row = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in r.items()
               if k in ("strategy", "rule", "signals", "k", "base", "season", "hi", "lo")}
        row["parts"] = sets.get(r["signals"])
        frozen.append(row)
    with open(os.path.join(ROOT, "reports/tqqq/agents/regime_finalists.json"), "w") as fh:
        json.dump(frozen, fh, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    if design_only:
        return df, fin, sets, None
    # ---- holdout: called exactly once per finalist (and for the two untuned baselines, for reference)
    FINALISTS.clear()
    _load_frozen()
    ho = {"G1 (30% vt)": L.holdout(L.run(base["G1 (30% vt)"])), "G2 Turbo": L.holdout(L.run(base["G2 Turbo"]))}
    for i, fn in ((1, finalist_1), (2, finalist_2), (3, finalist_3)):
        if i in FINALISTS:
            ho[f"finalist_{i}"] = L.holdout(L.run(fn()))
    write_report(df, fin, sets, ho, n_cfg)
    return df, fin, sets, ho


def _fmt_rule(r: dict, sets: dict) -> str:
    parts = sets.get(r["signals"])
    comp = (" composite of " + ", ".join(f"{n}({v})" for n, v in parts)) if parts else f" signal {r['signals']}"
    if r["rule"] == "switch":
        if r["strategy"] == "G1":
            return (f"G1 regime switch on{comp}: TQQQ weight = min(1, T / 20d vol), T = {r['hi']:.0%} if composite "
                    f"> 0 else {r['lo']:.0%}; weekly (Friday close), rest BIL.")
        return (f"G2 Turbo regime switch on{comp}: each sleeve target = (45% if index > SMA150 else 30%) x "
                f"({r['hi']} if composite > 0 else {r['lo']}); sleeve weight = 1/4 min(1, target / 20d vol); weekly.")
    f = f"f = clip(1 + {r['k']} x score" + (f" + {r['season']} x season" if r["season"] else "") + ", 0.5, 1.5)"
    if r["strategy"] == "G1":
        return f"G1 scaled by{comp}: {f}; TQQQ weight = min(1, {r['base']:.0%} x f / 20d vol); weekly, rest BIL."
    return (f"G2 Turbo scaled by{comp}: {f}; each sleeve target = (45% if index > SMA150 else 30%) x {r['base']} "
            f"x f; sleeve weight = 1/4 min(1, target / 20d vol); weekly, rest BIL.")


def _best_g2(df) -> str:
    g = df[(df["strategy"] == "G2") & np.isfinite(df["objective"])].sort_values("objective", ascending=False)
    if g.empty:
        return "none passed the constraints"
    r = g.iloc[0]
    return (f"{r['stage']} {r['rule']} {r['signals']} k={r['k']} mult={r['base']} (design CAGR {r['cagr']:.1%}, "
            f"max DD {r['max_dd']:.1%}, Sortino {r['sortino']:.2f}, Calmar {r['calmar']:.2f})")


def write_report(df, fin, sets, ho, n_cfg):
    def pct(x):
        return f"{x * 100:.1f}%"

    def line(name, s):
        return (f"| {name} | {pct(s['cagr'])} | {pct(s['max_dd'])} | {s['sharpe']:.2f} | {s['sortino']:.2f} | "
                f"{s['calmar']:.2f} | {s['pf_weekly']:.2f} |")

    hdr = "| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |\n|---|---|---|---|---|---|---|"
    base_rows = df[df["stage"] == "0"]
    top = df[df["stage"] != "0"].sort_values(["objective", "calmar"], ascending=False).head(10)
    out = ["# Regime and macro risk signals (agent: regime)", "",
           "Script: `research_loop/agents/regime.py` (re-runnable: `python research_loop/agents/regime.py`). "
           "Full design grid: `reports/tqqq/agents/regime_design_grid.csv`; frozen finalists: "
           "`reports/tqqq/agents/regime_finalists.json`.", "",
           "## Method", "",
           "Each macro/regime signal is converted to a benign score (positive = risk-on) with a sign fixed a priori "
           "(see the script docstring), clipped to [-3, 3], using only data up to the decision-day close. The score "
           "scales the vol target continuously: `f = clip(1 + k*score + s*season, 0.5, 1.5)`, target = base x f "
           "(G1: base 30%/35%; G2 Turbo: each sleeve's 45%/30% SMA150 target x mult x f). Composites average the "
           "component scores (no single signal is fitted) and rescale by the composite's own rolling 252d std. "
           "A second rule family switches between two targets on the sign of the composite. All decisions are "
           "weekly (Friday close), executed via `g2_lab.run()` (one-day delay, 0.15% cost, INR).", "",
           "Stages: A = 11 single signals x 2 variants x k{0.25,0.5} on G1 and G2, plus Halloween tilt alone; "
           "B = 4 composites (macro, volatility, all, top4 = best 4 distinct signals from stage A by design Calmar) "
           "x k{0.25,0.5,0.75} x season{0,0.1} x base{2} on G1 and G2; C = 4 composites x 4 (hi, lo) target pairs "
           "on G1 and G2.", "",
           f"**Configurations evaluated on design: {n_cfg}** (plus the 2 baselines). Top-4 set chosen in stage A: "
           f"{', '.join(f'{a}({b})' for a, b in sets['top4'])}.", "",
           f"Configs passing the constraints (CAGR >= 25%, Sortino >= G1's {L.baseline_design()['sortino']:.3f}): "
           f"{int(np.isfinite(df[df['stage'] != '0']['objective']).sum())} of {n_cfg}; of those, beating G1's "
           f"design Calmar {L.baseline_design()['calmar']:.3f}: "
           f"{int((df[df['stage'] != '0']['objective'] > L.baseline_design()['calmar']).sum())}.", "",
           "## Top 10 design results (2010-03-12 .. 2022-12-31)", "", hdr]
    for _, b in base_rows.iterrows():
        out.append(line(f"**baseline {b['strategy']}**", b))
    for _, r in top.iterrows():
        tag = (f"{r['stage']} {r['strategy']} {r['rule']} {r['signals']} "
               + (f"k={r['k']} base={r['base']} s={r['season']}" if r["rule"] == "scale"
                  else f"hi={r['hi']} lo={r['lo']}"))
        out.append(line(tag + ("" if np.isfinite(r["objective"]) else " (fails constraint)"), r))
    out += ["", "## Finalists (frozen on design before any holdout call)", ""]
    for i, (_, r) in enumerate(fin.iterrows(), 1):
        out.append(f"**finalist_{i}()** - {_fmt_rule(r, sets)}  ")
        out.append(f"Design: CAGR {pct(r['cagr'])}, max DD {pct(r['max_dd'])}, Sharpe {r['sharpe']:.2f}, "
                   f"Sortino {r['sortino']:.2f}, Calmar {r['calmar']:.2f}, PF wk {r['pf_weekly']:.2f}, "
                   f"avg invested {r['avg_invested']:.0%}, turnover {r['turnover_yr']:.1f}x/yr.")
        out.append("")
    out += ["Signal definitions used by the finalists (all windows end at the decision-day close; z(x, n) = "
            "(x - mean_n) / std_n, clipped to [-3, 3], 0 during warm-up):", "",
            "- breadth_iwm(63) = z(log(IWM/SPY), 63)",
            "- breadth_rsp(126) = z(log(RSP/SPY), 126)",
            "- rates(126) = -z(^TNX, 126)   (10y yield above its 126d mean = negative score)",
            "- vrp(z) = z(log(^VIX / SPY 20d realised vol in %), 126)",
            "- composite = mean of the component scores / its own rolling 252d std (63d min), clipped to [-3, 3]",
            "",
            "Tunable parameters: finalist_2 has 3 (lookback 63, k 0.5, base 30%). finalist_1 has 2 numeric "
            "(k 0.5, base 30%) plus the discrete stage-A choice of the 4 components and their variants; "
            "finalist_3 has 2 numeric (40% / 20%) plus the same component choice. Fixed constants (clip +/-3, "
            "f in [0.5, 1.5], 252d rescale, 20d vol, weekly Friday decisions) were set before the search. The "
            "component selection is the main degree of freedom and the main overfitting risk.", "",
            f"Best G2-basket result: {_best_g2(df)}; it did not make the top 3 by objective.", ""]
    out += ["## Holdout (called once per finalist)", ""]
    for per, label in (("validation_2023_25", "Validation 2023-2025"), ("lockbox_2026", "Lockbox 2026 (to Dec 4)"),
                       ("full", "Full 2010-2026")):
        out += [f"### {label}", "", hdr]
        for nm, h in ho.items():
            out.append(line(nm, h[per]))
        out.append("")
    out += ["## Verdict", "", VERDICT_PLACEHOLDER, ""]
    with open(REPORT, "w") as fh:
        fh.write("\n".join(out))
    print(f"\nreport written: {REPORT}")
    for nm, h in ho.items():
        print(nm, {p: {k: round(v, 3) for k, v in h[p].items() if k in ("cagr", "max_dd", "sharpe", "sortino",
                                                                           "calmar")} for p in h})


VERDICT_PLACEHOLDER = """\
Written after the single holdout pass; nothing was re-tuned afterwards (re-running the script re-computes the same
frozen rules and the same numbers).

**Mostly a negative result for macro signals, with one partial exception (breadth).**

1. *Design*: of 11 pre-specified macro/regime signals, only breadth (IWM/SPY, and weakly RSP/SPY and the 10y-yield
   trend) improved G1's design Calmar of 0.77. Credit (HYG/IEF, HYG/LQD), curve slope, dollar, commodities,
   VIX term structure, VRP and VIX level as continuous scalers all left Calmar at or below G1's (0.41-0.74 on G1).
   The pre-specified composites (all 11 signals, the volatility trio) were worse than G1; the "macro" composite was
   roughly equal. Halloween tilt alone: 0.66, i.e. harmful. Two-target regime switches were worse than continuous
   scaling on G1 for every signal set (on G2 the macro-composite switch, Calmar 0.85, was the one exception). The best design results all come from the "top4" composite, whose membership was
   itself chosen on design data (selection bias on top of the 220-config search), so its 1.29 design Calmar is
   optimistic.
2. *Holdout, risk*: all three finalists had smaller drawdowns than G1 in both holdout windows (2023-25: -26% to
   -28% vs -31%; 2026: -23% to -27% vs -29%). That part generalised.
3. *Holdout, return*: inconsistent. finalist_1 (top4 composite) and finalist_3 (top4 switch) matched/beat G1 in
   2023-25 (Calmar ~2.0 vs 1.69) but were flat in 2026 (CAGR ~0% vs G1 +13%, G2 Turbo +31%): the composite,
   driven mainly by the 10y-yield component, stayed negative through the Apr-Oct 2026 rally and kept them
   under-invested (avg 45% invested vs G1's 53%). finalist_2 (IWM/SPY breadth
   alone) did the opposite: worse than G1 in 2023-25 (CAGR 40% vs 52%, Calmar 1.44 vs 1.69) but better in 2026
   (CAGR 26.5%, DD -24%, Calmar 1.09 vs 0.46). No finalist beat G1 in both holdout windows on Calmar.
   Full-period figures include the design years and are therefore flattering.

**Recommendation**: do not replace G1/G2 Turbo with any of these rules on this evidence. The one idea worth carrying
forward is breadth (small-cap / equal-weight relative strength) as a mild drawdown dampener, ideally tested as one
input in a pre-registered blend rather than tuned further here. Macro signals (credit, curve, dollar, commodities)
should be considered failed for this account: they did not even help in-sample.
"""

if __name__ == "__main__":
    main(design_only="--design" in sys.argv)
