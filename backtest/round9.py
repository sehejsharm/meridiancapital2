"""Round 9: commodity trend following, seasonality, leverage chosen for a drawdown cap, and combinations.

User target: 75-100% a year with profit factor > 1.3 and max drawdown <= 40%.

Protocol (fixed before the out-of-sample run, see RESEARCH_LOG.md round 9):

1. Each family's parameters are chosen on the in-sample grid at the growth research
   sizing (10% risk, 60% margin cap, up to 4 positions, compounding), exactly as in
   round 7, and run once out of sample.
2. Leverage is then chosen IN-SAMPLE ONLY: over risk per trade 5-50% and margin caps
   60/90/100%, the cell with the highest IS CAGR whose IS max drawdown is <= 40%.
   That one cell is run out of sample.
3. Pre-registered pick: the family with the highest IS CAGR at its chosen leverage,
   among families with IS PF >= 1.30 and IS trades >= the floor at research sizing.
4. Combination: 50/50 capital split between the round-7 growth strategy K(10,3,3)
   and the pick (separate sub-accounts, rebalanced monthly), both at the same risk
   per trade and a 90% margin cap; the risk level is chosen in-sample with the same
   40% drawdown cap, then run once out of sample.
"""
from __future__ import annotations

import math
import os
import time

import numpy as np
import pandas as pd

import strategies as ST
from backtest import research as R
from backtest.growth import _cagr_txt, frontier_table, growth_settings
from backtest.metrics import cagr, max_drawdown, profit_factor, sharpe, summarize
from config.settings import Settings
from data import load_universe
from strategies.trend_family import ROUND9_REGISTRY, get_round9

DD_CAP = 0.40
TARGET = {"cagr": 0.75, "pf": 1.30, "max_dd": DD_CAP}
LEV_RISKS = (0.05, 0.10, 0.15, 0.20, 0.30, 0.50)
LEV_MARGINS = (0.60, 0.90, 1.00)


def tag_bars(bars: dict) -> dict:
    for u, b in bars.items():
        b.attrs["underlying"] = u
    return bars


def _m(res) -> dict:
    return summarize(res)


def choose_leverage(st, bars, base, split, risks=LEV_RISKS, margins=LEV_MARGINS) -> dict:
    """Highest IS CAGR with IS max DD <= DD_CAP (IS runs only)."""
    rows = []
    for mc in margins:
        for r in risks:
            G = growth_settings(base, risk_per_trade=r, max_margin_util=mc)
            m = _m(R.run_one(st, bars, G, split.is_start, split.is_end))
            rows.append({"risk": r, "margin": mc, "is": m})
    ok = [x for x in rows if x["is"]["max_drawdown"] <= DD_CAP and x["is"]["final_equity"] > 0
          and x["is"]["cagr"] == x["is"]["cagr"]]
    if not ok:
        return {"rows": rows, "chosen": None}
    best = max(ok, key=lambda x: x["is"]["cagr"])
    G = growth_settings(base, risk_per_trade=best["risk"], max_margin_util=best["margin"])
    oos = _m(R.run_one(st, bars, G, split.oos_start, split.oos_end))
    return {"rows": rows, "chosen": {"risk": best["risk"], "margin": best["margin"], "is": best["is"], "oos": oos}}


def meets_target(m: dict) -> bool:
    return bool(m["cagr"] == m["cagr"] and m["cagr"] >= TARGET["cagr"] and m["profit_factor"] > TARGET["pf"]
                and m["max_drawdown"] <= TARGET["max_dd"])


def combine(results: list, start, end) -> dict:
    """Equal-capital sub-accounts, rebalanced to 50/50 at each month start."""
    eqs = [r.equity.loc[start:end] for r in results]
    idx = eqs[0].index
    for e in eqs[1:]:
        idx = idx.intersection(e.index)
    rets = pd.DataFrame({i: e.reindex(idx).pct_change().fillna(0.0) for i, e in enumerate(eqs)})
    val, out = 1.0, []
    for _, g in rets.groupby([idx.year, idx.month]):
        sleeves = np.full(rets.shape[1], val / rets.shape[1])
        growth = (1 + g).cumprod().to_numpy()
        path = (growth * sleeves).sum(axis=1)
        out.append(pd.Series(path, index=g.index))
        val = path[-1]
    eq = pd.concat(out) * results[0].settings.risk.capital
    pnl = pd.concat([r.trades["net_pnl"] for r in results if len(r.trades)])
    return {"cagr": cagr(eq), "max_drawdown": max_drawdown(eq), "sharpe": sharpe(eq), "final_equity": float(eq.iloc[-1]),
            "profit_factor": profit_factor(pnl), "trades": int(len(pnl)), "equity": eq}


