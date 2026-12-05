"""The paper runner, stepped day by day, must reproduce the backtester's trades."""
import copy

import numpy as np
import pytest

from tests.conftest import needs_data


@needs_data
def test_paper_replay_equals_backtest(tmp_path):
    from backtest import engine
    from config.settings import DEFAULT
    from data.panel import for_strategy
    from execution.runner import Runner
    from strategies import registry as R

    cls = R.get("E3")
    params = {"lookback": 63, "top_k": 3, "stop_atr": 4.0}
    s = copy.deepcopy(DEFAULT)
    s.risk.daily_loss_limit = 1.0          # the backtester has no kill switch: disable it for the comparison
    s.risk.max_drawdown_limit = 1.0
    s.state_dir = str(tmp_path)
    p = for_strategy(cls, s)
    sig = cls(**params).signals(p)
    t0, t1 = p.slice_dates("2023-01-01", "2025-06-30")
    bt = engine.run(p, sig, "2023-01-01", "2025-06-30", s)

    r = Runner({"strategy": cls.name, "params": params}, "paper", settings=s, state_dir=str(tmp_path))
    for t in range(t0, t1 - 1):
        r.end_of_day(p, t, sig=sig, refresh_checks=False)
    last = str(p.dates[t1 - 1].date())
    bars = {sym: (p.O[t1 - 1, j], p.H[t1 - 1, j], p.L[t1 - 1, j], p.C[t1 - 1, j]) for j, sym in enumerate(p.syms)}
    r.broker.process_bar(last, bars)

    paper = [(x["symbol"], x["entry_date"], x["exit_date"], x["qty"]) for x in r.broker.state["trades"]]
    closed = bt.trades[bt.trades.reason != "end"]
    back = [(x.symbol, str(x.entry_date.date()), str(x.exit_date.date()), int(x.qty)) for x in closed.itertuples()]
    assert len(back) > 20
    assert sorted(paper) == sorted(back)
    net_paper = sum(x["net"] for x in r.broker.state["trades"])
    assert net_paper == pytest.approx(closed.net.sum(), rel=1e-9)
