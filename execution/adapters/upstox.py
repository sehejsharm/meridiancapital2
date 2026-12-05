"""Upstox adapter stub (live).  Requires ``pip install upstox-python-sdk``.

Mapping (Upstox API v2): login via the OAuth authorization-code flow
(``/v2/login/authorization/dialog`` -> code -> ``/v2/login/authorization/token``);
orders via ``OrderApi.place_order(PlaceOrderRequest(quantity, product="D",
validity="DAY", price=0, instrument_token="NSE_EQ|<ISIN>", order_type="MARKET",
transaction_type, is_amo=True, tag))``; stops via GTT orders; holdings via
``PortfolioApi.get_holdings``.  Instruments are addressed by
``NSE_EQ|<ISIN>``: load the instrument master and map symbols first.

Environment: UPSTOX_API_KEY, UPSTOX_API_SECRET, UPSTOX_REDIRECT_URI.
Not exercised against a live account from this repository.
"""
from __future__ import annotations

from execution.auth import TokenManager
from execution.broker_base import Broker
from execution.models import Holding, Order


class UpstoxBroker(Broker):
    name = "upstox"
    live = True

    def __init__(self, settings, tokens: TokenManager | None = None, instrument_keys: dict[str, str] | None = None):
        self.s = settings
        self.tokens = tokens or TokenManager("upstox", settings.state_dir)
        self.instrument_keys = instrument_keys or {}

    def login_hook(self) -> str:
        raise NotImplementedError("implement the OAuth code exchange (see module docstring)")

    def authenticate(self) -> None:
        self.token = self.tokens.token()

    def cash(self) -> float:
        raise NotImplementedError

    def holdings(self) -> dict[str, Holding]:
        raise NotImplementedError

    def open_orders(self) -> list[Order]:
        raise NotImplementedError

    def place_order(self, order: Order) -> str:
        raise NotImplementedError

    def cancel_order(self, order_id: str) -> None:
        raise NotImplementedError
