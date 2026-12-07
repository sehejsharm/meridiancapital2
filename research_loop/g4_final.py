"""Round 2 final: frozen finalists of the five agents, two pre-declared combinations, and the locked 1990-2009 test.

Decision rule, written BEFORE the deep period was evaluated for anything:
  Primary candidate G4 = signals agent finalist_2 (risk dial from breadth + long-bond trend) combined with the
  defensive agent's finalist_1 (idle money in TLT when the 63-day SPY/IEF correlation < -0.3, else UUP; TQQQ x 0.8
  while that correlation > 0). G4-cap = G4 with TQQQ capped at 90% (tail agent's finalist_3 rule).
  Adopt G4 (or G4-cap if G4 fails and G4-cap passes) only if on 1990-2009 its Calmar >= G3's and its max drawdown
  is not more than 5 points worse than G3's. Otherwise keep G3. All other finalists are reported for information.

Run: G3_LEAD=1 python -m research_loop.g4_final
"""
from __future__ import annotations

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from research_loop import g3_lab as L
from research_loop.agents2 import defensive as DF
from research_loop.agents2 import equity as EQ
from research_loop.agents2 import leverage as LV
from research_loop.agents2 import signals as SG
from research_loop.agents2 import tail_stats as TS

OUT = "reports/tqqq"


def g4(cap: float | None = None) -> pd.DataFrame:
    idx = L.R().index
    w = SG.finalist_2()["TQQQ"].reindex(idx).fillna(0.0)
    st = DF.stress_corr(63).reindex(idx).fillna(0.0)
    fri = pd.Series(idx.dayofweek == 4, index=idx)
    stw = st.where(fri).ffill().fillna(0.0)
    w = w * (1 - 0.2 * stw)
    if cap is not None:
        w = w.clip(upper=cap)
    m = DF.weekly_df(DF.norm_mix(DF.corr_switch("TLT", 63, -0.3).reindex(idx)))
    W = m.mul(1 - w, axis=0)
    W["TQQQ"] = w
    return W


def candidates() -> dict:
    c = {"G1": L.g1(), "G3 (current)": L.g3(), "G4": g4(), "G4-cap 90%": g4(0.9)}
    for mod, tag in ((SG, "signals"), (DF, "defensive"), (LV, "leverage"), (EQ, "equity"), (TS, "tail")):
        for i in (1, 2, 3):
            c[f"{tag} F{i}"] = getattr(mod, f"finalist_{i}")()
    return c


def trades_per_year(W, a, b):
    W = W.reindex(L.R().index).fillna(0.0)
    ch = (W.diff().abs() > 0.03).any(axis=1)[a:b]
    return ch.sum() / (len(ch) / 252)


def row(s):
    return f"{s['cagr']:.1%} | {s['max_dd']:.1%} | {s['sharpe']:.2f} | {s['sortino']:.2f} | {s['calmar']:.2f}"


def main():
    assert os.environ.get("G3_LEAD") == "1", "run with G3_LEAD=1"
    os.makedirs(OUT, exist_ok=True)
    C = candidates()
    res, rows = {}, []
    for nm, W in C.items():
        r = L.run(W)
        res[nm] = r
        rows.append({"name": nm, "design": L.design(r), "recent": L.recent(r), "deep": L.deep(r),
                     "full_1990_2026": L.stats(r["1990-01-01":"2026-12-05"]), "trades_yr": trades_per_year(W, *L.DESIGN)})
    by = {x["name"]: x for x in rows}
    g3d, decision = by["G3 (current)"]["deep"], "keep G3"
    for cand in ("G4", "G4-cap 90%"):
        d = by[cand]["deep"]
        if d["calmar"] >= g3d["calmar"] and d["max_dd"] >= g3d["max_dd"] - 0.05:
            decision = f"adopt {cand}"
            break

    T = ["# Round 2 final: locked 1990-2009 test", "",
         "1990-2009 was never used by any agent. Leveraged funds there are simulated from the indexes (fees and "
         "borrowing included; calibrated to within 0.4 points a year of the real funds over 2010-2026). Returns are in "
         "USD before Dec 2003 (no INR series) and in INR after.", "",
         "Decision rule fixed before this test: adopt G4 (or G4-cap) only if its 1990-2009 Calmar >= G3's and its "
         "max drawdown is not more than 5 points worse. **Result: " + decision + ".**", ""]
    for key, title in (("deep", "Locked test 1990-2009"), ("design", "Design 2010-2022 (selection period)"),
                       ("recent", "Recent 2023-2026 (seen before)"), ("full_1990_2026", "Whole history 1990-2026")):
        T += [f"## {title}", "", "| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar |", "|---|---:|---:|---:|---:|---:|"]
        for x in rows:
            T.append(f"| {x['name']} | {row(x[key])} |")
        T.append("")
    T += ["## Calendar years 1990-2026 (G3 vs G4 vs G1)", "", "| Year | G1 | G3 | G4 | G4-cap 90% |", "|---|---:|---:|---:|---:|"]
    ys = {k: (1 + res[k]).groupby(res[k].index.year).prod() - 1 for k in ("G1", "G3 (current)", "G4", "G4-cap 90%")}
    for y in ys["G1"].index:
        T.append(f"| {y} | " + " | ".join(f"{ys[k][y]:.1%}" for k in ys) + " |")
    T += ["", "Trades per year on design (days any weight moves > 3 points): " +
          ", ".join(f"{x['name']} {x['trades_yr']:.0f}" for x in rows if x["name"] in ("G1", "G3 (current)", "G4", "G4-cap 90%")), ""]
    with open(f"{OUT}/g4_final.md", "w") as f:
        f.write("\n".join(T))
    with open(f"{OUT}/g4_final.json", "w") as f:
        json.dump({"decision": decision, "rows": rows}, f, indent=1, default=float)

    fig, ax = plt.subplots(2, 1, figsize=(12, 8), gridspec_kw={"height_ratios": [2.2, 1]})
    for k, c in zip(("G1", "G3 (current)", "G4", "G4-cap 90%"), ("#999999", "#1f4e79", "#c0504d", "#d08c2b")):
        eq = (1 + res[k]["1990-01-01":]).cumprod()
        ax[0].plot(eq, color=c, lw=1.3 if k == "G4" else 1, label=k)
        ax[1].plot(100 * (eq / eq.cummax() - 1), color=c, lw=.7)
    for a in ax:
        a.axvspan(pd.Timestamp("1990-01-01"), pd.Timestamp("2009-12-31"), color="#f3e9e9", zorder=0)
    ax[0].set_yscale("log"); ax[0].legend(frameon=False); ax[0].set_ylabel("growth of 1 (log)"); ax[1].set_ylabel("drawdown %")
    ax[0].set_title("1990-2026. Shaded: locked test never used for selection (simulated funds, USD before 2004)")
    fig.tight_layout(); fig.savefig(f"{OUT}/g4_final.png", dpi=130)
    print("\n".join(T))


if __name__ == "__main__":
    main()
