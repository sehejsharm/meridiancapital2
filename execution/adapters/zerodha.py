"""Zerodha Kite Connect adapter (stub with the real call shapes; untested against the live API).

Requirements before use:
  pip install kiteconnect
  export KITE_API_KEY=...        # from the Kite Connect developer console
  export KITE_API_SECRET=...
  export KITE_ACCESS_TOKEN=...   # produced each morning by the official OAuth login flow

SEBI retail-algo framework (verify the current rules with Zerodha before going live):
  * API orders must originate from the static IP registered with the broker.
  * Login is OAuth with 2FA; the access token expires daily (~06:00 IST).
  * Algos below the exchange order-rate threshold (10 orders/sec) do not need
    exchange registration, but orders are still tagged; this system is capped at <10/s.
MCX specifics: product "NRML" (carry-forward futures), exchange "MCX". Use LIMIT
orders with a small buffer instead of MARKET (market protection), and stop-limit
("SL") orders for stops.
"""
from __future__ import annotations

import os
from datetime import date

from config.settings import Settings
from execution.broker import Broker, BrokerPosition, Order


class ZerodhaKiteBroker(Broker):
    name = "zerodha"

    def __init__(self, settings: Settings):
        self.s = settings
        self.kite = None
        self._instruments: dict | None = None

    def connect(self) -> None:
        try:
            from kiteconnect import KiteConnect
        except ImportError as exc:
            raise RuntimeError("pip install kiteconnect to use the Zerodha adapter") from exc
        key, token = os.environ.get("KITE_API_KEY"), os.environ.get("KITE_ACCESS_TOKEN")
        if not key or not token:
            raise RuntimeError("set KITE_API_KEY and KITE_ACCESS_TOKEN (see README: daily login)")
        self.kite = KiteConnect(api_key=key)
        self.kite.set_access_token(token)

    def refresh_session(self) -> None:
        """Exchange a fresh request_token (from the official OAuth redirect) for an access token.

        The request token must come from the user completing Zerodha's login + 2FA in a
        browser; set KITE_REQUEST_TOKEN and call this once each morning before 09:00 IST.
        """
        req = os.environ.get("KITE_REQUEST_TOKEN")
        secret = os.environ.get("KITE_API_SECRET")
        if not (req and secret):
            raise RuntimeError("daily login needed: complete Kite login and set KITE_REQUEST_TOKEN")
        data = self.kite.generate_session(req, api_secret=secret)
        self.kite.set_access_token(data["access_token"])
        os.environ["KITE_ACCESS_TOKEN"] = data["access_token"]   # process memory only

    def _tsym(self, symbol: str, expiry: date) -> str:
        if self._instruments is None:
            self._instruments = {(i["name"], i["expiry"]): i["tradingsymbol"]
                                 for i in self.kite.instruments("MCX") if i["instrument_type"] == "FUT"}
        tsym = self._instruments.get((symbol, expiry))
        if not tsym:
            raise KeyError(f"no MCX future {symbol} expiring {expiry}; check the expiry calendar")
        return tsym

    def ltp(self, symbol: str, expiry: date) -> float:
        k = f"MCX:{self._tsym(symbol, expiry)}"
        return float(self.kite.ltp([k])[k]["last_price"])

    def place_order(self, order: Order) -> str:
        kt = self.kite
        otype = {"LIMIT": kt.ORDER_TYPE_LIMIT, "MARKET": kt.ORDER_TYPE_MARKET,
                 "SL": kt.ORDER_TYPE_SL, "SL-M": kt.ORDER_TYPE_SLM}[order.order_type]
        c_lot = 1  # Kite quantity for MCX futures is in lots
        return kt.place_order(
            variety=kt.VARIETY_REGULAR, exchange=kt.EXCHANGE_MCX,
            tradingsymbol=self._tsym(order.symbol, order.expiry),
            transaction_type=kt.TRANSACTION_TYPE_BUY if order.side == "BUY" else kt.TRANSACTION_TYPE_SELL,
            quantity=order.lots * c_lot, product=kt.PRODUCT_NRML, order_type=otype,
            price=order.price, trigger_price=order.trigger, tag=order.tag[:20] or None)

    def modify_order(self, order_id: str, *, price=None, trigger=None) -> None:
        self.kite.modify_order(variety=self.kite.VARIETY_REGULAR, order_id=order_id,
                               price=price, trigger_price=trigger)

    def cancel_order(self, order_id: str) -> None:
        self.kite.cancel_order(variety=self.kite.VARIETY_REGULAR, order_id=order_id)

    def order(self, order_id: str) -> Order:
        # NOTE: symbol/expiry are not mapped back from the tradingsymbol here; the trader only
        # reads status and fill price from this object.
        hist = self.kite.order_history(order_id)[-1]
        status = {"COMPLETE": "COMPLETE", "CANCELLED": "CANCELLED", "REJECTED": "REJECTED",
                  "TRIGGER PENDING": "TRIGGER_PENDING"}.get(hist["status"], "OPEN")
        return Order(symbol=hist["tradingsymbol"], expiry=date.today(), side=hist["transaction_type"],
                     lots=int(hist["quantity"]), order_type=hist["order_type"], price=hist.get("price"),
                     trigger=hist.get("trigger_price"), order_id=order_id, status=status,
                     fill_price=hist.get("average_price"))

    def positions(self) -> list[BrokerPosition]:
        out = []
        for p in self.kite.positions()["net"]:
            if p["exchange"] == "MCX" and p["quantity"]:
                out.append(BrokerPosition(p["tradingsymbol"], date.today(), int(p["quantity"]),
                                          float(p["average_price"])))
        return out

    def funds(self) -> dict:
        m = self.kite.margins("commodity")
        eq = float(m["net"])
        used = float(m["utilised"]["debits"])
        return {"equity": eq, "margin_used": used, "available": float(m["available"]["live_balance"])}
