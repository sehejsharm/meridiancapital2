"""NSE F&O daily bhavcopy downloader (2019 onward) -> one normalised parquet.

Sources (NSE public archives):
  * up to 5 Jul 2024: archives.nseindia.com/content/historical/DERIVATIVES/<YYYY>/<MON>/fo<DD><MON><YYYY>bhav.csv.zip
  * from 8 Jul 2024:  nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_<YYYYMMDD>_F_0000.csv.zip (UDiFF)

Kept: index futures, stock futures, and index options on OPT_SYMBOLS (stock options are dropped: thin and wide).
Columns: date, instr (FUTIDX/FUTSTK/OPTIDX), symbol, expiry, strike, opt (CE/PE/XX), open, high, low, close,
settle, contracts, oi, underlying (UDiFF only), lot (UDiFF only).

Usage:  python -m data.fo_bhavcopy --start 2019-01-01 --end 2026-11-30 --out data/cache/fo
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

OPT_SYMBOLS = {"NIFTY", "BANKNIFTY"}
SWITCH = pd.Timestamp("2024-07-08")
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://www.nseindia.com/"}
COLS = ["date", "instr", "symbol", "expiry", "strike", "opt", "open", "high", "low", "close", "settle",
        "contracts", "oi", "underlying", "lot"]


def url(d: pd.Timestamp) -> str:
    if d >= SWITCH:
        return f"https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    mon = d.strftime("%b").upper()
    return f"https://archives.nseindia.com/content/historical/DERIVATIVES/{d:%Y}/{mon}/fo{d:%d}{mon}{d:%Y}bhav.csv.zip"


def normalise(df: pd.DataFrame, d: pd.Timestamp) -> pd.DataFrame:
    if "FinInstrmTp" in df:
        m = {"IDF": "FUTIDX", "STF": "FUTSTK", "IDO": "OPTIDX", "STO": "OPTSTK"}
        out = pd.DataFrame({
            "instr": df.FinInstrmTp.map(m), "symbol": df.TckrSymb, "expiry": pd.to_datetime(df.XpryDt),
            "strike": df.StrkPric.fillna(0.0), "opt": df.OptnTp.fillna("XX"), "open": df.OpnPric, "high": df.HghPric,
            "low": df.LwPric, "close": df.ClsPric, "settle": df.SttlmPric, "contracts": df.TtlTradgVol,
            "oi": df.OpnIntrst, "underlying": df.UndrlygPric, "lot": df.NewBrdLotQty})
    else:
        out = pd.DataFrame({
            "instr": df.INSTRUMENT.str.strip(), "symbol": df.SYMBOL.str.strip(),
            "expiry": pd.to_datetime(df.EXPIRY_DT, format="%d-%b-%Y"), "strike": df.STRIKE_PR,
            "opt": df.OPTION_TYP.str.strip(), "open": df.OPEN, "high": df.HIGH, "low": df.LOW, "close": df.CLOSE,
            "settle": df.SETTLE_PR, "contracts": df.CONTRACTS, "oi": df.OPEN_INT, "underlying": float("nan"),
            "lot": float("nan")})
    out["date"] = d
    keep = out.instr.isin(["FUTIDX", "FUTSTK"]) | ((out.instr == "OPTIDX") & out.symbol.isin(OPT_SYMBOLS))
    return out.loc[keep, COLS]


def fetch(d: pd.Timestamp, s: requests.Session, tries: int = 4) -> pd.DataFrame | None:
    for k in range(tries):
        try:
            r = s.get(url(d), headers=HDR, timeout=40)
            if r.status_code == 404:
                return None                                   # holiday / no session
            if r.status_code == 200 and r.content[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(r.content))
                return normalise(pd.read_csv(z.open(z.namelist()[0])), d)
        except Exception:  # noqa: BLE001 - network hiccup: retry
            pass
        time.sleep(1.5 * (k + 1))
    raise RuntimeError(f"failed {d.date()}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2019-01-01")
    ap.add_argument("--end", default=pd.Timestamp.today().strftime("%Y-%m-%d"))
    ap.add_argument("--out", default="data/cache/fo")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    days = pd.bdate_range(a.start, a.end)
    for yr in sorted(set(days.year)):
        path = os.path.join(a.out, f"fo_{yr}.parquet")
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
