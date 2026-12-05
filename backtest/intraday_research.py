"""Round 8: intraday research under the same IS/OOS protocol as the daily families.

* Data: OANDA 5-minute bars converted to MCX terms (``data/intraday.py``).
* Split: the daily research's dates (IS 2010-01-04 -> 2020-02-28, OOS 2020-03-02 -> latest).
* Sizing: the growth research mandate (compounding, 10% risk per trade on current
  equity, 60% margin cap, up to 4 positions, lots limited by margin).
* Selection: each family's grid runs on IS only; the chosen point maximises the
  median IS profit factor of itself and its grid neighbours among points with at
  least the IS trade floor; one OOS run per family.
* Pre-registered pick: the family with the highest IS Sharpe among those with
  IS PF >= 1.30 and IS trades >= floor; if none qualifies, the highest IS Sharpe
  among those with IS PF > 1.0, flagged as missing the PF bar.
* For the pick only: cost stress, grid-neighbour sensitivity, a random-direction
  test, a risk frontier and a per-commodity breakdown. A Sharpe/Kelly check uses
  every family.
"""
from __future__ import annotations

import glob
import math
import os
import pickle
import time
from dataclasses import replace

import numpy as np
import pandas as pd

from backtest import research as R
from backtest.growth import _cagr_txt, frontier_table, growth_settings
from backtest.intraday import (N_SLOTS, build_grid, candidate_trades, run_portfolio, simulate,
                               trading_calendar)
from backtest.metrics import summarize, yearly_pnl
from config.contracts import CONTRACTS
from config.settings import Settings
from strategies.intraday import INTRADAY_REGISTRY, get_intraday

IS_START, IS_END = pd.Timestamp("2010-01-04"), pd.Timestamp("2020-02-28")
OOS_START = pd.Timestamp("2020-03-02")
TARGET_CAGR = 0.75
INTRADAY_RISKS = (0.02, 0.05, 0.10, 0.20, 0.30)
INTRADAY_MARGINS = (0.60, 0.90, 1.00)
CACHE = "data/cache/intraday/grids.pkl"


# ------------------------------------------------------------------ data
def _signature(settings: Settings) -> str:
    files = sorted(glob.glob("data/cache/intraday/*/*.parquet"))
    return f"{len(files)}:{sum(os.path.getsize(f) for f in files)}:{settings.data.apply_import_duty}:" \
           f"{','.join(settings.universe)}"


def load_grids(settings: Settings, refresh: bool = False):
    """DayGrids per underlying plus the trading calendar (cached between runs)."""
    from data.intraday import load_intraday
    sig = _signature(settings)
    if not refresh and os.path.exists(CACHE):
        with open(CACHE, "rb") as fh:
            obj = pickle.load(fh)
        if obj.get("sig") == sig:
            return obj["grids"], obj["cal"]
    bars = load_intraday(settings, refresh=refresh)
    grids = {u: build_grid(d, u) for u, d in bars.items()}
    cal = trading_calendar(grids)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "wb") as fh:
        pickle.dump({"sig": _signature(settings), "grids": grids, "cal": cal}, fh)
    return grids, cal


def make_split(cal: pd.DatetimeIndex) -> R.Split:
    is_days = cal[(cal >= IS_START) & (cal <= IS_END)]
    oos_days = cal[cal >= OOS_START]
    return R.Split(is_days[0], is_days[-1], oos_days[0], oos_days[-1])


# ------------------------------------------------------------------ evaluation
def _by_underlying(res) -> dict:
    t = res.trades
    if t.empty:
        return {}
    out = {}
    for u, g in t.groupby("underlying"):
        pnl = g["net_pnl"]
        loss = -pnl[pnl < 0].sum()
        out[u] = {"trades": int(len(g)), "net": round(float(pnl.sum()), 2),
                  "pf": float(pnl[pnl > 0].sum() / loss) if loss > 0 else float("inf")}
    return out


