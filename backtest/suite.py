"""Full research suite: every strategy through the IS/OOS protocol, reports to disk."""
from __future__ import annotations

import os
import time

import numpy as np
import pandas as pd

import strategies as ST
from backtest import research as R
from backtest.engine import Backtester
from backtest.metrics import max_drawdown, summarize, yearly_pnl
from config.settings import Settings
from data import load_universe


def random_entry_test(strategy, bars, settings, start, end, n_iter=300, seed=7) -> dict:
    """Is the strategy's entry timing better than random LONG entries?

    Keeps the strategy's own exits (stop, time stop, exit signal) and its number of
    entry signals per underlying, but places the entries on random days of the same
    window. Returns the distribution of profit factors and the strategy's percentile.
    """
    rng = np.random.default_rng(seed)
    sig = {u: strategy.signals(b) for u, b in bars.items()}
    base = summarize(Backtester(bars, sig, settings, max_hold=strategy.max_hold).run(start, end))
    pfs = []
    for _ in range(n_iter):
        rs = {}
        for u, s in sig.items():
            s2 = s.copy()
            win = (s2.index >= pd.Timestamp(start)) & (s2.index <= pd.Timestamp(end))
            k = int((s2.loc[win, "entry"] != 0).sum())
            e = np.zeros(len(s2), dtype=int)
            pos = np.flatnonzero(win & s2["stop_dist"].notna().to_numpy())
            if k and len(pos):
                e[rng.choice(pos, size=min(k, len(pos)), replace=False)] = 1
            s2["entry"] = e
            rs[u] = s2
        m = summarize(Backtester(bars, rs, settings, max_hold=strategy.max_hold).run(start, end))
        pfs.append(R._finite(m["profit_factor"]))
    pfs = np.array(pfs)
    return {"strategy_pf": base["profit_factor"], "random_pf_median": float(np.median(pfs)),
            "random_pf_p95": float(np.quantile(pfs, 0.95)),
            "percentile": float((pfs < R._finite(base["profit_factor"])).mean()), "n_iter": n_iter}


def buy_and_hold(bars, settings, start, end, underlying="GOLD") -> dict:
    """Long one GOLDPETAL x2 position rolled monthly (futures excess return benchmark)."""
    b = bars[underlying]
    s = pd.DataFrame({"entry": 0, "exit_long": False, "exit_short": False,
                      "stop_dist": 0.5 * b["close"], "trail_dist": np.nan}, index=b.index)
    first = b.index[b.index >= pd.Timestamp(start)][0]
    s.loc[first, "entry"] = 1
    from dataclasses import replace
    s2 = replace(settings, risk=replace(settings.risk, risk_per_trade=1.0), contracts=("GOLDPETAL",))
    res = Backtester({underlying: b}, {underlying: s}, s2).run(start, end)
    return {"net_pnl": float(res.legs["net_pnl"].sum()) if len(res.legs) else 0.0,
            "contract": res.legs["contract"].iloc[0] if len(res.legs) else None,
            "lots": int(res.legs["lots"].iloc[0]) if len(res.legs) else 0,
            "max_drawdown": max_drawdown(res.equity)}


