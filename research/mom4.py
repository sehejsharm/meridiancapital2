"""Round 16: fixing the gold risk-off leg and pushing CAGR, on the 3-tranche round-15 strategy.

Brief: keep max drawdown under 20% (the Aug-Dec 2026 forward window reached -19% when the strategy went
risk-off into gold just before gold fell ~17%) and push CAGR above 40%.

Every setting is scored as the deployable product: capital split into 3 tranches rebalancing on trading
days 1, 8 and 14 of the month, zero brokerage (Rs 20 shown for the final). Periods: train 2018-07..2022-12,
test 2023-01..2026-08 (seen in earlier rounds), full 2018-07..2026-08, and the forward window
2026-08-06..2026-12-11. The forward window motivated this round, so it is no longer a clean test: it is
reported, never used to choose.

Run with MERIDIAN_DATA=/home/user/meridian_fwd (the bhavcopy extended with Yahoo bars, see forward.py).
"""
from __future__ import annotations

import itertools
import json
import os
import sys
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom3 as R

FWD = ("2026-08-06", "2026-12-11")
PER = {"is": (M.START, M.IS_END), "oos": M.OOS, "full": (M.START, M.OOS[1]), "fwd": FWD}
OUT = "/home/user/meridian_data"


def score(cfg, n=3, brk=0.0):
    out = {}
    for tag, (a, b) in PER.items():
        e, p = R.tranches(cfg, n, a, b, brk)
        m = M.metrics(e, p)
        for k in ("cagr%", "maxdd%", "calmar", "sharpe", "pf"):
            out[f"{tag}_{k}"] = m[k]
        if tag == "fwd":
            out["fwd_ret%"] = round(100 * (e.iloc[-1] / e.iloc[0] - 1), 1)
    # 1-book spread over 10 rebalance days for the full period: worst drawdown any start day could see
    dds = [M.metrics(*M.sim(dict(cfg, reb_off=o), *PER["full"]))["maxdd%"] for o in range(0, 20, 4)]
    out["full_dd_worst1book"] = min(dds)
    return out


def _job(cfg):
    try:
        return dict(cfg=json.dumps(cfg), **score(dict(R.R15, **cfg)))
    except Exception as ex:  # noqa: BLE001
        return dict(cfg=json.dumps(cfg), err=repr(ex)[:150])


def run(chs, name):
    assert os.environ.get("MERIDIAN_DATA") == "/home/user/meridian_fwd"
    M.D()
    M.score_mat("ramom", 252, 21)
    with Pool(4) as pool:
        rows = pool.map(_job, chs, chunksize=1)
    df = pd.DataFrame(rows)
    df.to_csv(f"{OUT}/{name}.csv", index=False)
    return df


COLS = ["cfg", "is_calmar", "oos_calmar", "full_cagr%", "full_maxdd%", "full_dd_worst1book", "full_calmar",
        "full_sharpe", "full_pf", "fwd_ret%", "fwd_maxdd%"]


def show(df, sort="full_calmar", n=40):
    pd.set_option("display.width", 260)
    pd.set_option("display.max_colwidth", 120)
    print(df.sort_values(sort, ascending=False)[COLS].head(n).to_string(index=False))


def safe_rules():
    rules = [dict()]
    for n in (50, 100, 200):
        rules.append(dict(safe="sma", safe_n=n))
    for n in (63, 126):
        rules += [dict(safe="mom", safe_n=n), dict(safe="dual", safe_n=n)]
    out = []
    for r in rules:
        if not r:
            out.append(r)
            continue
        for daily, follow in itertools.product((False, True), (True, False)):
            out.append(dict(r, safe_daily=daily, core_follow=follow))
    return out


def stage_a():
    """Safe-asset rule x gold core size, no leverage."""
    chs = [dict(r, gold_core=g) for r in safe_rules() for g in (0.0, 0.2, 0.35)]
    df = run(chs, "round16_A")
    show(df)
    return df


def stage_b():
    """CAGR push: leverage (MTF at 15%/yr), concentration, smaller gold core, with and without the gold trend."""
    rules = [dict(), dict(safe="sma", safe_n=200, core_follow=True), dict(safe="sma", safe_n=100, core_follow=True)]
    chs = [dict(r, gold_core=g, lev=lv, k=k) for r in rules for g in (0.0, 0.1, 0.2) for lv in (1.0, 1.15, 1.3, 1.5)
           for k in (2, 3)]
    df = run(chs, "round16_B")
    show(df, sort="full_cagr%", n=60)
    return df


# round 16 pick: no margin, no permanent gold core; risk-off money goes to GOLDBEES only while gold is above
# its 200-day SMA, else to LIQUIDBEES. R16_SAFE keeps a 10% gold core (same trend rule) for a lower drawdown.
R16 = dict(R.R15, safe="sma", safe_n=200, core_follow=True, gold_core=0.0, lev=1.0)
R16_SAFE = dict(R16, gold_core=0.1)
R16_LEV = dict(R.R15, safe="sma", safe_n=100, core_follow=True, gold_core=0.2, lev=1.3)   # best levered, not chosen


def tranches_shift(cfg, shift, a, b, brk=0.0):
    offs = [x + shift for x in (0, 7, 13)]
    curves, pn = [], []
    for o in offs:
        e, p = M.sim(dict(cfg, reb_off=o, cap=M.CAP / 3, brk=brk), a, b)
        curves.append(e)
        pn.append(p)
    return pd.concat(curves, axis=1).ffill().sum(axis=1), np.concatenate(pn)


def stage_c():
    rows = []
    tests = {"round 16 (3 tranches, Rs 0 brokerage)": (R16, 0.0), "round 16, Rs 20 brokerage": (R16, 20.0),
             "round 16, slippage 0.25%": (dict(R16, slip=0.0025), 0.0), "round 16 + 10% gold core": (R16_SAFE, 0.0),
             "levered 1.3x, Rs 20 brokerage": (R16_LEV, 20.0), "levered 1.3x, margin interest 18%": (R16_LEV, 20.0),
             "round 15 (reference)": (R.R15, 0.0)}
    for name, (cfg, brk) in tests.items():
        if "18%" in name:
            M.MTF_RATE = 0.18
        r = {"test": name}
        for tag, (a, b) in PER.items():
            e, p = R.tranches(cfg, 3, a, b, brk)
            m = M.metrics(e, p)
            r.update({f"{tag}_{k}": m[k] for k in ("cagr%", "maxdd%", "calmar", "sharpe", "pf")})
        M.MTF_RATE = 0.15
        rows.append(r)
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 260)
    print(df.to_string(index=False))
    # tranche start days shifted: does the result depend on which three days?
    sh = []
    for k in range(0, 7):
        e, p = tranches_shift(R16, k, *PER["full"])
        m = M.metrics(e, p)
        sh.append(dict(shift=k, **{x: m[x] for x in ("cagr%", "maxdd%", "calmar")}))
    print(pd.DataFrame(sh).to_string(index=False))
    e, p = R.tranches(R16, 3, *PER["full"], 0.0)
    y = e.resample("YE").last()
    y = pd.concat([pd.Series([M.CAP], index=[pd.Timestamp("2018-06-30")]), y]).pct_change().dropna()
    print("yearly %:", {k.year: round(100 * v, 1) for k, v in y.items()})
    print("worst drawdown inside each year %:", {k: round(100 * v, 1) for k, v in (e / e.cummax() - 1).groupby(e.index.year).min().items()})
    print("end equity 2026-08-05:", round(e.iloc[-1]))
    return df


if __name__ == "__main__":
    {"a": stage_a, "b": stage_b, "c": stage_c}[sys.argv[1]]()