def evaluate_family(name, grids, cal, settings, split, floor, verbose=True):
    proto = get_intraday(name)
    rows = []
    for p in R.grid_points(proto):
        st = proto.with_params(**p)
        tr = candidate_trades(st, grids)
        m = summarize(run_portfolio(tr, settings, split.is_start, split.is_end, cal))
        rows.append({"params": p, "is": m})
    chosen = R.choose_params(rows, proto, floor)
    st = proto.with_params(**chosen["params"])
    tr = candidate_trades(st, grids)
    is_res = run_portfolio(tr, settings, split.is_start, split.is_end, cal)
    oos_res = run_portfolio(tr, settings, split.oos_start, split.oos_end, cal)
    out = {"strategy": name, "params": st.params, "rules": st.rules(), "grid_size": len(rows),
           "is_grid_median_pf": float(np.median([R._finite(r["is"]["profit_factor"]) for r in rows])),
           "neigh_score": chosen["neigh_score"], "min_is_trades": floor,
           "is": summarize(is_res), "oos": summarize(oos_res),
           "is_by_underlying": _by_underlying(is_res), "oos_by_underlying": _by_underlying(oos_res),
           "oos_yearly": {int(k): round(float(v), 2) for k, v in yearly_pnl(oos_res).items()},
           "grid": rows}
    out["passes"] = R.passes(out["oos"])
    out["meets_target"] = bool(out["oos"]["cagr"] == out["oos"]["cagr"] and out["oos"]["cagr"] >= TARGET_CAGR)
    if verbose:
        i, o = out["is"], out["oos"]
        print(f"  {name}: chosen {st.params} | IS PF {i['profit_factor']:.2f} n={i['trades']} "
              f"CAGR {_cagr_txt(i)} Sharpe {i['sharpe']:.2f} | OOS PF {o['profit_factor']:.2f} n={o['trades']} "
              f"CAGR {_cagr_txt(o)} DD {o['max_drawdown']:.0%} Sharpe {o['sharpe']:.2f} "
              f"-> gates {'PASS' if out['passes'] else 'fail'}, 75%/yr {'MET' if out['meets_target'] else 'not met'}")
    return out, st, tr, is_res, oos_res


def preregistered_pick(results, floor):
    ok = [r for r in results if r["is"]["profit_factor"] >= 1.30 and r["is"]["trades"] >= floor]
    flagged = False
    if not ok:
        ok = [r for r in results if r["is"]["profit_factor"] > 1.0 and r["is"]["trades"] >= floor]
        flagged = True
    if not ok:
        return None, True
    sh = lambda r: r["is"]["sharpe"] if r["is"]["sharpe"] == r["is"]["sharpe"] else -9   # noqa: E731
    return max(ok, key=sh)["strategy"], flagged


def cost_stress(tr, settings, split, cal):
    rows = []
    for slip_, brok in [(0.0005, 20.0), (0.001, 20.0), (0.0015, 20.0), (0.001, 30.0)]:
        s2 = replace(settings, costs=replace(settings.costs, slippage_pct=slip_, brokerage_per_order=brok))
        i_m = summarize(run_portfolio(tr, s2, split.is_start, split.is_end, cal))
        o_m = summarize(run_portfolio(tr, s2, split.oos_start, split.oos_end, cal))
        rows.append({"slippage_per_side": slip_, "brokerage": brok, "is_pf": i_m["profit_factor"],
                     "is_cagr": i_m["cagr"], "oos_pf": o_m["profit_factor"], "oos_cagr": o_m["cagr"],
                     "oos_cagr_txt": _cagr_txt(o_m), "oos_maxdd": o_m["max_drawdown"]})
    return rows


