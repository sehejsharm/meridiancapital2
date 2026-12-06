"""Agent C: Indian cash-equity (CNC delivery) strategy search on Rs 50,000, whole shares, NSE CM bhavcopies.

Honest-backtest rules
---------------------
* LOCKBOX: nothing on or after 2026-01-01 is loaded or computed.
* Data 2018-2025 (EQ + BE series), survivorship-free (every listed stock on every day).
* Daily return = CLOSE / PREVCLOSE - 1. NSE adjusts PREVCLOSE for splits, bonuses and similar corporate actions, so
  this return is clean; prices for signals are the cumulative product of these returns.
* Signals at close t; orders fill at close t+1 (continuous market, no pre-open) with slippage 0.10% (median 20-day
  traded value >= Rs 10 cr), 0.20% (>= Rs 5 cr) or 0.30% (otherwise) per side.
* A buy is skipped if the stock closes at its high and up >= 1.9% on the fill day (likely upper circuit: no sellers);
  a sell is postponed if it closes at its low and down >= 1.9% (lower circuit: no buyers).
* CNC charges: STT 0.1% buy and sell, stamp 0.015% on buys, exchange 0.00297%, SEBI 0.0001%, 18% GST on fees,
  Rs 0 brokerage (discount broker delivery), DP charge Rs 15.93 per scrip per sell day.
* Rs 50,000 start, whole shares: target per position = equity / k; shares = floor(min(target, cash) / price).
* Universe filter on the signal day: median 20-day traded value >= Rs 2 crore, close >= Rs 20, >= 260 sessions of data.
* Design 2019-01-01 .. 2022-12-31 (2018 is warm-up for 12-month lookbacks); validation 2023-01-01 .. 2025-12-31.
  Every configuration is scored on design only; the top 3 picks are run once on validation; no re-tuning after.

Run: PYTHONPATH=. python -m research_loop.search_india_cash
"""
from __future__ import annotations

import glob
import itertools
import json
import os
import time

import numpy as np
import pandas as pd

OUT = "reports/search/india_cash"
LOCKBOX = pd.Timestamp("2026-01-01")
DESIGN = ("2019-01-01", "2022-12-31")
VALID = ("2023-01-01", "2025-12-31")
CAP = 50_000.0
DP = 15.93
TARGET = {"cagr": 0.50, "max_dd": -0.40, "pf": 1.2}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ----------------------------------------------------------------------------- data
def panels():
    fs = sorted(glob.glob("data/cache/cm/cm_20*.parquet"))
    df = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    df = df[df.date < LOCKBOX]
    df = df.sort_values(["date", "series"]).drop_duplicates(["date", "symbol"], keep="first")   # EQ before BE
    P = {}
    for c in ("close", "prevclose", "high", "low", "value"):
        P[c] = df.pivot(index="date", columns="symbol", values=c).astype(float)
    r = P["close"] / P["prevclose"] - 1
    # bad prints: a stock with a 0/missing prevclose, or a relisting jump > +/-60% with no adjustment, is not
    # tradable information; drop those single days (count reported)
    bad = (r.abs() > 0.6) | ~np.isfinite(r)
    P["n_bad"] = int(((r.abs() > 0.6) & np.isfinite(r)).sum().sum())
    r = r.mask(bad)
    P["r"] = r
    P["adj"] = (1 + r.fillna(0)).cumprod().where(P["close"].notna())
    P["med_val"] = P["value"].rolling(20, min_periods=10).median()
    P["hist"] = P["close"].notna().cumsum()
    return P


def nifty():
    s = pd.read_parquet("data/cache/idx/NIFTY.parquet").close
    s.index = pd.to_datetime(s.index).normalize()
    return s[s.index < LOCKBOX]


