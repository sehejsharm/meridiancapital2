"""Strategy research loop: in-sample grid -> parameter choice -> out-of-sample test.

Protocol (fixed before looking at any out-of-sample number):

1. Split the bar dates: first 60% in-sample (IS), last 40% out-of-sample (OOS).
   Indicators are computed on the full series but are causal, and each segment
   is backtested separately starting flat with INR 50,000.
2. For each strategy, every grid point (<= 4 parameters) is backtested IS only.
3. Parameters are chosen on IS only, by the *neighbourhood* median profit factor
   (the grid point together with its one-step neighbours) among settings whose
   IS trade count pro-rates to the 60-trade OOS gate (60 x IS years / OOS years,
   ~90). This prefers broad plateaus over isolated spikes. (Rounds 1-4 used a
   flat 60-trade IS floor; see RESEARCH_LOG.md.)
4. The chosen setting is run once on OOS and checked against the gates.
5. The best passing strategy gets a one-at-a-time +/-10% / +/-20% parameter
   sensitivity check on both segments.
"""
from __future__ import annotations

import itertools
import json
import math
import os
from dataclasses import dataclass

import numpy as np
import pandas as pd

from backtest.engine import Backtester
from backtest.metrics import summarize, yearly_pnl
from config.settings import Settings

GATES = {"oos_pf_min": 1.30, "oos_trades_min": 60, "oos_maxdd_max": 0.20}


@dataclass
class Split:
    is_start: pd.Timestamp
    is_end: pd.Timestamp
    oos_start: pd.Timestamp
    oos_end: pd.Timestamp


def min_is_trades_for(split: Split) -> int:
    """IS trade floor whose trade RATE projects to the OOS minimum (60 trades).

    The gate is 60 trades in the OOS window; requiring only 60 trades in the much
    longer IS window would accept settings that trade too rarely to reach 60 OOS.
    """
    is_years = (split.is_end - split.is_start).days / 365.25
    oos_years = (split.oos_end - split.oos_start).days / 365.25
    return int(math.ceil(GATES["oos_trades_min"] * is_years / oos_years))


def make_split(bars: dict, settings: Settings) -> Split:
    dates = pd.DatetimeIndex(sorted(set().union(*[b.index for b in bars.values()])))
    dates = dates[dates >= pd.Timestamp(settings.data.backtest_start)]
    k = int(len(dates) * settings.data.is_fraction)
    return Split(dates[0], dates[k - 1], dates[k], dates[-1])


def run_one(strategy, bars, settings, start, end, log_rules=False):
    sig = {u: strategy.signals(b) for u, b in bars.items()}
    return Backtester(bars, sig, settings, max_hold=strategy.max_hold, log_rules=log_rules).run(start, end)


def grid_points(strategy) -> list[dict]:
    keys = list(strategy.grid)
    return [dict(zip(keys, vals)) for vals in itertools.product(*[strategy.grid[k] for k in keys])]


def choose_params(rows: list[dict], strategy, min_trades: int) -> dict:
    """Neighbourhood-median IS profit factor (see module doc)."""
    keys = list(strategy.grid)
    pos = {k: {v: i for i, v in enumerate(strategy.grid[k])} for k in keys}

    def coord(p):
        return tuple(pos[k][p[k]] for k in keys)

    table = {coord(r["params"]): r for r in rows}
    eligible = [r for r in rows if r["is"]["trades"] >= min_trades] or rows
    best, best_key = None, None
    for r in eligible:
        c = coord(r["params"])
        neigh = [table[c]]
        for j in range(len(keys)):
            for step in (-1, 1):
                cc = list(c)
                cc[j] += step
                if tuple(cc) in table:
                    neigh.append(table[tuple(cc)])
        pfs = [_finite(n["is"]["profit_factor"]) for n in neigh]
        score = float(np.median(pfs))
        key = (score, _finite(r["is"]["profit_factor"]), r["is"]["trades"])
        if best_key is None or key > best_key:
            best, best_key = r, key
    best = dict(best)
    best["neigh_score"] = best_key[0]
    return best


def _finite(x, cap=10.0):
    return cap if (x is None or (isinstance(x, float) and math.isinf(x))) else (0.0 if x != x else min(x, cap))


def passes(m: dict) -> bool:
    return (m["profit_factor"] > GATES["oos_pf_min"] and m["trades"] >= GATES["oos_trades_min"]
            and m["max_drawdown"] < GATES["oos_maxdd_max"])


