"""Round 18: can Akshaya Nidhi earn more at the same risk? (2006-2026)

    MERIDIAN_DATA=<joined 2005-2026 root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_boost

Every variant changes ONE thing in the frozen balanced portfolio (mom4.R16 in 3 tranches + gold-trend sleeve,
65/35 monthly mix, as report_balanced.build_curves: Rs 0 brokerage in the momentum engine, 4.5% on idle gold-sleeve
cash). Judged on two halves separately:
  A = 2006-02 .. 2018-06 (never used to design the strategy)
  B = 2018-07 .. 2026-11 (the period the strategy was designed on)
"Same risk" is checked two ways: (1) raw CAGR, max drawdown and volatility; (2) vol-matched CAGR: the variant's
daily returns rescaled to the baseline's volatility in that half (money above 100% borrowed at 15% a year,
below 100% earning 4.5%), so a change that lowers risk is credited with the return it could buy back.
A variant counts as an improvement only if its vol-matched CAGR beats the baseline in BOTH halves and its max
drawdown is no worse than the baseline's by more than 2 points in either half.

Families:
  T  technical changes inside the momentum tranches (selection, sizing, exits, regime)
  Q  "trade your own equity": rules driven by the strategy's own equity curve (inside tranches: svt, ddc;
     on the whole account: equity-curve filters, drawdown brakes, volatility targeting with or without leverage)
  M  sleeve weights between momentum and gold
"""
from __future__ import annotations

import os
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom4 as Q
from research import mom5 as F5
from research import sleeves as SL

START, END = "2006-02-01", "2026-11-13"
HALVES = {"A": ("2006-02-01", "2018-06-30"), "B": ("2018-07-01", "2026-11-13")}
CASH, BORROW = 0.045, 0.15
OFFS = (0, 7, 13)

TRANCHE = {
    "base": {},
    "k=4": dict(k=4), "k=5": dict(k=5), "k=2": dict(k=2),
    "buffer 2": dict(buf=2.0), "buffer 4": dict(buf=4.0),
    "universe 100": dict(N=100), "universe 300": dict(N=300),
    "score: plain 12-1 return": dict(score="mom"),
    "score: 6-1 month": dict(L=126),
    "score: 3-horizon ensemble": dict(score="ramom_ens"),
    "score: residual momentum": dict(score="resmom"),
    "score: blend (6m,12m,52w high)": dict(score="blend"),
    "score: trend quality (clenow)": dict(score="clenow"),
    "score: no 1-month skip": dict(skip=0),
    "smooth momentum only (frog-in-pan)": dict(id_max=0.0),
    "max volatility 60%": dict(volcap=0.6),
    "correlation cap 0.7": dict(corr_cap=0.7),
    "equal weights": dict(sizing="eq"),
    "trail stop 20%": dict(stop=["pct", 0.20]), "trail stop 30%": dict(stop=["pct", 0.30]),
    "no trail stop": dict(stop=None),
    "exit below 50-day avg": dict(sma_exit=50), "exit below 200-day avg": dict(sma_exit=200),
    "no average exit": dict(sma_exit=None),
    "breadth 40%": dict(bthr=(0.4, 0.4)), "breadth 60%": dict(bthr=(0.6, 0.6)),
    "breadth on 55% / off 45%": dict(bthr=(0.55, 0.45)),
    "regime checked at rebalance only": dict(regime_daily=False),
    "idle cash to safe ETF when risk-on": dict(spare_off=True),
    "market vol target 15%": dict(vt=0.15),
    "own-equity vol target 20% (svt)": dict(svt=0.20),
    "own-equity vol target 25% (svt)": dict(svt=0.25),
    "own drawdown brake -10% -> half": dict(ddc=(0.10, 0.5)),
    "own drawdown brake -15% -> half": dict(ddc=(0.15, 0.5)),
}


def _tranche_job(args):
    name, cfg, off = args
    e, p = M.sim(dict(Q.R16, **cfg, reb_off=off, cap=M.CAP / 3, brk=0.0), START, END)
    return name, off, e, p


def gold_curve(idx):
    eg, _ = SL.gold_sleeve(M.CAP, START, END, True)
    d = M.D()
    on = d["gold_up"][np.searchsorted(d["dates"], idx)]
    cy = (1 + CASH) ** (1 / 248) - 1
    rg = eg.reindex(idx).ffill().pct_change().fillna(0.0) + np.where(on, 0.0, cy)
    return (1 + rg).cumprod()


def balanced(mom, gold, w=0.65):
    cur = pd.DataFrame({"mom": mom / mom.iloc[0], "gold": gold, "etf": 1.0, "cash": 1.0})
    return F5.mix(cur, {"mom": w, "gold": 1 - w, "etf": 0.0, "cash": 0.0})


# ── overlays on the whole account (decided at a close, applied from the next session) ────────────────────
def overlay(e: pd.Series, w: pd.Series, cost=0.0015) -> pd.Series:
    """Hold fraction w (decided at t-1) of the strategy, the rest in cash at 4.5% (or borrowed at 15% if w > 1)."""
    r = e.pct_change().fillna(0.0)
    wl = w.shift(1).fillna(1.0)
    cd, bd = (1 + CASH) ** (1 / 248) - 1, (1 + BORROW) ** (1 / 248) - 1
    rr = wl * r + np.where(wl < 1, (1 - wl) * cd, (1 - wl) * bd) - cost * wl.diff().abs().fillna(0.0)
    return (1 + rr).cumprod() * e.iloc[0]


def ov_eq_sma(e, n, x):
    return overlay(e, pd.Series(np.where(e < e.rolling(n, min_periods=n).mean(), x, 1.0), index=e.index))


