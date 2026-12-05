"""DhanHQ adapter stub. Wire the methods to the ``dhanhq`` SDK (pip install dhanhq).

Mapping notes: exchange segment "MCX_COMM", product "MARGIN" (carry forward),
security IDs come from Dhan's instrument master CSV; quantity is in lots for MCX.
Same SEBI requirements as the Zerodha adapter (static IP, daily token, <10 orders/s).
"""
from __future__ import annotations

from execution.broker import Broker


class DhanBroker(Broker):
    name = "dhan"

    def __init__(self, settings):
        self.s = settings

    def _todo(self, *a, **k):
        raise NotImplementedError("DhanHQ adapter is a stub: implement with the dhanhq SDK")

    connect = ltp = place_order = modify_order = cancel_order = order = positions = funds = _todo
