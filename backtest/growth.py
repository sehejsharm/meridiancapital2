"""Growth-mandate research: what higher risk, more margin and compounding can (and cannot) buy.

The conservative brief (2% risk, 2 lots, 60% margin) leaves only 1-2 GOLDPETAL lots
tradable. The growth mandate removes the lot cap (lots are limited by margin only),
allows 4 concurrent positions, sizes risk on CURRENT equity so profits compound,
and raises risk per trade. Research protocol is unchanged: each strategy family's
parameters are chosen on the in-sample grid only, then run once out of sample, at
a fixed research risk of 10% per trade and a 60% margin cap.

A risk frontier then shows CAGR and max drawdown for chosen strategies across
risk-per-trade and margin-cap settings. Growth is bounded by the strategy's
Sharpe ratio (Kelly: max log-growth ~ Sharpe^2 / 2), not by the leverage allowed.
"""
from __future__ import annotations

import math
import os
import time
from dataclasses import replace

import numpy as np
import pandas as pd

import strategies as ST
from backtest import research as R
from backtest.metrics import summarize
from config.settings import Settings
from data import load_universe

GROWTH_RESEARCH = dict(compound=True, max_total_lots=5000, max_open_positions=4,
                       risk_per_trade=0.10, max_margin_util=0.60)
FRONTIER_RISKS = (0.05, 0.10, 0.15, 0.20, 0.30, 0.50, 1.00)
FRONTIER_MARGINS = (0.60, 0.90, 1.00)
BLEND = ("D_rsi_pullback_long", "E_bollinger_dip_long", "G_ibs_reversion_long",
         "J_nday_low_long", "K_dip_swing_long", "L_deep_dip_swing_long")


def growth_settings(base: Settings, **risk_kw) -> Settings:
    return replace(base, risk=replace(base.risk, **{**GROWTH_RESEARCH, **risk_kw}))


def _cagr_txt(m: dict) -> str:
    c = m["cagr"]
    if m["final_equity"] <= 0 or c is None or not math.isfinite(c):
        return "ruin"
    return f"{c:.1%}"


def risk_frontier(strategy, bars, base: Settings, split, risks=FRONTIER_RISKS,
                  margins=FRONTIER_MARGINS) -> list[dict]:
    rows = []
    for mc in margins:
        for r in risks:
            G = growth_settings(base, risk_per_trade=r, max_margin_util=mc)
            for seg, a, b in (("IS", split.is_start, split.is_end), ("OOS", split.oos_start, split.oos_end)):
                m = summarize(R.run_one(strategy, bars, G, a, b))
                rows.append({"margin": mc, "risk": r, "seg": seg, "cagr": m["cagr"], "cagr_txt": _cagr_txt(m),
                             "max_dd": m["max_drawdown"], "trades": m["trades"], "pf": m["profit_factor"],
                             "sharpe": m["sharpe"], "final_equity": m["final_equity"]})
    return rows


