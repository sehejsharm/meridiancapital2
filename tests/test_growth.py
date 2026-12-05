from dataclasses import replace

import pytest

from backtest.sizing import risk_base, size_position
from config.settings import DEFAULT_SETTINGS as S
from execution.risk import KillSwitch, margin_ok

G = replace(S, risk=replace(S.risk, compound=True, risk_per_trade=0.15, max_margin_util=0.9,
                            max_total_lots=5000, max_open_positions=4))


def test_compounding_sizes_on_current_equity():
    assert risk_base(200_000, S) == 50_000          # conservative: never above the 50k base
    assert risk_base(200_000, G) == 200_000         # growth: profits compound
    small = size_position("GOLD", 12_000, 300, 50_000, 0, 0, G)
    big = size_position("GOLD", 12_000, 300, 200_000, 0, 0, G)
    assert big.lots > 3 * small.lots
    assert big.risk_inr <= 0.15 * 200_000


def test_growth_lots_limited_by_margin_not_lot_cap():
    d = size_position("GOLD", 12_000, 300, 50_000, 0, 0, G)
    assert d.lots > 2                                # lot cap of 2 no longer binds
    assert d.margin_inr <= 0.9 * 50_000
    assert margin_ok(d.margin_inr, 0, 50_000, G)


def test_growth_unlocks_other_commodities():
    # one SILVERMIC lot at a INR 7,000 stop is ~14% risk: skipped at 2%, allowed at 15%
    assert size_position("SILVER", 140_000, 7_000, 50_000, 0, 0, S).contract is None
    assert size_position("SILVER", 140_000, 7_000, 50_000, 0, 0, G).contract.symbol == "SILVERMIC"


def test_growth_daily_loss_limit_scales_with_equity(tmp_path):
    g = replace(G, risk=replace(G.risk, daily_loss_limit=0.25, max_drawdown_halt=0.6))
    ks = KillSwitch(g, {}, str(tmp_path / "s.json"))
    ks.evaluate(400_000, "2026-07-01")
    assert not ks.evaluate(320_000, "2026-07-01").halt      # -20% of day-start equity
    d = ks.evaluate(299_000, "2026-07-01")                   # -25.25%
    assert d.halt and not d.permanent
