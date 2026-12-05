import numpy as np
import pandas as pd
import pytest

from config.contracts import UNDERLYINGS
from data import synthetic as SY


def test_fx_spike_removed():
    idx = pd.bdate_range("2012-01-02", periods=10)
    fx = pd.Series([49.0, 49.1, 49.2, 52.5, 49.3, 49.4, 49.5, 49.6, 49.7, 49.8], index=idx)
    clean, n = SY.clean_fx(fx)
    assert n == 1 and clean.iloc[3] == pytest.approx(49.2)


def test_close_only_bars_get_neutral_range_and_bad_bars_dropped():
    idx = pd.bdate_range("2020-01-01", periods=4)
    df = pd.DataFrame({"open": [10, 11, 12, -1], "high": [10.5, 11.5, 12, 1], "low": [9.5, 10.5, 12, -2],
                       "close": [10, 11, 12, 1]}, index=idx, dtype=float)
    d, st = SY.clean_ohlc(df)
    assert st["dropped_nonpositive"] == 1
    assert st["close_only_bars"] == 1
    row = d.iloc[2]
    assert row["open"] == 11 and row["low"] == 11 and row["high"] == 12


def test_roll_gap_stripped_and_back_adjusted():
    idx = pd.bdate_range("2021-01-04", periods=120)
    close = np.full(120, 60.0)
    df = pd.DataFrame({"open": close, "high": close + 0.5, "low": close - 0.5, "close": close}, index=idx)
    # plant a 5% roll gap on 20 Apr (inside the crude roll window 17-26)
    k = idx.get_loc(pd.Timestamp("2021-04-20"))
    df.iloc[k:] *= 1.05
    fx = pd.Series(75.0, index=idx)
    out, st = SY.build_underlying(df, fx, UNDERLYINGS["CRUDE"], carry_drift_annual=0.0)
    assert st["roll_gaps_removed"] == 1
    # adjusted series is continuous across the roll; raw keeps the real level
    assert out["close"].iloc[k - 1] == pytest.approx(out["open"].iloc[k], rel=1e-9)
    assert out["raw_close"].iloc[-1] == pytest.approx(60 * 1.05 * 75)
    assert out["scale"].iloc[0] == pytest.approx(1 / 1.05)


def test_gold_units_and_duty():
    idx = pd.bdate_range("2025-01-02", periods=5)
    df = pd.DataFrame({"open": 2000.0, "high": 2010.0, "low": 1990.0, "close": 2000.0}, index=idx)
    fx = pd.Series(85.0, index=idx)
    out, _ = SY.build_underlying(df, fx, UNDERLYINGS["GOLD"], roll_adjust=False, carry_drift_annual=0.0)
    expected = 2000 / 31.1034768 * 85 * 1.06          # USD/oz -> INR/g incl. 6% duty (2025)
    assert out["raw_close"].iloc[-1] == pytest.approx(expected)
