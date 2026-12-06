"""Lockbox test: run the search finalists ONCE on unseen data, 1 Jan - 30 Nov 2026.

Finalists (fixed before any 2026 data was loaded; rules exactly as each agent selected them on design data):
  G1  TQQQ vol target: weekly weight in TQQQ = min(1, 30% / 20-day realised vol), rest BIL       (search_global)
  G2  UPRO trend: hold UPRO while it closes above its 200-day SMA, else BIL                        (search_global)
  C1  ETH Donchian 55/20 breakout, 80% vol target                                                  (search_crypto)
  C2  Crypto basket trend: 1/N in each coin above its 50-day SMA while BTC > 100-day SMA            (search_crypto)
  C3  Crypto cross-sectional momentum 14d, top 2, 14-day rebalance, BTC>100d filter, 60% vol target (search_crypto)
  I1  India cash momentum: 3m vol-adjusted, 5 stocks, monthly, cash when breadth<50%, Rs 50k whole shares
  BLEND (pre-registered): equal weight of the finalists that met DD>-40% and PF>1.2 on 2023-25 validation:
        G1, G2, C1, I1 (C2 had -43% DD, C3 -54%). Daily-rebalanced approximation, no extra costs.

2026 data is fetched into data/cache/lockbox/ so the agents' own caches (truncated at 2025-12-31) are untouched.
Run: PYTHONPATH=. python -m research_loop.lockbox_2026
"""
from __future__ import annotations

import json
import os
import time

import numpy as np
import pandas as pd
import requests

import research_loop.search_crypto as C
import research_loop.search_global as G
import research_loop.search_india_cash as IC

OUT = "reports/search/lockbox"
LB = "data/cache/lockbox"
NEW_END = pd.Timestamp("2026-12-01")
LOCK = ("2026-01-01", "2026-11-30")
VALID = ("2023-01-01", "2025-12-31")
DESIGN = ("2019-01-01", "2022-12-31")
HDR = {"User-Agent": "Mozilla/5.0 (research script)"}


def yahoo(sym: str, start="2009-01-01", end="2026-12-01") -> pd.DataFrame:
    p1, p2 = int(pd.Timestamp(start).timestamp()), int(pd.Timestamp(end).timestamp())
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2={p2}"
           "&interval=1d&events=div%7Csplit&includeAdjustedClose=true")
    for k in range(4):
        r = requests.get(url, headers=HDR, timeout=30)
        if r.status_code == 200:
            j = r.json()["chart"]["result"][0]
            q = j["indicators"]["quote"][0]
            adj = j["indicators"].get("adjclose", [{}])[0].get("adjclose", q["close"])
            idx = pd.to_datetime(j["timestamp"], unit="s").normalize()
            df = pd.DataFrame({"open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
                               "volume": q["volume"], "adj": adj}, index=idx)
            return df[~df.index.duplicated(keep="last")].dropna(subset=["close"])
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"yahoo {sym} {r.status_code}")


def fetch_all():
    os.makedirs(f"{LB}/global", exist_ok=True)
    os.makedirs(f"{LB}/crypto", exist_ok=True)
    for s in G.SYMS:
        f = f"{LB}/global/{s.replace('=', '_')}.parquet"
        if not os.path.exists(f):
            yahoo(s)[["close", "adj"]].to_parquet(f)
    for s in C.UNIVERSE:
        f = f"{LB}/crypto/{s}.parquet"
        if not os.path.exists(f):
            yahoo(f"{s}-USD", start="2017-01-01")[["open", "high", "low", "close", "volume"]].to_parquet(f)


def g_stats(r: pd.Series, W: pd.DataFrame, a, b) -> dict:
    r = r[a:b]
    s = G.stats(r, W.loc[a:b] if W is not None else None)
    return {k: s[k] for k in ("cagr", "max_dd", "pf_weekly", "yearly") if k in s} | {"pf_trades": s.get("pf_trades")}


