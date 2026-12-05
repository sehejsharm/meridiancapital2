"""Broker adapters. Only the paper broker works out of the box; the others are stubs."""
from __future__ import annotations


def make_broker(name: str, settings, state, quote_fn):
    if name == "paper":
        from execution.paper import PaperBroker
        return PaperBroker(settings, state, quote_fn)
    if name == "zerodha":
        from execution.adapters.zerodha import ZerodhaKiteBroker
        return ZerodhaKiteBroker(settings)
    if name == "dhan":
        from execution.adapters.dhan import DhanBroker
        return DhanBroker(settings)
    if name == "upstox":
        from execution.adapters.upstox import UpstoxBroker
        return UpstoxBroker(settings)
    raise ValueError(f"unknown broker {name}")
