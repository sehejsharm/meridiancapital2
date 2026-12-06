"""F&O study: index options (NIFTY, BANKNIFTY) and stock/index futures, design 2019-2022, holdout 2023-2026.

Protocol (fixed before the holdout is looked at):
  * Every configuration is scored on DESIGN expiries/days only (2019-01-01 .. 2022-12-31).
  * Per family, the configuration with the best design annual return among those with design PF > 1.3 is
    the family's pick. Picks are run once on HOLDOUT (2023-01-01 .. 2026-11-30); nothing is re-tuned after.
  * Target being tested: >= 80% a year with profit factor > 1.3, realistic costs, continuous-market fills.

Run: PYTHONPATH=. python -m research_loop.fo_study  -> reports/fo_study/results.json + CSVs
"""
from __future__ import annotations

import glob
import itertools
import json
import os
import pickle
import time

import numpy as np
import pandas as pd

from research_loop import fo_futures as F
from research_loop.fo_options import Chains, run, summarize

OUT = "reports/fo_study"
DESIGN = ("2019-01-01", "2022-12-31")
HOLD = ("2023-01-01", "2026-11-30")
TARGET = 0.80
CAPITAL = 50_000
TAILS = {"COVID crash (Mar 2020)": ("2020-02-20", "2020-03-31"),
         "Election result (4 Jun 2024)": ("2024-05-30", "2024-06-07"),
         "Tariff shock (Apr 2025)": ("2025-04-01", "2025-04-11")}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def spot(sym):
    s = pd.read_parquet(f"data/cache/idx/{sym}.parquet").close
    s.index = pd.to_datetime(s.index).astype("datetime64[us]")
    return s


# Pickles under data/cache are written by this repo's own code in the same session (never downloaded).
def chains(sym):
    p = f"data/cache/chains_{sym}.pkl"
    if os.path.exists(p):
        return pickle.load(open(p, "rb"))
    fo = pd.concat([pd.read_parquet(f, filters=[("instr", "==", "OPTIDX")]) for f in sorted(glob.glob("data/cache/fo/fo_20*.parquet"))])
    C = Chains(fo, sym)
    pickle.dump(C, open(p, "wb"))
    return C


def ann_simple(tr: pd.DataFrame) -> float:
    """Average annual return on margin, not compounded (sum of per-trade returns / years)."""
    if tr.empty:
        return np.nan
    yrs = max((tr.expiry.iloc[-1] - tr.entry.iloc[0]).days / 365.25, 0.25)
    return float(tr.ret.sum() / yrs)


def opt_row(tr, label):
    s = summarize(tr, 1.0)
    s.pop("yearly", None)
    s["ann_simple"] = ann_simple(tr)
    s["label"] = label
    return s


