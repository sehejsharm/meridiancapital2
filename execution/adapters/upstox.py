"""Upstox API v2 adapter stub. Wire the methods to ``upstox-python-sdk``.

Mapping notes: instrument keys look like "MCX_FO|<token>" (from the instrument
master), product "D" (delivery/carry-forward) for futures, quantity in lots.
Same SEBI requirements as the Zerodha adapter (static IP, daily token, <10 orders/s).
"""
from __future__ import annotations

from execution.broker import Broker


class UpstoxBroker(Broker):
    name = "upstox"

    def __init__(self, settings):
        self.s = settings

    def _todo(self, *a, **k):
        raise NotImplementedError("Upstox adapter is a stub: implement with upstox-python-sdk")

    connect = ltp = place_order = modify_order = cancel_order = order = positions = funds = _todo
