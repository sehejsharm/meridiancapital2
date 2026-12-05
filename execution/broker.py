"""Broker interface shared by the paper broker and real-broker adapters."""
from __future__ import annotations

import abc
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime


@dataclass
class Order:
    symbol: str                  # MCX contract, e.g. GOLDPETAL
    expiry: date                 # contract expiry
    side: str                    # BUY | SELL
    lots: int
    order_type: str = "LIMIT"    # LIMIT | MARKET | SL (stop-limit) | SL-M
    price: float | None = None   # limit price (quoted MCX price)
    trigger: float | None = None # stop trigger (quoted MCX price)
    tag: str = ""
    reason: str = ""             # white-box: which rule produced the order
    order_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "NEW"          # NEW | OPEN | TRIGGER_PENDING | COMPLETE | CANCELLED | REJECTED
    fill_price: float | None = None
    filled_at: str | None = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["expiry"] = str(self.expiry)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Order":
        d = dict(d)
        d["expiry"] = date.fromisoformat(d["expiry"])
        return cls(**d)


@dataclass
class BrokerPosition:
    symbol: str
    expiry: date
    lots: int                    # signed: + long, - short
    avg_price: float             # quoted MCX price


class Broker(abc.ABC):
    """Minimal surface the trader needs. Prices are MCX quoted prices."""

    name = "abstract"

    @abc.abstractmethod
    def connect(self) -> None: ...

    def refresh_session(self) -> None:
        """Daily OAuth / 2FA token refresh (no-op for paper)."""

    @abc.abstractmethod
    def ltp(self, symbol: str, expiry: date) -> float: ...

    @abc.abstractmethod
    def place_order(self, order: Order) -> str: ...

    @abc.abstractmethod
    def modify_order(self, order_id: str, *, price: float | None = None,
                     trigger: float | None = None) -> None: ...

    @abc.abstractmethod
    def cancel_order(self, order_id: str) -> None: ...

    @abc.abstractmethod
    def order(self, order_id: str) -> Order: ...

    @abc.abstractmethod
    def positions(self) -> list[BrokerPosition]: ...

    @abc.abstractmethod
    def funds(self) -> dict:
        """{'equity': ..., 'margin_used': ..., 'available': ...}"""

    def trading_symbol(self, symbol: str, expiry: date) -> str:
        """Broker's instrument name, e.g. Zerodha GOLDPETAL25DECFUT."""
        return f"{symbol}{expiry:%y%b}FUT".upper()

    def now(self) -> datetime:
        return datetime.now()
