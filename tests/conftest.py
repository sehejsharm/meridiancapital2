import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_bars(n=900, start="2019-01-01", seed=1, price=4000.0, drift=0.0004, vol=0.01):
    """Random-walk OHLC in the engine's bar format (INR per base unit)."""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    r = drift + vol * rng.standard_normal(n)
    close = price * np.exp(np.cumsum(r))
    open_ = np.r_[close[0], close[:-1]] * np.exp(0.002 * rng.standard_normal(n))
    hi = np.maximum(open_, close) * (1 + np.abs(0.004 * rng.standard_normal(n)))
    lo = np.minimum(open_, close) * (1 - np.abs(0.004 * rng.standard_normal(n)))
    return pd.DataFrame({"open": open_, "high": hi, "low": lo, "close": close, "raw_close": close,
                         "scale": 1.0, "close_only": False}, index=idx)


@pytest.fixture
def gold_bars():
    return make_bars()