def run_suite(settings: Settings, out_dir: str = "reports", names=None, refresh=False,
              n_random=300) -> dict:
    t0 = time.time()
    bars, data_report = load_universe(settings, refresh=refresh)
    split = R.make_split(bars, settings)
    print(f"Data: {', '.join(f'{k} {len(v)} bars' for k, v in bars.items())}")
    print(f"Split: IS {split.is_start.date()} -> {split.is_end.date()} | "
          f"OOS {split.oos_start.date()} -> {split.oos_end.date()} (60/40 by bars)")
    print(f"IS trade floor for parameter selection: {R.min_is_trades_for(split)} "
          f"(pro-rated from the 60-trade OOS gate)")
    names = names or list(ST.REGISTRY)
    results, objs = [], {}
    for n in names:
        out, st, is_res, oos_res = R.evaluate_strategy(ST.get(n), bars, settings, split)
        results.append(out)
        objs[n] = (st, is_res, oos_res)

    table = R.fmt_table(results)
    print("\n" + table + "\n")
    passing = [r for r in results if r["passes"]]
    winner = max(passing, key=lambda r: (r["oos"]["profit_factor"], r["oos"]["trades"])) if passing else None
    report = {"settings": settings.to_dict(), "data_report": data_report,
              "split": {k: str(v.date()) for k, v in vars(split).items()},
              "gates": R.GATES, "results": results, "table": table}
    if winner:
        st, is_res, oos_res = objs[winner["strategy"]]
        print(f"Winner: {winner['strategy']} {st.params}")
        cand = winner
    else:
        print("No strategy passed all out-of-sample gates under the protocol above.")
        st = ST.default()
        is_res = R.run_one(st, bars, settings, split.is_start, split.is_end)
        oos_res = R.run_one(st, bars, settings, split.oos_start, split.oos_end)
        cand = {"strategy": st.name, "params": st.params, "rules": st.rules(),
                "is": summarize(is_res), "oos": summarize(oos_res),
                "oos_yearly": {int(k): round(float(v), 2) for k, v in yearly_pnl(oos_res).items()},
                "is_yearly": {int(k): round(float(v), 2) for k, v in yearly_pnl(is_res).items()}}
        cand["passes"] = R.passes(cand["oos"])
        cand["gate_detail"] = {
            "pf": cand["oos"]["profit_factor"] > R.GATES["oos_pf_min"],
            "trades": cand["oos"]["trades"] >= R.GATES["oos_trades_min"],
            "maxdd": cand["oos"]["max_drawdown"] < R.GATES["oos_maxdd_max"]}
        print(f"\nCandidate deep-dive (recommended for PAPER trading): {st.label()}")
        print(f"  IS : PF {cand['is']['profit_factor']:.2f}, trades {cand['is']['trades']}, "
              f"win {cand['is']['win_rate']:.1%}, max DD {cand['is']['max_drawdown']:.1%}, "
              f"net INR {cand['is']['net_pnl']:,.0f}, CAGR {cand['is']['cagr']:.2%}")
        print(f"  OOS: PF {cand['oos']['profit_factor']:.2f}, trades {cand['oos']['trades']}, "
              f"win {cand['oos']['win_rate']:.1%}, max DD {cand['oos']['max_drawdown']:.1%}, "
              f"net INR {cand['oos']['net_pnl']:,.0f}, CAGR {cand['oos']['cagr']:.2%}")
        print(f"  Gates: PF>1.30 {'PASS' if cand['gate_detail']['pf'] else 'FAIL'} | trades>=60 "
              f"{'PASS' if cand['gate_detail']['trades'] else 'FAIL'} | maxDD<20% "
              f"{'PASS' if cand['gate_detail']['maxdd'] else 'FAIL'}")
    sens = R.sensitivity(st, bars, settings, split)
    stress = R.cost_stress(st, bars, settings, split)
    rnd = random_entry_test(st, bars, settings, split.oos_start, split.oos_end, n_iter=n_random)
    rnd_is = random_entry_test(st, bars, settings, split.is_start, split.is_end, n_iter=n_random)
    bh = {"is": buy_and_hold(bars, settings, split.is_start, split.is_end),
          "oos": buy_and_hold(bars, settings, split.oos_start, split.oos_end)}
    report.update({"winner": winner["strategy"] if winner else None, "candidate": cand,
                   "winner_params": st.params, "winner_rules": st.rules(),
                   "sensitivity": sens, "cost_stress": stress, "random_entry_oos": rnd,
                   "random_entry_is": rnd_is, "buy_and_hold": bh})
    os.makedirs(out_dir, exist_ok=True)
    oos_res.trades.to_csv(os.path.join(out_dir, "candidate_oos_trades.csv"), index=False)
    is_res.trades.to_csv(os.path.join(out_dir, "candidate_is_trades.csv"), index=False)
    oos_res.equity.to_csv(os.path.join(out_dir, "candidate_oos_equity.csv"))
    _print_winner(report, cand)
    report["runtime_sec"] = round(time.time() - t0, 1)
    R.save_json(report, os.path.join(out_dir, "research_results.json"))
    write_markdown(report, os.path.join(out_dir, "RESEARCH_REPORT.md"))
    print(f"\nReports written to {out_dir}/ (RESEARCH_REPORT.md, research_results.json) "
          f"in {report['runtime_sec']}s")
    return report


def _print_winner(report, winner):
    print("\nParameter sensitivity (one at a time):")
    print(_sens_table(report["sensitivity"]))
    print("\nCost stress:")
    print(_stress_table(report["cost_stress"]))
    r, ri = report["random_entry_oos"], report["random_entry_is"]
    print(f"\nRandom-entry test (same exits, same number of entries, {r['n_iter']} runs):")
    print(f"  IS : strategy PF {ri['strategy_pf']:.2f} vs random median {ri['random_pf_median']:.2f} "
          f"(p95 {ri['random_pf_p95']:.2f}) -> beats {ri['percentile']:.0%} of random runs")
    print(f"  OOS: strategy PF {r['strategy_pf']:.2f} vs random median {r['random_pf_median']:.2f} "
          f"(p95 {r['random_pf_p95']:.2f}) -> beats {r['percentile']:.0%} of random runs")
    bh = report["buy_and_hold"]
    print(f"  Buy-and-hold gold futures ({bh['oos']['contract']} x{bh['oos']['lots']}, rolled): OOS net "
          f"INR {bh['oos']['net_pnl']:,.0f}, max DD {bh['oos']['max_drawdown']:.1%}; strategy OOS net "
          f"INR {winner['oos']['net_pnl']:,.0f}, max DD {winner['oos']['max_drawdown']:.1%}")