def combo_search(st_a, st_b, bars, base, split, risks=LEV_RISKS, margin=0.90) -> dict:
    rows = []
    for r in risks:
        G = growth_settings(base, risk_per_trade=r, max_margin_util=margin)
        ra = R.run_one(st_a, bars, G, split.is_start, split.is_end)
        rb = R.run_one(st_b, bars, G, split.is_start, split.is_end)
        c = combine([ra, rb], split.is_start, split.is_end)
        rows.append({"risk": r, "is": {k: v for k, v in c.items() if k != "equity"}})
    ok = [x for x in rows if x["is"]["max_drawdown"] <= DD_CAP and x["is"]["final_equity"] > 0]
    if not ok:
        return {"rows": rows, "chosen": None}
    best = max(ok, key=lambda x: x["is"]["cagr"])
    G = growth_settings(base, risk_per_trade=best["risk"], max_margin_util=margin)
    oa = R.run_one(st_a, bars, G, split.oos_start, split.oos_end)
    ob = R.run_one(st_b, bars, G, split.oos_start, split.oos_end)
    c = combine([oa, ob], split.oos_start, split.oos_end)
    return {"rows": rows, "margin": margin,
            "chosen": {"risk": best["risk"], "is": best["is"], "oos": {k: v for k, v in c.items() if k != "equity"},
                       "oos_parts": {"a": _m(oa), "b": _m(ob)}}}


def _fmt(m: dict) -> str:
    return (f"CAGR {_cagr_txt(m)} | max DD {m['max_drawdown']:.0%} | PF {m['profit_factor']:.2f} | "
            f"trades {m['trades']} | Sharpe {m['sharpe']:.2f}")


def run_round9(settings: Settings, out_dir: str = "reports") -> dict:
    t0 = time.time()
    bars, _ = load_universe(settings)
    tag_bars(bars)
    split = R.make_split(bars, settings)
    G = growth_settings(settings)
    floor = R.min_is_trades_for(split)
    print("ROUND 9: commodity trend following, seasonality, drawdown-capped leverage, combinations")
    print(f"Target: OOS CAGR >= {TARGET['cagr']:.0%}, PF > {TARGET['pf']}, max DD <= {DD_CAP:.0%}")
    print(f"Split: IS {split.is_start.date()} -> {split.is_end.date()} | OOS {split.oos_start.date()} -> "
          f"{split.oos_end.date()} | IS trade floor {floor}\n")
    print(f"Step 1 - parameters chosen in-sample at research sizing (risk {G.risk.risk_per_trade:.0%}, margin "
          f"{G.risk.max_margin_util:.0%}, {G.risk.max_open_positions} positions):")
    results, strategies = [], {}
    for n in ROUND9_REGISTRY:
        out, st, *_ = R.evaluate_strategy(get_round9(n), bars, G, split)
        results.append(out)
        strategies[n] = st
    table = R.fmt_table(results)
    print("\n" + table + "\n")

    print(f"Step 2 - leverage chosen in-sample: highest IS CAGR with IS max DD <= {DD_CAP:.0%}; one OOS run each")
    k_st = ST.growth_default()
    lev = {}
    for n, st in list(strategies.items()) + [(ST.GROWTH_STRATEGY + " (round 7)", k_st)]:
        lv = choose_leverage(st, bars, settings, split)
        lev[n] = lv
        c = lv["chosen"]
        if c is None:
            print(f"  {n}: no leverage cell kept IS max DD <= {DD_CAP:.0%}")
            continue
        flag = "MEETS TARGET" if meets_target(c["oos"]) else "below target"
        print(f"  {n} {st.params}: risk {c['risk']:.0%}, margin {c['margin']:.0%}\n"
              f"      IS : {_fmt(c['is'])}\n      OOS: {_fmt(c['oos'])}  -> {flag}")

    elig = [r for r in results if r["is"]["profit_factor"] >= 1.30 and r["is"]["trades"] >= floor
            and lev[r["strategy"]]["chosen"] is not None]
    pick = max(elig, key=lambda r: lev[r["strategy"]]["chosen"]["is"]["cagr"])["strategy"] if elig else None
    print(f"\nPre-registered pick (highest IS CAGR at its chosen leverage, IS PF >= 1.30, IS trades >= {floor}): {pick}")
    rep = {"split": {k: str(v.date()) for k, v in vars(split).items()}, "floor": floor, "target": TARGET,
           "results": results, "table": table, "leverage": lev, "pick": pick}
    partner = pick or max(results, key=lambda r: r["is"]["profit_factor"])["strategy"]
    rep["combo_partner"] = partner
    print(f"\nStep 3 - 50/50 combination of K(10,3,3) and {partner}"
          + ("" if pick else " (no pick qualified; partner = highest IS PF family, not pre-registered)")
          + f": risk chosen in-sample with IS max DD <= {DD_CAP:.0%}, margin 90%")
    cs = combo_search(k_st, strategies[partner], bars, settings, split)
    rep["combo"] = cs
    if cs["chosen"]:
        c = cs["chosen"]
        flag = "MEETS TARGET" if meets_target(c["oos"]) else "below target"
        print(f"  risk {c['risk']:.0%}: IS {_fmt(c['is'])}\n             OOS {_fmt(c['oos'])}  -> {flag}")
    else:
        print(f"  no risk level kept the IS drawdown <= {DD_CAP:.0%}")

    info_name = pick or partner
    from backtest.growth import risk_frontier
    fr = risk_frontier(strategies[info_name], bars, settings, split, risks=LEV_RISKS, margins=LEV_MARGINS)
    rep["frontier"] = {"strategy": info_name, "params": strategies[info_name].params, "rows": fr,
                       "table": frontier_table(fr)}
    print(f"\nFull risk frontier for {info_name} (information only - leverage above was chosen in-sample):")
    print(rep["frontier"]["table"])

    cands = [(n, v["chosen"]["oos"]) for n, v in lev.items() if v["chosen"]]
    if cs["chosen"]:
        cands.append((f"combo K + {partner}", cs["chosen"]["oos"]))
    best = max(cands, key=lambda x: x[1]["cagr"] if x[1]["cagr"] == x[1]["cagr"] else -9)
    rep["best"] = {"name": best[0], "oos": {k: v for k, v in best[1].items() if k != "equity"}}
    met = [n for n, m in cands if meets_target(m)]
    rep["met"] = met
    print(f"\nTarget met out of sample by: {', '.join(met) if met else 'none'}. Best OOS: {best[0]} {_fmt(best[1])}")
    os.makedirs(out_dir, exist_ok=True)
    slim = {k: v for k, v in rep.items() if k not in ("results",)}
    slim["results"] = [{k: r[k] for k in ("strategy", "params", "rules", "is", "oos", "oos_yearly", "passes")}
                       for r in results]
    R.save_json(R.to_jsonable(slim), os.path.join(out_dir, "round9_results.json"))
    write_markdown(rep, os.path.join(out_dir, "ROUND9_REPORT.md"))
    print(f"\nReports written to {out_dir}/ (ROUND9_REPORT.md, round9_results.json) in {time.time() - t0:.0f}s")
    return rep


