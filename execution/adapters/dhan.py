"""DhanHQ adapter stub (live).  Requires ``pip install dhanhq``.

Mapping (DhanHQ v2): orders via ``dhan.place_order(security_id, exchange_segment=dhan.NSE,
transaction_type, quantity, order_type=dhan.MARKET, product_type=dhan.CNC, price=0,
after_market_order=True)``; protective stops via Forever Orders
(``place_forever(...)``); holdings via ``get_holdings()``; funds via
``get_fund_limits()``.  Dhan identifies instruments by numeric security_id:
load the scrip master CSV and map symbol -> security_id before going live.

Environment: DHAN_CLIENT_ID, and the daily access token stored by TokenManager.
Not exercised against a live account from this repository.
"""
from __future__ import annotations

import os

from execution.auth import TokenManager
from execution.broker_base import Broker
from execution.models import Holding, Order


class DhanBroker(Broker):
    name = "dhan"
    live = True

    def __init__(self, settings, tokens: TokenManager | None = None, security_ids: dict[str, str] | None = None):
        self.s = settings
        self.tokens = tokens or TokenManager("dhan", settings.state_dir)
        self.security_ids = security_ids or {}
        self.dhan = None

    def login_hook(self) -> str:
        print("Generate today's access token in the Dhan web console (2FA) and paste it:")
        return os.environ.get("DHAN_ACCESS_TOKEN") or input("access_token: ").strip()

    def authenticate(self) -> None:
        from dhanhq import dhanhq

        self.dhan = dhanhq(os.environ["DHAN_CLIENT_ID"], self.tokens.token())

    def cash(self) -> float:
        return float(self.dhan.get_fund_limits()["data"]["availabelBalance"])

    def holdings(self) -> dict[str, Holding]:
        out = {}
        for h in self.dhan.get_holdings().get("data", []):
            if int(h["totalQty"]) > 0:
                out[h["tradingSymbol"]] = Holding(h["tradingSymbol"], int(h["totalQty"]), float(h["avgCostPrice"]), "")
        return out

    def open_orders(self) -> list[Order]:
        raise NotImplementedError("map dhan.get_order_list() statuses before going live")

    def place_order(self, order: Order) -> str:
        d = self.dhan
        r = d.place_order(security_id=self.security_ids[order.symbol], exchange_segment=d.NSE,
                          transaction_type=d.BUY if order.side == "BUY" else d.SELL, quantity=int(order.qty),
                          order_type=d.MARKET, product_type=d.CNC, price=0, after_market_order=True, tag=order.tag)
        return str(r["data"]["orderId"])

    def cancel_order(self, order_id: str) -> None:
        self.dhan.cancel_order(order_id)

    def place_stop(self, symbol: str, qty: int, trigger: float) -> str:
        raise NotImplementedError("implement with dhan.place_forever(...) (single-leg stop) before going live")
