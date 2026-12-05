"""Daily trading cycle shared by paper and live mode.

Mirrors the backtest exactly: signals are computed on COMPLETED daily candles
only, acted on at the next session (09:05 IST by default), sized with the same
sizing function, and every position gets an exchange-resident stop-loss order
immediately after the entry fills. Each completed candle is processed once
(``last_bar`` in the state file), so re-running a cycle never duplicates orders.

Cycle:
  1. session + token checks (live)       5. expiry guard: exit (and roll) 2 bdays before expiry
  2. refresh market data                  6. exit signals / time stops on a new candle
  3. trigger resting stops (paper)        7. entries on a new candle -> entry + stop order
  4. reconcile + kill switch              8. persist state, white-box log every decision
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date, datetime, timedelta

import numpy as np

import strategies as ST
from backtest import expiry as X
from backtest.sizing import size_position
from config.contracts import CONTRACTS
from config.settings import Settings
from data import load_universe
from execution.adapters import make_broker
from execution.auth import TokenManager
from execution.broker import Order
from execution.paper import PaperBroker
from execution.risk import KillSwitch, RateLimiter
from execution.rule_log import RuleLogger
from execution.scheduler import IST, MCXSession, load_holidays

log = logging.getLogger(__name__)
DATA_REFRESH_MIN = 15


def load_state(path: str) -> dict:
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return {"positions": {}, "last_bar": {}, "trades": [], "campaign": 0}


def save_state(state: dict, path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=1, default=str)
    os.replace(tmp, path)


class Trader:
    def __init__(self, settings: Settings, strategy, state_path: str, live: bool, broker_name: str):
        self.s, self.strategy, self.state_path, self.live = settings, strategy, state_path, live
        self.mode = "live" if live else "paper"
        self.state = load_state(state_path)
        ex = settings.execution
        hol = load_holidays(ex.holidays_file)
        X.set_holidays(hol)
        self.session = MCXSession(hol)
        self.rl = RuleLogger(ex.log_dir, self.mode)
        self.limiter = RateLimiter(settings.risk.max_orders_per_sec)
        self.kill = KillSwitch(settings, self.state, state_path)
        self.bars: dict = {}
        self._data_at: datetime | None = None
        self.broker = make_broker(broker_name, settings, self.state, self.quote)
        self.tokens = TokenManager(os.path.join(os.path.dirname(state_path) or ".", f"{self.mode}_token.json"),
                                   refresh_hook=None if broker_name == "paper" else self._refresh_hook)

    # ------------------------------------------------------------- data/quotes
    def refresh_data(self, force: bool = False) -> None:
        now = datetime.now(IST)
        if force or not self.bars or self._data_at is None or now - self._data_at > timedelta(minutes=DATA_REFRESH_MIN):
            self.bars, _ = load_universe(self.s, refresh=True)
            self._data_at = now

    def quote(self, symbol: str) -> float:
        """Paper LTP proxy: latest synthetic INR price, in the contract's quoted units."""
        c = CONTRACTS[symbol]
        return float(self.bars[c.underlying]["raw_close"].iloc[-1]) * c.quote_units

    def _refresh_hook(self) -> dict:
        self.broker.refresh_session()
        return {"access_token": "set"}

    # ------------------------------------------------------------- orders
    def _submit(self, order: Order) -> Order:
        order.tag = self.s.execution.order_tag
        self.limiter.acquire()
        oid = self.broker.place_order(order)
        self.rl.log("order", **order.to_dict())
        for _ in range(10):                         # wait briefly for a marketable fill
            o = self.broker.order(oid)
            if o.status in ("COMPLETE", "TRIGGER_PENDING", "REJECTED", "CANCELLED"):
                break
            time.sleep(1)
        o = self.broker.order(oid)
        o.order_id = oid
        return o

    def _cancel(self, oid: str | None) -> None:
        if oid:
            self.limiter.acquire()
            try:
                self.broker.cancel_order(oid)
            except Exception as exc:  # already filled/cancelled
                log.warning("cancel %s: %s", oid, exc)

    def _marketable_limit(self, symbol: str, expiry: date, side: str) -> float:
        ltp = self.broker.ltp(symbol, expiry)
        b = self.s.execution.limit_buffer_pct
        tick = CONTRACTS[symbol].tick
        px = ltp * (1 + b) if side == "BUY" else ltp * (1 - b)
        return round(round(px / tick) * tick, 2)

    def _place_stop(self, pos: dict) -> None:
        side = "SELL" if pos["direction"] > 0 else "BUY"
        trig = pos["stop_quote"]
        b = self.s.execution.stop_limit_buffer_pct
        tick = CONTRACTS[pos["symbol"]].tick
        lim = trig * (1 - b) if side == "SELL" else trig * (1 + b)
        o = Order(pos["symbol"], date.fromisoformat(pos["expiry"]), side, pos["lots"], "SL",
                  price=round(round(lim / tick) * tick, 2), trigger=round(round(trig / tick) * tick, 2),
                  reason="hard ATR stop")
        pos["stop_order_id"] = self._submit(o).order_id

    # ------------------------------------------------------------- positions
    def _open(self, u: str, contract, direction: int, lots: int, stop_dist_quote: float,
              reason: str, today: date, campaign: int | None = None, bars_held: int = 0,
              signal_info: dict | None = None) -> dict | None:
        rc = self.s.risk
        e = X.active_contract_expiry(contract, today, rc.exit_bdays_before_expiry, rc.min_bdays_to_roll_on_entry)
        side = "BUY" if direction > 0 else "SELL"
        o = self._submit(Order(contract.symbol, e, side, lots, "LIMIT",
                               price=self._marketable_limit(contract.symbol, e, side), reason=reason))
        if o.status != "COMPLETE":
            self.rl.log("entry_not_filled", underlying=u, status=o.status, order_id=o.order_id)
            self._cancel(o.order_id)
            return None
        if campaign is None:
            self.state["campaign"] = self.state.get("campaign", 0) + 1
            campaign = self.state["campaign"]
        pos = {"underlying": u, "symbol": contract.symbol, "expiry": str(e),
               "exit_by": str(X.exit_by(contract, e, rc.exit_bdays_before_expiry)),
               "direction": direction, "lots": lots, "entry_quote": o.fill_price,
               "entry_date": str(today), "stop_quote": o.fill_price - direction * stop_dist_quote,
               "best_quote": o.fill_price, "bars_held": bars_held, "campaign": campaign}
        self._place_stop(pos)
        self.state["positions"][u] = pos
        self.rl.log("entry", rule=self.strategy.label(), reason=reason, **pos, signal=signal_info or {})
        return pos

    def _close(self, u: str, reason: str, today: date) -> float | None:
        pos = self.state["positions"].get(u)
        if not pos:
            return None
        self._cancel(pos.get("stop_order_id"))
        side = "SELL" if pos["direction"] > 0 else "BUY"
        e = date.fromisoformat(pos["expiry"])
        o = self._submit(Order(pos["symbol"], e, side, pos["lots"], "LIMIT",
                               price=self._marketable_limit(pos["symbol"], e, side), reason=reason))
        if o.status != "COMPLETE":
            # never leave a position without protection: re-arm the stop and retry next cycle
            self.rl.log("exit_not_filled", underlying=u, reason=reason, status=o.status)
            self._cancel(o.order_id)
            self._place_stop(pos)
            return None
        self._record_exit(u, o.fill_price, reason, today)
        return o.fill_price

    def _record_exit(self, u: str, fill: float, reason: str, today: date) -> None:
        pos = self.state["positions"].pop(u)
        c = CONTRACTS[pos["symbol"]]
        gross = (fill - pos["entry_quote"]) * pos["direction"] * pos["lots"] * c.lot_units / c.quote_units
        rec = {**pos, "exit_quote": fill, "exit_date": str(today), "exit_reason": reason,
               "gross_pnl": round(gross, 2)}
        self.state["trades"].append(rec)
        self.rl.log("exit", rule=self.strategy.label(), **rec)

    def reconcile(self, today: date) -> None:
        """Positions whose stop order filled at the broker are closed in the state."""
        for u, pos in list(self.state["positions"].items()):
            oid = pos.get("stop_order_id")
            if not oid:
                continue
            o = self.broker.order(oid)
            if o.status == "COMPLETE":
                self._record_exit(u, o.fill_price, "stop", today)

    def flatten(self, reason: str, today: date) -> None:
        for u in list(self.state["positions"]):
            self._close(u, reason, today)

    # ------------------------------------------------------------- cycle
    def cycle(self, now: datetime | None = None, force: bool = False) -> None:
        now = (now or datetime.now(IST)).astimezone(IST)
        today = now.date()
        if not self.session.is_open(now):
            if self.live or not force:
                self.rl.log("skip_cycle", reason="MCX closed", now=now.isoformat())
                print(f"MCX is closed at {now:%Y-%m-%d %H:%M} IST; next open {self.session.next_open(now):%Y-%m-%d %H:%M}.")
                return
            print("Note: MCX is closed - paper cycle simulated at the latest available prices.")
        if self.live:
            self.tokens.ensure_fresh(now)
        self.refresh_data()
        if isinstance(self.broker, PaperBroker):
            self.broker.process_stops()
        self.reconcile(today)

        funds = self.broker.funds()
        equity = funds["equity"]
        kd = self.kill.evaluate(equity, str(today))
        self.rl.log("risk_check", equity=equity, margin_used=funds.get("margin_used"), halted=kd.halt,
                    reason=kd.reason)
        if kd.halt:
            self.flatten(f"kill_switch: {kd.reason}", today)
            save_state(self.state, self.state_path)
            print(f"KILL SWITCH ACTIVE: {kd.reason}. All positions flattened; no new orders.")
            return

        last_done = self.session.last_completed_session(now)
        for u in self.s.universe:
            if u not in self.bars:
                continue
            b = self.bars[u]
            b = b[b.index.date <= last_done]
            if len(b) < 250:
                continue
            self._manage(u, b, today, last_done)
        save_state(self.state, self.state_path)

    def _manage(self, u: str, b, today: date, last_done: date) -> None:
        rc = self.s.risk
        bar_date = b.index[-1].date()
        sig_df = self.strategy.signals(b)
        sig = sig_df.iloc[-1]
        info = {k: (float(v) if isinstance(v, (int, float, np.floating, np.integer, np.bool_)) else str(v))
                for k, v in sig.items()}
        info["bar_date"] = str(bar_date)
        new_bar = str(bar_date) > self.state["last_bar"].get(u, "1900-01-01")
        scale = float(b["scale"].iloc[-1])
        pos = self.state["positions"].get(u)

        if pos and today >= date.fromisoformat(pos["exit_by"]):
            d = pos["direction"]
            wants = not ((d > 0 and sig["exit_long"]) or (d < 0 and sig["exit_short"]))
            dist = abs(pos["entry_quote"] - pos["stop_quote"]) if not np.isfinite(sig["trail_dist"]) else \
                abs(self.broker.ltp(pos["symbol"], date.fromisoformat(pos["expiry"])) - pos["stop_quote"])
            meta = (pos["symbol"], d, pos["lots"], pos["campaign"], pos["bars_held"])
            exit_px = self._close(u, "expiry_roll" if (wants and rc.roll_positions) else "expiry", today)
            if exit_px is not None and wants and rc.roll_positions:
                sym, d, lots, camp, held = meta
                # same contract type and lots, next expiry, same stop DISTANCE (keeps risk; the next
                # contract trades at a different price, so the absolute level is shifted)
                self._open(u, CONTRACTS[sym], d, lots, dist, "roll", today, campaign=camp, bars_held=held,
                           signal_info=info)
            pos = self.state["positions"].get(u)

        if pos and new_bar:
            pos["bars_held"] += 1
            d = pos["direction"]
            c = CONTRACTS[pos["symbol"]]
            if np.isfinite(sig["trail_dist"]):
                ltp = self.broker.ltp(pos["symbol"], date.fromisoformat(pos["expiry"]))
                pos["best_quote"] = max(pos["best_quote"], ltp) if d > 0 else min(pos["best_quote"], ltp)
                trail = pos["best_quote"] - d * sig["trail_dist"] * scale * c.quote_units
                if (d > 0 and trail > pos["stop_quote"]) or (d < 0 and trail < pos["stop_quote"]):
                    pos["stop_quote"] = trail
                    self.limiter.acquire()
                    self.broker.modify_order(pos["stop_order_id"], trigger=round(trail / c.tick) * c.tick)
                    self.rl.log("trail_stop", underlying=u, stop=trail)
            reason = None
            if (d > 0 and sig["exit_long"]) or (d < 0 and sig["exit_short"]):
                reason = "signal"
            elif self.strategy.max_hold and pos["bars_held"] >= self.strategy.max_hold:
                reason = "time"
            elif int(sig["entry"]) == -d:
                reason = "reverse"
            if reason:
                self._close(u, reason, today)
                pos = self.state["positions"].get(u)

        if pos is None and new_bar and int(sig["entry"]) != 0 and np.isfinite(sig["stop_dist"]):
            if len(self.state["positions"]) >= rc.max_open_positions:
                self.rl.log("skip_entry", underlying=u, reason="max_positions", signal=info)
            else:
                funds = self.broker.funds()
                lots_used = sum(p["lots"] for p in self.state["positions"].values())
                price_base = float(b["raw_close"].iloc[-1])
                dec = size_position(u, price_base, float(sig["stop_dist"]) * scale, funds["equity"],
                                    funds.get("margin_used", 0.0), lots_used, self.s)
                if dec.contract is None:
                    self.rl.log("skip_entry", underlying=u, reason=dec.reason, signal=info)
                else:
                    dist_quote = float(sig["stop_dist"]) * scale * dec.contract.quote_units
                    self._open(u, dec.contract, int(sig["entry"]), dec.lots, dist_quote, "signal", today,
                               signal_info={**info, "risk_inr": dec.risk_inr, "margin_inr": dec.margin_inr})
        if new_bar:
            self.state["last_bar"][u] = str(bar_date)


