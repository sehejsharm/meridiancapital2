"""Per-contract minute bars across days, for multi-day trades.

Each expiry file is read once into sparse arrays per (strike, right): traded
minutes only, float32. A trade asks for one contract's bars on one day and gets
dense 375-minute arrays (NaN where nothing traded), as in ``data.Chain``.
"""

from __future__ import annotations

import os
import pickle
from datetime import date

import numpy as np
import pandas as pd

from research import data as D

_STORE: dict = {}


def _build(sym: str, exp: date) -> dict:
    f = os.path.join(D.TM, "options", sym, f"{exp.isoformat()}.parquet")
    x = pd.read_parquet(f, columns=["timestamp", "open", "high", "low", "close", "strike", "option_type"])
    x["ts"] = D._naive_ist(x["timestamp"])
    x["m"] = D.minute_index(x["ts"])
    x = x[(x.m >= 0) & (x.m < D.N_MIN)].drop_duplicates(["ts", "strike", "option_type"], keep="last")
    x["d"] = x["ts"].dt.date.map(date.toordinal).astype(np.int32)
    x = x.sort_values(["strike", "option_type", "d", "m"])
    out = {}
    for (k, r), g in x.groupby(["strike", "option_type"], sort=False):
        out[(int(k), r)] = (g["d"].to_numpy(np.int32), g["m"].to_numpy(np.int16),
                            g[["open", "high", "low", "close"]].to_numpy(np.float32))
    return out


def load_all(sym: str, exps: list[date]) -> None:
    path = os.path.join(D.DATA, "cache", f"store_{sym}.pkl")
    if os.path.exists(path):
        with open(path, "rb") as fh:
            saved = pickle.load(fh)
    else:
        saved = {}
    changed = False
    for e in exps:
        if (sym, e) not in saved:
            saved[(sym, e)] = _build(sym, e)
            changed = True
    if changed:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            pickle.dump(saved, fh, protocol=pickle.HIGHEST_PROTOCOL)
    _STORE.update(saved)


def bars(sym: str, exp: date, k: int, right: str, d: date) -> dict | None:
    st = _STORE.get((sym, exp))
    if st is None:
        st = _build(sym, exp)
        _STORE[(sym, exp)] = st
    rec = st.get((k, right))
    if rec is None:
        return None
    dd, mm, v = rec
    o = d.toordinal()
    a, b = np.searchsorted(dd, o, "left"), np.searchsorted(dd, o, "right")
    if a == b:
        return None
    out = {}
    for j, key in enumerate("ohlc"):
        arr = np.full(D.N_MIN, np.nan)
        arr[mm[a:b]] = v[a:b, j]
        out[key] = arr
    return out
