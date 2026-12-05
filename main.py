#!/usr/bin/env python3
"""MCX micro/mini algorithmic trading system - command line entry point.

    python main.py fetch                         # download + build synthetic MCX series
    python main.py research                      # full IS/OOS research suite -> reports/
    python main.py backtest [--strategy K_dip_swing_long --param n_low=10 ...]
    python main.py paper --once                  # one paper-trading cycle (default mode)
    python main.py paper                         # paper trading loop inside MCX hours
    python main.py live --broker zerodha --confirm-live   # real orders (see README first)
    python main.py status                        # positions, equity, kill-switch state
    python main.py reset-kill-switch             # clear a drawdown halt (manual)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from config.settings import Settings


def _params(kv: list[str] | None) -> dict:
    out = {}
    for item in kv or []:
        k, v = item.split("=", 1)
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def cmd_fetch(args, settings):
    from data import load_universe
    bars, rep = load_universe(settings, refresh=True)
    for k, v in bars.items():
        print(f"{k:7s} {v.index[0].date()} -> {v.index[-1].date()}  bars={len(v)}  "
              f"last raw INR/{_unit(k)} = {v['raw_close'].iloc[-1]:,.2f}")
    print(json.dumps(rep, indent=1))


def _unit(u):
    from config.contracts import UNDERLYINGS
    return UNDERLYINGS[u].base_unit


def cmd_research(args, settings):
    from backtest.suite import run_suite
    run_suite(settings, out_dir=args.out, names=args.strategies, refresh=args.refresh,
              n_random=args.random_runs)


def cmd_backtest(args, settings):
    import strategies as ST
    from backtest.metrics import summarize, yearly_pnl
    from backtest.research import make_split, run_one
    from data import load_universe
    bars, _ = load_universe(settings)
    st = ST.get(args.strategy, **_params(args.param)) if args.strategy else ST.default().with_params(**_params(args.param))
    split = make_split(bars, settings)
    segs = {"IS": (split.is_start, split.is_end), "OOS": (split.oos_start, split.oos_end),
            "FULL": (split.is_start, split.oos_end)}
    if args.start or args.end:
        segs = {"CUSTOM": (args.start or split.is_start, args.end or split.oos_end)}
    print(st.label())
    print(st.rules())
    for name, (a, b) in segs.items():
        res = run_one(st, bars, settings, a, b)
        m = summarize(res)
        print(f"\n[{name}] {m['start']} -> {m['end']}")
        for k in ("trades", "legs", "win_rate", "profit_factor", "net_pnl", "costs", "max_drawdown",
                  "cagr", "sharpe", "pf_ex_top3", "avg_bars_held"):
            v = m[k]
            print(f"  {k:14s} {v:,.4f}" if isinstance(v, float) else f"  {k:14s} {v}")
        print(f"  skipped        {m['skipped']}")
        print("  yearly net P&L:", {int(y): round(v) for y, v in yearly_pnl(res).items()})
        if args.trades:
            res.trades.to_csv(f"{args.trades}_{name}.csv", index=False)


def cmd_trade(args, settings, live: bool):
    from execution.trader import run_trader
    run_trader(settings, live=live, broker_name=args.broker, once=args.once,
               confirm_live=getattr(args, "confirm_live", False), strategy_name=args.strategy,
               params=_params(args.param), state_path=args.state)


def cmd_status(args, settings):
    from execution.trader import print_status
    print_status(args.state)


def cmd_reset(args, settings):
    from execution.risk import KillSwitch
    KillSwitch.reset(args.state)
    print("Kill switch cleared.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="JSON file overriding config/settings.py defaults")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("fetch", help="download data and build synthetic MCX series")

    r = sub.add_parser("research", help="run the full strategy research suite")
    r.add_argument("--out", default="reports")
    r.add_argument("--strategies", nargs="*", help="subset of strategy names")
    r.add_argument("--refresh", action="store_true", help="re-download data")
    r.add_argument("--random-runs", type=int, default=300)

    b = sub.add_parser("backtest", help="backtest one strategy")
    b.add_argument("--strategy", default=None, help="default: the recommended candidate")
    b.add_argument("--param", action="append", help="override a parameter, e.g. length=10")
    b.add_argument("--start")
    b.add_argument("--end")
    b.add_argument("--trades", help="write trades CSV with this prefix")

    for mode in ("paper", "live"):
        t = sub.add_parser(mode, help=f"{mode} trading")
        t.add_argument("--broker", default="paper" if mode == "paper" else "zerodha")
        t.add_argument("--strategy", default=None, help="default: the recommended candidate")
        t.add_argument("--param", action="append")
        t.add_argument("--once", action="store_true", help="run one cycle and exit")
        t.add_argument("--state", default=f"state/{mode}_state.json")
        if mode == "live":
            t.add_argument("--confirm-live", action="store_true",
                           help="required: acknowledge that real orders will be sent")

    s = sub.add_parser("status")
    s.add_argument("--state", default="state/paper_state.json")
    k = sub.add_parser("reset-kill-switch")
    k.add_argument("--state", default="state/paper_state.json")

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings.from_json(args.config)
    if args.cmd == "fetch":
        cmd_fetch(args, settings)
    elif args.cmd == "research":
        cmd_research(args, settings)
    elif args.cmd == "backtest":
        cmd_backtest(args, settings)
    elif args.cmd in ("paper", "live"):
        cmd_trade(args, settings, live=args.cmd == "live")
    elif args.cmd == "status":
        cmd_status(args, settings)
    elif args.cmd == "reset-kill-switch":
        cmd_reset(args, settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
