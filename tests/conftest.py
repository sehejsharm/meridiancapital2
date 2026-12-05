import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _have_cache() -> bool:
    return os.path.exists(os.path.join(ROOT, "data", "cache", "yf", "IDX_NSEI.parquet"))


needs_data = pytest.mark.skipif(not _have_cache(), reason="price cache missing: run `python -m data.downloader`")
