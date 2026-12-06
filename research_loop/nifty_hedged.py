"""NIFTY weekly hedged short strangle (iron condor with wings) on Rs 50,000, whole lots only.

Protocol: every setting is scored on 2019-2022 with the Rs 50k simulation; the pick (design PF > 1.3, at least 80% of
expiries affordable, best design CAGR) is run ONCE on 2023-01-01 .. 2026-11-30. Same engine, costs and slippage as
research_loop/fo_options.py (entry/exit at NSE closing prices, cash settlement, close-only stop).

Sizing: lots = floor(0.8 x equity / (wing width x lot size)); 0 lots -> expiry skipped. Max loss of one lot is roughly
the wing width x lot size, so 0.8 of equity is the realistic ceiling a broker would allow.

Run: PYTHONPATH=. python -m research_loop.nifty_hedged
"""
from __future__ import annotations

import itertools
import json
import os
import pickle

import numpy as np
import pandas as pd

from research_loop.fo_options import run
from research_loop.fo_study import spot

OUT = "reports/nifty_hedged"
CAP, UTIL = 50_000, 0.8
DESIGN, HOLD = ("2019-01-01", "2022-12-31"), ("2023-01-01", "2026-11-30")


def sim(tr: pd.DataFrame, cap: float = CAP, util: float = UTIL, max_lots: int | None = None) -> tuple[pd.DataFrame, dict]:
    eq, rows = cap, []
    for r in tr.itertuples():
        mpl = r.margin * r.lot
        n = int(util * eq // mpl) if mpl > 0 and eq > 0 else 0
        if max_lots is not None:
            n = min(n, max_lots)
        pnl = n * r.pnl * r.lot
        eq += pnl
        rows.append({"entry": r.entry, "expiry": r.expiry, "exit": r.exit, "reason": r.reason, "spot": r.spot,
                     "kc": r.kc, "kp": r.kp, "lot": r.lot, "lots": n, "margin_per_lot": mpl, "credit_rs": r.credit * r.lot * n,
                     "pnl_rs": pnl, "equity": eq, "ret_on_margin": r.ret, "move": r.move})
    d = pd.DataFrame(rows)
    if d.empty:
        return d, {}
    t = d[d.lots > 0]
    yrs = max((d.expiry.iloc[-1] - d.entry.iloc[0]).days / 365.25, 0.25)
    curve = pd.concat([pd.Series([cap]), d.equity])
    dd = float((curve / curve.cummax() - 1).min())
    win, loss = t.pnl_rs[t.pnl_rs > 0].sum(), -t.pnl_rs[t.pnl_rs < 0].sum()
    end = float(d.equity.iloc[-1])
    yearly = {}
    for y, g in d.groupby(d.expiry.dt.year):
        start = g.equity.iloc[0] - g.pnl_rs.iloc[0]
        yearly[str(y)] = {"pnl_rs": float(g.pnl_rs.sum()), "ret": float(g.equity.iloc[-1] / start - 1) if start > 0 else -1.0,
                          "trades": int((g.lots > 0).sum())}
    return d, {"start": cap, "end": end, "cagr": (end / cap) ** (1 / yrs) - 1 if end > 0 else -1.0, "max_dd": dd,
               "pf": float(win / loss) if loss > 0 else float("inf"), "trades": int(len(t)), "skipped": int((d.lots == 0).sum()),
               "trades_per_year": len(t) / yrs, "win_rate": float((t.pnl_rs > 0).mean()) if len(t) else np.nan,
               "avg_pnl_rs": float(t.pnl_rs.mean()) if len(t) else np.nan,
               "worst_rs": float(t.pnl_rs.min()) if len(t) else np.nan, "best_rs": float(t.pnl_rs.max()) if len(t) else np.nan,
               "stops": int((t.reason == "stop").sum()), "yearly": yearly}


def main():
    os.makedirs(OUT, exist_ok=True)
    # local cache written by research_loop.fo_study in this repo (never downloaded)
    C = pickle.load(open("data/cache/chains_NIFTY.pkl", "rb"))
    S = spot("NIFTY")
    grid = []
    for n, m, w, stop in itertools.product([1, 2, 3, 5], [0.5, 1.0, 1.5], [1.0, 2.0, 3.0], [None, 1.0, 2.0]):
        tr = run(C, S, n, m, w, stop, start=DESIGN[0], end=DESIGN[1])
        if tr.empty:
            continue
        _, s = sim(tr)
        grid.append({"n": n, "m": m, "w": w, "stop": stop, **{k: v for k, v in s.items() if k != "yearly"},
                     "afford": s["trades"] / (s["trades"] + s["skipped"])})
    g = pd.DataFrame(grid)
    g.to_csv(f"{OUT}/design_grid.csv", index=False)
    ok = g[(g.pf > 1.3) & (g.afford >= 0.8)]
    best = (ok if len(ok) else g).sort_values("cagr", ascending=False).iloc[0]
    stop = None if pd.isna(best["stop"]) else float(best["stop"])
    kw = dict(n=int(best.n), m=float(best.m), w=float(best.w), stop=stop)
    print("design configs", len(g), "passing", len(ok), "pick", kw)

    res = {"params": kw, "passed_design_gate": bool(len(ok)), "n_configs": int(len(g)), "n_pass": int(len(ok)),
           "n_pass_80": int(((g.pf > 1.3) & (g.afford >= 0.8) & (g.cagr >= 0.8)).sum())}
    for name, (a, b), sm in (("design", DESIGN, 1.0), ("holdout", HOLD, 1.0), ("holdout_slip2x", HOLD, 2.0)):
        tr = run(C, S, start=a, end=b, slip_mult=sm, **kw)
        d, s = sim(tr)
        res[name] = s
        _, s1 = sim(tr, max_lots=1)
        res[name + "_1lot"] = s1
        if name == "holdout":
            d.to_csv(f"{OUT}/holdout_trades.csv", index=False)
            post = tr[tr.expiry >= "2024-11-20"]
            res["holdout_post_nov2024"] = sim(post)[1]
        if name == "design":
            d.to_csv(f"{OUT}/design_trades.csv", index=False)
    # robustness: neighbours of the pick on holdout (same family, one step either way), all run once
    nb = []
    for dw, dm in itertools.product([-1.0, 0.0, 1.0], [-0.5, 0.0, 0.5]):
        w2, m2 = kw["w"] + dw, kw["m"] + dm
        if w2 < 1 or m2 < 0.5:
            continue
        tr = run(C, S, kw["n"], m2, w2, kw["stop"], start=HOLD[0], end=HOLD[1])
        s = sim(tr)[1]
        nb.append({"m": m2, "w": w2, "cagr": s["cagr"], "pf": s["pf"], "max_dd": s["max_dd"], "end": s["end"]})
    res["neighbours_holdout"] = nb
    json.dump(res, open(f"{OUT}/results.json", "w"), indent=1, default=str)
    for k in ("design", "holdout", "holdout_slip2x", "holdout_1lot", "holdout_post_nov2024"):
        s = res[k]
        print(f"{k:22s} end Rs {s['end']:>10,.0f} CAGR {s['cagr']:7.1%} PF {s['pf']:.2f} DD {s['max_dd']:7.1%} trades {s['trades']} "
              f"skipped {s['skipped']} win {s['win_rate']:.0%} worst Rs {s['worst_rs']:,.0f}")
    print("holdout yearly", {y: (round(v["ret"], 3), round(v["pnl_rs"])) for y, v in res["holdout"]["yearly"].items()})
    print("neighbours", pd.DataFrame(nb).round(3).to_string())


if __name__ == "__main__":
    main()
