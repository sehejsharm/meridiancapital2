"""Cross-sectional ranking helper."""
from __future__ import annotations

import numpy as np
import pandas as pd


def cross_rank(score: np.ndarray) -> np.ndarray:
    """Rank each row descending (1 = best); NaN scores get +inf.  Ties broken by column order."""
    r = pd.DataFrame(score).rank(axis=1, ascending=False, method="first").to_numpy()
    return np.where(np.isfinite(r), r, np.inf)
