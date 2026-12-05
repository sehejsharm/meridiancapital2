"""Paper broker: simulated MCX fills with the same charges and slippage as the backtest."""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Callable

from backtest.costs import order_cost, slip
from config.contracts import CONTRACTS
from config.settings import Settings
from execution.broker import Broker, BrokerPosition, Order

log = logging.getLogger(__name__)


def multiplier(symbol: str) -> float:
    """INR P&L per 1.0 move in the QUOTED price, per lot."""
    c = CONTRACTS[symbol]
    return c.lot_units / c.quote_units


class PaperBroker(Broker):
    """State lives in ``state['paper']`` so it persists with the trader's state file.

    LIMIT orders fill at LTP (+/- slippage) if marketable, otherwise rest. Stop
    orders (SL / SL-M) trigger when LTP crosses the trigger and fill at LTP with
    adverse slippage (i.e. gaps through the stop are filled at the gapped price).
    """

    name = "paper"

    def __init__(self, settings: Settings, state: dict, quote_fn: Callable[[str], float]):
        self.s = settings
        self.quote_fn = quote_fn
        st = state.setdefault("paper", {})
        st.setdefault("cash", settings.risk.capital)
        st.setdefault("positions", {})
        st.setdefault("orders", {})
        st.setdefault("fills", [])
        self.st = st

    # ---------------------------------------------------------------- interface
    def connect(self) -> None:
        log.info("paper broker ready (cash INR %.2f)", self.st["cash"])

    def ltp(self, symbol: str, expiry: date) -> float:
        return float(self.quote_fn(symbol))

    def place_order(self, order: Order) -> str:
        order.status = "TRIGGER_PENDING" if order.order_type in ("SL", "SL-M") else "OPEN"
        self.st["orders"][order.order_id] = order.to_dict()
        if order.status == "OPEN":
            self._try_fill(order.order_id)
        return order.order_id

    def modify_order(self, order_id: str, *, price=None, trigger=None) -> None:
        o = self.st["orders"][order_id]
        if price is not None:
            o["price"] = price
        if trigger is not None:
            o["trigger"] = trigger

    def cancel_order(self, order_id: str) -> None:
        o = self.st["orders"].get(order_id)
        if o and o["status"] in ("OPEN", "TRIGGER_PENDING"):
            o["status"] = "CANCELLED"

    def order(self, order_id: str) -> Order:
        return Order.from_dict(self.st["orders"][order_id])

    def positions(self) -> list[BrokerPosition]:
        return [BrokerPosition(p["symbol"], date.fromisoformat(p["expiry"]), p["lots"], p["avg_price"])
                for p in self.st["positions"].values() if p["lots"] != 0]

    def funds(self) -> dict:
        unreal, margin = 0.0, 0.0
        for p in self.st["positions"].values():
            if p["lots"] == 0:
                continue
            px = self.ltp(p["symbol"], date.fromisoformat(p["expiry"]))
            m = multiplier(p["symbol"])
            unreal += (px - p["avg_price"]) * p["lots"] * m
            margin += abs(p["lots"]) * m * px * CONTRACTS[p["symbol"]].margin_pct
        eq = self.st["cash"] + unreal
        return {"equity": eq, "cash": self.st["cash"], "unrealized": unreal,
                "margin_used": margin, "available": eq - margin}

    # ---------------------------------------------------------------- simulation
    def process_stops(self) -> list[str]:
        """Trigger resting stop orders against the current LTP. Returns filled order ids."""
        filled = []
        for oid, o in list(self.st["orders"].items()):
            if o["status"] != "TRIGGER_PENDING":
                continue
            px = self.ltp(o["symbol"], date.fromisoformat(o["expiry"]))
            hit = px <= o["trigger"] if o["side"] == "SELL" else px >= o["trigger"]
            if hit:
                o["status"] = "OPEN"
                o["price"] = None          # executes like SL-M in the simulation
                self._try_fill(oid, force=True)
                filled.append(oid)
        return filled

    def _try_fill(self, oid: str, force: bool = False) -> None:
        o = self.st["orders"][oid]
        c = CONTRACTS[o["symbol"]]
        ltp = self.ltp(o["symbol"], date.fromisoformat(o["expiry"]))
        side = "buy" if o["side"] == "BUY" else "sell"
        fill = slip(ltp, side, self.s.costs, c.tick)
        if not force and o["order_type"] == "LIMIT" and o.get("price") is not None:
            if (side == "buy" and fill > o["price"]) or (side == "sell" and fill < o["price"]):
                return                      # not marketable: rests
        m = multiplier(o["symbol"])
        turnover = fill * m * o["lots"]
        cost = order_cost(turnover, side, self.s.costs).total
        key = f"{o['symbol']}|{o['expiry']}"
        pos = self.st["positions"].setdefault(key, {"symbol": o["symbol"], "expiry": o["expiry"],
                                                    "lots": 0, "avg_price": 0.0})
        signed = o["lots"] if side == "buy" else -o["lots"]
        realized = 0.0
        if pos["lots"] == 0 or (pos["lots"] > 0) == (signed > 0):
            tot = pos["lots"] + signed
            pos["avg_price"] = (pos["avg_price"] * abs(pos["lots"]) + fill * abs(signed)) / abs(tot)
            pos["lots"] = tot
        else:
            closing = min(abs(signed), abs(pos["lots"]))
            direction = 1 if pos["lots"] > 0 else -1
            realized = (fill - pos["avg_price"]) * closing * direction * m
            pos["lots"] += signed
            if pos["lots"] == 0:
                pos["avg_price"] = 0.0
            elif (pos["lots"] > 0) != (direction > 0):
                pos["avg_price"] = fill
        self.st["cash"] += realized - cost
        o.update(status="COMPLETE", fill_price=fill, filled_at=datetime.now().isoformat(timespec="seconds"))
        self.st["fills"].append({"order_id": oid, "symbol": o["symbol"], "expiry": o["expiry"],
                                 "side": o["side"], "lots": o["lots"], "price": fill,
                                 "charges": round(cost, 2), "realized": round(realized, 2),
                                 "reason": o.get("reason", ""), "ts": o["filled_at"]})
