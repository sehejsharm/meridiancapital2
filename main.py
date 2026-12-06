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

    python main.py growth                        # growth-mandate research + risk frontier -> reports/
    python main.py frontier                      # CAGR / drawdown across risk and margin settings
    python main.py --profile growth backtest     # any command with the growth preset (config/growth.json)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from config.settings import Settings, _merge

GROWTH_PRESET = "config/growth.json"


def _default_strategy(args):
    import strategies as ST
    return ST.growth_default() if getattr(args, "profile", None) == "growth" else ST.default()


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
    st = ST.get(args.strategy, **_params(args.param)) if args.strategy else _default_strategy(args).with_params(**_params(args.param))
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
    name, params = args.strategy, _params(args.param)
    if not name:
        d = _default_strategy(args)
        name, params = d.name, {**d.params, **params}
    run_trader(settings, live=live, broker_name=args.broker, once=args.once,
               confirm_live=getattr(args, "confirm_live", False), strategy_name=name,
               params=params, state_path=args.state)


def cmd_growth(args, settings):
    from backtest.growth import run_growth
    run_growth(settings, out_dir=args.out)


def cmd_frontier(args, settings):
    import strategies as ST
    from backtest import research as R
    from backtest.growth import frontier_table, risk_frontier
    from data import load_universe
    bars, _ = load_universe(settings)
    split = R.make_split(bars, settings)
    st = ST.get(args.strategy, **_params(args.param)) if args.strategy else ST.growth_default().with_params(**_params(args.param))
    risks = tuple(float(x) for x in args.risks.split(","))
    margins = tuple(float(x) for x in args.margins.split(","))
    print(f"{st.label()} - CAGR / max drawdown, compounding, lots limited by margin, up to 4 positions")
    print(frontier_table(risk_frontier(st, bars, settings, split, risks, margins)))


def cmd_intraday(args, settings):
    from backtest.intraday_research import run_intraday
    run_intraday(settings, out_dir=args.out, refresh=args.refresh, random_runs=args.random_runs)


def cmd_round9(args, settings):
    from backtest.round9 import run_round9
    run_round9(settings, out_dir=args.out)


def cmd_round10(args, settings):
    from backtest.round10 import run_round10
    run_round10(settings, out_dir=args.out)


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
    ap.add_argument("--profile", choices=("conservative", "growth"), default="conservative",
                    help="growth: apply config/growth.json (compounding, 15%% risk, 90%% margin, 4 positions) "
                         "and default to the growth candidate")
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

    g = sub.add_parser("growth", help="growth-mandate research and risk frontier")
    g.add_argument("--out", default="reports")

    f = sub.add_parser("frontier", help="CAGR / max drawdown across risk-per-trade and margin caps")
    f.add_argument("--strategy", default=None, help="default: the growth candidate")
    f.add_argument("--param", action="append")
    f.add_argument("--risks", default="0.05,0.1,0.15,0.2,0.3,0.5,1.0")
    f.add_argument("--margins", default="0.6,0.9,1.0")

    i = sub.add_parser("intraday", help="round 8: intraday (5-minute) research on OANDA data")
    i.add_argument("--out", default="reports")
    i.add_argument("--refresh", action="store_true", help="re-download the intraday data from Hugging Face")
    i.add_argument("--random-runs", type=int, default=200)

    n9 = sub.add_parser("round9", help="round 9: trend following, seasonality, drawdown-capped leverage")
    n9.add_argument("--out", default="reports")

    n10 = sub.add_parser("round10", help="round 10: combination search across every daily family")
    n10.add_argument("--out", default="reports")

    s = sub.add_parser("status")
    s.add_argument("--state", default="state/paper_state.json")
    k = sub.add_parser("reset-kill-switch")
    k.add_argument("--state", default="state/paper_state.json")

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    if args.profile == "growth":
        with open(GROWTH_PRESET) as fh:
            settings = _merge(settings, json.load(fh))
    if args.config:
        with open(args.config) as fh:
            settings = _merge(settings, json.load(fh))
    if args.cmd == "fetch":
        cmd_fetch(args, settings)
    elif args.cmd == "research":
        cmd_research(args, settings)
    elif args.cmd == "backtest":
        cmd_backtest(args, settings)
    elif args.cmd in ("paper", "live"):
        cmd_trade(args, settings, live=args.cmd == "live")
    elif args.cmd == "growth":
        cmd_growth(args, settings)
    elif args.cmd == "frontier":
        cmd_frontier(args, settings)
    elif args.cmd == "intraday":
        cmd_intraday(args, settings)
    elif args.cmd == "round9":
        cmd_round9(args, settings)
    elif args.cmd == "round10":
        cmd_round10(args, settings)
    elif args.cmd == "status":
        cmd_status(args, settings)
    elif args.cmd == "reset-kill-switch":
        cmd_reset(args, settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
