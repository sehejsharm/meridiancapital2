"""Broker-neutral order / position records."""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime


@dataclass
class Order:
    symbol: str                      # NSE trading symbol, e.g. "NIFTYBEES"
    side: str                        # "BUY" | "SELL"
    qty: int
    order_type: str = "MARKET"       # MARKET | LIMIT | SL | SL-M
    product: str = "CNC"             # CNC = delivery
    price: float | None = None
    trigger_price: float | None = None
    variety: str = "amo"             # after-market order: executes in the next pre-open / open
    tag: str = "meridian-e3"         # order tag (<= 20 chars on Kite); carries the algo identifier
    reason: str = ""                 # entry | rule | stop | rotate | ...
    stop_dist: float | None = None   # for entries: stop distance fixed at the signal close
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    placed_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    status: str = "PENDING"          # PENDING | FILLED | CANCELLED | REJECTED
    broker_order_id: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Holding:
    symbol: str
    qty: int
    avg_price: float
    entry_date: str
    stop: float | None = None
    stop_dist: float | None = None
    buy_charges: float = 0.0
    stop_order_id: str | None = None
