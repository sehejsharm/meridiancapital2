"""Round 17: consistency and low drawdown.

Brief: more consistent results and a much lower drawdown than round 16 (39% CAGR, -17% max DD, three
flat-or-down years). This trades CAGR for steadiness; the question is how much CAGR each level of drawdown
costs.

Consistency metrics (daily equity): worst rolling 12-month return, share of rolling 12-month windows that
end positive, share of positive calendar months, worst calendar year, longest time under water (trading
days from a peak to recovering it), Ulcer index (root-mean-square drawdown).

Stage A: the momentum sleeve itself (round 16, 3 tranches) made smoother: more stocks, volatility targeting
on its own returns, stricter regime, tighter stops.
Stage B: mixing sleeves with monthly rebalancing between them: momentum (stage A pick), gold-trend
(GOLDBEES above its 200-day SMA, else cash), an ETF trend basket (index / gold / silver / US / Hong Kong
ETFs each held while above its 200-day SMA, inverse-volatility weights) and cash. Weights are chosen on
2018-07..2022-12 for a drawdown cap, then reported on 2023-01..2026-08 and the forward window.

Cash: the bhavcopy LIQUIDBEES price is flat (it pays its yield as daily dividend units), so inside the
engine parked money earns nothing (conservative). The explicit cash sleeve here earns 4.5% a year, about a
liquid fund's yield after costs over 2018-26. Sleeve mixing is done on daily returns with a monthly
rebalance and 0.15% cost on the traded amount; whole-share rounding inside the mix is ignored.

Run with MERIDIAN_DATA=/home/user/meridian_fwd.
"""
from __future__ import annotations

import itertools
import json
import os
import sys
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom3 as R
from research import mom4 as Q

CASH_YIELD = 0.045
PER = Q.PER
OUT = "/home/user/meridian_data"


