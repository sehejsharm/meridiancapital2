"""Backtest one strategy: in-sample, out-of-sample and full period, with the acceptance gates.

    python -m backtest.run --strategy E3                         # winner's parameters (reports/winner.json)
    python -m backtest.run --strategy A --params '{"breakout": 55}'
    python -m backtest.run --strategy E3 --risk 0.015 --trades reports/my_trades.csv
    python -m backtest.run --strategy E3 --start 2015-01-01 --end 2020-12-31

Signals are computed at each close and filled at the next open; every fill pays
slippage and the full NSE delivery charges (see backtest/costs.py).
"""
from __future__ import annotations

import argparse
import copy
import json
import os

from backtest import validation as V
from config.settings import DEFAULT
from data.panel import for_strategy
from strategies import registry as R

COLS = ("trades", "profit_factor", "pf_ex_top3", "win_rate", "max_dd", "cagr", "net_pnl", "charges", "sharpe", "exposure")


def default_params(cls) -> dict:
    w = os.path.join(DEFAULT.reports_dir, "winner.json")
    if os.path.exists(w):
        win = json.load(open(w))
        if R.get(win["strategy"]) is cls:
            return win["params"]
    return dict(cls.PARAMS)


def fmt(k, v):
    if k in ("win_rate", "max_dd", "cagr", "exposure"):
        return f"{v:.1%}"
    if k in ("profit_factor", "pf_ex_top3", "sharpe"):
        return f"{v:.2f}"
    return f"{v:,.0f}"


def main() -> None:
    ap = argparse.ArgumentParser(description="Backtest one strategy with Indian delivery costs")
    ap.add_argument("--strategy", default="E3", help="registry name or alias: A B C C2 C3 D E E3")
    ap.add_argument("--params", default=None, help="JSON dict (default: winner.json for the winner, else class defaults)")
    ap.add_argument("--risk", type=float, default=None, help="risk per trade as a fraction of equity (default 0.01)")
    ap.add_argument("--start", default=None, help="custom window start (otherwise IS / OOS / full)")
    ap.add_argument("--end", default=None)
    ap.add_argument("--trades", default=None, help="write the trade list (full or custom window) to this CSV")
    a = ap.parse_args()

    cls = R.get(a.strategy)
    params = json.loads(a.params) if a.params else default_params(cls)
    s = copy.deepcopy(DEFAULT)
    if a.risk:
        s.risk.risk_per_trade = a.risk
    st = cls(**params)
    P = for_strategy(cls, s)
    sig = st.signals(P)
    label = f"{cls.display_name} ({cls.name})" if getattr(cls, "display_name", None) else cls.name
    print(f"{label}  params={st.p}  risk/trade={s.risk.risk_per_trade:.1%}  capital=Rs {s.risk.capital:,.0f}")
    print(f"rules: {st.rules()}")

    if a.start or a.end:
        windows = [("custom", a.start or s.data.backtest_start, a.end)]
    else:
        sp = V.split(P, s)
        windows = [("in-sample", sp.is_start, sp.is_end), ("out-of-sample", sp.oos_start, sp.oos_end),
                   ("full", s.data.backtest_start, None)]
    last = None
    print(f"\n{'window':<14} {'from':<11} {'to':<11} " + " ".join(f"{c:>13}" for c in COLS))
    for nm, start, end in windows:
        res, m = V.run_window(P, st, start, end, s, sig=sig)
        print(f"{nm:<14} {str(res.start.date()):<11} {str(res.end.date()):<11} " + " ".join(f"{fmt(c, m[c]):>13}" for c in COLS))
        if nm in ("in-sample", "out-of-sample"):
            print(f"{'':<14} gates: {V.gates(m)}")
        last = res
    if a.trades:
        last.trades.to_csv(a.trades, index=False)
        print(f"\n{len(last.trades)} trades written to {a.trades}")


if __name__ == "__main__":
    main()
