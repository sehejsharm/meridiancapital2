"""Round 10 data: per-symbol 1-minute files from the Upstox candle dump on
Hugging Face (``xxparthparekhxx/indian-stock-market-minute-data``, MIT; 3,182
NSE stocks/ETFs, Jan 2022 - Nov 2026, with volume).

    # 1. download (about 14 GB) into $MERIDIAN_DATA/hf/upstox_equity/
    #    day/train-00000.parquet, minute/train-0000[0-9].parquet
    # 2. python -m research.fetch_equity_minute
    #    -> $MERIDIAN_DATA/equity_minute/<SYMBOL>.parquet for the chosen universe

Universe, chosen on 2021 daily data only (before the minute data starts, so no
look-ahead): the 30 EQ stocks with the highest median daily traded value, the
30 with the widest median daily range among the 100 most traded, and the
NIFTYBEES and BANKBEES ETFs (55 symbols). The source has survivorship bias
(stocks delisted before Jan 2026 are absent); for these large, liquid names in
2022-26 that matters little.
"""
from __future__ import annotations

import os

import duckdb
import pandas as pd

from research.data import DATA

SRC = os.path.join(DATA, "hf", "upstox_equity")
OUT = os.path.join(DATA, "equity_minute")


def universe() -> list[str]:
    d = pd.read_parquet(os.path.join(SRC, "day", "train-00000.parquet"))
    d["date"] = d.timestamp.dt.tz_convert("Asia/Kolkata").dt.normalize()
    x = d[(d.date.dt.year == 2021)].copy()
    x["tv"], x["rng"] = x.close * x.volume, (x.high - x.low) / x.close
    g = x.groupby("symbol").agg(tv=("tv", "median"), rng=("rng", "median"), n=("tv", "size"))
    sy = pd.read_csv(os.path.join(SRC, "symbols.csv")).set_index("symbol") if os.path.exists(
        os.path.join(SRC, "symbols.csv")) else None
    if sy is not None:
        g = g.join(sy[["type"]])
        g = g[g.type == "EQ"]
    g = g[(g.n >= 200) & ~g.index.str.contains("BEES")].sort_values("tv", ascending=False)
    liq, top100 = list(g.index[:30]), g.head(100)
    vol = list(top100.sort_values("rng", ascending=False).index[:30])
    return sorted(set(liq) | set(vol) | {"NIFTYBEES", "BANKBEES"})


def main():
    syms = universe()
    os.makedirs(OUT, exist_ok=True)
    con = duckdb.connect()
    shards = os.path.join(SRC, "minute", "*.parquet")
    for s in syms:
        con.sql(f"""copy (select timestamp, open, high, low, close, volume from '{shards}'
                    where symbol = '{s}' order by timestamp) to '{os.path.join(OUT, s + ".parquet")}' (format parquet)""")
        print("wrote", s)


if __name__ == "__main__":
    main()
