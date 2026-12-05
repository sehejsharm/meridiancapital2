"""Zerodha Kite Connect adapter (live).  Requires ``pip install kiteconnect``.

Maps the Broker interface onto Kite Connect v3:
* entries/exits: ``place_order(variety="amo", exchange="NSE", product="CNC",
  order_type="MARKET")`` after the close -> executes at the next open;
* protective stop: a single-leg GTT (good-till-triggered) sell at the stop with
  a limit 1% below, because day orders (SL-M) expire every session while GTT
  survives for a year;
* login: ``KiteConnect.login_url()`` -> user logs in with password + TOTP 2FA
  -> ``request_token`` -> ``generate_session(request_token, api_secret)``.

Environment: KITE_API_KEY, KITE_API_SECRET (never commit them).  The adapter is
written against the published Kite Connect API but has not been exercised
against a live account from this repository: run it in paper-parallel first.
"""
from __future__ import annotations

import os

from execution.auth import TokenManager
from execution.broker_base import Broker
from execution.models import Holding, Order


class KiteBroker(Broker):
    name = "kite"
    live = True

    def __init__(self, settings, tokens: TokenManager | None = None):
        from kiteconnect import KiteConnect  # lazy: only needed in live mode

        self.s = settings
        self.api_key = os.environ["KITE_API_KEY"]
        self.kite = KiteConnect(api_key=self.api_key)
        self.tokens = tokens or TokenManager("kite", settings.state_dir)

    # -- session -----------------------------------------------------------------------------
    def login_hook(self) -> str:
        print("Open this URL, log in with your password + TOTP, and paste the request_token from the redirect:")
        print("  ", self.kite.login_url())
        req = os.environ.get("KITE_REQUEST_TOKEN") or input("request_token: ").strip()
        data = self.kite.generate_session(req, api_secret=os.environ["KITE_API_SECRET"])
        return data["access_token"]

    def authenticate(self) -> None:
        self.kite.set_access_token(self.tokens.token())

    # -- account -------------------------------------------------------------------------------
    def cash(self) -> float:
        m = self.kite.margins(segment="equity")
        return float(m["available"]["live_balance"])

    def holdings(self) -> dict[str, Holding]:
        out = {}
        for h in self.kite.holdings():
            qty = int(h["quantity"]) + int(h.get("t1_quantity", 0))
            if qty > 0:
                out[h["tradingsymbol"]] = Holding(h["tradingsymbol"], qty, float(h["average_price"]), "")
        for p in self.kite.positions()["net"]:          # today's CNC buys not yet in holdings
            if p["product"] == "CNC" and int(p["quantity"]) > 0 and p["tradingsymbol"] not in out:
                out[p["tradingsymbol"]] = Holding(p["tradingsymbol"], int(p["quantity"]), float(p["average_price"]), "")
        return out

    def open_orders(self) -> list[Order]:
        live = {"OPEN", "TRIGGER PENDING", "AMO REQ RECEIVED", "PUT ORDER REQ RECEIVED"}
        return [Order(o["tradingsymbol"], o["transaction_type"], int(o["quantity"]), o["order_type"], o["product"],
                      broker_order_id=o["order_id"], tag=o.get("tag") or "")
                for o in self.kite.orders() if o["status"] in live]

    # -- orders ----------------------------------------------------------------------------------
    def place_order(self, order: Order) -> str:
        k = self.kite
        oid = k.place_order(variety=order.variety, exchange=k.EXCHANGE_NSE, tradingsymbol=order.symbol,
                            transaction_type=order.side, quantity=int(order.qty), product=order.product,
                            order_type=order.order_type, price=order.price, trigger_price=order.trigger_price,
                            tag=order.tag[:20])
        return str(oid)

    def cancel_order(self, order_id: str) -> None:
        if order_id.startswith("GTT-"):
            self.kite.delete_gtt(int(order_id[4:]))
        else:
            self.kite.cancel_order(variety="regular", order_id=order_id)

    def place_stop(self, symbol: str, qty: int, trigger: float) -> str:
        k = self.kite
        ltp = k.ltp([f"NSE:{symbol}"])[f"NSE:{symbol}"]["last_price"]
        gid = k.place_gtt(trigger_type=k.GTT_TYPE_SINGLE, tradingsymbol=symbol, exchange=k.EXCHANGE_NSE,
                          trigger_values=[round(trigger, 2)], last_price=ltp,
                          orders=[{"transaction_type": k.TRANSACTION_TYPE_SELL, "quantity": int(qty),
                                   "order_type": k.ORDER_TYPE_LIMIT, "product": k.PRODUCT_CNC,
                                   "price": round(trigger * 0.99, 2)}])
        return f"GTT-{gid['trigger_id']}"
