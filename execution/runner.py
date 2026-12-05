"""Daily paper / live trading runner.

Run once per trading day after the close (e.g. 16:15 IST via cron):

    python -m execution.runner                         # paper mode (default)
    python -m execution.runner --mode live --broker kite
    python -m execution.runner --phase morning --mode live --broker kite   # 09:20 IST: place GTT stops
    python -m execution.runner --login --broker kite   # daily OAuth + 2FA token refresh
    python -m execution.runner --status                # positions, equity, kill-switch state
    python -m execution.runner --reset-kill-switch

End-of-day sequence
-------------------
1. Manual KILL file / token / static-IP checks (live).
2. Top up the price cache (yfinance) and sanity-check the latest bar.
3. Paper: settle yesterday's after-market orders at today's open and today's
   stop triggers (same fill rules as the backtester).
4. Mark to market; update the kill switch (daily loss 3%, drawdown 15%).
5. Compute the strategy's signals with the same Strategy class used in the
   backtest and read the last row: exits (rule) and ranked entries sized by
   backtest.decisions (the backtester calls the same functions).
6. Pre-trade checks, rate limiter (< 10 orders/s), place after-market orders;
   log rules, signals, orders and risk events to the hash-chained audit log.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
from datetime import date

import numpy as np

from backtest import decisions as D
from config.settings import DEFAULT, Settings
from data import downloader as DL
from data import universe as U
from data.panel import Panel, for_strategy, market_calendar
from execution.adapters import get_broker
from execution.audit import AuditLog
from execution.auth import TokenManager, check_static_ip
from execution.models import Order
from execution.rate_limiter import RateLimiter
from execution.risk import KillSwitch, pre_trade_check
from strategies import registry as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_live_config(path: str | None = None) -> dict:
    path = path or os.path.join(ROOT, "config", "live.json")
    if not os.path.exists(path):
        path = os.path.join(ROOT, "config", "live.example.json")
    with open(path) as f:
        cfg = json.load(f)
    winner = os.path.join(ROOT, "reports", "winner.json")
    if "strategy" not in cfg and os.path.exists(winner):
        w = json.load(open(winner))
        cfg["strategy"], cfg["params"] = w["strategy"], w["params"]
    return cfg


def settings_from(cfg: dict) -> Settings:
    s = copy.deepcopy(DEFAULT)
    for k, v in cfg.get("risk", {}).items():
        setattr(s.risk, k, v)
    for k, v in cfg.get("costs", {}).items():
        setattr(s.costs, k, v)
    return s


def tickers_for(strategy) -> list[str]:
    if getattr(strategy, "PANEL", "stocks") == "etf":
        return U.etf_tickers() + [U.INDEX]
    return U.stock_tickers() + [U.INDEX]


def data_check(panel: Panel, t: int, max_move: float = 0.20) -> list[str]:
    """Reject a latest bar with an implausible move (bad print) before trading on it."""
    issues = []
    prev = panel.C[t - 1]
    cur = panel.C[t]
    ok = np.isfinite(prev) & np.isfinite(cur)
    mv = np.abs(cur[ok] / prev[ok] - 1)
    for j in np.flatnonzero(ok)[mv > max_move]:
        issues.append(f"{panel.syms[j]} moved {cur[j] / prev[j] - 1:+.1%} on {panel.dates[t].date()}")
    return issues


def last_complete_bar(panel: Panel, min_frac: float = 0.5, lookback: int = 10) -> int:
    """Index of the latest bar on which at least ``min_frac`` of the recently-active instruments have a close.

    Yahoo sometimes publishes today's bar with open/high/low but no close for a few hours after the session;
    trading on such a row would see every instrument as untradable.  The runner evaluates the last complete bar
    instead and logs the gap.
    """
    n = len(panel.dates)
    for t in range(n - 1, max(n - 1 - lookback, 0), -1):
        active = np.isfinite(panel.C[max(t - lookback, 0):t]).any(axis=0)
        if not active.any():
            continue
        if np.isfinite(panel.C[t, active]).mean() >= min_frac:
            return t
    return n - 1


class Runner:
    def __init__(self, cfg: dict, mode: str = "paper", broker_name: str | None = None, settings: Settings | None = None,
                 state_dir: str | None = None):
        self.cfg = cfg
        self.mode = mode
        self.s = settings or settings_from(cfg)
        if state_dir:
            self.s.state_dir = state_dir
        os.makedirs(self.s.state_dir, exist_ok=True)
        self.strategy = R.get(cfg["strategy"])(**cfg.get("params", {}))
        name = "paper" if mode == "paper" else (broker_name or cfg.get("broker", "kite"))
        if mode == "live" and name == "paper":
            raise SystemExit("live mode needs a real broker: --broker kite|dhan|upstox")
        self.broker = get_broker(name, self.s)
        self.audit = AuditLog(os.path.join(self.s.state_dir, f"audit_{name}.jsonl"))
        self.run_state_path = os.path.join(self.s.state_dir, f"run_state_{name}.json")
        self.run_state = json.load(open(self.run_state_path)) if os.path.exists(self.run_state_path) else {}
        self.kill = KillSwitch(self.s.risk, self.s.state_dir, self.run_state.get("kill"))
        self.limiter = RateLimiter(self.s.risk.max_orders_per_second, self.s.risk.max_orders_per_day)

    def save(self) -> None:
        self.run_state["kill"] = self.kill.to_dict()
        with open(self.run_state_path, "w") as f:
            json.dump(self.run_state, f, indent=1, default=str)
        if hasattr(self.broker, "save"):
            self.broker.save()

    # ------------------------------------------------------------------------------------------
    def end_of_day(self, panel: Panel, t: int | None = None, sig=None, refresh_checks: bool = True) -> dict:
        """One end-of-day cycle on bar t (default: the latest).  Returns a summary dict."""
        latest_missing = None
        if t is None:
            t = last_complete_bar(panel)
            if t < len(panel.dates) - 1:
                latest_missing = [str(d.date()) for d in panel.dates[t + 1:]]
        today = str(panel.dates[t].date())
        st, s = self.strategy, self.s
        summary = {"date": today, "orders": [], "events": []}
        if latest_missing:
            msg = (f"latest bar(s) {latest_missing} incomplete in the data feed (no closes); "
                   f"evaluating the last complete bar {today}")
            self.audit.log("latest_bar_incomplete", missing=latest_missing, using=today)
            summary["events"].append({"latest_bar_incomplete": msg})
            if self.broker.live:
                # an AMO placed now would fill a session late: wait for the feed instead of trading stale signals
                summary["events"].append({"aborted": "live mode does not trade on a stale bar; re-run once the feed has today's close"})
                return summary
        if refresh_checks and self.run_state.get("last_eod") == today:
            summary["events"].append({"already_processed": f"end-of-day for {today} already ran; nothing to do"})
            return summary
        self.limiter.reset_day()
        if refresh_checks:
            self.audit.log("run_start", mode=self.mode, broker=self.broker.name, strategy=st.name, params=st.p,
                           rules=st.rules(), risk=s.risk.__dict__)
            issues = data_check(panel, t)
            if issues:
                self.audit.log("data_check_failed", issues=issues)
                summary["events"].append({"data_check_failed": issues})
                return summary

        # 3. settle fills on today's bar (paper)
        bars = {sym: (panel.O[t, j], panel.H[t, j], panel.L[t, j], panel.C[t, j]) for j, sym in enumerate(panel.syms)
                if np.isfinite(panel.C[t, j])}
        if not self.broker.live:
            for ev in self.broker.process_bar(today, bars):
                self.audit.log("fill", **ev)
                summary["events"].append(ev)

        # 4. mark to market, kill switch
        last_close = {}
        for j, sym in enumerate(panel.syms):
            col = panel.C[: t + 1, j]
            fin = np.flatnonzero(np.isfinite(col))
            if len(fin):
                last_close[sym] = float(col[fin[-1]])
        holdings = self.broker.holdings()
        cash = self.broker.cash()
        equity = cash + sum(h.qty * last_close.get(sym, h.avg_price) for sym, h in holdings.items())
        for ev in self.kill.update(equity, today):
            self.audit.log("kill_switch", event=ev, equity=equity)
            summary["events"].append({"kill_switch": ev})
        self.run_state.setdefault("equity", []).append({"date": today, "equity": round(equity, 2), "cash": round(cash, 2)})
        summary.update({"equity": round(equity, 2), "cash": round(cash, 2), "holdings": {k: v.qty for k, v in holdings.items()}})
        ok_orders, why = self.kill.orders_allowed()
        if not ok_orders:
            self.audit.log("orders_blocked", reason=why)
            summary["events"].append({"orders_blocked": why})
            return summary

        # 5. signals and decisions (shared with the backtester)
        sig = sig if sig is not None else st.signals(panel)
        col = {sym: j for j, sym in enumerate(panel.syms)}
        held_cols = {}
        for sym, h in holdings.items():
            if sym in col:
                ed = h.entry_date or today
                held_cols[col[sym]] = int(np.searchsorted(panel.dates, np.datetime64(ed)))
        has_bar = np.isfinite(panel.C[t])
        exits = D.exit_decisions(t, held_cols, sig, has_bar)
        slip = s.costs.slippage_pct
        avail = cash + sum(holdings[panel.syms[j]].qty * last_close[panel.syms[j]] * (1 - slip) for j in exits)
        risk_pt = sig.risk_per_trade if sig.risk_per_trade is not None else s.risk.risk_per_trade
        entries = D.entry_decisions(t, set(held_cols), len(held_cols) - len(exits), sig, panel.tradable[t], panel.C[t],
                                    equity, avail, s, risk_pt, slip)
        allowed, why = self.kill.entries_allowed(today)
        self.audit.log("signals", date=today, equity=equity,
                       exits={panel.syms[j]: r for j, r in exits.items()},
                       entries=[{"symbol": panel.syms[j], "qty": q, "stop_dist": round(sd, 4),
                                 "score": float(sig.score[t, j])} for j, q, sd in entries],
                       entries_allowed=allowed, block_reason=why)
        if not allowed and entries:
            summary["events"].append({"entries_blocked": why})
            entries = []

        # 6. orders
        universe = set(panel.syms)
        pending = self.broker.open_orders()
        orders = [Order(panel.syms[j], "SELL", holdings[panel.syms[j]].qty, reason=r, tag=self.cfg.get("algo_tag", "meridian"))
                  for j, r in exits.items()]
        orders += [Order(panel.syms[j], "BUY", q, reason="entry", stop_dist=sd, tag=self.cfg.get("algo_tag", "meridian"))
                   for j, q, sd in entries]
        for o in orders:
            ref = last_close.get(o.symbol, np.nan)
            ok, why = pre_trade_check(o, equity, ref, universe, pending, s.risk, self.limiter.sent_today)
            if not ok:
                self.audit.log("order_rejected", order=o.to_dict(), reason=why)
                summary["events"].append({"rejected": o.symbol, "reason": why})
                continue
            self.limiter.acquire()
            o.broker_order_id = self.broker.place_order(o)
            pending.append(o)
            self.audit.log("order", order=o.to_dict(), ref_close=ref)
            summary["orders"].append({"symbol": o.symbol, "side": o.side, "qty": o.qty, "reason": o.reason})
            if o.side == "BUY" and self.broker.live:
                self.run_state.setdefault("pending_stops", {})[o.symbol] = o.stop_dist
        self.run_state["last_eod"] = today
        return summary

    def morning(self) -> list[dict]:
        """Live only: after the open, place GTT stops for new holdings (avg price - stored stop distance)."""
        placed = []
        pend = self.run_state.get("pending_stops", {})
        for sym, h in self.broker.holdings().items():
            if sym in pend:
                trig = h.avg_price - float(pend[sym])
                self.limiter.acquire()
                oid = self.broker.place_stop(sym, h.qty, trig)
                self.audit.log("stop_placed", symbol=sym, qty=h.qty, trigger=round(trig, 2), order_id=oid)
                placed.append({"symbol": sym, "trigger": round(trig, 2)})
                pend.pop(sym)
        return placed


def main() -> None:
    ap = argparse.ArgumentParser(description="Meridian NSE swing system: paper / live runner")
    ap.add_argument("--mode", choices=["paper", "live"], default="paper")
    ap.add_argument("--broker", default=None, help="kite | dhan | upstox (live mode)")
    ap.add_argument("--phase", choices=["eod", "morning"], default="eod")
    ap.add_argument("--config", default=None, help="path to live.json (default config/live.json or the example)")
    ap.add_argument("--no-refresh", action="store_true", help="do not download new bars (use the cache)")
    ap.add_argument("--login", action="store_true", help="run the broker's daily OAuth + 2FA login")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reset-kill-switch", action="store_true")
    a = ap.parse_args()

    cfg = load_live_config(a.config)
    if a.login:
        s = settings_from(cfg)
        br = get_broker(a.broker or cfg.get("broker", "kite"), s)
        TokenManager(br.name, s.state_dir).refresh(br.login_hook)
        print(f"{br.name} token stored; valid until the broker's daily expiry")
        return
    r = Runner(cfg, a.mode, a.broker)
    if a.reset_kill_switch:
        r.kill.reset()
        r.audit.log("kill_switch_reset", by="operator")
        r.save()
        print("kill switch reset")
        return
    if a.status:
        print(json.dumps({"algo": getattr(r.strategy, "display_name", r.strategy.name), "mode": a.mode,
                          "broker": r.broker.name, "strategy": r.strategy.name, "params": r.strategy.p,
                          "cash": r.broker.cash(), "holdings": {k: v.__dict__ for k, v in r.broker.holdings().items()},
                          "kill_switch": r.kill.to_dict(), "last_equity": (r.run_state.get("equity") or [None])[-1]},
                         indent=1, default=str))
        return
    if a.mode == "live":
        ok, msg = check_static_ip(cfg.get("static_ip")) if cfg.get("verify_static_ip") else (True, "static-IP check disabled")
        r.audit.log("static_ip_check", ok=ok, detail=msg)
        if not ok:
            raise SystemExit(f"static IP check failed: {msg}")
        r.broker.authenticate()
    if a.phase == "morning":
        print(json.dumps(r.morning(), indent=1))
        r.save()
        return
    if not a.no_refresh:
        st = DL.download(tickers_for(r.strategy), refresh=True)
        r.audit.log("data_refresh", status={k: v for k, v in st.items()})
        market_calendar.cache_clear()
    panel = for_strategy(r.strategy, r.s)
    summary = r.end_of_day(panel)
    r.save()
    print(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
