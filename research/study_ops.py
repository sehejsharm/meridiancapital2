"""Round 19b: the drawdown halt and order timing, on the program's own code.

    MERIDIAN_DATA=<joined 2005-2026 root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_ops [features.pkl]

Trishul as deployed at Rs 50,000 (parked gold cash earning 4.5%, as in study_levers):
* the drawdown halt (no new buys while equity < peak x (1 - x)) at 15-35% and off;
* fills at the next open (the program), at the deciding session's close, at the next session's close;
* Trishul RB: the breadth regime checked only at each tranche's rebalance (programs/trishul_rb.py).
"""
from __future__ import annotations

import os
import sys
from multiprocessing import Pool

import pandas as pd

from research import equity as E
from research import replay_trishul as R
from research import study_levers as L
from research import study_boost as B

VARS = {
    "no halt (base)": {},
    "halt at 15%": dict(dd_halt=0.15),
    "halt at 20%": dict(dd_halt=0.20),
    "halt at 25%": dict(dd_halt=0.25),
    "halt at 30% (program)": dict(dd_halt=0.30),
    "halt at 35%": dict(dd_halt=0.35),
    "fill at the deciding close": dict(fill="close_same"),
    "fill at the next close": dict(fill="close_next"),
    "Trishul RB (breadth at rebalance only)": dict(regime_daily=False),
}


def job(name):
    P = R.load_program()
    P.GOLD_IDLE_TO_LIQUID = False
    kw = dict(VARS[name])
    P.REGIME_DAILY = kw.pop("regime_daily", True)
    cap = 50_000
    books = [P.new_book(f"T{i + 1}", "mom", cap * P.MOM_WEIGHT / 3, o) for i, o in enumerate(P.TRANCHE_OFFSETS)] + \
            [P.new_book("G", "gold", cap * P.GOLD_WEIGHT)]
    e, tr = R.replay(P, L.F, L.START, L.END, books=books, brk_mom=P.brokerage, brk_gold=P.brokerage,
                     reserve=P.BROKERAGE_RS * 1.2, use_cap=True, mix=True, gold_cash_yield=0.045, **kw)
    return name, e, tr


def main():
    assert E.SPLIT_CONFIRM
    L.F = L.features(sys.argv[1] if len(sys.argv) > 1 else None)
    with Pool(4) as pool:
        res = pool.map(job, list(VARS), chunksize=1)
    rows = []
    for name, e, tr in res:
        dd = e / e.cummax() - 1
        row = {"variant": name, "cagr": round(L.cagr(e), 2), "maxdd": round(100 * dd.min(), 2), "sells": len(tr)}
        for h, (a, b) in B.HALVES.items():
            row[f"{h}_cagr"] = round(L.cagr(e.loc[a:b]), 2)
        x = VARS[name].get("dd_halt")
        if x:
            hit = dd[dd < -x]
            row["first_halt"] = hit.index[0].date().isoformat() if len(hit) else ""
        rows.append(row)
    out = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(out.to_string(index=False))
    out.to_csv(os.path.join(E.D.DATA, "cache", "study_ops.csv"), index=False)


if __name__ == "__main__":
    main()
