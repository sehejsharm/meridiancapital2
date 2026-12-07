"""Synthesis of the five optimisation agents (reports/tqqq/agents/*.md) into one candidate, "G3".

The agents tested ~1,170 configurations; none beat G1 robustly on its own. Three components each helped on
design AND have a simple economic story; this script tests every combination of them, fixed in advance:

  breadth : scale the volatility target by f = clip(1 + 0.5 * z, 0.5, 1.5), where z is the 63-day z-score of
            log(IWM/SPY), clipped to +-3 (regime agent, finalist_2). Small caps leading = healthy market.
  cut     : weights reset every Friday, but cut the same day the target falls below what is held; add back only
            on Fridays (sizing agent).
  uup     : money not in the equity sleeves sits in UUP (US dollar index fund) instead of BIL (universe agent,
            finalist_2). The dollar tends to rise in risk-off periods.

on two bases (G1 = TQQQ 30% target; G2 Turbo = 4-ETF basket 45%/30%): 2 x 2^3 = 16 configurations.
Selection: highest design objective (g2_lab.objective); the winner then runs once on 2023-25 and 2026, and on
a Rs 50,000 IBKR account with USD 0.35 minimum commissions.

Run: python -m research_loop.g3_synthesis
"""
from __future__ import annotations

import itertools
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from research_loop import g2_lab as L

OUT = "reports/tqqq"
BASKET = ("TQQQ", "TECL", "SOXL", "UPRO")


def breadth_factor(k=0.5, n=63) -> pd.Series:
    c = L.close()
    x = np.log(c["IWM"] / c["SPY"])
    z = ((x - x.rolling(n).mean()) / x.rolling(n).std()).replace([np.inf, -np.inf], np.nan).clip(-3, 3).fillna(0.0)
    return (1 + k * z).clip(0.5, 1.5)


def targets(base: str, breadth: bool) -> pd.DataFrame:
    """Daily (un-sampled) target weights of the equity sleeves."""
    c = L.close()
    f = breadth_factor() if breadth else pd.Series(1.0, index=c.index)
    if base == "G1":
        return pd.DataFrame({"TQQQ": (0.30 * f / L.vol("TQQQ")).clip(upper=1).fillna(0.0)})
    cols = {}
    for a in BASKET:
        u = c[L.UND[a]]
        tv = pd.Series(np.where(u > u.rolling(150).mean(), 0.45, 0.30), index=c.index) * f
        cols[a] = (tv / L.vol(a)).clip(upper=1).fillna(0.0) / len(BASKET)
    return pd.DataFrame(cols)


def sample(T: pd.DataFrame, cut: bool) -> pd.DataFrame:
    if not cut:
        return L.weekly(T)
    fri = T.index.dayofweek == 4
    vals, out, cur = T.to_numpy(), np.zeros_like(T.to_numpy()), np.zeros(T.shape[1])
    for t in range(len(T)):
        if fri[t]:
            cur = vals[t].copy()
        else:
            cur = np.minimum(cur, vals[t])
        out[t] = cur
    return pd.DataFrame(out, index=T.index, columns=T.columns)


def build(base, breadth, cut, uup) -> pd.DataFrame:
    W = sample(targets(base, breadth), cut)
    if uup:
        W["UUP"] = (1 - W.sum(axis=1)).clip(lower=0)
    return W


def name(base, breadth, cut, uup):
    parts = [base] + [p for p, on in (("breadth", breadth), ("cut", cut), ("uup", uup)) if on]
    return " + ".join(parts)


def broker(W: pd.DataFrame, band=0.03, min_comm=0.35, slip=0.0005, cap_inr=50_000.0) -> dict:
    """Rs 50,000 at IBKR: fractional shares, USD 0.35 minimum per order. A sleeve trades on the session after
    its target changes (Friday decisions, or a same-day cut), only if it is more than `band` from target."""
    c = L.close()[L.FULL[0]:L.FULL[1]]
    W = W.reindex(c.index).fillna(0.0)
    syms = list(W.columns)
    fx = c["INR=X"]
    cash, sh, comm, n, eq = cap_inr / fx.iloc[0], dict.fromkeys(syms, 0.0), 0.0, 0, []
    changed = (W.diff().abs().sum(axis=1) > 1e-12) | pd.Series(W.index.dayofweek == 4, index=W.index)
    for i in range(len(c)):
        px = c[syms].iloc[i]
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
    e = pd.Series(eq, index=c.index)
    r = e.pct_change().dropna()
    s = L.stats(r)
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    return {"final_rs": e.iloc[-1], "orders_per_year": n / yrs, "commissions_usd": comm, **s}


def fmt(s):
    return (f"{s['cagr']:.1%} | {s['max_dd']:.1%} | {s['sharpe']:.2f} | {s['sortino']:.2f} | {s['calmar']:.2f} | "
            f"{s['pf_weekly']:.2f}")


