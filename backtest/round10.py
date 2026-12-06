"""Round 10: combination search across every daily family ("permutations and combinations").

Blending strategies whose returns do not move together raises the Sharpe ratio,
and a higher Sharpe lets leverage rise within the same drawdown limit.

Protocol (fixed before the out-of-sample run, see RESEARCH_LOG.md round 10):

* Components: the 16 daily families (A-M, N1-N4) at their in-sample-chosen
  parameters (rounds 7 and 9), each on two universes: all four commodities, or
  bullion only (gold + silver) -> 32 components.
* Every combination of 1, 2 or 3 components (5,488 portfolios), equal capital,
  is scored on IN-SAMPLE daily returns at research sizing (10% risk, 60% margin).
* Pick: the highest IS Sharpe among portfolios with IS CAGR > 0 and a profit
  factor >= 1.30 over all their IS trades.
* Leverage: one common risk per trade (5-50%) and margin cap (60/90/100%) for all
  components, chosen in-sample as the highest IS CAGR with IS max DD <= 40%,
  with sub-accounts rebalanced monthly. That one setting is run out of sample.
* Information only (no decision): the 10 best IS portfolios' OOS results at
  research sizing, to show whether the in-sample ranking carries over.

Approximation: sub-accounts are simulated at the full INR 50k each and combined
by percentage returns. With 2-3 real sub-accounts of INR 17-25k, fewer lots fit.
"""
from __future__ import annotations

import itertools
import json
import os
import time

import numpy as np
import pandas as pd

import strategies as ST
from backtest import research as R
from backtest.growth import _cagr_txt, growth_settings
from backtest.metrics import profit_factor
from backtest.round9 import DD_CAP, LEV_MARGINS, LEV_RISKS, combine, meets_target, tag_bars
from config.settings import Settings
from data import load_universe
from strategies.trend_family import get_round9

UNIVERSES = {"all": ("GOLD", "SILVER", "CRUDE", "NATGAS"), "bullion": ("GOLD", "SILVER")}


def chosen_params(reports_dir="reports") -> dict:
    out = {}
    for f in ("growth_results.json", "round9_results.json"):
        with open(os.path.join(reports_dir, f)) as fh:
            for r in json.load(fh)["results"]:
                out[r["strategy"]] = r["params"]
    return out


def make(name, params):
    return get_round9(name, **params) if name.startswith("N") else ST.get(name, **params)


def _sub(bars, uni):
    return {u: b for u, b in bars.items() if u in UNIVERSES[uni]}


def _stats(rets: pd.Series) -> tuple[float, float, float]:
    eq = (1 + rets).cumprod()
    years = len(rets) / 252
    cg = eq.iloc[-1] ** (1 / years) - 1 if eq.iloc[-1] > 0 else -1.0
    sh = rets.mean() / rets.std() * np.sqrt(252) if rets.std() > 0 else 0.0
    dd = float(((eq.cummax() - eq) / eq.cummax()).max())
    return float(sh), float(cg), dd


def _fmt(m):
    return (f"CAGR {_cagr_txt(m)} | max DD {m['max_drawdown']:.0%} | PF {m['profit_factor']:.2f} | "
            f"trades {m['trades']} | Sharpe {m['sharpe']:.2f}")