def neighbours(st, grids, settings, split, cal):
    """Each parameter moved one grid step either way (IS and OOS)."""
    rows = []
    for k, vals in st.grid.items():
        i = vals.index(st.params[k])
        for j in (i - 1, i + 1):
            if 0 <= j < len(vals):
                s2 = st.with_params(**{k: vals[j]})
                tr = candidate_trades(s2, grids)
                i_m = summarize(run_portfolio(tr, settings, split.is_start, split.is_end, cal))
                o_m = summarize(run_portfolio(tr, settings, split.oos_start, split.oos_end, cal))
                rows.append({"param": k, "value": vals[j], "is_pf": i_m["profit_factor"], "is_trades": i_m["trades"],
                             "oos_pf": o_m["profit_factor"], "oos_trades": o_m["trades"],
                             "oos_cagr_txt": _cagr_txt(o_m), "oos_maxdd": o_m["max_drawdown"]})
    return rows


def random_direction(tr, grids, settings, split, cal, runs=200, seed=0):
    """Same entry bars and stop distances as the strategy, random direction, market entry, same square-off."""
    rng = np.random.default_rng(seed)
    out = {"IS": [], "OOS": []}
    by_u = {u: g for u, g in tr.groupby("underlying")}
    for _ in range(runs):
        parts = []
        for u, t in by_u.items():
            g = grids[u]
            di = g.days.get_indexer(pd.DatetimeIndex(t["day"]))
            n = g.n_days
            side = np.zeros(n, dtype=int)
            e_slot = np.full(n, N_SLOTS)
            e_px = np.full(n, np.nan)
            stop = np.full(n, np.nan)
            sd = rng.choice([-1, 1], size=len(t))
            dist = np.abs(t["entry_px"].to_numpy() - t["stop_px"].to_numpy())
            es = t["entry_slot"].to_numpy()
            side[di], e_slot[di] = sd, es
            e_px[di] = g.O[di, es]
            stop[di] = e_px[di] - sd * dist
            parts.append(simulate(g, side, e_slot, e_px, stop))
        rt = pd.concat(parts, ignore_index=True)
        for seg, a, b in (("IS", split.is_start, split.is_end), ("OOS", split.oos_start, split.oos_end)):
            out[seg].append(summarize(run_portfolio(rt, settings, a, b, cal))["profit_factor"])
    return {k: np.array(v) for k, v in out.items()}


def frontier(tr, base, split, cal, risks=INTRADAY_RISKS, margins=INTRADAY_MARGINS):
    rows = []
    for mc in margins:
        for r in risks:
            G = growth_settings(base, risk_per_trade=r, max_margin_util=mc)
            for seg, a, b in (("IS", split.is_start, split.is_end), ("OOS", split.oos_start, split.oos_end)):
                m = summarize(run_portfolio(tr, G, a, b, cal))
                rows.append({"margin": mc, "risk": r, "seg": seg, "cagr": m["cagr"], "cagr_txt": _cagr_txt(m),
                             "max_dd": m["max_drawdown"], "trades": m["trades"], "pf": m["profit_factor"],
                             "sharpe": m["sharpe"], "final_equity": m["final_equity"]})
    return rows


def charges_bp(settings: Settings) -> float:
    """Proportional MCX charges per round trip in basis points (no brokerage, no slippage)."""
    c = settings.costs
    return 1e4 * (c.ctt_sell + c.stamp_buy + 2 * (c.exchange_txn + c.sebi_per_crore / 1e7) * (1 + c.gst))