def main():
    os.makedirs(OUT, exist_ok=True)
    rows, runs = [], {}
    for base, br, cut, uup in itertools.product(("G1", "G2"), (False, True), (False, True), (False, True)):
        nm = name(base, br, cut, uup)
        r = L.run(build(base, br, cut, uup))
        runs[nm] = (r, (base, br, cut, uup))
        d = L.design(r)
        rows.append({"name": nm, "objective": L.objective(r), **{f"d_{k}": v for k, v in d.items()}})
    X = pd.DataFrame(rows).sort_values("objective", ascending=False)
    winner = X.iloc[0]["name"]
    base_names = ["G1", "G2"]
    show = [winner] + [b for b in base_names if b != winner]
    hold = {nm: L.holdout(runs[nm][0]) for nm in show}

    L_ = ["# G3: synthesis of the five optimisation agents", "",
          "Five agents tested about 1,170 configurations (entry/exit, sizing, universe, regime, ensembles); see "
          "`reports/tqqq/agents/`. None beat G1 robustly on its own. This step combines the three components "
          "that helped on design with a simple economic reason (breadth scaler, same-day cuts, idle money in UUP) "
          "on both bases: 16 configurations, fixed in advance, winner chosen on design only.", "",
          "## All 16 combinations on design (2010-03 to 2022-12)", "",
          "| Configuration | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | Objective |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for _, row in X.iterrows():
        s = {k[2:]: row[k] for k in row.index if k.startswith("d_")}
        obj = "fails constraint" if not np.isfinite(row["objective"]) else f"{row['objective']:.2f}"
        L_.append(f"| {row['name']} | {fmt(s)} | {obj} |")
    L_ += ["", f"**Winner on design: {winner}.**", "", "## Winner vs baselines on data it was not chosen on", ""]
    for per, key in (("Validation 2023-25", "validation_2023_25"), ("2026 (unseen)", "lockbox_2026"), ("Full 2010-26", "full")):
        L_ += [f"### {per}", "", "| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |", "|---|---:|---:|---:|---:|---:|---:|"]
        for nm in show:
            L_.append(f"| {nm} | {fmt(hold[nm][key])} |")
        L_.append("")
    L_ += ["## Calendar years", "", "| Year | " + " | ".join(show) + " |", "|---|" + "---:|" * len(show)]
    ys = {nm: L.yearly(runs[nm][0]) for nm in show}
    for y in ys[show[0]].index:
        L_.append(f"| {y} | " + " | ".join(f"{ys[nm][y]:.1%}" for nm in show) + " |")
    L_ += ["", "## Real Rs 50,000 account at IBKR (2010-2026, USD 0.35 minimum per order, 3-point band)", "",
           "| Strategy | Orders / year | Commissions (USD) | Rs 50k becomes | CAGR | Max DD | Sharpe | Sortino |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    acct = {}
    for nm in show:
        b = broker(build(*runs[nm][1]))
        acct[nm] = b
        L_.append(f"| {nm} | {b['orders_per_year']:.0f} | {b['commissions_usd']:,.0f} | Rs {b['final_rs']:,.0f} | {b['cagr']:.1%} | "
                  f"{b['max_dd']:.1%} | {b['sharpe']:.2f} | {b['sortino']:.2f} |")
    with open(f"{OUT}/g3_synthesis.md", "w") as f:
        f.write("\n".join(L_) + "\n")
    with open(f"{OUT}/g3_synthesis.json", "w") as f:
        json.dump({"winner": winner, "design": X.to_dict(orient="records"), "holdout": hold, "ibkr": acct}, f, indent=1, default=float)

    fig, ax = plt.subplots(2, 1, figsize=(11, 8), gridspec_kw={"height_ratios": [2.2, 1]})
    for nm, c in zip(show, ["#c0504d", "#999999", "#1f4e79"]):
        eq = 50_000 * (1 + runs[nm][0]).cumprod()
        ax[0].plot(eq, color=c, lw=1.5 if nm == winner else 1, label=nm)
        ax[1].plot(100 * (eq / eq.cummax() - 1), color=c, lw=.8)
    for a in ax:
        a.axvspan(pd.Timestamp("2023-01-01"), pd.Timestamp("2026-12-05"), color="#eef3e6", zorder=0)
    ax[0].set_yscale("log"); ax[0].legend(frameon=False); ax[0].set_ylabel("Rs (log)"); ax[1].set_ylabel("drawdown %")
    ax[0].set_title("G3 vs G1 and G2 Turbo (INR, after costs). Shaded: data not used for selection")
    fig.tight_layout(); fig.savefig(f"{OUT}/g3_synthesis.png", dpi=130)
    print("\n".join(L_))


if __name__ == "__main__":
    main()
