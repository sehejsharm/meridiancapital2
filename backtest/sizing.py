"""Contract selection and lot sizing under the risk, margin and lot caps.

For one underlying several contracts may be eligible (gold: GOLDGUINEA 8 g and
GOLDPETAL 1 g). The sizer picks the (contract, lots) pair that puts the most
risk on the trade without exceeding any cap:

* risk at the stop, including slippage on both sides and round-trip charges,
  <= ``risk_per_trade`` x capital
* initial margin of the whole book <= ``max_margin_util`` x capital
* total lots in the book <= ``max_total_lots``

"Capital" is min(current equity, configured capital), so risk shrinks after
losses and never grows beyond the INR 50,000 cap - unless ``risk.compound`` is
set, in which case it is current equity. If even one lot of the
smallest contract breaks a cap, the trade is skipped and the reason recorded.
"""
from __future__ import annotations

from dataclasses import dataclass

from backtest.costs import round_trip_cost
from config.contracts import Contract, contracts_for
from config.settings import Settings


def risk_base(equity: float, settings: Settings) -> float:
    """Capital that risk and margin caps are measured against."""
    rc = settings.risk
    return equity if rc.compound else min(equity, rc.capital)


@dataclass(frozen=True)
class SizeDecision:
    contract: Contract | None
    lots: int
    risk_inr: float
    margin_inr: float
    reason: str          # "ok" or why the trade was skipped


def trade_risk(contract: Contract, lots: int, price: float, stop_dist: float, settings: Settings) -> float:
    """INR lost if the stop is hit: move + slippage both sides + charges."""
    units = lots * contract.lot_units
    slip_per_unit = 2 * max(price * settings.costs.slippage_pct, contract.tick_base)
    return units * (stop_dist + slip_per_unit) + round_trip_cost(units * price, settings.costs)


def size_position(underlying: str, price: float, stop_dist: float, equity: float,
                  margin_used: float, lots_used: int, settings: Settings) -> SizeDecision:
    """``price`` and ``stop_dist`` are raw INR per base unit."""
    rc = settings.risk
    base = risk_base(equity, settings)
    risk_budget = rc.risk_per_trade * base
    margin_room = rc.max_margin_util * base - margin_used
    lots_room = rc.max_total_lots - lots_used
    if lots_room < 1:
        return SizeDecision(None, 0, 0.0, 0.0, "max_lots")
    if stop_dist <= 0 or price <= 0:
        return SizeDecision(None, 0, 0.0, 0.0, "bad_stop")

    best: SizeDecision | None = None
    reasons = set()
    for c in contracts_for(underlying):
        if c.symbol not in settings.contracts:
            continue
        # risk(n) = a*n + b exactly (per-unit move/slippage/charges plus the flat per-order brokerage)
        r1 = trade_risk(c, 1, price, stop_dist, settings)
        a = trade_risk(c, 2, price, stop_dist, settings) - r1
        b = r1 - a
        m = c.lot_units * price * c.margin_pct
        n_risk = int((risk_budget - b) // a) if a > 0 else lots_room
        n_margin = int(margin_room // m) if m > 0 else lots_room
        if n_risk < lots_room:
            reasons.add("risk")
        if n_risk >= 1 and n_margin < min(lots_room, n_risk):
            reasons.add("margin")
        n = min(lots_room, n_risk, n_margin)
        while n >= 1 and (trade_risk(c, n, price, stop_dist, settings) > risk_budget or n * m > margin_room):
            n -= 1                                           # guard against float rounding
        if n < 1:
            continue
        risk = trade_risk(c, n, price, stop_dist, settings)
        if best is None or risk > best.risk_inr:
            best = SizeDecision(c, n, risk, n * m, "ok")
    if best is None:
        reason = "risk" if "risk" in reasons and "margin" not in reasons else (
            "margin" if "margin" in reasons and "risk" not in reasons else "risk+margin")
        return SizeDecision(None, 0, 0.0, 0.0, reason)
    return best
