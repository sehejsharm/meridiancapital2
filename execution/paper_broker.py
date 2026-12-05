"""Paper-trading broker (default mode).

Simulates a discount delivery broker with the same fill rules and charges as
the backtester, driven by end-of-day bars:

* orders placed after the close are after-market orders (AMO): they fill at the
  next session's open, sells before buys, with slippage against us; a buy is
  trimmed if cash is short and skipped when the book already holds the maximum
  number of positions;
* protective stops (SL-M / GTT) trigger when the day's low reaches them and
  fill at min(open, stop) - a gap through the stop fills at the open;
* Indian delivery charges from backtest.costs on every fill.

State lives in a JSON file so a daily cron job can resume where it left off.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict

import numpy as np

from backtest import costs as K
from config.settings import Settings
from execution.broker_base import Broker
from execution.models import Holding, Order


class PaperBroker(Broker):
    name = "paper"
    live = False

    def __init__(self, settings: Settings, state_path: str | None = None):
        self.s = settings
        self.path = state_path or os.path.join(settings.state_dir, "paper_state.json")
        self.state = {"cash": settings.risk.capital, "holdings": {}, "orders": [], "trades": [], "equity": [],
                      "last_bar_date": None}
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.state.update(json.load(f))

    # -- persistence -----------------------------------------------------------------------
    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f, indent=1, default=str)
        os.replace(tmp, self.path)

    # -- Broker interface --------------------------------------------------------------------
    def cash(self) -> float:
        return float(self.state["cash"])

    def holdings(self) -> dict[str, Holding]:
        return {k: Holding(**v) for k, v in self.state["holdings"].items()}

    def open_orders(self) -> list[Order]:
        return [Order(**o) for o in self.state["orders"] if o["status"] == "PENDING"]

    def place_order(self, order: Order) -> str:
        order.broker_order_id = "P" + order.id
        self.state["orders"].append(order.to_dict())
        return order.broker_order_id

    def cancel_order(self, order_id: str) -> None:
        for o in self.state["orders"]:
            if o["broker_order_id"] == order_id and o["status"] == "PENDING":
                o["status"] = "CANCELLED"

    def place_stop(self, symbol: str, qty: int, trigger: float) -> str:
        h = self.state["holdings"][symbol]
        h["stop"] = float(trigger)
        h["stop_order_id"] = "STOP-" + symbol
        return h["stop_order_id"]

    def modify_stop(self, stop_order_id: str, symbol: str, qty: int, trigger: float) -> str:
        return self.place_stop(symbol, qty, trigger)

    # -- simulation ----------------------------------------------------------------------------
    def _close(self, sym: str, ref: float, date: str, reason: str) -> dict:
        cm, slip = self.s.costs, self.s.costs.slippage_pct
        h = self.state["holdings"].pop(sym)
        px = ref * (1 - slip)
        ch = K.leg_charges(px, h["qty"], "SELL", "CNC", cm).total
        self.state["cash"] += px * h["qty"] - ch
        net = (px - h["avg_price"]) * h["qty"] - h["buy_charges"] - ch
        tr = {"symbol": sym, "entry_date": h["entry_date"], "exit_date": date, "qty": h["qty"],
              "entry_px": h["avg_price"], "exit_px": px, "charges": h["buy_charges"] + ch, "net": net, "reason": reason}
        self.state["trades"].append(tr)
        return tr

    def process_bar(self, date: str, bars: dict[str, tuple[float, float, float, float]]) -> list[dict]:
        """Apply one session: AMO fills at the open, then protective stops.  bars: {sym: (O, H, L, C)}."""
        if self.state["last_bar_date"] and date <= self.state["last_bar_date"]:
            return []
        cm, slip, events = self.s.costs, self.s.costs.slippage_pct, []
        pend = [o for o in self.state["orders"] if o["status"] == "PENDING" and o["reason"] != "stop"]
        for o in [o for o in pend if o["side"] == "SELL"]:
            b = bars.get(o["symbol"])
            if o["symbol"] not in self.state["holdings"]:
                o["status"] = "CANCELLED"
            elif b and np.isfinite(b[0]):
                tr = self._close(o["symbol"], b[0], date, o["reason"])
                o["status"] = "FILLED"
                events.append({"fill": "SELL", **tr})
        for o in [o for o in pend if o["side"] == "BUY"]:
            b = bars.get(o["symbol"])
            if (o["symbol"] in self.state["holdings"] or not b or not np.isfinite(b[0])
                    or len(self.state["holdings"]) >= self.s.risk.max_positions):
                o["status"] = "CANCELLED"
                continue
            px, qty = b[0] * (1 + slip), int(o["qty"])
            ch = K.leg_charges(px, qty, "BUY", "CNC", cm).total
            while qty > 0 and qty * px + ch > self.state["cash"]:
                qty -= 1
                ch = K.leg_charges(px, qty, "BUY", "CNC", cm).total
            if qty < 1:
                o["status"] = "CANCELLED"
                continue
            self.state["cash"] -= qty * px + ch
            sd = float(o["stop_dist"])
            self.state["holdings"][o["symbol"]] = asdict(Holding(o["symbol"], qty, px, date, px - sd, sd, ch,
                                                                 "STOP-" + o["symbol"]))
            o["status"], o["qty"] = "FILLED", qty
            events.append({"fill": "BUY", "symbol": o["symbol"], "qty": qty, "price": px, "stop": px - sd})
        for sym in list(self.state["holdings"]):
            h, b = self.state["holdings"][sym], bars.get(sym)
            if not b or not np.isfinite(b[2]) or h["stop"] is None:
                continue
            if b[2] <= h["stop"]:
                ref = h["stop"] if h["entry_date"] == date else min(b[0], h["stop"])
                tr = self._close(sym, ref, date, "stop")
                events.append({"fill": "STOP", **tr})
        self.state["last_bar_date"] = date
        return events

    def equity(self, closes: dict[str, float]) -> float:
        val = self.state["cash"]
        for sym, h in self.state["holdings"].items():
            px = closes.get(sym)
            val += h["qty"] * (px if px is not None and np.isfinite(px) else h["avg_price"])
        return float(val)
