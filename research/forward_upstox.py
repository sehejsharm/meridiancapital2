"""Forward extension of the bhavcopy from the Upstox daily dump (instead of Yahoo, as in forward.py).

    python -m research.forward_upstox            # writes /home/user/meridian_fwd/hf/equity/bhav.parquet

The bhavcopy master ends 2026-08-05. The Upstox daily candles in the Hugging Face dump
``xxparthparekhxx/indian-stock-market-minute-data`` (``day/train-00000.parquet``, stamped 00:00 IST,
split/bonus-adjusted to the dump's last update) run to 2026-11-13. Same method as forward.py: for every
stock ranked in the top 320 by traded value on 2026-08-05, plus NIFTYBEES, GOLDBEES and LIQUIDBEES, the
Upstox series is rescaled to the bhavcopy's units by the median close ratio over the overlap (June to
5 August 2026), volume the other way, and the rows after 5 August are appended.

Limits: as forward.py (stocks entering the top 320 after August are missing; the strategy trades the top
200); the window ends 13 November, four weeks short of forward.py's 11 December.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

SRC = "/home/user/meridian_data"
DST = "/home/user/meridian_fwd"
UPSTOX_DAY = os.environ.get("UPSTOX_DAY", "/tmp/claude-0/s/176935436120/scratchpad/hfdata/day.parquet")
LAST = pd.Timestamp("2026-08-05")
RENAME = {"ZOMATO": "ETERNAL", "TATAMOTORS": "TMPV", "LTIM": "LTIMINDTREE"}   # bhavcopy name -> later name


def build():
    os.environ["MERIDIAN_DATA"] = SRC
    from research import equity as E
    b = pd.read_parquet(f"{SRC}/hf/equity/bhav.parquet")
    p = E.panel()
    t = len(p.dates) - 1
    syms = sorted({s for s, r in zip(p.syms, p.rank[t]) if r <= 320} | {"NIFTYBEES", "GOLDBEES", "LIQUIDBEES"})
    u = pd.read_parquet(UPSTOX_DAY)
    u["d"] = u.timestamp.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None).dt.normalize()
    u = u[u.d >= pd.Timestamp("2026-06-01")]
    g = {s: x.set_index("d").sort_index() for s, x in u.groupby("symbol")}
    rows, bad = [], []
    for s in syms:
        y = g.get(s)
        if y is None and s in RENAME:
            y = g.get(RENAME[s])
        if y is None:
            bad.append(s)
            continue
        old = b[(b.Symbol == s) & (b.TradeDate >= pd.Timestamp("2026-06-01"))].set_index("TradeDate").Close
        ov = old.index.intersection(y.index)
        if len(ov) < 5:
            bad.append(s)
            continue
        k = float(np.median(old.loc[ov].values / y.close.loc[ov].values))
        new = y[y.index > LAST]
        rows.append(pd.DataFrame({"Symbol": s, "TradeDate": new.index, "Open": new.open * k, "High": new.high * k,
                                  "Low": new.low * k, "Close": new.close * k,
                                  "Volume": (new.volume.fillna(0) / k).round().astype("int64")}))
        if abs(np.log(k)) > 0.05:
            print(f"  {s}: rescaled by {k:.3f} (split or bonus after the bhavcopy)")
    ext = pd.concat([b] + rows, ignore_index=True)
    ext["Symbol"] = ext.Symbol.astype(b.Symbol.dtype)
    ext["TradeDate"] = pd.to_datetime(ext.TradeDate).astype(b.TradeDate.dtype)
    os.makedirs(f"{DST}/hf/equity", exist_ok=True)
    ext.to_parquet(f"{DST}/hf/equity/bhav.parquet", index=False)
    print(len(syms), "symbols; missing:", bad)
    print("appended rows:", sum(len(r) for r in rows), "last date:", ext.TradeDate.max())


if __name__ == "__main__":
    build()