def write_markdown(rep: dict, path: str) -> None:
    s = rep["split"]
    L = ["# Round 9: trend following, seasonality, drawdown-capped leverage, combinations", "",
         f"Target: out-of-sample CAGR >= 75%, PF > 1.30, max drawdown <= 40%. In-sample {s['is_start']} -> "
         f"{s['is_end']}; out-of-sample {s['oos_start']} -> {s['oos_end']}. INR 50,000 start, compounding, all MCX "
         "charges and 0.05%/side slippage.", "",
         "## Step 1: parameters (in-sample grid, research sizing 10% risk / 60% margin)", "", rep["table"], "",
         "## Step 2: leverage chosen in-sample (highest IS CAGR with IS max DD <= 40%), one OOS run", "",
         "| Strategy | Risk / margin | IS CAGR | IS DD | IS PF | OOS CAGR | OOS DD | OOS PF | OOS trades | Target |",
         "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for n, v in rep["leverage"].items():
        c = v["chosen"]
        if c is None:
            L.append(f"| {n} | none keeps DD <= 40% | | | | | | | | |")
            continue
        i, o = c["is"], c["oos"]
        L.append(f"| {n} | {c['risk']:.0%} / {c['margin']:.0%} | {_cagr_txt(i)} | {i['max_drawdown']:.0%} | "
                 f"{i['profit_factor']:.2f} | {_cagr_txt(o)} | {o['max_drawdown']:.0%} | {o['profit_factor']:.2f} | "
                 f"{o['trades']} | {'met' if meets_target(o) else 'no'} |")
    L += ["", f"Pre-registered pick: **{rep['pick'] or 'none'}**.", "",
          f"## Step 3: 50/50 combination, K(10,3,3) + {rep['combo_partner']}", ""]
    cs = rep["combo"]
    if cs["chosen"]:
        c = cs["chosen"]
        L += [f"Risk per trade chosen in-sample: {c['risk']:.0%} (margin cap {cs['margin']:.0%}).", "",
              "| Segment | CAGR | Max DD | PF (all trades) | Sharpe |", "|---|---:|---:|---:|---:|",
              f"| IS | {_cagr_txt(c['is'])} | {c['is']['max_drawdown']:.0%} | {c['is']['profit_factor']:.2f} | "
              f"{c['is']['sharpe']:.2f} |",
              f"| OOS | {_cagr_txt(c['oos'])} | {c['oos']['max_drawdown']:.0%} | {c['oos']['profit_factor']:.2f} | "
              f"{c['oos']['sharpe']:.2f} |", ""]
    else:
        L += ["No risk level kept the in-sample drawdown within 40%.", ""]
    f = rep["frontier"]
    L += [f"## Full risk frontier: {f['strategy']} {f['params']} (information only)", "",
          "Cells are CAGR / max drawdown. Leverage in step 2 was chosen on in-sample rows only.", "", f["table"], ""]
    b = rep["best"]
    L += ["## Result", "",
          f"* Target met out of sample by: {', '.join(rep['met']) if rep['met'] else 'none'}.",
          f"* Best OOS result: {b['name']}: CAGR {_cagr_txt(b['oos'])}, max DD {b['oos']['max_drawdown']:.0%}, "
          f"PF {b['oos']['profit_factor']:.2f}."]
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")
