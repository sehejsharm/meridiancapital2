"""Trishul vs Trishul RB as deployed (program replay), at three account sizes, plus monthly growth curves.

    MERIDIAN_DATA=<joined 2005-2026 root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.compare_rb [features.pkl]

Both programs' own code on the NSE bhavcopy, Feb 2006 to Nov 2026, all charges, parked gold cash earning 4.5%.
Trishul RB = REGIME_DAILY False and tranches on trading days 1, 6, 11, 16 (programs/trishul_rb.py).
Writes cache/compare_rb.csv (summary) and cache/compare_rb_growth.csv (month-end values from Rs 50,000).
"""
from __future__ import annotations

import os
import sys
from multiprocessing import Pool

import pandas as pd

from research import equity as E
from research import replay_trishul as R
from research import study_levers as L

PROGRAMS = {"Trishul": (True, (0, 7, 13)), "Trishul RB": (False, (0, 5, 10, 15))}
CAPS = (50_000, 200_000, 1_000_000)


def job(args):
    name, cap = args
    rd, offs = PROGRAMS[name]
    P = R.load_program()
    P.GOLD_IDLE_TO_LIQUID, P.REGIME_DAILY, P.TRANCHE_OFFSETS = False, rd, offs
    books = [P.new_book(f"T{i + 1}", "mom", cap * P.MOM_WEIGHT / len(offs), o) for i, o in enumerate(offs)] + \
            [P.new_book("G", "gold", cap * P.GOLD_WEIGHT)]
    e, tr = R.replay(P, L.F, L.START, L.END, books=books, brk_mom=P.brokerage, brk_gold=P.brokerage,
                     reserve=P.BROKERAGE_RS * 1.2, use_cap=True, mix=True, gold_cash_yield=0.045)
    return name, cap, e, len(tr)


def main():
    assert E.SPLIT_CONFIRM
    L.F = L.features(sys.argv[1] if len(sys.argv) > 1 else None)
    with Pool(4) as pool:
        res = pool.map(job, [(n, c) for c in CAPS for n in PROGRAMS], chunksize=1)
    rows, growth = [], []
    for name, cap, e, sells in res:
        rows.append({"program": name, "account": cap, "cagr": round(L.cagr(e), 2),
                     "maxdd": round(100 * (e / e.cummax() - 1).min(), 2), "cagr_2006_2018": round(L.cagr(e.loc[:"2018-06-30"]), 2),
                     "cagr_2018_2026": round(L.cagr(e.loc["2018-07-01":]), 2), "sells": sells})
        if cap == CAPS[0]:
            for d, v in e.resample("ME").last().items():
                growth.append({"month": d.strftime("%Y-%m"), "program": name, "value": round(float(v))})
    out = os.path.join(E.D.DATA, "cache")
    s = pd.DataFrame(rows)
    print(s.to_string(index=False))
    s.to_csv(f"{out}/compare_rb.csv", index=False)
    pd.DataFrame(growth).to_csv(f"{out}/compare_rb_growth.csv", index=False)


if __name__ == "__main__":
    main()