def ov_dd(e, a, x):
    dd = e / e.cummax() - 1
    return overlay(e, pd.Series(np.where(dd <= -a, x, 1.0), index=e.index))


def ov_mom(e, n, x):
    return overlay(e, pd.Series(np.where(e / e.shift(n) - 1 < 0, x, 1.0), index=e.index))


def ov_vt(e, target, cap, n=63):
    rv = e.pct_change().rolling(n, min_periods=40).std() * np.sqrt(248)
    w = (target / rv).clip(upper=cap).fillna(1.0)
    w = w.where((w - w.shift(1)).abs() > 0.1).ffill().fillna(1.0)     # trade only on a 10-point change
    return overlay(e, w)


def stats(e: pd.Series) -> dict:
    e = e.dropna()
    r = e.pct_change().dropna()
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    cagr = (e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1
    dd = (e / e.cummax() - 1).min()
    vol = r.std() * np.sqrt(248)
    yr = e.resample("YE").last().pct_change().dropna()
    return {"cagr": 100 * cagr, "maxdd": 100 * dd, "vol": 100 * vol,
            "sharpe": (r.mean() * 248 - CASH) / (r.std() * np.sqrt(248)), "calmar": cagr / -dd if dd < 0 else np.nan,
            "worst_year": 100 * yr.min() if len(yr) else np.nan}


def vol_matched(e: pd.Series, target_vol: float) -> float:
    """CAGR after rescaling daily returns to target_vol (cash 4.5% / borrowing 15% on the difference)."""
    r = e.pct_change().dropna()
    m = target_vol / (r.std() * np.sqrt(248))
    cd, bd = (1 + CASH) ** (1 / 248) - 1, (1 + BORROW) ** (1 / 248) - 1
    rr = m * r + ((1 - m) * cd if m < 1 else (1 - m) * bd)
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return 100 * ((1 + rr).prod() ** (1 / yrs) - 1)


def evaluate(curves: dict) -> pd.DataFrame:
    base = curves["base"]
    rows = []
    for name, e in curves.items():
        row = {"variant": name}
        ok = True
        for h, (a, b) in HALVES.items():
            s, sb = stats(e.loc[a:b]), stats(base.loc[a:b])
            vm = vol_matched(e.loc[a:b], sb["vol"] / 100)
            row.update({f"{h}_cagr": s["cagr"], f"{h}_maxdd": s["maxdd"], f"{h}_vol": s["vol"],
                        f"{h}_sharpe": s["sharpe"], f"{h}_volmatched_cagr": vm, f"{h}_gain": vm - sb["cagr"]})
            ok &= vm > sb["cagr"] + 0.1 and s["maxdd"] >= sb["maxdd"] - 2.0
        s = stats(e)
        row.update({"all_cagr": s["cagr"], "all_maxdd": s["maxdd"], "all_sharpe": s["sharpe"],
                    "all_worst_year": s["worst_year"], "passes_both": bool(ok) and name != "base"})
        rows.append(row)
    return pd.DataFrame(rows).round(2)


def main():
    assert M.E.SPLIT_CONFIRM, "run with MERIDIAN_SPLIT_CONFIRM=1"
    names = sys.argv[1].split(",") if len(sys.argv) > 1 else list(TRANCHE)
    jobs = [(n, TRANCHE[n], o) for n in names for o in OFFS]
    M.D()                                                      # build once, inherited by the workers
    with Pool(4) as pool:
        res = pool.map(_tranche_job, jobs, chunksize=1)
    mom = {}
    for n in names:
        parts = [e for (nn, o, e, p) in res if nn == n]
        mom[n] = pd.concat(parts, axis=1).ffill().sum(axis=1)
    idx = mom["base"].index
    gold = gold_curve(idx)
    curves = {n: balanced(mom[n], gold) for n in names}
    base = curves["base"]
    bvol = stats(base)["vol"] / 100
    # Q: the account's own equity curve
    for n in (50, 100, 200):
        for x in (0.0, 0.5):
            curves[f"account below its {n}-day avg -> {x:.0%} invested"] = ov_eq_sma(base, n, x)
    for a in (0.08, 0.12):
        curves[f"account drawdown {a:.0%} -> 50% invested"] = ov_dd(base, a, 0.5)
    curves["account 3-month return < 0 -> 50% invested"] = ov_mom(base, 63, 0.5)
    curves[f"account vol target {bvol:.0%}, no leverage"] = ov_vt(base, bvol, 1.0)
    curves[f"account vol target {bvol:.0%}, up to 1.5x (borrow 15%)"] = ov_vt(base, bvol, 1.5)
    # M: sleeve weights
    for w in (0.5, 0.55, 0.75, 0.85, 1.0):
        curves[f"weights {w:.0%} momentum / {1 - w:.0%} gold"] = balanced(mom["base"], gold, w)
    res = evaluate(curves)
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 40)
    pd.set_option("display.max_rows", 200)
    cols = ["variant", "A_cagr", "A_maxdd", "A_vol", "A_volmatched_cagr", "A_gain", "B_cagr", "B_maxdd", "B_vol",
            "B_volmatched_cagr", "B_gain", "all_cagr", "all_maxdd", "all_sharpe", "passes_both"]
    print(res[cols].to_string(index=False))
    out = os.path.join(M.E.D.DATA, "cache")
    os.makedirs(out, exist_ok=True)
    res.to_csv(f"{out}/study_boost.csv", index=False)
    pd.DataFrame(curves).to_pickle(f"{out}/study_boost_curves.pkl")
    pd.DataFrame(mom).to_pickle(f"{out}/study_boost_mom.pkl")


if __name__ == "__main__":
    main()
