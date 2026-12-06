"""NSE cash-market (CM) daily bhavcopy downloader, 2018-2025 (never 2026+: lockbox) -> one parquet per year.

Sources (NSE public archives):
  * up to 5 Jul 2024: archives.nseindia.com/content/historical/EQUITIES/<YYYY>/<MON>/cm<DD><MON><YYYY>bhav.csv.zip
  * from 8 Jul 2024:  nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_<YYYYMMDD>_F_0000.csv.zip (UDiFF)
Kept: series EQ and BE. Columns: date, symbol, series, open, high, low, close, prevclose (exchange-adjusted for
corporate actions), volume, value (Rs).
Usage: python -m data.cm_bhavcopy --start 2018-01-01 --end 2025-12-31 --out data/cache/cm
"""
from __future__ import annotations

import argparse
import io
import os
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests

SWITCH = pd.Timestamp("2024-07-08")
LOCKBOX = pd.Timestamp("2026-01-01")
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://www.nseindia.com/"}
COLS = ["date", "symbol", "series", "open", "high", "low", "close", "prevclose", "volume", "value"]


def url(d: pd.Timestamp) -> str:
    if d >= SWITCH:
        return f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    mon = d.strftime("%b").upper()
    return f"https://archives.nseindia.com/content/historical/EQUITIES/{d:%Y}/{mon}/cm{d:%d}{mon}{d:%Y}bhav.csv.zip"


def normalise(df: pd.DataFrame, d: pd.Timestamp) -> pd.DataFrame:
    df.columns = [c.strip() for c in df.columns]
    if "TckrSymb" in df:
        out = pd.DataFrame({"symbol": df.TckrSymb, "series": df.SctySrs, "open": df.OpnPric, "high": df.HghPric,
                            "low": df.LwPric, "close": df.ClsPric, "prevclose": df.PrvsClsgPric,
                            "volume": df.TtlTradgVol, "value": df.TtlTrfVal})
    else:
        out = pd.DataFrame({"symbol": df.SYMBOL.str.strip(), "series": df.SERIES.str.strip(), "open": df.OPEN,
                            "high": df.HIGH, "low": df.LOW, "close": df.CLOSE, "prevclose": df.PREVCLOSE,
                            "volume": df.TOTTRDQTY, "value": df.TOTTRDVAL})
    out["date"] = d
    return out.loc[out.series.isin(["EQ", "BE"]), COLS]


def fetch(d: pd.Timestamp, s: requests.Session, tries: int = 4) -> pd.DataFrame | None:
    assert d < LOCKBOX
    for k in range(tries):
        try:
            r = s.get(url(d), headers=HDR, timeout=40)
            if r.status_code == 404:
                return None
            if r.status_code == 200 and r.content[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(r.content))
                return normalise(pd.read_csv(z.open(z.namelist()[0])), d)
        except Exception:  # noqa: BLE001 - network hiccup: retry
            pass
        time.sleep(1.5 * (k + 1))
    raise RuntimeError(f"failed {d.date()}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2018-01-01")
    ap.add_argument("--end", default="2025-12-31")
    ap.add_argument("--open-lockbox", action="store_true", help="final lockbox test only: allow 2026 dates")
    ap.add_argument("--out", default="data/cache/cm")
    a = ap.parse_args()
    global LOCKBOX
    if a.open_lockbox:
        LOCKBOX = pd.Timestamp("2026-12-01")
    end = min(pd.Timestamp(a.end), LOCKBOX - pd.Timedelta(days=1))
    os.makedirs(a.out, exist_ok=True)
    days = pd.bdate_range(a.start, end)
    for yr in sorted(set(days.year)):
        path = os.path.join(a.out, f"cm_{yr}.parquet")
        if os.path.exists(path):
            print("have", path, flush=True)
            continue
        dd = [d for d in days if d.year == yr]
        s = requests.Session()
        with ThreadPoolExecutor(6) as ex:
            frames = [f for f in ex.map(lambda d: fetch(d, s), dd) if f is not None]
        df = pd.concat(frames, ignore_index=True)
        df.to_parquet(path, index=False)
        print(yr, "sessions", df.date.nunique(), "rows", len(df), flush=True)


if __name__ == "__main__":
    main()
