import pytest

from backtest import costs as K
from config.settings import CostModel


def test_delivery_round_trip_breakdown():
    cm = CostModel()
    b = K.round_trip(100.0, 100.0, 100, "CNC", cm)       # Rs 10,000 each way
    assert b.brokerage == 0.0                            # discount broker, delivery
    assert b.stt == pytest.approx(20.0)                  # 0.1% x 2 legs
    assert b.stamp == pytest.approx(1.5)                 # 0.015% buy leg only
    assert b.exchange == pytest.approx(0.594)            # 0.00297% x 2
    assert b.sebi == pytest.approx(0.02)                 # Rs 10 / crore x 2
    assert b.gst == pytest.approx(0.18 * (0.594 + 0.02))
    assert b.dp == pytest.approx(15.93)                  # one sell
    assert b.total == pytest.approx(20 + 1.5 + 0.594 + 0.02 + 0.18 * 0.614 + 15.93)


def test_intraday_charges():
    cm = CostModel()
    buy = K.leg_charges(500.0, 100, "BUY", "MIS", cm)    # Rs 50,000
    sell = K.leg_charges(500.0, 100, "SELL", "MIS", cm)
    assert buy.brokerage == pytest.approx(15.0)          # 0.03% < Rs 20
    assert buy.stt == 0 and sell.stt == pytest.approx(12.5)
    assert buy.stamp == pytest.approx(1.5) and sell.stamp == 0
    assert sell.dp == 0
    big = K.leg_charges(1000.0, 1000, "BUY", "MIS", cm)  # Rs 10 lakh: capped at Rs 20
    assert big.brokerage == 20.0


def test_slippage_against_us():
    assert K.fill_price(100, "BUY", slippage=0.001) == pytest.approx(100.1)
    assert K.fill_price(100, "SELL", slippage=0.001) == pytest.approx(99.9)


def test_round_trip_pct_reasonable():
    pct = K.round_trip_cost_pct(16_666)
    assert 0.004 < pct < 0.007     # ~0.52% all-in on a Rs 16.7k delivery position
