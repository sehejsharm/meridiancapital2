"""Strategy research loop: in-sample grid -> plateau selection -> one out-of-sample run.

Protocol (fixed before any out-of-sample number is looked at)
-------------------------------------------------------------
1. Data 2011-01-01 .. latest bar; first 60% of trading days in-sample (IS),
   last 40% out-of-sample (OOS).  Each window starts with Rs 50,000 cash.
2. For each strategy, every combination of its small grid (<= 4 parameters) is
   backtested on IS only, at 1% risk per trade.
3. Selection uses IS only: among combos with >= 100 IS trades and IS max
   drawdown < 20%, pick the one with the highest *neighbourhood* PF (median
   IS PF of the combo and every combo one grid step away).  This prefers broad
   plateaus over isolated peaks.
4. The chosen combo is run once on OOS.  PASS requires the gates
   (PF > 1.30, >= 60 trades, max DD < 20%) on BOTH IS and OOS.
6. Winner: among PASS strategies, the one with the highest IS neighbourhood
   PF (an IS-only criterion), written to reports/winner.json.
5. For transparency the OOS PF of *every* combo is also recorded (never used
   for selection): if the edge is real, most IS-good combos stay good OOS.

Usage::

    python -m research_loop.run_research                 # all registered strategies
    python -m research_loop.run_research --only C D      # a subset
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

from backtest import validation as V
from config.settings import DEFAULT
from data.panel import build
from data import universe as U
from strategies import registry as R

_PANELS: dict = {}   # panels shared with worker processes (fork)
_SP = None


def _init():
    global _SP
    if not _PANELS:
        _PANELS["stocks"] = build()
        _PANELS["etf"] = build(tickers=U.etf_tickers())
        _SP = V.split(_PANELS["stocks"])


def _panel(cls):
    return _PANELS[getattr(cls, "PANEL", "stocks")]


def _eval(args):
    name, params = args
    cls = R.get(name)
    st = cls(**params)
    P = _panel(cls)
    sig = st.signals(P)
    _, mi = V.run_window(P, st, _SP.is_start, _SP.is_end, sig=sig)
    _, mo = V.run_window(P, st, _SP.oos_start, _SP.oos_end, sig=sig)
    row = {**params}
    for k in ("trades", "profit_factor", "win_rate", "max_dd", "cagr", "net_pnl", "pf_ex_top3"):
        row[f"is_{k}"] = mi[k]
        row[f"oos_{k}"] = mo[k]
    return row


def neighbourhood_score(grid: pd.DataFrame, keys: list[str], values: dict) -> pd.Series:
    pos = {k: {v: i for i, v in enumerate(values[k])} for k in keys}
    idx = {tuple(pos[k][r[k]] for k in keys): i for i, r in grid.iterrows()}
    pf = grid["is_profit_factor"].replace(np.inf, np.nan).to_numpy()
    out = np.full(len(grid), np.nan)
    for coord, i in idx.items():
        vals = [pf[i]]
        for d in range(len(keys)):
            for step in (-1, 1):
                c = list(coord)
                c[d] += step
                if tuple(c) in idx:
                    vals.append(pf[idx[tuple(c)]])
        out[i] = np.nanmedian(vals)
    return pd.Series(out, index=grid.index)


def select(grid: pd.DataFrame, keys: list[str], values: dict, min_trades: int = 100) -> pd.Series | None:
    g = grid.copy()
    g["nbhd_pf"] = neighbourhood_score(g, keys, values)
    ok = g[(g.is_trades >= min_trades) & (g.is_max_dd < V.GATES["max_dd"])]
    if ok.empty:
        return None
    return ok.sort_values(["nbhd_pf", "is_profit_factor"], ascending=False).iloc[0]


def research(names: list[str], procs: int = 4) -> pd.DataFrame:
    _init()
    os.makedirs(DEFAULT.reports_dir, exist_ok=True)
    rows = []
    for name in names:
        cls = R.get(name)
        keys = list(cls.GRID)
        combos = [dict(zip(keys, v)) for v in itertools.product(*(cls.GRID[k] for k in keys))]
        t = time.time()
        with Pool(procs, initializer=_init) as pool:
            res = pool.map(_eval, [(cls.name, c) for c in combos])
        grid = pd.DataFrame(res)
        grid["nbhd_pf"] = neighbourhood_score(grid, keys, cls.GRID)
        grid.to_csv(os.path.join(DEFAULT.reports_dir, f"grid_{cls.name}.csv"), index=False)
        pick = select(grid, keys, cls.GRID)
        is_good = grid[(grid.is_profit_factor > 1.3) & (grid.is_trades >= 100)]
        summary = {
            "strategy": cls.name, "title": cls.title, "combos": len(grid),
            "is_pf_median": round(float(grid.is_profit_factor.median()), 3),
            "oos_pf_median": round(float(grid.oos_profit_factor.median()), 3),
            "is_pass_share": round(len(is_good) / len(grid), 3),
            "oos_pf_median_of_is_pass": round(float(is_good.oos_profit_factor.median()), 3) if len(is_good) else np.nan,
            "secs": round(time.time() - t, 1),
        }
        if pick is None:
            summary.update({"params": None, "verdict": "no combo meets the IS selection rule"})
        else:
            params = {k: (int(pick[k]) if k in cls.INT_PARAMS else float(pick[k])) for k in keys}
            st = cls(**params)
            P = _panel(cls)
            sig = st.signals(P)
            _, mi = V.run_window(P, st, _SP.is_start, _SP.is_end, sig=sig)
            _, mo = V.run_window(P, st, _SP.oos_start, _SP.oos_end, sig=sig)
            summary.update({"params": params, "nbhd_pf": round(float(pick["nbhd_pf"]), 3), "is": mi, "oos": mo, "is_gates": V.gates(mi), "oos_gates": V.gates(mo),
                            "verdict": "PASS" if V.passes(mo) and V.passes(mi) else "FAIL"})
        rows.append(summary)
        print(json.dumps({k: v for k, v in summary.items() if k not in ("is", "oos")}, default=str))
        if pick is not None:
            print("   IS :", {k: summary["is"][k] for k in ("trades", "profit_factor", "win_rate", "max_dd", "cagr", "net_pnl")})
            print("   OOS:", {k: summary["oos"][k] for k in ("trades", "profit_factor", "win_rate", "max_dd", "cagr", "net_pnl")})
    with open(os.path.join(DEFAULT.reports_dir, "research_results.json"), "w") as f:
        json.dump({"split": {k: str(v.date()) for k, v in vars(_SP).items()}, "results": rows}, f, indent=1, default=str)
    passing = [r for r in rows if r.get("verdict") == "PASS"]
    if passing and set(names) == set(R.REGISTRY):
        best = max(passing, key=lambda r: (r["nbhd_pf"], r["is"]["profit_factor"]))
        with open(os.path.join(DEFAULT.reports_dir, "winner.json"), "w") as f:
            json.dump({"strategy": best["strategy"], "params": best["params"], "nbhd_pf": best["nbhd_pf"],
                       "split": {k: str(v.date()) for k, v in vars(_SP).items()},
                       "rule": "PASS on IS and OOS gates; highest IS neighbourhood PF"}, f, indent=1)
        print(f"WINNER (IS-only tie-break among passing strategies): {best['strategy']} {best['params']}")
    write_comparison(rows)
    return pd.DataFrame(rows)


def write_comparison(rows: list[dict]) -> None:
    lines = ["| Strategy | Params (IS-selected) | Period | Trades | PF | Win % | Max DD | CAGR | Net P&L (Rs) | Verdict |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        if r.get("params") is None:
            lines.append(f"| {r['strategy']} | none met IS rule (median IS PF {r['is_pf_median']}) | IS | - | - | - | - | - | - | FAIL |")
            continue
        ps = ", ".join(f"{k}={v:g}" for k, v in r["params"].items())
        for per in ("is", "oos"):
            m = r[per]
            lines.append(f"| {r['strategy']} | {ps} | {per.upper()} | {m['trades']} | {m['profit_factor']:.2f} | "
                         f"{m['win_rate']:.0%} | {m['max_dd']:.1%} | {m['cagr']:.1%} | {m['net_pnl']:,.0f} | "
                         f"{r['verdict'] if per == 'oos' else ''} |")
    grid = ["| Strategy | Combos | Median IS PF | Median OOS PF | Share passing IS | Median OOS PF of IS-passers | IS nbhd PF |",
            "|---|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        grid.append(f"| {r['strategy']} | {r['combos']} | {r['is_pf_median']} | {r['oos_pf_median']} | "
                    f"{r['is_pass_share']:.0%} | {r['oos_pf_median_of_is_pass']} | {r.get('nbhd_pf', '-')} |")
    with open(os.path.join(DEFAULT.reports_dir, "strategy_comparison.md"), "w") as f:
        f.write("# Strategy comparison (after Indian delivery charges and 0.10% slippage per side)\n\n")
        f.write("Rs 50,000 start in each window, max 3 positions, 1% risk per trade, hard stop on every trade.\n\n")
        f.write("\n".join(lines) + "\n\n## Grid robustness\n\n" + "\n".join(grid) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None, help="strategy names or letters (default: all)")
    ap.add_argument("--procs", type=int, default=4)
    a = ap.parse_args()
    names = a.only or list(R.REGISTRY)
    research(names, a.procs)


if __name__ == "__main__":
    main()
