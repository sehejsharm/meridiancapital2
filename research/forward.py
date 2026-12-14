"""Round 15 forward check: the frozen round-15 rules on daily data after 2026-08-05, which no round has seen.

The bhavcopy file ends 2026-08-05. Yahoo daily bars (chart API) for every stock ranked in the top 320 by
traded value on that date, plus NIFTYBEES, GOLDBEES and LIQUIDBEES, are appended after it. Yahoo's prices
are split-adjusted to today's units, so each symbol's Yahoo series is rescaled to the bhavcopy's units by
the median close ratio over the overlap (June to 5 August 2026); volume is rescaled the other way. The
extended file is written under a separate data root, so the main data is untouched.

Limits: stocks that entered the top 320 only after August are missing (the strategy trades the top 200);
four months is a short window and says little on its own.
"""
from __future__ import annotations

import os
import sys
import time

import numpy as np
import pandas as pd

from research import hourly as H

SRC = "/home/user/meridian_data"
DST = "/home/user/meridian_fwd"
LAST = pd.Timestamp("2026-08-05")


def build():
    os.environ["MERIDIAN_DATA"] = SRC
    b = pd.read_parquet(f"{SRC}/hf/equity/bhav.parquet")
    from research import equity as E
    p = E.panel()
    t = len(p.dates) - 1
    syms = [s for s, r in zip(p.syms, p.rank[t]) if r <= 320]
    syms = sorted(set(syms) | {"NIFTYBEES", "GOLDBEES", "LIQUIDBEES"})
    print(len(syms), "symbols", flush=True)
    rows, bad = [], []
    p1 = int(pd.Timestamp("2026-06-01").timestamp())
    for i, s in enumerate(syms):
        y = None
        for name in (H.RENAME.get(s, s), s):
            try:
                y = H._chart(name.replace("&", "%26"), "1d", f"period1={p1}&period2={int(time.time())}")
            except Exception:  # noqa: BLE001
                y = None
            if y is not None and len(y):
                break
        if y is None or not len(y):
            bad.append(s)
            continue
        y["d"] = y.ts.dt.normalize()
        y = y.groupby("d").last()
        old = b[(b.Symbol == s) & (b.TradeDate >= pd.Timestamp("2026-06-01"))].set_index("TradeDate").Close
        ov = old.index.intersection(y.index)
        if len(ov) < 5:
            bad.append(s)
            continue
        k = float(np.median(old.loc[ov].values / y.c.loc[ov].values))
        new = y[y.index > LAST]
        new = new[new.index < pd.Timestamp.now().normalize()]   # drop a partial bar for today
        rows.append(pd.DataFrame({"Symbol": s, "TradeDate": new.index, "Open": new.o * k, "High": new.h * k,
                                  "Low": new.l * k, "Close": new.c * k,
                                  "Volume": (new.v.fillna(0) / k).round().astype("int64")}))
        if abs(np.log(k)) > 0.05:
            print(f"  {s}: rescaled by {k:.3f} (split or bonus after the bhavcopy)", flush=True)
        if i % 50 == 0:
            print(i, s, flush=True)
    ext = pd.concat([b] + rows, ignore_index=True)
    ext["Symbol"] = ext.Symbol.astype(b.Symbol.dtype)
    os.makedirs(f"{DST}/hf/equity", exist_ok=True)
    ext.to_parquet(f"{DST}/hf/equity/bhav.parquet", index=False)
    print("missing:", bad)
    print("appended rows:", sum(len(r) for r in rows), "last date:", ext.TradeDate.max())


def evaluate():
    # must run in a fresh process with MERIDIAN_DATA=DST so the cached panel is the extended one
    from research import mom2 as M
    from research import mom3 as R
    assert os.environ.get("MERIDIAN_DATA") == DST
    d = M.D()
    end = str(d["dates"][-1].date())
    a = "2026-08-06"
    nb = d["syms"].index("NIFTYBEES")
    i0, i1 = np.searchsorted(d["dates"], pd.Timestamp(a)), len(d["dates"]) - 1
    print(f"forward window {a} .. {end} ({i1 - i0 + 1} trading days); NIFTYBEES "
          f"{100 * (d['C'][i1, nb] / d['C'][i0 - 1, nb] - 1):+.1f}%, GOLDBEES "
          f"{100 * (d['C'][i1, d['syms'].index('GOLDBEES')] / d['C'][i0 - 1, d['syms'].index('GOLDBEES')] - 1):+.1f}%")
    rows = []
    for name, cfg in (("reference (round 13)", R.REF), ("round 15", R.R15)):
        # (1) continuous from 2018, forward slice: what an account already running would have seen
        for n in (1, 3):
            e, _ = R.tranches(cfg, n, M.START, end, 0.0 if n > 1 else None)
            f = e[e.index >= pd.Timestamp(a)]
            base = e[e.index < pd.Timestamp(a)].iloc[-1]
            dd = (f / np.maximum.accumulate(np.r_[base, f.values])[1:] - 1).min()
            rows.append(dict(strategy=name, tranches=n, start="running since 2018",
                             ret=round(100 * (f.iloc[-1] / base - 1), 1), maxdd=round(100 * dd, 1)))
        # (2) fresh start on the first forward day, average over rebalance offsets
        rs, ds = [], []
        for o in R.OFFS:
            e, _ = M.sim(dict(cfg, reb_off=o), a, end)
            rs.append(e.iloc[-1] / M.CAP - 1)
            ds.append((e / e.cummax() - 1).min())
        rows.append(dict(strategy=name, tranches=1, start="fresh 6 Aug, mean of 5 rebalance days",
                         ret=round(100 * np.mean(rs), 1), maxdd=round(100 * np.mean(ds), 1)))
    print(pd.DataFrame(rows).to_string(index=False))
    # current holdings of the round-15 book (1st-of-month rebalance), for the record
    M.sim(R.R15, M.START, end)


if __name__ == "__main__":
    {"build": build, "eval": evaluate}[sys.argv[1]]()