def lot_sim(tr: pd.DataFrame, sym: str, capital: float = CAPITAL, util: float = 0.8) -> dict:
    """Integer-lot simulation: each trade uses floor(util * equity / margin_per_lot) lots (0 if unaffordable)."""
    eq, rows = capital, []
    for r in tr.itertuples():
        mpl = r.margin * r.lot
        n = int(util * eq // mpl) if mpl > 0 else 0
        pnl = n * r.pnl * r.lot
        eq += pnl
        rows.append((r.expiry, n, mpl, pnl, eq))
        if eq <= 0:
            break
    d = pd.DataFrame(rows, columns=["expiry", "lots", "margin_per_lot", "pnl", "equity"])
    traded = int((d.lots > 0).sum()) if len(d) else 0
    return {"start": capital, "end": float(d.equity.iloc[-1]) if len(d) else capital, "trades_taken": traded,
            "trades_skipped_unaffordable": int((d.lots == 0).sum()) if len(d) else 0,
            "min_margin_per_lot": float(d.margin_per_lot.min()) if len(d) else np.nan,
            "last_margin_per_lot": float(d.margin_per_lot.iloc[-1]) if len(d) else np.nan}


def tail_report(tr: pd.DataFrame) -> dict:
    out = {}
    for name, (a, b) in TAILS.items():
        t = tr[(tr.expiry >= a) & (tr.entry <= b)]
        out[name] = {"trades": int(len(t)), "sum_ret": float(t.ret.sum()) if len(t) else 0.0,
                     "worst": float(t.ret.min()) if len(t) else 0.0}
    return out


# ------------------------------------------------------------------ options
def options_study():
    grid = list(itertools.product([1, 2, 3, 5], [0.0, 0.5, 1.0, 1.5], [0.0, 1.0, 2.0], [None, 1.0, 2.0]))
    longs = list(itertools.product([1, 2, 5], [0.0, 0.5, 1.0]))
    res, picks = [], {}
    for sym in ["NIFTY", "BANKNIFTY"]:
        C, S = chains(sym), spot(sym)
        log("options", sym, "chains ready", len(C.expiries))
        rows = []
        for n, m, w, stop in grid:
            tr = run(C, S, n, m, w, stop, start=DESIGN[0], end=DESIGN[1])
            if tr.empty:
                continue
            fam = ("short straddle" if m == 0 else "short strangle") if w == 0 else ("iron fly" if m == 0 else "iron condor")
            r = opt_row(tr, f"{sym} {fam} n={n} m={m} w={w} stop={stop}")
            r.update(sym=sym, family=fam, n=n, m=m, w=w, stop=stop, short=True, period="design")
            rows.append(r)
        for n, m in longs:
            tr = run(C, S, n, m, 0.0, None, short=False, start=DESIGN[0], end=DESIGN[1])
            if tr.empty:
                continue
            r = opt_row(tr, f"{sym} long {'straddle' if m == 0 else 'strangle'} n={n} m={m}")
            r.update(sym=sym, family="long straddle/strangle", n=n, m=m, w=0.0, stop=None, short=False, period="design")
            rows.append(r)
        log("options", sym, "design grid done", len(rows))
        res += rows
        d = pd.DataFrame(rows)
        for fam, g in d.groupby("family"):
            ok = g[g.pf > 1.3]
            best = (ok if len(ok) else g).sort_values("ann_simple", ascending=False).iloc[0]
            key = f"{sym} | {fam}"
            stop = None if best["stop"] is None or (isinstance(best["stop"], float) and np.isnan(best["stop"])) else float(best["stop"])
            kw = dict(n=int(best.n), m=float(best.m), w=float(best.w), stop=stop, short=bool(best.short))
            trd = run(C, S, start=DESIGN[0], end=DESIGN[1], **kw)
            trh = run(C, S, start=HOLD[0], end=HOLD[1], **kw)
            trh2 = run(C, S, start=HOLD[0], end=HOLD[1], slip_mult=2.0, **kw)
            tra = pd.concat([trd, trh], ignore_index=True)
            picks[key] = {"params": kw, "passed_design_pf": bool(len(ok) > 0),
                          "design": opt_row(trd, key), "holdout": opt_row(trh, key),
                          "holdout_slip2x": opt_row(trh2, key),
                          "holdout_yearly": summarize(trh, 1.0).get("yearly", {}),
                          "design_yearly": summarize(trd, 1.0).get("yearly", {}),
                          "sizing": {f: {k: v for k, v in summarize(tra, f).items() if k in ("cagr", "max_dd", "final_multiple")}
                                     for f in (0.25, 0.5, 1.0)},
                          "lots_50k": lot_sim(tra, sym), "tails": tail_report(tra)}
            tra.assign(pick=key).to_csv(f"{OUT}/trades_{sym}_{fam.replace(' ', '_').replace('/', '_')}.csv", index=False)
            log("pick", key, kw, "design ann", round(picks[key]["design"]["ann_simple"], 3), "PF",
                round(picks[key]["design"]["pf"], 2), "| holdout ann", round(picks[key]["holdout"]["ann_simple"], 3),
                "PF", round(picks[key]["holdout"]["pf"], 2))
    pd.DataFrame(res).to_csv(f"{OUT}/options_design_grid.csv", index=False)
    return res, picks


# ------------------------------------------------------------------ futures
def futures_study():
    stk = pickle.load(open("data/cache/cont_FUTSTK.pkl", "rb"))
    idx = pickle.load(open("data/cache/cont_FUTIDX.pkl", "rb"))
    ret_s, close_s, rolled_s = stk
    ret_s, flagged = F.clean_corporate_actions(ret_s)
    flagged.to_csv(f"{OUT}/corporate_action_days_zeroed.csv", index=False)
    log("futures: corporate-action days zeroed", len(flagged))
    ret_i, close_i, rolled_i = idx
    rows, series = [], {}

    def score(name, fam, daily, params):
        d = daily[DESIGN[0]:DESIGN[1]]
        r = F.stats(d)
        r.pop("yearly", None)
        r.update(label=name, family=fam, **params)
        rows.append(r)
        series[name] = daily

    for look, k, rev, lo in itertools.product([5, 20, 60, 120], [5, 10, 20], [False, True], [False, True]):
        if rev and lo:
            continue
        W = F.xs_momentum(close_s, ret_s, look, k, reverse=rev, long_only=lo)
        bt = F.backtest(W, ret_s, rolled_s, slip=0.0005)
        fam = "stock reversal" if rev else ("stock momentum long-only" if lo else "stock momentum long-short")
        score(f"{fam} look={look} k={k}", fam, bt.ret, dict(look=look, k=k))
    log("futures: stock grid done")
    for sym in ["NIFTY", "BANKNIFTY"]:
        px = (1 + ret_i[sym].fillna(0)).cumprod()
        for (fa, sl), sh in itertools.product([(5, 20), (10, 50), (20, 100), (50, 200)], [True, False]):
            sig = F.trend(px, fa, sl, allow_short=sh)
            W = pd.DataFrame({sym: sig})
            bt = F.backtest(W, ret_i[[sym]], rolled_i[[sym]], slip=0.0003)
            fam = f"{sym} futures trend {'long-short' if sh else 'long-only'}"
            score(f"{fam} {fa}/{sl}", fam, bt.ret, dict(fast=fa, slow=sl))
        bh = F.backtest(pd.DataFrame({sym: pd.Series(1.0, index=ret_i.index)}), ret_i[[sym]], rolled_i[[sym]], slip=0.0003)
        score(f"{sym} futures buy-and-hold", f"{sym} futures buy-and-hold", bh.ret, {})
    log("futures: index grid done")
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/futures_design_grid.csv", index=False)
    picks = {}
    for fam, g in d.groupby("family"):
        ok = g[g.pf_weekly > 1.3]
        best = (ok if len(ok) else g).sort_values("cagr", ascending=False).iloc[0]
        s = series[best.label]
        lev = {}
        for L in (1, 3, 5):
            sl = (s * L).clip(lower=-0.99)
            lev[f"{L}x"] = {"design": {k: v for k, v in F.stats(sl[DESIGN[0]:DESIGN[1]]).items() if k != "yearly"},
                            "holdout": {k: v for k, v in F.stats(sl[HOLD[0]:HOLD[1]]).items() if k != "yearly"}}
        picks[fam] = {"label": best.label, "passed_design_pf": bool(len(ok) > 0),
                      "holdout_yearly_1x": F.stats(s[HOLD[0]:HOLD[1]])["yearly"], "leverage": lev}
        s.to_frame("ret").to_csv(f"{OUT}/daily_{fam.replace(' ', '_').replace('/', '_')}.csv")
        log("futures pick", fam, best.label, "design cagr", round(best.cagr, 3), "pfW", round(best.pf_weekly, 2),
            "| holdout 1x cagr", round(lev["1x"]["holdout"]["cagr"], 3), "pfW", round(lev["1x"]["holdout"]["pf_weekly"], 2))
    return rows, picks


def main():
    import sys
    os.makedirs(OUT, exist_ok=True)
    fut_rows, fut_picks = futures_study()
    if "--futures-only" in sys.argv:
        R = json.load(open(f"{OUT}/results.json"))
        R["futures_picks"] = fut_picks
        json.dump(R, open(f"{OUT}/results.json", "w"), indent=1, default=str)
        log("done (futures only)")
        return
    opt_rows, opt_picks = options_study()
    json.dump({"design": DESIGN, "holdout": HOLD, "target": TARGET, "capital": CAPITAL,
               "options_picks": opt_picks, "futures_picks": fut_picks},
              open(f"{OUT}/results.json", "w"), indent=1, default=str)
    log("done")


if __name__ == "__main__":
    main()