def evaluate_strategy(strategy, bars, settings, split, min_is_trades=None, verbose=True):
    if min_is_trades is None:
        min_is_trades = min_is_trades_for(split)
    rows = []
    for p in grid_points(strategy):
        st = strategy.with_params(**p)
        m = summarize(run_one(st, bars, settings, split.is_start, split.is_end))
        rows.append({"params": p, "is": m})
    chosen = choose_params(rows, strategy, min_is_trades)
    st = strategy.with_params(**chosen["params"])
    is_res = run_one(st, bars, settings, split.is_start, split.is_end)
    oos_res = run_one(st, bars, settings, split.oos_start, split.oos_end)
    out = {
        "strategy": strategy.name,
        "params": st.params,
        "rules": st.rules(),
        "grid_size": len(rows),
        "is_grid_median_pf": float(np.median([_finite(r["is"]["profit_factor"]) for r in rows])),
        "neigh_score": chosen["neigh_score"],
        "min_is_trades": min_is_trades,
        "is": summarize(is_res),
        "oos": summarize(oos_res),
        "oos_yearly": {int(k): round(float(v), 2) for k, v in yearly_pnl(oos_res).items()},
        "is_yearly": {int(k): round(float(v), 2) for k, v in yearly_pnl(is_res).items()},
        "grid": rows,
    }
    out["passes"] = passes(out["oos"])
    if verbose:
        print(f"  {strategy.name}: chosen {st.params} | IS PF {out['is']['profit_factor']:.2f} "
              f"n={out['is']['trades']} | OOS PF {out['oos']['profit_factor']:.2f} n={out['oos']['trades']} "
              f"DD {out['oos']['max_drawdown']:.1%} -> {'PASS' if out['passes'] else 'fail'}")
    return out, st, is_res, oos_res


def sensitivity(strategy, bars, settings, split, steps=(-0.2, -0.1, 0.1, 0.2)) -> list[dict]:
    rows = []
    base = strategy.params
    for k, v in base.items():
        seen = {v}
        for s in steps:
            nv = v * (1 + s)
            nv = int(round(nv)) if isinstance(v, int) else round(nv, 3)
            if nv in seen or nv <= 0:
                continue
            seen.add(nv)
            st = strategy.with_params(**{k: nv})
            i_m = summarize(run_one(st, bars, settings, split.is_start, split.is_end))
            o_m = summarize(run_one(st, bars, settings, split.oos_start, split.oos_end))
            rows.append({"param": k, "change": f"{s:+.0%}", "value": nv,
                         "is_pf": i_m["profit_factor"], "is_trades": i_m["trades"],
                         "oos_pf": o_m["profit_factor"], "oos_trades": o_m["trades"],
                         "oos_maxdd": o_m["max_drawdown"], "oos_cagr": o_m["cagr"]})
    return rows


def cost_stress(strategy, bars, settings, split) -> list[dict]:
    """Re-run the chosen setting with heavier slippage / brokerage."""
    from dataclasses import replace
    rows = []
    for slip_, brok in [(0.0005, 20.0), (0.001, 20.0), (0.0015, 20.0), (0.001, 30.0)]:
        s2 = replace(settings, costs=replace(settings.costs, slippage_pct=slip_, brokerage_per_order=brok))
        o_m = summarize(run_one(strategy, bars, s2, split.oos_start, split.oos_end))
        i_m = summarize(run_one(strategy, bars, s2, split.is_start, split.is_end))
        rows.append({"slippage_per_side": slip_, "brokerage": brok, "is_pf": i_m["profit_factor"],
                     "oos_pf": o_m["profit_factor"], "oos_net": o_m["net_pnl"], "oos_maxdd": o_m["max_drawdown"]})
    return rows


# ---------------------------------------------------------------- reporting
def fmt_table(results: list[dict]) -> str:
    hdr = ("| Strategy | Params (chosen IS) | Seg | Trades | Win% | PF | Net P&L (INR) | Max DD | CAGR | Gate |\n"
           "|---|---|---|---:|---:|---:|---:|---:|---:|---|")
    lines = [hdr]
    for r in results:
        ps = ", ".join(f"{k}={v}" for k, v in r["params"].items())
        for seg in ("is", "oos"):
            m = r[seg]
            gate = ("PASS" if r["passes"] else "fail") if seg == "oos" else ""
            lines.append(f"| {r['strategy']} | {ps} | {seg.upper()} | {m['trades']} | {m['win_rate']:.1%} | "
                         f"{m['profit_factor']:.2f} | {m['net_pnl']:,.0f} | {m['max_drawdown']:.1%} | "
                         f"{m['cagr']:.2%} | {gate} |")
    return "\n".join(lines)


def to_jsonable(x):
    if isinstance(x, dict):
        return {str(k): to_jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [to_jsonable(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if (x != x or math.isinf(x)) else float(x)
    if isinstance(x, (pd.Timestamp,)):
        return str(x.date())
    return x


def save_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        json.dump(to_jsonable(obj), fh, indent=1, default=str)