def cost_decomposition(name, st, tr, settings, split, cal) -> dict:
    """Post-hoc diagnostic (not used for selection): gross edge per trade vs costs, and a near-frictionless run."""
    out = {"strategy": name}
    ch = charges_bp(settings)
    for seg, a, b in (("IS", split.is_start, split.is_end), ("OOS", split.oos_start, split.oos_end)):
        t = tr[(tr["day"] >= a) & (tr["day"] <= b)]
        g = 1e4 * t["side"] * (t["exit_px"] - t["entry_px"]) / t["entry_px"]
        out[seg] = {"n": int(len(t)), "gross_bp": float(g.mean()) if len(t) else float("nan"),
                    "sd_bp": float(g.std()) if len(t) else float("nan")}
        out[seg]["breakeven_slip_pct"] = (out[seg]["gross_bp"] - ch) / 2 / 100
    lo = growth_settings(settings, risk_per_trade=0.02)
    lo = replace(lo, costs=replace(lo.costs, slippage_pct=0.0))          # one tick per side remains
    for seg, a, b in (("IS", split.is_start, split.is_end), ("OOS", split.oos_start, split.oos_end)):
        res = run_portfolio(tr, lo, a, b, cal)
        m = summarize(res)
        tt = res.trades
        if len(tt):
            units = tt["lots"] * tt["contract"].map(lambda c: CONTRACTS[c].lot_units)
            cbp = 1e4 * tt["costs"] / (units * tt["entry_price"])
            out[seg]["tick_cost_bp_median"] = float(cbp.median())
        else:
            out[seg]["tick_cost_bp_median"] = float("nan")
        out[seg].update({"tick_pf": m["profit_factor"], "tick_cagr": m["cagr"], "tick_cagr_txt": _cagr_txt(m),
                         "tick_sharpe": m["sharpe"], "tick_dd": m["max_drawdown"]})
    return out


def sharpe_blend(eqs: dict) -> dict:
    out = {}
    for seg in ("IS", "OOS"):
        rets = pd.DataFrame({n: e[seg].pct_change() for n, e in eqs.items()}).dropna()
        rets = rets.loc[:, rets.std() > 0]
        sh = (rets.mean() / rets.std() * np.sqrt(252)).round(2).to_dict()
        bl = rets.mean(axis=1)
        bsh = float(bl.mean() / bl.std() * np.sqrt(252)) if bl.std() > 0 else float("nan")
        corr = rets.corr().values[np.triu_indices(rets.shape[1], 1)].mean() if rets.shape[1] > 1 else float("nan")
        out[seg] = {"single": sh, "blend": round(bsh, 2), "avg_corr": round(float(corr), 2),
                    "kelly_growth": round(max(bsh, 0) ** 2 / 2, 3)}
    return out


