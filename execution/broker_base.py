"""Broker-agnostic interface.  Paper trading and every live adapter implement this."""
from __future__ import annotations

from abc import ABC, abstractmethod

from execution.models import Holding, Order


class Broker(ABC):
    name = "base"
    live = False

    # -- session -------------------------------------------------------------------------
    def authenticate(self) -> None:
        """Establish the trading session (live brokers: daily OAuth + 2FA token)."""

    # -- account -------------------------------------------------------------------------
    @abstractmethod
    def cash(self) -> float: ...

    @abstractmethod
    def holdings(self) -> dict[str, Holding]: ...

    @abstractmethod
    def open_orders(self) -> list[Order]: ...

    # -- orders --------------------------------------------------------------------------
    @abstractmethod
    def place_order(self, order: Order) -> str:
        """Submit an order; returns the broker order id."""

    @abstractmethod
    def cancel_order(self, order_id: str) -> None: ...

    def place_stop(self, symbol: str, qty: int, trigger: float) -> str:
        """Protective stop for a delivery holding (GTT / forever order at live brokers)."""
        return self.place_order(Order(symbol, "SELL", qty, order_type="SL-M", trigger_price=round(trigger, 2),
                                      variety="regular", reason="stop"))

    def modify_stop(self, stop_order_id: str, symbol: str, qty: int, trigger: float) -> str:
        self.cancel_order(stop_order_id)
        return self.place_stop(symbol, qty, trigger)