def run_round10(settings: Settings, out_dir="reports") -> dict:
    t0 = time.time()
    bars, _ = load_universe(settings)
    tag_bars(bars)
    split = R.make_split(bars, settings)
    G = growth_settings(settings)
    params = chosen_params()
    comps = [(n, u) for n in params for u in UNIVERSES]
    print("ROUND 10: combination search over every daily family (in-sample selection, one OOS run)")
    print(f"Target: OOS CAGR >= 75%, PF > 1.3, max DD <= {DD_CAP:.0%}")
    print(f"{len(comps)} components (16 families x 2 universes); portfolios of 1-3 components scored on IS "
          f"{split.is_start.date()} -> {split.is_end.date()}")
    is_res = {c: R.run_one(make(c[0], params[c[0]]), _sub(bars, c[1]), G, split.is_start, split.is_end) for c in comps}
    idx = is_res[comps[0]].equity.index
    rets = pd.DataFrame({c: is_res[c].equity.reindex(idx).ffill().pct_change().fillna(0.0) for c in comps})
    pnl = {c: (is_res[c].trades["net_pnl"].to_numpy() if len(is_res[c].trades) else np.array([])) for c in comps}
    rows = []
    for k in (1, 2, 3):
        for combo in itertools.combinations(range(len(comps)), k):
            cs = [comps[i] for i in combo]
            sh, cg, dd = _stats(rets[cs].mean(axis=1))
            allp = np.concatenate([pnl[c] for c in cs])
            pf = profit_factor(pd.Series(allp)) if len(allp) else float("nan")
            rows.append({"combo": cs, "is_sharpe": sh, "is_cagr": cg, "is_dd": dd, "is_pf": pf, "n": int(len(allp))})
    print(f"Scored {len(rows):,} portfolios in-sample.")
    ok = [r for r in rows if r["is_cagr"] > 0 and r["is_pf"] == r["is_pf"] and r["is_pf"] >= 1.30]
    ok.sort(key=lambda r: -r["is_sharpe"])
    if not ok:
        print("No portfolio had IS CAGR > 0 and IS PF >= 1.30.")
        return {}
    pick = ok[0]
    name = " + ".join(f"{n}[{u}]" for n, u in pick["combo"])
    print(f"\nPick (highest IS Sharpe, IS CAGR > 0, IS PF >= 1.30): {name}\n"
          f"  IS at research sizing: Sharpe {pick['is_sharpe']:.2f}, CAGR {pick['is_cagr']:.1%}, max DD "
          f"{pick['is_dd']:.0%}, PF {pick['is_pf']:.2f}, trades {pick['n']}")

    # leverage chosen in-sample under the drawdown cap (monthly-rebalanced sub-accounts)
    lev_rows = []
    for mc in LEV_MARGINS:
        for r in LEV_RISKS:
            S = growth_settings(settings, risk_per_trade=r, max_margin_util=mc)
            parts = [R.run_one(make(n, params[n]), _sub(bars, u), S, split.is_start, split.is_end) for n, u in pick["combo"]]
            c = combine(parts, split.is_start, split.is_end)
            lev_rows.append({"risk": r, "margin": mc, **{k: v for k, v in c.items() if k != "equity"}})
    good = [x for x in lev_rows if x["max_drawdown"] <= DD_CAP and x["final_equity"] > 0]
    rep = {"split": {k: str(v.date()) for k, v in vars(split).items()}, "n_portfolios": len(rows),
           "pick": {**pick, "name": name}, "leverage_rows": lev_rows}
    if good:
        best = max(good, key=lambda x: x["cagr"])
        S = growth_settings(settings, risk_per_trade=best["risk"], max_margin_util=best["margin"])
        parts = [R.run_one(make(n, params[n]), _sub(bars, u), S, split.oos_start, split.oos_end) for n, u in pick["combo"]]
        oos = {k: v for k, v in combine(parts, split.oos_start, split.oos_end).items() if k != "equity"}
        rep["chosen"] = {"risk": best["risk"], "margin": best["margin"], "is": best, "oos": oos,
                         "meets_target": meets_target(oos)}
        print(f"\nLeverage chosen in-sample (highest IS CAGR with IS max DD <= {DD_CAP:.0%}): risk {best['risk']:.0%}, "
              f"margin {best['margin']:.0%}\n  IS : {_fmt(best)}\n  OOS: {_fmt(oos)}  -> "
              f"{'MEETS TARGET' if meets_target(oos) else 'below target'}")
    else:
        rep["chosen"] = None
        print(f"No leverage setting kept the IS drawdown within {DD_CAP:.0%}.")

    print("\nInformation only: the 10 best IS portfolios, out of sample at research sizing (10% risk, 60% margin)")
    info = []
    for r in ok[:10]:
        parts = [R.run_one(make(n, params[n]), _sub(bars, u), G, split.oos_start, split.oos_end) for n, u in r["combo"]]
        o = {k: v for k, v in combine(parts, split.oos_start, split.oos_end).items() if k != "equity"}
        nm = " + ".join(f"{n.split('_')[0]}[{u}]" for n, u in r["combo"])
        info.append({"name": nm, "is_sharpe": r["is_sharpe"], "is_cagr": r["is_cagr"], "is_dd": r["is_dd"], "oos": o})
        print(f"  {nm:<28} IS Sharpe {r['is_sharpe']:.2f} CAGR {r['is_cagr']:.1%} DD {r['is_dd']:.0%} | OOS CAGR "
              f"{_cagr_txt(o)} DD {o['max_drawdown']:.0%} PF {o['profit_factor']:.2f} Sharpe {o['sharpe']:.2f}")
    rep["top10_info"] = info
    os.makedirs(out_dir, exist_ok=True)
    R.save_json(R.to_jsonable(rep), os.path.join(out_dir, "round10_results.json"))
    write_markdown(rep, os.path.join(out_dir, "ROUND10_REPORT.md"))
    print(f"\nReports written to {out_dir}/ (ROUND10_REPORT.md, round10_results.json) in {time.time() - t0:.0f}s")
    return rep


