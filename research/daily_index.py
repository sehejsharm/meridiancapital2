"""Long-history daily index candles (for daily signals before 2021).

Source: Hugging Face ``average-developer/stocks-{SYM}-1D-candles``, delta-encoded
JSON per year (time ms, then open/high/low/close x100, volume). Checked against
the one-minute index series (TradeMarkk) on every overlapping session.
"""
from __future__ import annotations
import glob, gzip, json, os
from datetime import datetime, timedelta, timezone
import numpy as np
import pandas as pd
from research import data as D

IST = timezone(timedelta(hours=5, minutes=30))

def load(sym: str) -> pd.DataFrame:
    rows = []
    for f in sorted(glob.glob(os.path.join(D.DATA, "hf", "avgdev", sym, "*.json.gzip"))):
        try:
            t = json.loads(gzip.decompress(open(f, "rb").read()))
        except Exception:
            continue
        ts = np.cumsum(np.array(t[0], dtype=np.int64))
        cols = [np.cumsum(np.array(t[k], dtype=np.int64)) / 100.0 for k in (1, 2, 3, 4)]
        for i in range(len(ts)):
            d = datetime.fromtimestamp(ts[i] / 1000, IST).date()
            rows.append((d, cols[0][i], cols[1][i], cols[2][i], cols[3][i]))
    df = pd.DataFrame(rows, columns=["d", "open", "high", "low", "close"]).drop_duplicates("d").sort_values("d")
    return df.set_index("d")