# ------------------------------------------------------------------ main
def run_intraday(settings: Settings, out_dir: str = "reports", refresh: bool = False, random_runs: int = 200) -> dict:
    t0 = time.time()
    grids, cal = load_grids(settings, refresh=refresh)
    split = make_split(cal)
    G = growth_settings(settings)
    floor = R.min_is_trades_for(split)
    print("ROUND 8: INTRADAY (5-minute bars, flat by the session end)")
    for u, g in grids.items():
        print(f"  {u}: {g.valid_day.sum()} sessions {g.days[0].date()} -> {g.days[-1].date()}, "
              f"median ATR {np.nanmedian(g.atr / g.prev_close):.2%} of price")
    print(f"Sizing: risk {G.risk.risk_per_trade:.0%}/trade on current equity, {G.risk.max_margin_util:.0%} margin cap, "
          f"up to {G.risk.max_open_positions} positions. Costs: all MCX charges + "
          f"{settings.costs.slippage_pct:.2%}/side slippage (min 1 tick)")
    print(f"Split: IS {split.is_start.date()} -> {split.is_end.date()} | OOS {split.oos_start.date()} -> "
          f"{split.oos_end.date()} | IS trade floor {floor}\n")
    results, eqs, trades = [], {}, {}
    for name in INTRADAY_REGISTRY:
        out, st, tr, i_res, o_res = evaluate_family(name, grids, cal, G, split, floor)
        results.append(out)
        eqs[name] = {"IS": i_res.equity, "OOS": o_res.equity}
        trades[name] = (st, tr)
    table = R.fmt_table(results)
    print("\n" + table + "\n")
    pick, flagged = preregistered_pick(results, floor)
    print(f"Pre-registered pick (highest IS Sharpe with IS PF >= 1.30 and IS trades >= {floor}): {pick}"
          + (" [no family reached IS PF 1.30; fallback rule IS PF > 1.0 used]" if flagged and pick else ""))
    rep = {"settings": G.to_dict(), "split": {k: str(v.date()) for k, v in vars(split).items()}, "floor": floor,
           "results": results, "table": table, "pick": pick, "pick_flagged": flagged}
    if pick:
        st, tr = trades[pick]
        res = next(r for r in results if r["strategy"] == pick)
        print(f"\nDeep-dive on {st.label()}")
        print("  OOS by commodity: " + ", ".join(f"{u} PF {v['pf']:.2f} n={v['trades']} net {v['net']:,.0f}"
                                                 for u, v in res["oos_by_underlying"].items()))
        rep["cost_stress"] = cost_stress(tr, G, split, cal)
        for c in rep["cost_stress"]:
            print(f"  cost stress slip {c['slippage_per_side']:.2%} brokerage {c['brokerage']:.0f}: "
                  f"IS PF {c['is_pf']:.2f} | OOS PF {c['oos_pf']:.2f} CAGR {c['oos_cagr_txt']}")
        rep["neighbours"] = neighbours(st, grids, G, split, cal)
        for nb in rep["neighbours"]:
            print(f"  neighbour {nb['param']}={nb['value']}: IS PF {nb['is_pf']:.2f} n={nb['is_trades']} | "
                  f"OOS PF {nb['oos_pf']:.2f} n={nb['oos_trades']} CAGR {nb['oos_cagr_txt']}")
        rd = random_direction(tr, grids, G, split, cal, runs=random_runs)
        rep["random"] = {}
        for seg in ("IS", "OOS"):
            actual = res["is" if seg == "IS" else "oos"]["profit_factor"]
            pfs = rd[seg][np.isfinite(rd[seg])]
            pct = float((pfs < actual).mean()) if len(pfs) else float("nan")
            rep["random"][seg] = {"median_pf": float(np.median(pfs)) if len(pfs) else float("nan"),
                                  "p95_pf": float(np.quantile(pfs, 0.95)) if len(pfs) else float("nan"),
                                  "strategy_pf": actual, "beats_pct": pct}
            print(f"  random direction ({random_runs} runs) {seg}: median PF {rep['random'][seg]['median_pf']:.2f}, "
                  f"95th pct {rep['random'][seg]['p95_pf']:.2f}; strategy PF {actual:.2f} beats {pct:.0%}")
        fr = frontier(tr, settings, split, cal)
        rep["frontier"] = {"rows": fr, "table": frontier_table(fr)}
        print(f"\n  Risk frontier, CAGR / max drawdown: {st.label()}")
        print(rep["frontier"]["table"])
    ch = charges_bp(settings)
    print(f"\nCost decomposition (post-hoc diagnostic, not used for selection). Round trip at the brief's costs: "
          f"{2 * settings.costs.slippage_pct * 1e4:.1f} bp slippage + {ch:.1f} bp charges + INR "
          f"{2 * settings.costs.brokerage_per_order:.0f} brokerage (+GST). 'Tick' = slippage cut to one tick per "
          "side, risk 2%/trade:")
    rep["decomposition"] = []
    for name in INTRADAY_REGISTRY:
        st, tr = trades[name]
        d = cost_decomposition(name, st, tr, settings, split, cal)
        rep["decomposition"].append(d)
        print(f"  {name}: gross edge/trade IS {d['IS']['gross_bp']:+.1f} bp (sd {d['IS']['sd_bp']:.0f}) | OOS "
              f"{d['OOS']['gross_bp']:+.1f} bp (sd {d['OOS']['sd_bp']:.0f}) | break-even slippage IS "
              f"{d['IS']['breakeven_slip_pct']:.3f}%/side | tick: IS PF {d['IS']['tick_pf']:.2f} Sharpe "
              f"{d['IS']['tick_sharpe']:.2f}, OOS PF {d['OOS']['tick_pf']:.2f} Sharpe {d['OOS']['tick_sharpe']:.2f} "
              f"CAGR {d['OOS']['tick_cagr_txt']}")
    rep["blend"] = sharpe_blend(eqs)
    for seg, v in rep["blend"].items():
        print(f"\n{seg}: Sharpe by family {v['single']} | equal-weight blend {v['blend']} (avg corr {v['avg_corr']})"
              f" -> Kelly ceiling ~{v['kelly_growth']:.0%}/yr")
    best = max(results, key=lambda r: r["oos"]["cagr"] if r["oos"]["cagr"] == r["oos"]["cagr"] else -9)
    rep["best_oos"] = {"strategy": best["strategy"], "cagr": best["oos"]["cagr"], "max_dd": best["oos"]["max_drawdown"]}
    print(f"\nTarget check: any family with OOS CAGR >= {TARGET_CAGR:.0%}? "
          f"{'YES' if any(r['meets_target'] for r in results) else 'NO'} (best OOS: {best['strategy']} "
          f"{_cagr_txt(best['oos'])}, DD {best['oos']['max_drawdown']:.0%})")
    os.makedirs(out_dir, exist_ok=True)
    slim = {k: v for k, v in rep.items() if k != "results"}
    slim["results"] = [{k: r[k] for k in ("strategy", "params", "rules", "is", "oos", "is_by_underlying",
                                          "oos_by_underlying", "oos_yearly", "passes", "meets_target")}
                       for r in results]
    R.save_json(R.to_jsonable(slim), os.path.join(out_dir, "intraday_results.json"))
    write_markdown(rep, os.path.join(out_dir, "INTRADAY_REPORT.md"))
    print(f"\nReports written to {out_dir}/ (INTRADAY_REPORT.md, intraday_results.json) in {time.time() - t0:.0f}s")
    return rep


