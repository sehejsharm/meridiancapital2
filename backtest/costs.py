"""MCX transaction-cost model (non-agri futures) and slippage."""
from __future__ import annotations

from dataclasses import dataclass

from config.settings import CostModel


@dataclass(frozen=True)
class OrderCost:
    turnover: float
    brokerage: float
    ctt: float
    exchange: float
    sebi: float
    stamp: float
    gst: float

    @property
    def total(self) -> float:
        return self.brokerage + self.ctt + self.exchange + self.sebi + self.stamp + self.gst


def order_cost(turnover: float, side: str, cm: CostModel) -> OrderCost:
    """Charges for ONE executed order of ``turnover`` INR. ``side`` is 'buy' or 'sell'.

    brokerage  : flat INR per executed order
    CTT        : 0.01% of sell-side turnover
    exchange   : 0.0021% of turnover (MCX)
    SEBI       : INR 10 per crore of turnover
    stamp duty : 0.002% of buy-side turnover
    GST        : 18% on (brokerage + exchange + SEBI)
    """
    if side not in ("buy", "sell"):
        raise ValueError(side)
    brokerage = cm.brokerage_per_order
    ctt = turnover * cm.ctt_sell if side == "sell" else 0.0
    exchange = turnover * cm.exchange_txn
    sebi = turnover * cm.sebi_per_crore / 1e7
    stamp = turnover * cm.stamp_buy if side == "buy" else 0.0
    gst = (brokerage + exchange + sebi) * cm.gst
    return OrderCost(turnover, brokerage, ctt, exchange, sebi, stamp, gst)


def round_trip_cost(notional: float, cm: CostModel) -> float:
    """Charges for opening and closing ``notional`` (excludes slippage)."""
    return order_cost(notional, "buy", cm).total + order_cost(notional, "sell", cm).total


def slip(price: float, side: str, cm: CostModel, tick: float = 0.0) -> float:
    """Fill price after adverse slippage of max(slippage_pct * price, one tick)."""
    s = max(price * cm.slippage_pct, tick)
    return price + s if side == "buy" else price - s
