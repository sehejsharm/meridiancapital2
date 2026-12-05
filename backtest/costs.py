"""Indian NSE cash-equity transaction-cost calculator.

All charges are computed per order leg from the CostModel in config.settings:

Delivery (CNC), per leg
    brokerage            Rs 0 (discount broker) - configurable
    STT                  0.1% of turnover on BOTH buy and sell
    exchange txn charge  0.00297% of turnover (NSE)
    SEBI turnover fee    Rs 10 per crore (0.0001%)
    stamp duty           0.015% on the buy leg only
    GST                  18% on (brokerage + exchange charge + SEBI fee)
    DP charge            Rs 15.93 per scrip on the sell day (CDSL + broker, incl. GST)

Intraday (MIS), per leg
    brokerage            min(Rs 20, 0.03% of turnover)
    STT                  0.025% on the sell leg only
    stamp duty           0.003% on the buy leg only
    exchange, SEBI, GST  as above; no DP charge

Slippage is not a charge: it is applied to the fill price (``fill_price``).
"""
from __future__ import annotations

from dataclasses import dataclass

from config.settings import DEFAULT, CostModel


@dataclass
class ChargeBreakdown:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    stamp: float = 0.0
    gst: float = 0.0
    dp: float = 0.0

    @property
    def total(self) -> float:
        return self.brokerage + self.stt + self.exchange + self.sebi + self.stamp + self.gst + self.dp

    def __add__(self, o: "ChargeBreakdown") -> "ChargeBreakdown":
        return ChargeBreakdown(*(getattr(self, k) + getattr(o, k) for k in self.__dataclass_fields__))


def leg_charges(price: float, qty: float, side: str, product: str = "CNC", cm: CostModel | None = None) -> ChargeBreakdown:
    """Charges for one order leg.  side: 'BUY'/'SELL'; product: 'CNC' (delivery) or 'MIS' (intraday)."""
    cm = cm or DEFAULT.costs
    turn = abs(price * qty)
    if turn == 0:
        return ChargeBreakdown()
    buy = side.upper() == "BUY"
    b = ChargeBreakdown()
    if product == "CNC":
        b.brokerage = cm.delivery_brokerage_per_order
        b.stt = turn * cm.stt_delivery_pct
        b.stamp = turn * cm.stamp_delivery_buy_pct if buy else 0.0
        b.dp = 0.0 if buy else cm.dp_charge_per_sell
    elif product == "MIS":
        b.brokerage = min(cm.intraday_brokerage_per_order, turn * cm.intraday_brokerage_pct)
        b.stt = 0.0 if buy else turn * cm.stt_intraday_sell_pct
        b.stamp = turn * cm.stamp_intraday_buy_pct if buy else 0.0
    else:
        raise ValueError(f"unknown product {product}")
    b.exchange = turn * cm.exchange_txn_pct
    b.sebi = turn * cm.sebi_fee_pct
    b.gst = cm.gst_pct * (b.brokerage + b.exchange + b.sebi)
    return b


def round_trip(buy_px: float, sell_px: float, qty: float, product: str = "CNC", cm: CostModel | None = None) -> ChargeBreakdown:
    return leg_charges(buy_px, qty, "BUY", product, cm) + leg_charges(sell_px, qty, "SELL", product, cm)


def fill_price(ref_price: float, side: str, cm: CostModel | None = None, slippage: float | None = None) -> float:
    """Reference price moved against us by the slippage fraction."""
    cm = cm or DEFAULT.costs
    sl = cm.slippage_pct if slippage is None else slippage
    return ref_price * (1 + sl) if side.upper() == "BUY" else ref_price * (1 - sl)


def round_trip_cost_pct(notional: float = 15_000.0, product: str = "CNC", cm: CostModel | None = None) -> float:
    """All-in round-trip cost (charges + 2 x slippage) as a fraction of notional, flat price."""
    cm = cm or DEFAULT.costs
    qty = notional / 100.0
    ch = round_trip(100.0, 100.0, qty, product, cm).total
    return ch / notional + 2 * cm.slippage_pct


if __name__ == "__main__":
    for n in (10_000, 16_666, 25_000):
        b = round_trip(100.0, 100.0, n / 100.0)
        print(f"delivery round trip on Rs {n:>6,}: charges Rs {b.total:7.2f} ({b.total / n:.3%}) "
              f"+ slippage {2 * DEFAULT.costs.slippage_pct:.2%} = {round_trip_cost_pct(n):.3%}  {b}")
