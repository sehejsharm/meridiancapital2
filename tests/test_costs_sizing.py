import math

import pytest

from backtest.costs import order_cost, round_trip_cost, slip
from backtest.sizing import size_position, trade_risk
from config.contracts import CONTRACTS
from config.settings import DEFAULT_SETTINGS as S


def test_sell_order_charges_on_one_lakh():
    c = order_cost(100_000, "sell", S.costs)
    assert c.brokerage == 20
    assert c.ctt == pytest.approx(10.0)            # 0.01% CTT on sell side
    assert c.exchange == pytest.approx(2.1)        # 0.0021%
    assert c.sebi == pytest.approx(0.10)           # INR 10 per crore (1 lakh = 0.01 crore)
    assert c.stamp == 0
    assert c.gst == pytest.approx(0.18 * (20 + 2.1 + 0.10))
    assert c.total == pytest.approx(20 + 10 + 2.1 + 0.10 + 0.18 * 22.20)


def test_buy_order_charges_on_one_lakh():
    c = order_cost(100_000, "buy", S.costs)
    assert c.ctt == 0
    assert c.stamp == pytest.approx(2.0)           # 0.002% stamp duty on buy side
    assert c.total == pytest.approx(20 + 2.1 + 0.10 + 2.0 + 0.18 * 22.20)


def test_round_trip_and_slippage():
    assert round_trip_cost(100_000, S.costs) == pytest.approx(
        order_cost(100_000, "buy", S.costs).total + order_cost(100_000, "sell", S.costs).total)
    assert slip(10_000, "buy", S.costs) == pytest.approx(10_005)       # 0.05% adverse
    assert slip(10_000, "sell", S.costs) == pytest.approx(9_995)
    assert slip(100, "buy", S.costs, tick=1.0) == pytest.approx(101)   # minimum one tick


def test_sizer_respects_risk_lot_and_margin_caps():
    # gold at INR 12,000/g with a INR 300/g stop: GOLDGUINEA (8 g) would risk ~INR 2,500 > 2%
    d = size_position("GOLD", 12_000, 300, 50_000, 0, 0, S)
    assert d.contract.symbol == "GOLDPETAL"
    assert 1 <= d.lots <= S.risk.max_total_lots
    assert d.risk_inr <= S.risk.risk_per_trade * S.risk.capital
    assert d.risk_inr == pytest.approx(trade_risk(d.contract, d.lots, 12_000, 300, S))


def test_sizer_prefers_guinea_when_it_fits():
    # cheap gold, tight stop: one 8 g lot risks more (but within cap) than two 1 g lots
    d = size_position("GOLD", 4_000, 80, 50_000, 0, 0, S)
    assert d.contract.symbol == "GOLDGUINEA"
    assert d.risk_inr <= 1_000


def test_sizer_skips_oversized_contracts():
    # one SILVERMIC lot at INR 1.4 lakh/kg with a INR 7,000 stop risks 14% of capital
    assert size_position("SILVER", 140_000, 7_000, 50_000, 0, 0, S).reason == "risk"
    # no lot room left
    assert size_position("GOLD", 12_000, 100, 50_000, 0, 2, S).reason == "max_lots"
    # margin cap: 60% of capital minus what is already used
    assert "margin" in size_position("GOLD", 12_000, 100, 50_000, 29_999, 0, S).reason


def test_risk_scales_down_after_losses():
    full = size_position("GOLD", 5_000, 60, 50_000, 0, 0, S)
    after_loss = size_position("GOLD", 5_000, 60, 20_000, 0, 0, S)
    assert after_loss.risk_inr <= 0.02 * 20_000 + 1e-9
    assert after_loss.risk_inr < full.risk_inr


def test_contract_specs():
    assert CONTRACTS["GOLDPETAL"].lot_units == 1
    assert CONTRACTS["GOLDGUINEA"].lot_units == 8 and CONTRACTS["GOLDGUINEA"].quote_units == 8
    assert CONTRACTS["CRUDEOILM"].lot_units == 10
    assert CONTRACTS["NATGASMINI"].lot_units == 250
    assert math.isclose(CONTRACTS["NATGASMINI"].tick_base, 0.10)