def write_markdown(rep, path):
    s = rep["split"]
    p = rep["pick"]
    L = ["# Round 10: combination search across every daily family", "",
         f"Target: out-of-sample CAGR >= 75%, PF > 1.30, max DD <= 40%. In-sample {s['is_start']} -> {s['is_end']}; "
         f"out-of-sample {s['oos_start']} -> {s['oos_end']}. INR 50,000 start, compounding, all MCX charges and "
         "0.05%/side slippage.", "",
         f"{rep['n_portfolios']:,} portfolios (1-3 of 32 components: 16 families x all-commodity or bullion-only) were "
         "scored on in-sample returns only.", "",
         f"## Pick: {p['name']}", "",
         f"In-sample at research sizing (10% risk, 60% margin): Sharpe {p['is_sharpe']:.2f}, CAGR {p['is_cagr']:.1%}, "
         f"max DD {p['is_dd']:.0%}, PF {p['is_pf']:.2f}, {p['n']} trades.", ""]
    c = rep.get("chosen")
    if c:
        L += [f"Leverage chosen in-sample: {c['risk']:.0%} risk per trade, {c['margin']:.0%} margin cap.", "",
              "| Segment | CAGR | Max DD | PF | Trades | Sharpe |", "|---|---:|---:|---:|---:|---:|"]
        for seg in ("is", "oos"):
            m = c[seg]
            L.append(f"| {seg.upper()} | {_cagr_txt(m)} | {m['max_drawdown']:.0%} | {m['profit_factor']:.2f} | "
                     f"{m['trades']} | {m['sharpe']:.2f} |")
        L += ["", f"Target met out of sample: **{'yes' if c['meets_target'] else 'no'}**.", ""]
    L += ["## Information only: the 10 best in-sample portfolios, out of sample at research sizing", "",
          "| Portfolio | IS Sharpe | IS CAGR | IS DD | OOS CAGR | OOS DD | OOS PF | OOS Sharpe |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rep["top10_info"]:
        o = r["oos"]
        L.append(f"| {r['name']} | {r['is_sharpe']:.2f} | {r['is_cagr']:.1%} | {r['is_dd']:.0%} | {_cagr_txt(o)} | "
                 f"{o['max_drawdown']:.0%} | {o['profit_factor']:.2f} | {o['sharpe']:.2f} |")
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")
