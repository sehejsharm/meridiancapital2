"""Live broker adapters.  Imported lazily so paper mode needs no broker SDK."""
from __future__ import annotations


def get_broker(name: str, settings):
    if name == "paper":
        from execution.paper_broker import PaperBroker
        return PaperBroker(settings)
    if name == "kite":
        from execution.adapters.kite import KiteBroker
        return KiteBroker(settings)
    if name == "dhan":
        from execution.adapters.dhan import DhanBroker
        return DhanBroker(settings)
    if name == "upstox":
        from execution.adapters.upstox import UpstoxBroker
        return UpstoxBroker(settings)
    raise ValueError(f"unknown broker {name}")