def run_trader(settings: Settings, live: bool, broker_name: str, once: bool, confirm_live: bool,
               strategy_name: str | None, params: dict, state_path: str) -> None:
    if live:
        if not confirm_live:
            raise SystemExit("Refusing to trade live without --confirm-live (read the README go-live checklist).")
        if broker_name == "paper":
            raise SystemExit("live mode needs a real broker adapter (--broker zerodha|dhan|upstox).")
        if not settings.execution.expected_static_ip:
            raise SystemExit("Set execution.expected_static_ip in your --config JSON: SEBI requires API orders "
                             "from a static IP whitelisted with your broker.")
    st = ST.get(strategy_name, **params) if strategy_name else ST.default()
    if not strategy_name and params:
        st = st.with_params(**params)
    tr = Trader(settings, st, state_path, live, broker_name)
    tr.broker.connect()
    print(f"[{tr.mode}] strategy {st.label()} | broker {broker_name} | state {state_path}")
    if once:
        tr.cycle(force=not live)
        print_status(state_path, tr)
        return
    while True:
        now = datetime.now(IST)
        if tr.session.is_open(now):
            start, _ = tr.session.session_bounds(now.date())
            if now >= start + timedelta(minutes=settings.execution.entry_delay_minutes):
                try:
                    tr.cycle(now)
                except Exception:
                    log.exception("cycle failed; positions keep their exchange stop orders")
            time.sleep(settings.execution.poll_seconds)
        else:
            nxt = tr.session.next_open(now) - timedelta(minutes=15)
            wait = max(60.0, min(3600.0, (nxt - now).total_seconds()))
            time.sleep(wait)


