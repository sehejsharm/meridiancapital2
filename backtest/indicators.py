"""Causal technical indicators on (T x N) arrays.

Every value at row t uses only rows <= t (closes known at the end of day t).
NaN marks "not enough history" or "did not trade".
"""
from __future__ import annotations

import numpy as np
import pandas as pd


FFILL_LIMIT = 20


def _df(x: np.ndarray) -> pd.DataFrame:
    """Prices with short gaps (no bar that day) carried forward for indicator maths only.

    Without this, one missing bar would blank a 200-day average for 200 days.
    Carrying the last close forward is causal; the engine never fills an order
    on a day without a real bar.
    """
    return pd.DataFrame(x).ffill(limit=FFILL_LIMIT)


def sma(x: np.ndarray, n: int) -> np.ndarray:
    return _df(x).rolling(n, min_periods=n).mean().to_numpy()


def ema(x: np.ndarray, n: int) -> np.ndarray:
    return _df(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def rolling_max(x: np.ndarray, n: int) -> np.ndarray:
    return _df(x).rolling(n, min_periods=n).max().to_numpy()


def rolling_min(x: np.ndarray, n: int) -> np.ndarray:
    return _df(x).rolling(n, min_periods=n).min().to_numpy()


def shift(x: np.ndarray, k: int = 1) -> np.ndarray:
    out = np.full_like(x, np.nan, dtype=float)
    if k > 0:
        out[k:] = x[:-k]
    elif k < 0:
        out[:k] = x[-k:]
    else:
        out[:] = x
    return out


def true_range(H: np.ndarray, L: np.ndarray, C: np.ndarray) -> np.ndarray:
    pc = pd.DataFrame(C).ffill().shift(1).to_numpy()
    return np.fmax(H - L, np.fmax(np.abs(H - pc), np.abs(L - pc)))   # NaN on days without a bar


def atr(H: np.ndarray, L: np.ndarray, C: np.ndarray, n: int = 14) -> np.ndarray:
    """Wilder's average true range (days without a bar are skipped, last value carried)."""
    tr = pd.DataFrame(true_range(H, L, C))
    return tr.ewm(alpha=1.0 / n, adjust=False, min_periods=n, ignore_na=True).mean().ffill(limit=FFILL_LIMIT).to_numpy()


def rsi(C: np.ndarray, n: int = 14) -> np.ndarray:
    """Wilder's RSI."""
    d = _df(C).diff()
    up = d.clip(lower=0).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    out = np.array((100 - 100 / (1 + rs)).to_numpy(), dtype=float)
    out[(dn.to_numpy() == 0) & (up.to_numpy() > 0)] = 100.0
    return out


def roc(C: np.ndarray, n: int, skip: int = 0) -> np.ndarray:
    """Return from t-n to t-skip (on gap-filled closes)."""
    Cf = _df(C).to_numpy()
    return shift(Cf, skip) / shift(Cf, n) - 1 if skip else Cf / shift(Cf, n) - 1


def series(x: np.ndarray) -> np.ndarray:
    """Helper: make a 1-D series a (T x 1) column for broadcasting."""
    return np.asarray(x, float).reshape(-1, 1)
