"""Round-2 agent: LEVERAGE MECHANICS AND OPTIMAL EXPOSURE (TQQQ / QLD / QQQ, long-only, INR).

Run from the repo root:   python -m research_loop.agents2.leverage          (full search + report tables)
Import:                   from research_loop.agents2.leverage import finalist_1, finalist_2, finalist_3

Framing. Every Nasdaq rule here is written as a target *effective index exposure* E_t (units of QQQ), then
implemented with a mix of 1x/2x/3x funds; the unused capital goes to UUP (as in G3).
    G3 implicitly targets E = 3 * min(1, 0.30 f / vol20(TQQQ)) ~= 0.30 f / vol20(QQQ), capped at 3.
Growth-optimal (Kelly) exposure on the index is E* = mu / sigma^2. A constant-Sharpe forecast (mu ~ sigma)
gives the vol-target rule E ~ 1/sigma (G3); a constant-mu forecast gives E ~ 1/sigma^2 (Moreira-Muir style,
"lever up only in calm markets", Gayed-Bilello). We parameterise
    E_t = clip( Eref * f_t * (0.15 / sigma_t)^p , 0, Emax )
Eref = exposure at 15% QQQ vol (G3 ~ 2.0), p = vol-scaling power (1 = vol target, 2 = Kelly with flat mu),
f_t = mu-forecast scaler (G3 breadth: clip(1 + 0.5 z63(log IWM/SPY), 0.5, 1.5)), Emax = exposure cap.

Mechanics note. g3_lab.run() re-sets the target weights every day (it holds W.shift(1)), so intra-week drift
of daily-reset funds is not simulated and is not charged. With a daily rebalanced portfolio the volatility
drag is a function of E only (log growth ~ E mu - E^2 sigma^2 / 2), so 0.5 TQQQ and 0.75 QLD differ only by fund
carry (fees + swap financing) and by what the idle capital earns. `drift_run()` below re-simulates finalists
with true weekly buy-and-hold drift as a realism check (not used for selection).

Signals on day t use closes up to t only (rolling windows end at t); run() adds the one-day execution delay.
No metric is ever computed before 2010-01-01; rolling inputs look back at most 252 trading days.
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

import research_loop.g3_lab as L  # noqa: E402

OUT_DIR = os.path.join(ROOT, "reports/tqqq/agents2")
CSV = os.path.join(OUT_DIR, "leverage_design.csv")
SIG0 = 0.15          # anchor vol for Eref (fixed, not tuned)
LEV = {"QQQ": 1, "QLD": 2, "TQQQ": 3}

# ----------------------------------------------------------------------------- inputs (close-t information only)


def qvol(n: int = 20) -> pd.Series:
    return L.vol("QQQ", n)


def vol_input(kind: str = "q20") -> pd.Series:
    """Annualised QQQ-equivalent vol forecast."""
    q = L.P()["QQQ"]
    if kind == "q20":
        return qvol(20)
    if kind == "t20":                      # fund vol (G3 uses this) expressed per unit of index exposure
        return L.vol("TQQQ", 20) / 3
    if kind == "q10":
        return qvol(10)
    if kind == "q40":
        return qvol(40)
    if kind == "ew10":                     # EWMA, half-life 10 days
        return np.sqrt((q ** 2).ewm(halflife=10, min_periods=20).mean() * 252)
    if kind == "max1040":                  # react fast to spikes, remember slowly
        return np.maximum(qvol(10), qvol(40))
    if kind == "vixblend":                 # 50/50 realised and VIX scaled by trailing 252d median realised/implied
        v = L.P()["VIX"] / 100
        beta = (qvol(20) / v).rolling(252).median()
        return 0.5 * qvol(20) + 0.5 * v * beta
    raise ValueError(kind)


def breadth_f(k: float = 0.5, n: int = 63) -> pd.Series:
    return (1 + k * L.breadth_z(n)).clip(0.5, 1.5)


def tsmom_z(n: int) -> pd.Series:
    """t-stat of the mean daily QQQ log return over n days, clipped +-3 (trend strength)."""
    lr = np.log1p(L.P()["QQQ"])
    z = lr.rolling(n).mean() / (lr.rolling(n).std() / np.sqrt(n))
    return z.clip(-3, 3).fillna(0.0)


def sma_z(n: int = 200) -> pd.Series:
    """distance of QQQ to its n-day SMA in units of 20d vol over a quarter, clipped +-3."""
    p = L.px("QQQ")
    d = np.log(p / p.rolling(n).mean())
    return (d / (qvol(20) * np.sqrt(63 / 252))).clip(-3, 3).fillna(0.0)


def score_f(kind: str, k: float = 0.5) -> pd.Series:
    if kind == "breadth":
        z = L.breadth_z(63)
    elif kind == "none":
        return pd.Series(1.0, index=L.P().index)
    elif kind == "ts126":
        z = tsmom_z(126)
    elif kind == "ts252":
        z = tsmom_z(252)
    elif kind == "b+ts126":
        z = 0.5 * (L.breadth_z(63) + tsmom_z(126))
    elif kind == "b+sma":
        z = 0.5 * (L.breadth_z(63) + sma_z(200))
    else:
        raise ValueError(kind)
    return (1 + k * z).clip(0.5, 1.5)


def exposure(Eref=2.0, p=1.0, Emax=3.0, vol="q20", score="breadth", k=0.5, cap=None) -> pd.Series:
    """Daily target effective QQQ exposure (before the weekly sampling)."""
    s = vol_input(vol)
    E = (Eref * score_f(score, k) * (SIG0 / s) ** p).clip(0, Emax)
    if cap is not None:
        cond, emax2 = cap
        E = E.where(~regime(cond), np.minimum(E, emax2))
    return E.fillna(0.0)


def regime(cond: str) -> pd.Series:
    P = L.P()
    if cond == "vol25":
        return qvol(20) > 0.25
    if cond == "vol30":
        return qvol(20) > 0.30
    if cond == "vix25":
        return P["VIX"] > 25
    if cond == "sma200":
        p = L.px("QQQ")
        return p < p.rolling(200).mean()
    raise ValueError(cond)


# ----------------------------------------------------------------------------- implementation of E with funds


def implement(E: pd.Series, how: str = "tqqq", rest: str = "UUP") -> pd.DataFrame:
    """Turn daily target exposure into fund weights (sum <= 1); the remainder goes to `rest`."""
    E = E.clip(lower=0)
    W = pd.DataFrame(0.0, index=E.index, columns=["QQQ", "QLD", "TQQQ"])
    if how == "tqqq":                                  # max leverage fund, max idle capital (G3 style)
        W["TQQQ"] = (E / 3).clip(upper=1)
    elif how == "qld":                                 # 2x only (E <= 2)
        W["QLD"] = (E / 2).clip(upper=1)
    elif how == "minlev":                              # lowest-leverage pair that can deliver E with 100% capital
        e = E.clip(upper=3)
        lo = e <= 1
        mid = (e > 1) & (e <= 2)
        hi = e > 2
        W.loc[lo, "QQQ"] = e[lo]
        W.loc[mid, "QLD"] = e[mid] - 1                 # x QLD + (1-x) QQQ: 2x + 1 - x = e
        W.loc[mid, "QQQ"] = 2 - e[mid]
        W.loc[hi, "TQQQ"] = e[hi] - 2                  # y TQQQ + (1-y) QLD: 3y + 2 - 2y = e
        W.loc[hi, "QLD"] = 3 - e[hi]
    elif how.startswith("hv"):                         # hvXX: QLD when QQQ vol > XX%, else TQQQ
        thr = int(how[2:]) / 100
        hv = qvol(20) > thr
        W.loc[~hv, "TQQQ"] = (E[~hv] / 3).clip(upper=1)
        W.loc[hv, "QLD"] = (E[hv] / 2).clip(upper=1)
    else:
        raise ValueError(how)
    W[rest] = (1 - W.sum(axis=1)).clip(lower=0)
    return W


def weekly_band(W: pd.DataFrame, E: pd.Series, band: float) -> pd.DataFrame:
    """Friday decisions; only re-trade when the target exposure moved more than `band` (E units) from the held one."""
    fri = W.index.dayofweek == 4
    out = W.copy() * np.nan
    held_E, held_row = None, None
    for i, d in enumerate(W.index):
        if not fri[i]:
            continue
        e = E.iloc[i]
        if held_E is None or abs(e - held_E) > band or (e == 0) != (held_E == 0):
            held_E, held_row = e, W.iloc[i]
        out.iloc[i] = held_row.values
    return out.ffill().fillna(0.0)


def daily_band(W: pd.DataFrame, E: pd.Series, rel: float) -> pd.DataFrame:
    """Decide every day; re-trade only when target exposure differs from the held one by more than rel * held."""
    out = W.copy() * np.nan
    held_E, held_row = None, None
    Ev = E.values
    for i in range(len(W)):
        e = Ev[i]
        if held_E is None or abs(e - held_E) > rel * max(held_E, 0.05):
            held_E, held_row = e, W.iloc[i].values
        out.iloc[i] = held_row
    return out.fillna(0.0)


def on_day(W: pd.DataFrame, dow: int) -> pd.DataFrame:
    return W.where(pd.Series(W.index.dayofweek == dow, index=W.index), np.nan).ffill().fillna(0.0)


def build(Eref=2.0, p=1.0, Emax=3.0, vol="q20", score="breadth", k=0.5, cap=None, how="tqqq",
          rest="UUP", band=0.0, dband=0.0, dow=4) -> pd.DataFrame:
    E = exposure(Eref, p, Emax, vol, score, k, cap)
    W = implement(E, how, rest)
    if dband > 0:
        return daily_band(W, E, dband)
    if band > 0:
        assert dow == 4
        return weekly_band(W, E, band)
    return on_day(W, dow)


def n_params(m: dict) -> int:
    """Numbers in the final rule that were chosen by search (this or earlier rounds). Always: Eref (= G3 base),
    breadth k, breadth window n. Structural / fixed a priori (not counted): p = 1 (plain inverse vol), Emax = 3
    (100% in TQQQ, the no-margin limit), 20d vol window, 15% anchor, f clip [0.5, 1.5], SMA length 200."""
    n = 3 if m.get("score", "breadth") != "none" else 1
    n += m.get("p", 1.0) != 1.0
    n += m.get("Emax", 3.0) != 3.0
    if m.get("cap"):
        n += 1 + (m["cap"][0] != "sma200")
    n += m.get("how", "tqqq").startswith("hv")
    n += (m.get("band", 0) > 0) + (m.get("dband", 0) > 0)
    return int(n)


# ----------------------------------------------------------------------------- evaluation bookkeeping

RESULTS: list[dict] = []


def trades_per_year(W: pd.DataFrame, span=L.DESIGN, thr: float = 0.03) -> float:
    """days on which the target weight of any sleeve (incl. BIL remainder) changes by more than thr."""
    W = W.reindex(L.R().index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0).drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1 - W.sum(axis=1)).clip(lower=0)
    ch = (W.diff().abs() > thr).any(axis=1)[span[0]:span[1]]
    return ch.sum() / (len(ch) / 252)


def eff_exposure(W: pd.DataFrame) -> pd.Series:
    return sum(W[c] * l for c, l in LEV.items() if c in W)


def evaluate(name: str, family: str, nparams: int, W: pd.DataFrame, **meta) -> dict:
    r = L.run(W)
    s = L.design(r)
    rec = {"config": name, "family": family, "params": nparams, **{k: s[k] for k in
           ("cagr", "max_dd", "sharpe", "sortino", "calmar", "pf_weekly", "worst_year")},
           "objective": L.objective(r),
           "avg_E": eff_exposure(W)[L.DESIGN[0]:L.DESIGN[1]].mean(),
           "trades_yr": trades_per_year(W), "meta": meta}
    RESULTS.append(rec)
    return rec


def key(rec):
    return (rec["objective"] > -np.inf, rec["objective"] if rec["objective"] > -np.inf else rec["calmar"])


def top(recs, n):
    return sorted(recs, key=key, reverse=True)[:n]


def fam(name):
    return [r for r in RESULTS if r["family"] == name]


def label(m: dict) -> str:
    d = dict(Eref=2.0, p=1.0, Emax=3.0, vol="q20", score="breadth", k=0.5, cap=None, how="tqqq", rest="UUP", band=0.0,
             dband=0.0, dow=4)
    parts = [f"Eref{m['Eref']} p{m['p']} Emax{m['Emax']}"]
    for kk in ("vol", "score", "k", "cap", "how", "rest", "band", "dband", "dow"):
        if m.get(kk, d[kk]) != d[kk]:
            parts.append(f"{kk}={m[kk]}")
    return " ".join(parts)


def run_cfg(family: str, _unused=None, **m) -> dict:
    return evaluate(label(m), family, n_params(m), build(**m), **m)


# ----------------------------------------------------------------------------- search (stages fixed in advance;
# each later stage takes the best configs of earlier stages by design objective only)


def search(verbose=True):
    RESULTS.clear()
    evaluate("BASE G1 (TQQQ 30%/vol20, rest BIL)", "baseline", 2, L.g1())
    evaluate("BASE G3 (breadth x G1, rest UUP)", "baseline", 3, L.g3())

    # S1 exposure-scaling power p x level Eref x cap Emax, breadth scaler, TQQQ+UUP, index vol
    for p in (1.0, 1.5, 2.0):
        for Eref in (1.6, 1.8, 2.0, 2.2, 2.4):
            for Emax in (2.0, 2.5, 3.0):
                run_cfg("S1 power/level/cap", 4, Eref=Eref, p=p, Emax=Emax)
        run_cfg("S1 power/level/cap", 3, Eref=2.0, p=p, Emax=3.0, score="none")   # control: no breadth
    s1 = fam("S1 power/level/cap")
    best_p = {p: top([r for r in s1 if r["meta"]["p"] == p and r["meta"].get("score", "breadth") == "breadth"], 1)[0]
              for p in (1.0, 1.5, 2.0)}

    # S2 vol input for the best rule at each power
    for p, b in best_p.items():
        for v in ("t20", "q10", "q40", "ew10", "max1040", "vixblend"):
            m = dict(b["meta"]); m["vol"] = v
            run_cfg("S2 vol input", 4, **m)
    base2 = top(fam("S1 power/level/cap") + fam("S2 vol input"), 60)
    # two best distinct powers
    bases, seen = [], set()
    for r in base2:
        if r["meta"]["p"] not in seen and r["meta"].get("score", "breadth") == "breadth":
            bases.append(r["meta"]); seen.add(r["meta"]["p"])
        if len(bases) == 2:
            break

    # S3 mu forecast (what scales Kelly's numerator)
    for b in bases:
        for sc in ("ts126", "ts252", "b+ts126", "b+sma"):
            for k in (0.5, 1.0):
                m = dict(b); m["score"] = sc; m["k"] = k
                run_cfg("S3 mu forecast", 4, **m)
        m = dict(b); m["k"] = 1.0
        run_cfg("S3 mu forecast", 4, **m)

    # S4 exposure caps in stressed regimes (Gayed-Bilello: no leverage in high vol / downtrend)
    for b in bases:
        for cond in ("vol25", "vol30", "vix25", "sma200"):
            for c in (1.0, 1.5, 2.0):
                m = dict(b); m["cap"] = (cond, c)
                run_cfg("S4 regime cap", 5, **m)

    # S5 implementation of the same E with different funds / idle asset
    pool = top([r for r in RESULTS if r["family"] in ("S1 power/level/cap", "S2 vol input", "S3 mu forecast",
                                                       "S4 regime cap")], 40)
    imps, seen = [], set()
    for r in pool:
        sig = (r["meta"]["p"], r["meta"].get("score"), r["meta"].get("cap"))
        if sig not in seen:
            imps.append(r["meta"]); seen.add(sig)
        if len(imps) == 3:
            break
    for b in imps:
        for how in ("minlev", "qld", "hv20", "hv25", "hv30"):
            m = dict(b); m["how"] = how
            run_cfg("S5 fund mix", 4, **m)
        m = dict(b); m["rest"] = "BIL"
        run_cfg("S5 fund mix", 4, **m)

    # S6 trading mechanics: exposure no-trade band (fewer IBKR tickets)
    for b in imps:
        for band in (0.15, 0.3, 0.5):
            m = dict(b); m["band"] = band
            run_cfg("S6 E band", 5, **m)

    # S7 extension, declared after reading S1-S6 design results (counted like everything else):
    #   p < 1 (S1 was monotone in p); SMA200 down-trend cap around the S4 winner at higher Eref; implied-vol blend
    #   with the cap; daily decisions with a relative no-trade band (faster cuts, fewer tickets than weekly).
    for p in (0.5, 0.75):
        for Eref in (1.8, 2.0):
            run_cfg("S7 extension", Eref=Eref, p=p, Emax=3.0, vol="t20")
    for Eref in (1.8, 1.9, 2.0, 2.2):
        for c in (1.5, 2.0, 2.5):
            if Eref == 1.8 and c != 2.5:
                continue                                    # already in S4
            run_cfg("S7 extension", Eref=Eref, p=1.0, Emax=3.0, vol="t20", cap=("sma200", c))
    for Eref in (1.8, 2.0):
        run_cfg("S7 extension", Eref=Eref, p=1.0, Emax=3.0, vol="vixblend", cap=("sma200", 2.0))
        if Eref != 1.8:                                     # Eref 1.8 version already in S6
            run_cfg("S7 extension", Eref=Eref, p=1.0, Emax=3.0, vol="t20", cap=("sma200", 2.0), band=0.3)
    for b in (dict(Eref=1.8, p=1.0, Emax=3.0, vol="t20"), dict(Eref=1.8, p=1.0, Emax=3.0, vol="t20", cap=("sma200", 2.0))):
        for rel in (0.2, 0.35):
            run_cfg("S7 extension", **b, dband=rel)

    if verbose:
        print(f"configs evaluated on design: {len(RESULTS) - 2} (+2 baselines)")
    return RESULTS


# ----------------------------------------------------------------------------- finalists (frozen after the design
# search; see reports/tqqq/agents2/leverage.md). Filled in from the design ranking only.

# Selection rule (design objective only, declared before the robustness runs and before any RECENT number):
#   F1 = best design objective among rules with <= 4 counted parameters;
#   F2 = best design objective among <= 4-parameter rules with <= 22 trade days / year (IBKR USD 0.35 minimum);
#   F3 = best <= 4-parameter rule that changes only the exposure level (no cap, no band): isolates how much of
#        the gain is simply running G3 with less leverage.
FINALISTS = {
    1: dict(Eref=1.8, p=1.0, Emax=3.0, vol="t20", cap=("sma200", 2.5)),
    2: dict(Eref=1.8, p=1.0, Emax=3.0, vol="t20", band=0.3),
    3: dict(Eref=1.8, p=1.0, Emax=3.0, vol="t20"),
}
FINALIST_NAMES = {1: "LEV-F1 delevered G3 + downtrend cap", 2: "LEV-F2 delevered G3 + exposure band",
                  3: "LEV-F3 delevered G3 (base 0.27)"}


def finalist_1() -> pd.DataFrame:
    """E = 1.8 f (0.15 / (vol20(TQQQ)/3)), f = clip(1 + 0.5 z63(log IWM/SPY), 0.5, 1.5), E <= 3;
    E <= 2.5 while QQQ closes below its 200d SMA. TQQQ = E/3, rest UUP, decided Friday close."""
    return build(**FINALISTS[1])


def finalist_2() -> pd.DataFrame:
    """Same exposure as finalist_3, but Friday re-trade only if target E moved > 0.3 from the held E."""
    return build(**FINALISTS[2])


def finalist_3() -> pd.DataFrame:
    """G3 with vol-target base 0.27 instead of 0.30: TQQQ = min(1, 0.27 f / vol20(TQQQ)), rest UUP."""
    return build(**FINALISTS[3])


def robustness():
    """Neighbours of the frozen finalists (counted as configurations; informational, not used to re-select)."""
    for i, m in FINALISTS.items():
        fam_ = f"S8 robustness F{i}"
        for Eref in (1.7, 1.9):
            run_cfg(fam_, **{**m, "Eref": Eref})
        for k in (0.25, 0.75):
            run_cfg(fam_, **{**m, "k": k})
        for n in (42, 126):
            evaluate(label(m) + f" n={n}", fam_, n_params(m), build_n(m, n), **m)
        if m.get("cap"):
            for c in (2.25, 2.75):
                run_cfg(fam_, **{**m, "cap": ("sma200", c)})
        if m.get("band"):
            for b in (0.2, 0.4):
                run_cfg(fam_, **{**m, "band": b})
        else:
            for dow in range(4):
                run_cfg(fam_, **{**m, "dow": dow})


def build_n(m: dict, n: int) -> pd.DataFrame:
    """finalist rule with a different breadth window n (monkey-free: rebuild the scaler explicitly)."""
    s = vol_input(m.get("vol", "q20"))
    f = breadth_f(m.get("k", 0.5), n)
    E = (m["Eref"] * f * (SIG0 / s) ** m.get("p", 1.0)).clip(0, m.get("Emax", 3.0))
    if m.get("cap"):
        E = E.where(~regime(m["cap"][0]), np.minimum(E, m["cap"][1]))
    E = E.fillna(0.0)
    W = implement(E, m.get("how", "tqqq"), m.get("rest", "UUP"))
    return weekly_band(W, E, m["band"]) if m.get("band") else L.weekly(W)


# ----------------------------------------------------------------------------- realism check: weekly drift


def drift_run(W: pd.DataFrame, cost: float = L.COST) -> pd.Series:
    """Like L.run but weights drift with prices between target changes (no daily reset). Trades only when the
    target changes; cost on the actual turnover from the drifted book. INR returns, design/recent slices only."""
    rets = L.R()
    W = W.reindex(rets.index).fillna(0.0).clip(lower=0.0)
    W = W.div(np.maximum(W.sum(axis=1), 1.0), axis=0).drop(columns=["BIL"], errors="ignore")
    W["BIL"] = (1.0 - W.sum(axis=1)).clip(lower=0)
    tgt = W.shift(1).fillna(0.0)                  # executed at close t+1
    change = (tgt.diff().abs().sum(axis=1) > 1e-12)
    R = rets[W.columns].fillna(0.0).values
    T = tgt.values
    start = np.searchsorted(rets.index, pd.Timestamp("2010-01-04"))
    w = T[start].copy()
    out = np.zeros(len(rets))
    for i in range(start + 1, len(rets)):
        g = w * (1 + R[i])                       # day i return on book held from close i-1
        tot = g.sum()
        out[i] = tot - 1
        w = g / tot
        if change.iloc[i]:
            out[i] -= np.abs(T[i] - w).sum() * cost
            w = T[i].copy()
    usd = pd.Series(out, index=rets.index)
    fx = L.P()["INR"].pct_change().fillna(0.0)
    return ((1 + usd) * (1 + fx) - 1)["2010-01-04":L.RECENT[1]]


def fmt_row(name, st, extra=""):
    return (f"| {name} | {st['cagr']:.1%} | {st['max_dd']:.1%} | {st['sharpe']:.2f} | {st['sortino']:.2f} | "
            f"{st['calmar']:.2f} | {st['pf_weekly']:.2f} |{extra}")


if __name__ == "__main__":
    res = search()
    n_search = len(RESULTS) - 2
    robustness()
    df = pd.DataFrame(RESULTS)
    df.to_csv(CSV, index=False)
    print(f"search configs: {n_search}; robustness configs: {len(RESULTS) - 2 - n_search}; total {len(RESULTS) - 2}")
    pd.set_option("display.width", 250, "display.max_colwidth", 80, "display.max_rows", 400)
    cols = ["config", "family", "params", "cagr", "max_dd", "sharpe", "sortino", "calmar", "pf_weekly",
            "objective", "avg_E", "trades_yr"]
    srch = df[~df.family.str.startswith("S8")]
    print(srch.sort_values(["objective", "calmar"], ascending=False)[cols].head(25).round(3).to_string())
    print(df[df.family.str.startswith("S8")][cols].round(3).to_string())

    print("\n| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | trades/yr | drift-sim CAGR / DD |")
    strategies = [("G1", L.g1()), ("G3", L.g3())] + [(FINALIST_NAMES[i], f()) for i, f in
                                                      ((1, finalist_1), (2, finalist_2), (3, finalist_3))]
    for span, fn in (("DESIGN", L.design), ("RECENT", L.recent)):
        print(f"--- {span}")
        sp = L.DESIGN if span == "DESIGN" else L.RECENT
        for nm, W in strategies:
            r = L.run(W)
            d = fn(drift_run(W))
            print(fmt_row(nm, fn(r), f" {trades_per_year(W, sp):.0f} | {d['cagr']:.1%} / {d['max_dd']:.1%} |"))
    print("\nCalendar years (design + recent, INR):")
    yrs = {nm: (lambda r: (1 + r).groupby(r.index.year).prod() - 1)(L.run(W)["2010-03-12":]) for nm, W in strategies}
    print(pd.DataFrame(yrs).round(3).to_string())