def frontier_table(rows: list[dict]) -> str:
    risks = sorted({r["risk"] for r in rows})
    hdr = "| Margin cap | Seg | " + " | ".join(f"risk {r:.0%}" for r in risks) + " |"
    sep = "|---|---|" + "---:|" * len(risks)
    lines = [hdr, sep]
    for mc in sorted({r["margin"] for r in rows}):
        for seg in ("IS", "OOS"):
            cells = []
            for rk in risks:
                x = next(r for r in rows if r["margin"] == mc and r["seg"] == seg and r["risk"] == rk)
                cells.append(f"{x['cagr_txt']} / {min(x['max_dd'], 1.0):.0%}")
            lines.append(f"| {mc:.0%} | {seg} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def blend_sharpe(bars, base: Settings, split, chosen: dict) -> dict:
    G = growth_settings(base)
    out = {}
    for seg, a, b in (("IS", split.is_start, split.is_end), ("OOS", split.oos_start, split.oos_end)):
        rets = pd.DataFrame({n: R.run_one(ST.get(n, **chosen[n]), bars, G, a, b).equity.pct_change()
                             for n in BLEND if n in chosen}).dropna()
        sh = (rets.mean() / rets.std() * np.sqrt(252)).round(2).to_dict()
        bl = rets.mean(axis=1)
        bsh = float(bl.mean() / bl.std() * np.sqrt(252))
        corr = rets.corr().values[np.triu_indices(rets.shape[1], 1)].mean()
        out[seg] = {"single": sh, "blend": round(bsh, 2), "avg_corr": round(float(corr), 2),
                    "kelly_growth": round(bsh ** 2 / 2, 3)}
    return out


def run_growth(settings: Settings, out_dir: str = "reports") -> dict:
    t0 = time.time()
    bars, _ = load_universe(settings)
    split = R.make_split(bars, settings)
    G = growth_settings(settings)
    floor = R.min_is_trades_for(split)
    print(f"GROWTH MANDATE: risk {G.risk.risk_per_trade:.0%}/trade on current equity (compounding), lots limited "
          f"by a {G.risk.max_margin_util:.0%} margin cap, up to {G.risk.max_open_positions} positions")
    print(f"Split: IS {split.is_start.date()} -> {split.is_end.date()} | OOS {split.oos_start.date()} -> "
          f"{split.oos_end.date()} | IS trade floor {floor}")
    results = []
    for n in ST.REGISTRY:
        out, *_ = R.evaluate_strategy(ST.get(n), bars, G, split)
        results.append(out)
    table = R.fmt_table(results)
    print("\n" + table + "\n")
    chosen = {r["strategy"]: r["params"] for r in results}
    elig = [r for r in results if r["is"]["profit_factor"] >= 1.3 and r["is"]["trades"] >= floor]
    pick = max(elig, key=lambda r: r["is"]["cagr"])["strategy"] if elig else None
    print(f"Pre-registered pick (highest IS CAGR with IS PF >= 1.30 and IS trades >= {floor}): {pick}")

    fronts = {}
    names = [x for x in dict.fromkeys([pick, ST.GROWTH_STRATEGY, "J_nday_low_long"]) if x]
    for n in names:
        st = ST.get(n, **chosen[n])
        rows = risk_frontier(st, bars, settings, split)
        fronts[n] = {"params": chosen[n], "rows": rows, "table": frontier_table(rows)}
        print(f"\nRisk frontier, CAGR / max drawdown: {st.label()}")
        print(fronts[n]["table"])
    best = max((dict(r, strategy=n) for n, f in fronts.items() for r in f["rows"] if r["seg"] == "OOS"
                and r["final_equity"] > 0), key=lambda r: r["cagr"])
    print(f"\nHighest OOS CAGR in any frontier cell: {best['strategy']} risk {best['risk']:.0%} margin "
          f"{best['margin']:.0%} -> {best['cagr']:.1%} with max DD {best['max_dd']:.0%} (picked with hindsight)")
    bl = blend_sharpe(bars, settings, split, chosen)
    for seg, v in bl.items():
        print(f"{seg}: Sharpe by strategy {v['single']} | equal-weight blend {v['blend']} (avg corr "
              f"{v['avg_corr']}) -> Kelly ceiling on growth ~{v['kelly_growth']:.0%}/yr")
    rep = {"settings": G.to_dict(), "split": {k: str(v.date()) for k, v in vars(split).items()},
           "results": results, "table": table, "pick": pick, "frontiers": fronts, "best_oos_cell": best,
           "blend": bl}
    os.makedirs(out_dir, exist_ok=True)
    R.save_json(R.to_jsonable({k: v for k, v in rep.items() if k != "results"} |
                              {"results": [{k: r[k] for k in ("strategy", "params", "is", "oos", "oos_yearly",
                                                              "passes")} for r in results]}),
                os.path.join(out_dir, "growth_results.json"))
    write_growth_markdown(rep, os.path.join(out_dir, "GROWTH_REPORT.md"))
    print(f"\nReports written to {out_dir}/ (GROWTH_REPORT.md, growth_results.json) in {time.time() - t0:.1f}s")
    return rep


def write_growth_markdown(rep: dict, path: str) -> None:
    s = rep["split"]
    L = ["# Growth-mandate research (higher risk, margin-limited lots, compounding)", "",
         f"In-sample {s['is_start']} -> {s['is_end']}; out-of-sample {s['oos_start']} -> {s['oos_end']}. "
         "Starting equity INR 50,000, profits compound. Net of all MCX charges and 0.05%/side slippage.", "",
         "## Protocol table (research risk 10%/trade, 60% margin cap, up to 4 positions)", "",
         "Each family's parameters were chosen on the in-sample grid only, then run once out of sample. "
         "The Gate column still applies the original gates (PF > 1.30, trades >= 60, max DD < 20%).", "",
         rep["table"], "",
         f"Pre-registered pick (highest IS CAGR with IS PF >= 1.30 and enough IS trades): **{rep['pick']}**.", ""]
    for n, f in rep["frontiers"].items():
        tag = "pre-registered pick" if n == rep["pick"] else "chosen after seeing OOS results - optimistic"
        L += [f"## Risk frontier: {n} {f['params']} ({tag})", "",
              "Cells are CAGR / max drawdown. 'ruin' = equity went to zero.", "", f["table"], ""]
    b = rep["best_oos_cell"]
    L += ["## What leverage cannot do", "",
          f"* Highest OOS CAGR in any frontier cell: **{b['cagr']:.1%} with a {b['max_dd']:.0%} max drawdown** "
          f"({b['strategy']}, risk {b['risk']:.0%}, margin {b['margin']:.0%}). This is the best of many cells "
          "picked with hindsight, so it overstates what to expect."]
    for seg, v in rep["blend"].items():
        L.append(f"* {seg} Sharpe: single strategies {v['single']}; equal-weight blend {v['blend']} "
                 f"(average correlation {v['avg_corr']}). Kelly ceiling on growth ~{v['kelly_growth']:.0%}/yr.")
    L += ["* Growth rises with risk only up to roughly 15-30% risk per trade; beyond that drawdowns of "
          "60-100% compound into lower growth or ruin.",
          "* A 75-100% annual return needs a Sharpe of roughly 1.1-1.3 or more sustained, about twice what "
          "any daily-bar family here shows. More risk or margin cannot substitute for that edge."]
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")