def print_status(state_path: str, trader: Trader | None = None) -> None:
    st = trader.state if trader else load_state(state_path)
    pp = st.get("paper", {})
    print(f"\nState file: {state_path}")
    if trader:
        f = trader.broker.funds()
        print(f"Equity INR {f['equity']:,.2f} | margin used INR {f.get('margin_used', 0):,.2f}")
    elif pp:
        print(f"Paper cash INR {pp.get('cash', 0):,.2f}")
    halted = st.get("halted_permanent") or st.get("halted_day")
    print(f"Kill switch: {'ACTIVE - ' + st.get('halt_reason', '') if halted else 'armed (not triggered)'}")
    print(f"Open positions: {len(st.get('positions', {}))}")
    for u, p in st.get("positions", {}).items():
        print(f"  {u}: {p['symbol']} {p['expiry']} {'LONG' if p['direction'] > 0 else 'SHORT'} {p['lots']} lot(s) "
              f"@ {p['entry_quote']:,.2f} stop {p['stop_quote']:,.2f} exit-by {p['exit_by']}")
    print(f"Last processed candles: {st.get('last_bar', {})}")
    print(f"Closed trades: {len(st.get('trades', []))}")
    for t in st.get("trades", [])[-5:]:
        print(f"  {t['symbol']} {t['entry_date']} -> {t['exit_date']} {t['exit_reason']} gross INR {t['gross_pnl']:,.2f}")