def consistency(e: pd.Series) -> dict:
    r = e.pct_change().fillna(0.0)
    yrs = len(e) / 248.0
    cagr = (e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1 if yrs > 0 else np.nan
    dd = e / e.cummax() - 1
    out = {"cagr%": round(100 * cagr, 1), "maxdd%": round(100 * dd.min(), 1),
           "calmar": round(cagr / -dd.min(), 2) if dd.min() < 0 else np.nan,
           "sharpe": round(r.mean() / r.std() * np.sqrt(248), 2) if r.std() > 0 else np.nan,
           "ulcer%": round(100 * np.sqrt((dd ** 2).mean()), 1)}
    if len(e) > 260:
        r12 = e / e.shift(248) - 1
        out["worst12m%"] = round(100 * r12.min(), 1)
        out["pos12m%"] = round(100 * (r12.dropna() > 0).mean(), 0)
    m = e.resample("ME").last().pct_change().dropna()
    out["posmonth%"] = round(100 * (m > 0).mean(), 0)
    y = e.resample("YE").last()
    y = pd.concat([e.iloc[:1], y]).pct_change().dropna()
    out["worstyear%"] = round(100 * y.min(), 1)
    # longest stretch below a previous peak, in trading days
    under = (dd < 0).astype(int).to_numpy()
    run_, best = 0, 0
    for u in under:
        run_ = run_ + 1 if u else 0
        best = max(best, run_)
    out["underwater_d"] = best
    return out


# ── stage A: smoother momentum sleeve ─────────────────────────────────────────────────────────────────
def score_a(cfg):
    out = {}
    for tag, (a, b) in PER.items():
        e, p = R.tranches(cfg, 3, a, b, 0.0)
        m = consistency(e)
        keys = ("cagr%", "maxdd%", "calmar") if tag != "full" else tuple(m)
        out.update({f"{tag}_{k}": m[k] for k in keys if k in m})
        if tag == "fwd":
            out["fwd_ret%"] = round(100 * (e.iloc[-1] / e.iloc[0] - 1), 1)
    return out


def _job_a(ch):
    try:
        return dict(cfg=json.dumps(ch), **score_a(dict(Q.R16, **ch)))
    except Exception as ex:  # noqa: BLE001
        return dict(cfg=json.dumps(ch), err=repr(ex)[:150])


def stage_a():
    assert os.environ.get("MERIDIAN_DATA") == "/home/user/meridian_fwd"
    chs = [{}]
    chs += [dict(k=k) for k in (4, 5, 6, 8)]
    chs += [dict(svt=v) for v in (0.12, 0.15, 0.20, 0.25)]
    chs += [dict(k=k, svt=v) for k in (5, 6) for v in (0.15, 0.20)]
    chs += [dict(bthr=(0.55, 0.5)), dict(bthr=(0.6, 0.5)), dict(regime="both")]
    chs += [dict(stop=["pct", 0.15]), dict(stop=["pct", 0.12]), dict(sma_exit=50), dict(stop=["atr", 3.0])]
    chs += [dict(k=5, stop=["pct", 0.15]), dict(k=6, bthr=(0.55, 0.5)), dict(k=5, svt=0.15, stop=["pct", 0.15])]
    M.D()
    M.score_mat("ramom", 252, 21)
    with Pool(4) as pool:
        rows = pool.map(_job_a, chs, chunksize=1)
    df = pd.DataFrame(rows)
    df.to_csv(f"{OUT}/round17_A.csv", index=False)
    pd.set_option("display.width", 300)
    cols = ["cfg", "is_calmar", "oos_calmar", "full_cagr%", "full_maxdd%", "full_calmar", "full_sharpe", "full_ulcer%",
            "full_worst12m%", "full_pos12m%", "full_posmonth%", "full_worstyear%", "full_underwater_d", "fwd_ret%", "fwd_maxdd%"]
    print(df.sort_values("full_calmar", ascending=False)[cols].to_string(index=False))
    return df


# ── stage B: sleeves ──────────────────────────────────────────────────────────────────────────────────
ETF_TREND = dict(uni=M.ASSETS, score="ramom", L=252, skip=21, k=len(M.ASSETS), buf=1.0, sma_f=200, absmom=False,
                 regime=None, off="LIQUIDBEES", spare_off=True, sizing="ivol", stop=None, sma_exit=None, vt=None,
                 gold_core=0.0, stocks_only=False, safe=None, lev=1.0)


def cash_curve(index):
    days = np.r_[0, np.diff(index.values).astype("timedelta64[D]").astype(int)]
    return pd.Series(np.cumprod((1 + CASH_YIELD) ** (days / 365.0)), index=index)


@lru_cache(maxsize=None)
def sleeves(period, mom_key):
    a, b = PER[period]
    mom_cfg = dict(Q.R16, **json.loads(mom_key))
    em, _ = R.tranches(mom_cfg, 3, a, b, 0.0)
    eg, _ = __import__("research.sleeves", fromlist=["gold_sleeve"]).gold_sleeve(M.CAP, a, b, True)
    ee, _ = M.sim(ETF_TREND, a, b)
    idx = em.index
    df = pd.DataFrame({"mom": em, "gold": eg.reindex(idx).ffill(), "etf": ee.reindex(idx).ffill()})
    # gold-trend and ETF sleeves park money at a flat LIQUIDBEES price: add the cash yield on their idle part
    d = M.D()
    g = d["syms"].index("GOLDBEES")
    ix = np.searchsorted(d["dates"], idx)
    gold_on = d["gold_up"][ix]
    cy = (1 + CASH_YIELD) ** (1 / 248) - 1
    rg = df.gold.pct_change().fillna(0.0) + np.where(gold_on, 0.0, cy)
    df["gold"] = (1 + rg).cumprod()
    df["cash"] = cash_curve(idx)
    _ = g
    return df / df.iloc[0]


def mix(curves: pd.DataFrame, w: dict, cost=0.0015):
    """Monthly-rebalanced mix of sleeve curves (each starting at 1). Within a month each sleeve's share grows
    with it; at the first day of each month the weights are reset, paying `cost` on the amount traded."""
    names = list(w)
    tw = np.array([w[n] for n in names])
    X = curves[names].to_numpy()
    month = curves.index.year * 12 + curves.index.month
    starts = np.flatnonzero(np.r_[True, month[1:] != month[:-1]])
    out = np.empty(len(X))
    val = 1.0
    for k, s0 in enumerate(starts):
        s1 = starts[k + 1] if k + 1 < len(starts) else len(X)
        base = X[s0 - 1] if s0 > 0 else X[0]
        g = X[s0:s1] / base                       # growth of each sleeve since the last month-end close
        port = val * (g @ tw)
        out[s0:s1] = port
        end = g[-1] * tw
        drift = end / end.sum()
        val = port[-1] * (1 - cost * np.abs(drift - tw).sum())
    return pd.Series(out, index=curves.index)


def weight_grid(step=0.05):
    ws = []
    n = int(round(1 / step))
    for a in range(n + 1):
        for b in range(n + 1 - a):
            for c in range(n + 1 - a - b):
                d_ = n - a - b - c
                ws.append({"mom": a * step, "gold": b * step, "etf": c * step, "cash": d_ * step})
    return ws


def stage_b(mom_key="{}"):
    assert os.environ.get("MERIDIAN_DATA") == "/home/user/meridian_fwd"
    cv = {p: sleeves(p, mom_key) for p in PER}
    print("sleeve correlations (daily returns, full period):")
    print(cv["full"].pct_change().corr().round(2).to_string())
    for name in cv["full"]:
        print(name, consistency(cv["full"][name]))
    rows = []
    for w in weight_grid(0.05):
        row = {k: round(v, 2) for k, v in w.items()}
        for tag in ("is", "oos", "full", "fwd"):
            e = mix(cv[tag], w)
            m = consistency(e)
            keys = tuple(m) if tag == "full" else ("cagr%", "maxdd%", "calmar")
            row.update({f"{tag}_{k}": m[k] for k in keys if k in m})
            if tag == "fwd":
                row["fwd_ret%"] = round(100 * (e.iloc[-1] - 1), 1)
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(f"{OUT}/round17_B.csv", index=False)
    pick_report(df)
    return df


def pick_report(df):
    pd.set_option("display.width", 300)
    cols = ["mom", "gold", "etf", "cash", "is_cagr%", "is_maxdd%", "oos_cagr%", "oos_maxdd%", "full_cagr%", "full_maxdd%",
            "full_calmar", "full_sharpe", "full_ulcer%", "full_worst12m%", "full_pos12m%", "full_posmonth%",
            "full_worstyear%", "full_underwater_d", "fwd_ret%", "fwd_maxdd%"]
    picks = []
    for cap in (5, 6, 8, 10, 12, 15):
        ok = df[df["is_maxdd%"] >= -cap]
        if len(ok):
            picks.append(ok.sort_values("is_cagr%", ascending=False).iloc[0].to_dict() | {"cap": cap})
    print("\nmax train CAGR subject to train max DD >= -cap (chosen on 2018-22 only):")
    print(pd.DataFrame(picks)[["cap"] + cols].to_string(index=False))




MIXES = {"steady (30% momentum / 35% gold-trend / 35% cash)": {"mom": 0.30, "gold": 0.35, "etf": 0.0, "cash": 0.35},
         "balanced (65% momentum / 35% gold-trend)": {"mom": 0.65, "gold": 0.35, "etf": 0.0, "cash": 0.0},
         "round 16 alone (100% momentum)": {"mom": 1.0, "gold": 0.0, "etf": 0.0, "cash": 0.0}}


def stage_c():
    """Final report: yearly returns, consistency, and a stress with gold earning 10% a year less."""
    cv = {p: sleeves(p, "{}") for p in PER}
    rows = []
    for name, w in MIXES.items():
        for stress in (False, True):
            r = {"mix": name, "gold -10%/yr": stress}
            for tag in ("is", "oos", "full", "fwd"):
                c = cv[tag].copy()
                if stress:
                    d = M.D()
                    on = d["gold_up"][np.searchsorted(d["dates"], c.index)]
                    rg = c.gold.pct_change().fillna(0.0) - np.where(on, 0.10 / 248, 0.0)
                    c["gold"] = (1 + rg).cumprod()
                e = mix(c, w)
                m = consistency(e)
                keys = tuple(m) if tag == "full" else ("cagr%", "maxdd%")
                r.update({f"{tag}_{k}": m[k] for k in keys if k in m})
                if tag == "fwd":
                    r["fwd_ret%"] = round(100 * (e.iloc[-1] - 1), 1)
                if tag == "full" and not stress:
                    y = e.resample("YE").last()
                    y = pd.concat([e.iloc[:1], y]).pct_change().dropna()
                    print(name, "yearly %:", {k.year: round(100 * v, 1) for k, v in y.items()})
            rows.append(r)
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 300)
    print(df.to_string(index=False))
    return df


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "a":
        stage_a()
    elif cmd == "b":
        stage_b(sys.argv[2] if len(sys.argv) > 2 else "{}")
    elif cmd == "c":
        stage_c()