def _f(x, fmt="{:.2f}"):
    return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else fmt.format(x)


def write_markdown(rep: dict, path: str) -> None:
    s = rep["split"]
    L = ["# Round 8: intraday research (5-minute bars, flat by the session end)", "",
         f"In-sample {s['is_start']} -> {s['is_end']}; out-of-sample {s['oos_start']} -> {s['oos_end']}. "
         "Starting equity INR 50,000, compounding. Net of all MCX charges and 0.05%/side slippage (at least one tick). "
         "Data: OANDA 5-minute mid prices x USD/INR (x import duty for bullion), restricted to MCX hours.", "",
         "## Protocol table (research risk 10%/trade, 60% margin cap, up to 4 positions)", "",
         "Each family's parameters were chosen on the in-sample grid only (neighbourhood-median PF), then run once "
         "out of sample. The Gate column applies the original gates (PF > 1.30, trades >= 60, max DD < 20%).", "",
         rep["table"], "",
         "| Family | IS Sharpe | OOS Sharpe | OOS CAGR | OOS by commodity (PF / trades) |", "|---|---:|---:|---:|---|"]
    for r in rep["results"]:
        bu = "; ".join(f"{u} {_f(v['pf'])} / {v['trades']}" for u, v in r["oos_by_underlying"].items())
        L.append(f"| {r['strategy']} | {_f(r['is']['sharpe'])} | {_f(r['oos']['sharpe'])} | {_cagr_txt(r['oos'])} | {bu} |")
    L += ["", "## Rules of the chosen settings", ""]
    for r in rep["results"]:
        L.append(f"* **{r['strategy']}** {r['params']}: {r['rules']}")
    pick = rep["pick"]
    L += ["", f"## Pre-registered pick: {pick or 'none'}", ""]
    if pick:
        if rep["pick_flagged"]:
            L.append("No family reached IS PF 1.30, so the fallback rule (highest IS Sharpe with IS PF > 1.0) applied.")
            L.append("")
        L += ["### Cost stress", "", "| Slippage/side | Brokerage | IS PF | OOS PF | OOS CAGR | OOS max DD |",
              "|---:|---:|---:|---:|---:|---:|"]
        for c in rep["cost_stress"]:
            L.append(f"| {c['slippage_per_side']:.2%} | {c['brokerage']:.0f} | {_f(c['is_pf'])} | {_f(c['oos_pf'])} | "
                     f"{c['oos_cagr_txt']} | {_f(c['oos_maxdd'], '{:.0%}')} |")
        L += ["", "### Grid neighbours (one step per parameter)", "",
              "| Param | Value | IS PF | IS trades | OOS PF | OOS trades | OOS CAGR |", "|---|---:|---:|---:|---:|---:|---:|"]
        for nb in rep["neighbours"]:
            L.append(f"| {nb['param']} | {nb['value']} | {_f(nb['is_pf'])} | {nb['is_trades']} | {_f(nb['oos_pf'])} | "
                     f"{nb['oos_trades']} | {nb['oos_cagr_txt']} |")
        L += ["", "### Random-direction test", "",
              "Same entry bars and stop distances, random long/short, market entry, same square-off.", ""]
        for seg, v in rep["random"].items():
            L.append(f"* {seg}: random median PF {_f(v['median_pf'])}, 95th percentile {_f(v['p95_pf'])}; "
                     f"strategy PF {_f(v['strategy_pf'])} beats {_f(v['beats_pct'], '{:.0%}')} of random runs.")
        L += ["", "### Risk frontier (CAGR / max drawdown; 'ruin' = equity went to zero)", "",
              rep["frontier"]["table"], ""]
    L += ["## Why every family fails: gross edge per trade vs costs", "",
          "Post-hoc diagnostic on the chosen settings, not used for selection. 'Gross edge' is the mean "
          "mid-price move per trade in the trade's direction, before any cost. At the brief's costs a round trip "
          "pays 10 bp of slippage plus about 1.7 bp of charges plus INR 40 brokerage (+GST). 'Tick' re-runs the "
          "same trades with slippage cut to one tick per side, at 2% risk per trade.", "",
          "| Family | Candidate trades IS / OOS | IS gross bp/trade (sd) | OOS gross bp/trade (sd) | "
          "Break-even slippage (IS) | Tick: median charges+brokerage IS (bp) | Tick: IS PF / Sharpe | "
          "Tick: OOS PF / Sharpe / CAGR |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for d in rep.get("decomposition", []):
        i, o = d["IS"], d["OOS"]
        L.append(f"| {d['strategy']} | {i['n']:,} / {o['n']:,} | {i['gross_bp']:+.1f} ({i['sd_bp']:.0f}) | {o['gross_bp']:+.1f} ({o['sd_bp']:.0f}) | "
                 f"{i['breakeven_slip_pct']:.3f}%/side | {_f(i['tick_cost_bp_median'], '{:.0f}')} | {_f(i['tick_pf'])} / {_f(i['tick_sharpe'])} | "
                 f"{_f(o['tick_pf'])} / {_f(o['tick_sharpe'])} / {o['tick_cagr_txt']} |")
    L += ["", "The protocol table counts only trades actually taken. At 10% risk per trade every family lost most "
          "of the account within its first few hundred trades; after that, one lot risked more than 10% of what "
          "was left, so the sizer skipped most candidate trades. Break-even slippage ignores brokerage and the "
          "one-tick minimum, so it flatters the strategies. Even the 'tick' runs lose money: on INR 50k each trade's "
          "notional is only about INR 20-80k, so the flat INR 20/order brokerage alone (INR 47 a round trip with GST) "
          "costs 6-20 bp, and more once losses shrink the account.", "",
          "## Sharpe and the growth ceiling", ""]
    for seg, v in rep["blend"].items():
        L.append(f"* {seg}: Sharpe by family {v['single']}; equal-weight blend {v['blend']} (average correlation "
                 f"{v['avg_corr']}). Kelly ceiling on growth ~{v['kelly_growth']:.0%}/yr.")
    b = rep["best_oos"]
    L += ["", f"Best OOS CAGR of any family: {b['strategy']} {_f(b['cagr'], '{:.1%}')} with a "
          f"{_f(b['max_dd'], '{:.0%}')} max drawdown. 75-100% a year needs a sustained Sharpe of roughly 1.1-1.3 "
          "or more at full-Kelly leverage."]
    with open(path, "w") as fh:
        fh.write("\n".join(L) + "\n")