def cal_stats(r: pd.Series, a, b) -> dict:
    """Generic stats on a daily-return series indexed by calendar dates."""
    r = r[a:b].fillna(0.0)
    eq = (1 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    wk = (1 + r).resample("W").prod() - 1
    return {"cagr": float(eq.iloc[-1] ** (1 / max(yrs, 0.25)) - 1), "period_return": float(eq.iloc[-1] - 1),
            "max_dd": float((eq / eq.cummax() - 1).min()),
            "pf_weekly": float(wk[wk > 0].sum() / -wk[wk < 0].sum()) if (wk < 0).any() else float("inf"),
            "rs50k_end": float(50_000 * eq.iloc[-1]),
            "yearly": {str(y): float((1 + g).prod() - 1) for y, g in r.groupby(r.index.year)}}


def main():
    os.makedirs(OUT, exist_ok=True)
    fetch_all()
    # point the agents' modules at the lockbox data and lift their lockbox only for this run
    G.D, G.LOCK = f"{LB}/global", NEW_END
    C.CACHE, C.LOCK = f"{LB}/crypto", NEW_END
    IC.LOCKBOX = NEW_END
    res, daily = {}, {}

    A, R, fx = G.load()
    picks_g = {"G1 TQQQ vol target 30%": ("voltarget", {"lev": "TQQQ", "tv": 0.30, "vl": 20, "use_ma": False}),
               "G2 UPRO 200-day trend": ("trend", {"lev": "UPRO", "sig": "UPRO", "ma": 200, "buf": 0.0, "off": "BIL"})}
    for name, (fam, p) in picks_g.items():
        W = G.build(A, fam, p)
        r = G.backtest(W, A, fx, "2010-03-12", LOCK[1])
        daily[name] = r
        res[name] = {"validation": g_stats(r, W, *VALID), "lockbox_2026": g_stats(r, W, *LOCK),
                     "check_design_2010_22": g_stats(r, W, "2010-03-12", "2022-12-31")}

    P = C.load()
    picks_c = {"C1 ETH Donchian 55/20, 80% vol target": C.single_trend(P, "ETH", "donchian", 55, 20, 0.8),
               "C2 crypto basket trend 50d, BTC>100d": C.basket_trend(P, 50, 100, None),
               "C3 crypto XS momentum 14d top2": C.xs_mom(P, 14, 2, 14, 100, 0.6, True)}
    for name, W in picks_c.items():
        r = C.run_weights(W, P).ret
        daily[name] = r
        res[name] = {"validation": C.metrics(r, *VALID), "lockbox_2026": C.metrics(r, *LOCK),
                     "check_design": C.metrics(r, *DESIGN)}

    Pi = IC.panels()
    idx = IC.nifty()
    reg = IC.regime_series(Pi, "breadth50", idx)
    S = IC.scores(Pi, "mom", {"look": 63, "skip": 0, "voladj": True})
    name = "I1 India cash momentum, breadth filter"
    res[name] = {}
    for per, (a, b) in (("validation", VALID), ("lockbox_2026", LOCK), ("check_design", DESIGN)):
        eq, tr = IC.simulate(Pi, S, reg, 5, "M", None, a, b)
        m = IC.metrics(eq, tr)
        res[name][per] = m
        if per == "lockbox_2026":
            tr.to_csv(f"{OUT}/india_trades_2026.csv", index=False)
    eq_all, _ = IC.simulate(Pi, S, reg, 5, "M", None, "2019-01-01", LOCK[1])
    daily[name] = eq_all.pct_change().fillna(0.0)

    # pre-registered blend: equal weight of G1, G2, C1, I1 on a calendar-day index
    members = ["G1 TQQQ vol target 30%", "G2 UPRO 200-day trend", "C1 ETH Donchian 55/20, 80% vol target", name]
    cal = pd.date_range("2019-01-01", LOCK[1], freq="D")
    M = pd.DataFrame({k: daily[k].reindex(cal).fillna(0.0) for k in members})
    blend = M.mean(axis=1)
    res["BLEND equal weight G1+G2+C1+I1"] = {"check_design": cal_stats(blend, *DESIGN), "validation": cal_stats(blend, *VALID),
                                             "lockbox_2026": cal_stats(blend, *LOCK),
                                             "corr_2023_25": M[VALID[0]:VALID[1]].corr().round(2).to_dict()}
    for k in members:
        res[k]["calendar_2026"] = cal_stats(M[k], *LOCK)
    pd.DataFrame({**{k: daily[k] for k in daily}}).to_csv(f"{OUT}/daily_returns.csv")
    blend.to_frame("blend").to_csv(f"{OUT}/blend_daily.csv")
    json.dump(res, open(f"{OUT}/results.json", "w"), indent=1, default=str)

    def g(d, k):
        return d.get(k, d.get("pf_weekly", d.get("pf")))

    print(f"{'finalist':45s} {'valid CAGR':>10s} {'DD':>7s} {'PF':>5s} | {'2026 CAGR':>9s} {'DD':>7s} {'PF':>5s}")
    for k, v in res.items():
        a, b = v["validation"], v["lockbox_2026"]
        pa = a.get("pf_weekly", a.get("pf"))
        pb = b.get("pf_weekly", b.get("pf"))
        print(f"{k:45s} {a['cagr']:10.1%} {a['max_dd']:7.1%} {pa:5.2f} | {b['cagr']:9.1%} {b['max_dd']:7.1%} {pb:5.2f}")


if __name__ == "__main__":
    main()
