"""Signals at bar t must not change when every bar after t is removed."""
import numpy as np
import pytest

from tests.conftest import needs_data


def _truncate(p, t):
    from data.panel import Panel
    sl = slice(0, t + 1)
    return Panel(p.dates[sl], p.syms, p.O[sl], p.H[sl], p.L[sl], p.C[sl], p.V[sl], p.rank[sl], p.index_close[sl],
                 p.tradable[sl], p.qa)


@needs_data
@pytest.mark.parametrize("name", ["E3", "C", "A", "B"])
def test_signals_causal(name):
    from data.panel import for_strategy
    from strategies import registry as R
    cls = R.get(name)
    st = cls()
    p = for_strategy(cls)
    full = st.signals(p)
    for t in (len(p.dates) - 400, len(p.dates) - 150, len(p.dates) - 2):
        part = st.signals(_truncate(p, t))
        assert np.array_equal(full.entry[t], part.entry[t])
        assert np.allclose(full.stop_dist[t], part.stop_dist[t], equal_nan=True)
        if full.exit is not None:
            assert np.array_equal(full.exit[t], part.exit[t])