def _sens_table(rows):
    out = ["| Param | Change | Value | IS PF | IS n | OOS PF | OOS n | OOS MaxDD |", "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        out.append(f"| {r['param']} | {r['change']} | {r['value']} | {r['is_pf']:.2f} | {r['is_trades']} | "
                   f"{r['oos_pf']:.2f} | {r['oos_trades']} | {r['oos_maxdd']:.1%} |")
    return "\n".join(out)


def _stress_table(rows):
    out = ["| Slippage/side | Brokerage/order | IS PF | OOS PF | OOS net INR | OOS MaxDD |", "|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        out.append(f"| {r['slippage_per_side']:.2%} | {r['brokerage']:.0f} | {r['is_pf']:.2f} | {r['oos_pf']:.2f} | "
                   f"{r['oos_net']:,.0f} | {r['oos_maxdd']:.1%} |")
    return "\n".join(out)


def write_markdown(rep: dict, path: str) -> None:
    sp = rep["split"]
    L = ["# MCX research report", "",
         f"In-sample {sp['is_start']} -> {sp['is_end']}; out-of-sample {sp['oos_start']} -> {sp['oos_end']} "
         f"(60/40 by bars). Capital INR {rep['settings']['risk']['capital']:,.0f}. All figures net of "
         f"brokerage, CTT, exchange, SEBI, stamp duty, GST and 0.05%/side slippage.", "",
         "Gates (OOS): PF > 1.30, trades >= 60, max drawdown < 20%.", "",
         "## Strategy comparison", "", rep["table"], ""]
    L += ["## Chosen rules", ""]
    for r in rep["results"]:
        L.append(f"* **{r['strategy']}** {r['params']} - {r['rules']} "
                 f"(IS grid of {r['grid_size']}, median IS PF across grid {r['is_grid_median_pf']:.2f})")
    L.append("")
    L += ["## Skipped signals (risk / margin / lot caps), OOS", ""]
    for r in rep["results"]:
        L.append(f"* {r['strategy']}: {r['oos']['skipped']}")
    L.append("")
    w = rep.get("candidate")
    if w:
        title = "Selected strategy (passed all gates)" if rep.get("winner") else \
            "Recommended candidate for paper trading (did NOT pass every gate)"
        L += [f"## {title}: {w['strategy']} {w['params']}", "", rep["winner_rules"], ""]
        if not rep.get("winner"):
            g = w["gate_detail"]
            L += [f"OOS gates: PF > 1.30 **{'PASS' if g['pf'] else 'FAIL'}** "
                  f"({w['oos']['profit_factor']:.2f}); trades >= 60 **{'PASS' if g['trades'] else 'FAIL'}** "
                  f"({w['oos']['trades']}); max DD < 20% **{'PASS' if g['maxdd'] else 'FAIL'}** "
                  f"({w['oos']['max_drawdown']:.1%}).", ""]
        L += ["| Segment | Trades | Win% | PF | PF ex top-3 | Net P&L (INR) | Max DD | CAGR |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for seg in ("is", "oos"):
            m = w[seg]
            L.append(f"| {seg.upper()} | {m['trades']} | {m['win_rate']:.1%} | {m['profit_factor']:.2f} | "
                     f"{m['pf_ex_top3']:.2f} | {m['net_pnl']:,.0f} | {m['max_drawdown']:.1%} | {m['cagr']:.2%} |")
        L += ["", "### Out-of-sample yearly net P&L (INR)", "", "| Year | Net P&L |", "|---|---:|"]
        L += [f"| {y} | {v:,.0f} |" for y, v in w["oos_yearly"].items()]
        L += ["", "### Parameter sensitivity (one parameter at a time)", "", _sens_table(rep["sensitivity"]), "",
              "### Cost stress", "", _stress_table(rep["cost_stress"]), ""]
        r, ri, bh = rep["random_entry_oos"], rep["random_entry_is"], rep["buy_and_hold"]
        L += ["### Random-entry and buy-and-hold benchmarks", "",
              f"* Random long entries with the same exits and entry count ({r['n_iter']} runs): IS median PF "
              f"{ri['random_pf_median']:.2f} (strategy {ri['strategy_pf']:.2f}, beats {ri['percentile']:.0%}); "
              f"OOS median PF {r['random_pf_median']:.2f} (strategy {r['strategy_pf']:.2f}, beats "
              f"{r['percentile']:.0%}).",
              f"* Buy-and-hold rolled gold futures ({bh['oos']['contract']} x{bh['oos']['lots']}): OOS net INR "
              f"{bh['oos']['net_pnl']:,.0f}, max DD {bh['oos']['max_drawdown']:.1%}.", ""]
    L += ["## Data quality", "", "```", str(rep["data_report"]), "```", ""]
    with open(path, "w") as fh:
        fh.write("\n".join(L))