# ----------------------------------------------------------------------------- scores
def scores(P, fam: str, p: dict) -> pd.DataFrame:
    A = P["adj"].ffill(limit=5)
    r = P["r"]
    if fam == "mom":
        m = A.shift(p["skip"]) / A.shift(p["look"]) - 1
        if p["voladj"]:
            m = m / (r.rolling(p["look"], min_periods=p["look"] // 2).std() * np.sqrt(252))
        return m
    if fam == "high52":
        prox = A / A.rolling(252, min_periods=200).max()
        return prox + 0.001 * (A / A.shift(126) - 1).clip(-1, 5)     # tie-break by 6-month momentum
    if fam == "breakout":
        hi = A.rolling(p["n"], min_periods=p["n"]).max()
        volr = P["value"].rolling(10, min_periods=5).mean() / P["value"].rolling(100, min_periods=50).mean()
        ok = (A >= hi * 0.98) & (volr >= p["volr"])
        return (A / A.shift(126) - 1).where(ok)
    if fam == "lowvol_mom":
        m = A / A.shift(126) - 1
        v = r.rolling(60, min_periods=40).std()
        top = m.rank(axis=1, pct=True) >= 0.5
        return (-v).where(top & m.notna())
    raise ValueError(fam)


def regime_series(P, kind: str, idx: pd.Series) -> pd.Series:
    d = P["close"].index
    if kind == "none":
        return pd.Series(True, index=d)
    if kind == "nifty200":
        n = idx.reindex(d).ffill()
        return (n > n.rolling(200, min_periods=150).mean()).fillna(False)
    if kind == "breadth50":
        A = P["adj"]
        el = (P["med_val"] >= 2e7)
        above = (A > A.rolling(200, min_periods=150).mean()) & el
        return (above.sum(axis=1) / el.sum(axis=1).replace(0, np.nan) >= 0.5).fillna(False)
    raise ValueError(kind)


# ----------------------------------------------------------------------------- engine
def slip_for(medv):
    return 0.001 if medv >= 1e8 else (0.002 if medv >= 5e7 else 0.003)


def buy_cost(v):
    fees = v * (0.0000297 + 0.000001)
    return v * (0.001 + 0.00015) + fees * 1.18


def sell_cost(v):
    fees = v * (0.0000297 + 0.000001)
    return v * 0.001 + fees * 1.18 + DP


def simulate(P, S: pd.DataFrame, reg: pd.Series, k: int, reb: str, trail: float | None, start, end,
             buffer: float = 2.0):
    dates = P["close"].index
    dates = dates[(dates >= pd.Timestamp(start)) & (dates <= pd.Timestamp(end))]
    C, H, L, R, MV = P["close"], P["high"], P["low"], P["r"], P["med_val"]
    elig = (MV >= 2e7) & (C >= 20) & (P["hist"] >= 260)
    S = S.where(elig)
    if reb == "W":
        rebd = set(pd.Series(dates, index=dates).groupby(dates.to_period("W")).max().values)
    else:
        rebd = set(pd.Series(dates, index=dates).groupby(dates.to_period("M")).max().values)
    cash, pos, eq_curve, trades = CAP, {}, [], []
    orders_buy, orders_sell = [], set()
    Cv, Hv, Lv, Rv, MVv = C.values, H.values, L.values, R.values, MV.values
    col = {s: i for i, s in enumerate(C.columns)}
    didx = {d: i for i, d in enumerate(C.index)}
    for d in dates:
        i = didx[d]
        # 1. mark to market with today's return
        for s, p in pos.items():
            rr = Rv[i, col[s]]
            if np.isfinite(rr):
                p["px"] *= 1 + rr
                p["missing"] = 0
            else:
                p["missing"] += 1
            p["peak"] = max(p["peak"], p["px"])
        # 2. execute orders decided yesterday at today's close
        for s in list(orders_sell):
            if s not in pos:
                orders_sell.discard(s)
                continue
            j = col[s]
            c, lo, rr = Cv[i, j], Lv[i, j], Rv[i, j]
            if not np.isfinite(c):
                if pos[s]["missing"] >= 10:            # long suspension / delisting: exit at last price, flag
                    c = pos[s]["px"]
                else:
                    continue
            elif lo == c and np.isfinite(rr) and rr <= -0.019:
                continue                                # lower circuit: cannot sell today
            p = pos.pop(s)
            px = p["px"] * (1 - slip_for(MVv[i, j] if np.isfinite(MVv[i, j]) else 0))
            v = p["sh"] * px
            net = v - sell_cost(v)
            cash += net
            trades.append({"symbol": s, "entry": p["d"], "exit": d, "pnl": net - p["cost"], "ret": net / p["cost"] - 1})
            orders_sell.discard(s)
        if orders_buy:
            equity = cash + sum(p["sh"] * p["px"] for p in pos.values())
            for s in orders_buy:
                if s in pos or len(pos) >= k:
                    continue
                j = col[s]
                c, hi, rr = Cv[i, j], Hv[i, j], Rv[i, j]
                if not np.isfinite(c) or (hi == c and np.isfinite(rr) and rr >= 0.019):
                    continue                            # no print / upper circuit
                px = c * (1 + slip_for(MVv[i, j]))
                sh = int(min(equity / k, cash) // (px * 1.0012))
                if sh <= 0:
                    continue
                v = sh * px
                tot = v + buy_cost(v)
                if tot > cash:
                    sh -= 1
                    if sh <= 0:
                        continue
                    v = sh * px
                    tot = v + buy_cost(v)
                cash -= tot
                pos[s] = {"sh": sh, "px": c, "peak": c, "cost": tot, "d": d, "missing": 0}
            orders_buy = []
        eq_curve.append(cash + sum(p["sh"] * p["px"] for p in pos.values()))
        # 3. decide tomorrow's orders from today's close
        on = bool(reg.get(d, False))
        if trail is not None:
            for s, p in pos.items():
                if p["px"] <= p["peak"] * (1 - trail):
                    orders_sell.add(s)
        if not on:
            orders_sell |= set(pos)
            continue
        if d in rebd:
            row = S.iloc[i].dropna()
            if row.empty:
                continue
            rk = row.rank(ascending=False)
            top = list(row.sort_values(ascending=False).index[:k])
            keep_lim = int(np.ceil(k * buffer))
            for s in pos:
                if s not in rk.index or rk[s] > keep_lim:
                    orders_sell.add(s)
            held_after = [s for s in pos if s not in orders_sell]
            orders_buy = [s for s in top if s not in held_after][: max(0, k - len(held_after))]
    eq = pd.Series(eq_curve, index=dates)
    return eq, pd.DataFrame(trades)


def metrics(eq: pd.Series, tr: pd.DataFrame) -> dict:
    yrs = len(eq) / 247.0
    dd = eq / eq.cummax() - 1
    win = tr.pnl[tr.pnl > 0].sum() if len(tr) else 0.0
    loss = -tr.pnl[tr.pnl < 0].sum() if len(tr) else 0.0
    yearly = {}
    for y, g in eq.groupby(eq.index.year):
        prev = eq[eq.index.year < y]
        base = prev.iloc[-1] if len(prev) else CAP
        yearly[str(y)] = float(g.iloc[-1] / base - 1)
    return {"cagr": float((eq.iloc[-1] / CAP) ** (1 / yrs) - 1) if eq.iloc[-1] > 0 else -1.0,
            "max_dd": float(dd.min()), "pf": float(win / loss) if loss > 0 else float("inf"),
            "trades": int(len(tr)), "trades_per_year": len(tr) / yrs,
            "win_rate": float((tr.pnl > 0).mean()) if len(tr) else float("nan"),
            "end_equity": float(eq.iloc[-1]), "yearly": yearly}


def meets(m: dict) -> bool:
    return m["cagr"] > TARGET["cagr"] and m["max_dd"] > TARGET["max_dd"] and m["pf"] > TARGET["pf"]


# ----------------------------------------------------------------------------- search
def grid():
    fams = []
    for look, skip, va in itertools.product([63, 126, 252], [0, 21], [False, True]):
        fams.append(("mom", {"look": look, "skip": skip, "voladj": va}))
    fams.append(("high52", {}))
    for n, vr in itertools.product([50, 100, 252], [1.0, 1.5]):
        fams.append(("breakout", {"n": n, "volr": vr}))
    fams.append(("lowvol_mom", {}))
    common = list(itertools.product([5, 10, 15], ["W", "M"], ["none", "nifty200", "breadth50"], [None, 0.15, 0.25]))
    return fams, common


def main():
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    P = panels()
    idx = nifty()
    log("panels", P["close"].shape, "bad prints dropped", P["n_bad"], round(time.time() - t0))
    regs = {k: regime_series(P, k, idx) for k in ("none", "nifty200", "breadth50")}
    fams, common = grid()
    rows = []
    for fam, p in fams:
        S = scores(P, fam, p)
        for k, reb, rg, trail in common:
            eq, tr = simulate(P, S, regs[rg], k, reb, trail, *DESIGN)
            m = metrics(eq, tr)
            m.pop("yearly")
            rows.append({"family": fam, **{f"p_{a}": b for a, b in p.items()}, "k": k, "reb": reb, "regime": rg,
                         "trail": trail, **m})
        log(fam, p, "done", len(rows), "configs", round(time.time() - t0), "s",
            "best design cagr so far", round(max(r["cagr"] for r in rows), 3))
    g = pd.DataFrame(rows)
    g.to_csv(f"{OUT}/design_grid.csv", index=False)
    g["meets"] = (g.cagr > 0.5) & (g.max_dd > -0.4) & (g.pf > 1.2)
    ok = g[(g.max_dd > -0.4) & (g.pf > 1.2)]
    pick = (ok if len(ok) >= 3 else g.assign(calmar=g.cagr / -g.max_dd).sort_values("calmar", ascending=False)) \
        .sort_values("cagr", ascending=False).head(3)
    res = {"n_configs": int(len(g)), "n_meet_design": int(g.meets.sum()),
           "n_dd_pf_ok_design": int(len(ok)), "bad_prints_dropped": P["n_bad"],
           "design": DESIGN, "validation": VALID, "picks": []}
    for _, r in pick.iterrows():
        fam = r.family
        p = {c[2:]: r[c] for c in g.columns if c.startswith("p_") and pd.notna(r[c])}
        for a in ("look", "skip", "n"):
            if a in p:
                p[a] = int(p[a])
        if "voladj" in p:
            p["voladj"] = bool(p["voladj"])
        trail = None if pd.isna(r.trail) else float(r.trail)
        S = scores(P, fam, p)
        out = {"family": fam, "params": p, "k": int(r.k), "rebalance": r.reb, "regime": r.regime, "trail": trail}
        for name, (a, b) in (("design", DESIGN), ("validation", VALID)):
            eq, tr = simulate(P, S, regs[r.regime], int(r.k), r.reb, trail, a, b)
            out[name] = metrics(eq, tr)
            out[name]["meets_all_targets"] = meets(out[name])
            eq.to_csv(f"{OUT}/equity_{name}_{len(res['picks']) + 1}.csv")
            tr.to_csv(f"{OUT}/trades_{name}_{len(res['picks']) + 1}.csv", index=False)
        res["picks"].append(out)
        log("PICK", out["family"], out["params"], out["k"], out["rebalance"], out["regime"], out["trail"],
            "| design", {x: round(out["design"][x], 3) for x in ("cagr", "max_dd", "pf")},
            "| valid", {x: round(out["validation"][x], 3) for x in ("cagr", "max_dd", "pf")})
    json.dump(res, open(f"{OUT}/results.json", "w"), indent=1, default=str)
    log("done", round(time.time() - t0), "s")


if __name__ == "__main__":
    main()
