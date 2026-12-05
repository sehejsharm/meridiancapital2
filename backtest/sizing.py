"""Contract selection and lot sizing under the risk, margin and lot caps.

For one underlying several contracts may be eligible (gold: GOLDGUINEA 8 g and
GOLDPETAL 1 g). The sizer picks the (contract, lots) pair that puts the most
risk on the trade without exceeding any cap:

* risk at the stop, including slippage on both sides and round-trip charges,
  <= ``risk_per_trade`` x capital
* initial margin of the whole book <= ``max_margin_util`` x capital
* total lots in the book <= ``max_total_lots``

"Capital" is min(current equity, configured capital), so risk shrinks after
losses and never grows beyond the INR 50,000 cap. If even one lot of the
smallest contract breaks a cap, the trade is skipped and the reason recorded.
"""
from __future__ import annotations

from dataclasses import dataclass

from backtest.costs import round_trip_cost
from config.contracts import Contract, contracts_for
from config.settings import Settings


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
    base = min(equity, rc.capital)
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
        for lots in range(lots_room, 0, -1):
            risk = trade_risk(c, lots, price, stop_dist, settings)
            margin = lots * c.lot_units * price * c.margin_pct
            if risk > risk_budget:
                reasons.add("risk")
                continue
            if margin > margin_room:
                reasons.add("margin")
                continue
            if best is None or risk > best.risk_inr:
                best = SizeDecision(c, lots, risk, margin, "ok")
            break
    if best is None:
        reason = "risk" if "risk" in reasons and "margin" not in reasons else (
            "margin" if "margin" in reasons and "risk" not in reasons else "risk+margin")
        return SizeDecision(None, 0, 0.0, 0.0, reason)
    return best
