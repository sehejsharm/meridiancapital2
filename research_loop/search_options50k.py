"""Search agent D: defined-risk DIRECTIONAL index-option structures for a Rs 50,000 account (NIFTY, BANKNIFTY).

Structures (one trade per expiry, entered n sessions before expiry at the official close, side from a signal known
at that close; d=+1 bullish, -1 bearish, 0 = no trade):
  long_k{k}       buy CE (bull) / PE (bear) at spot +/- k*EM
  debit_w{w}      buy ATM CE / PE, sell the same type w*EM further out (bull call / bear put spread)
  credit_k{k}_w{w} sell CE/PE k*EM out (bear call / bull put), buy w*EM further out
  vixswitch       VIX percentile >= 0.5: credit_k0.5_w1 ; else debit_w1
Exits: hold to cash settlement, or managed at daily closes only (debit: +100% / -50% of debit; credit: 50% of credit
captured / loss of 1x credit).
Costs, slippage, lot sizes and fills come from research_loop/fo_options.py (closing-price fills, exercise STT on long
ITM legs at expiry, date-aware STT/exchange fees, slippage max(Rs 0.25-0.5, 1-1.5%) per leg per side).

Sizing: Rs 50,000 at the start of each period, lots = floor(0.8 * equity / (max loss per lot)); skipped if 0.
Protocol: LOCKBOX - nothing with entry or expiry >= 2026-01-01 is ever built. Design 2019-2022 selects; top 3 are run once
on validation 2023-2025.

Run: PYTHONPATH=. python -m research_loop.search_options50k
"""
from __future__ import annotations

import itertools
import json
import os
import pickle
import time

import numpy as np
import pandas as pd

from research_loop.fo_options import SLIP, leg_cost, lot_size

OUT = "reports/search/options50k"
LOCK = pd.Timestamp("2026-01-01")
DESIGN = (pd.Timestamp("2019-01-01"), pd.Timestamp("2022-12-31"))
VALID = (pd.Timestamp("2023-01-01"), pd.Timestamp("2025-12-31"))
CAP, UTIL = 50_000.0, 0.8
TARGET = {"cagr": 0.50, "max_dd": -0.40, "pf": 1.2}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ----------------------------------------------------------------------------- data
def spot(sym):
    s = pd.read_parquet(f"data/cache/idx/{sym}.parquet").close
    s.index = pd.to_datetime(s.index).astype("datetime64[us]")
    return s[s.index < LOCK]


def signals(s: pd.Series, vix: pd.Series) -> dict[str, pd.Series]:
    """Direction known at each close (+1 / -1 / 0)."""
    r = s.pct_change()
    sma = lambda n: s.rolling(n).mean()  # noqa: E731
    d = s.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    rs = up.ewm(alpha=0.5, adjust=False).mean() / dn.ewm(alpha=0.5, adjust=False).mean()
    rsi2 = 100 - 100 / (1 + rs)
    r3 = s.pct_change(3)
    z3 = r3 / r3.rolling(60).std()
    v = vix.reindex(s.index).ffill()
    vpct = v.rolling(252, min_periods=120).apply(lambda a: (a[:-1] < a[-1]).mean(), raw=True)
    sg = lambda b: pd.Series(np.where(b, 1.0, -1.0), index=s.index)  # noqa: E731
    out = {
        "trend10": sg(s > sma(10)), "trend20": sg(s > sma(20)), "trend50": sg(s > sma(50)),
        "xover5_20": sg(sma(5) > sma(20)),
        "rsi2_mr": pd.Series(np.select([rsi2 < 15, rsi2 > 85], [1.0, -1.0], 0.0), index=s.index),
        "z3_mr": pd.Series(np.select([z3 < -1, z3 > 1], [1.0, -1.0], 0.0), index=s.index),
        "mom1": np.sign(r).fillna(0.0), "rev1": -np.sign(r).fillna(0.0), "mom3": np.sign(r3).fillna(0.0),
        "always_bull": pd.Series(1.0, index=s.index),
    }
    t20 = out["trend20"]
    out["trend20_vixlo"] = t20.where(vpct < 0.5, 0.0)
    out["trend20_vixhi"] = t20.where(vpct >= 0.5, 0.0)
    # warm-up rows -> no trade
    warm = sma(50).isna() | z3.isna()
    for k in out:
        out[k] = out[k].where(~warm, 0.0)
    return out, vpct


def build(C, S, n):
    """Per-expiry snapshots: entry chain (traded strikes/prices), path chains (close or settle), settlement spot."""
    dates = pd.DatetimeIndex(C.dates)
    trades, last_x = [], pd.Timestamp("1900-01-01")
    for x in C.expiries:
        x = pd.Timestamp(x)
        if x >= LOCK or x < DESIGN[0]:
            continue
        ix = dates.searchsorted(x)
        if ix >= len(dates) or dates[ix] != x or ix - n < 0:
            continue
        e = dates[ix - n]
        if e <= last_x or e not in S.index or x not in S.index:
            continue
        ch = C.get(e, x)
        if ch is None:
            continue
        s0 = float(S[e])
        lot = lot_size(C.sym, e, float(ch.lot.dropna().iloc[0]) if ch.lot.notna().any() else np.nan)
        allk = ch.index.get_level_values(1).unique().values
        atm = float(allk[np.argmin(np.abs(allk - s0))])
        tr = ch[(ch.contracts > 0) & (ch.close > 0)]
        px = {(o, float(k)): float(c) for (o, k), c in tr.close.items()}
        if ("CE", atm) not in px or ("PE", atm) not in px:
            continue
        em = px[("CE", atm)] + px[("PE", atm)]
        ks = {o: np.sort(np.array([k for (oo, k) in px if oo == o])) for o in ("CE", "PE")}
        lo, hi = s0 * 0.8, s0 * 1.2
        path = []
        for j in range(ix - n + 1, ix):
            cj = C.get(dates[j], x)
            if cj is None:
                continue
            cj = cj[(cj.index.get_level_values(1) >= lo) & (cj.index.get_level_values(1) <= hi)]
            p = np.where((cj.contracts > 0) & (cj.close > 0), cj.close, cj.settle)
            path.append((dates[j], {(o, float(k)): float(v) for (o, k), v in zip(cj.index, p)}))
        trades.append({"e": e, "x": x, "s0": s0, "sx": float(S[x]), "lot": lot, "atm": atm, "em": em,
                       "px": px, "ks": ks, "path": path})
        last_x = x
    return trades


def pick(arr, target, side):
    if side == "up":
        i = np.searchsorted(arr, target, "left")
        return float(arr[i]) if i < len(arr) else np.nan
    i = np.searchsorted(arr, target, "right") - 1
    return float(arr[i]) if i >= 0 else np.nan


# ----------------------------------------------------------------------------- one config
def legs_for(t, d, struct):
    """Return [(opt, strike, q)] with q=+1 long, -1 short, or None if not constructible."""
    s0, em, atm, ks = t["s0"], t["em"], t["atm"], t["ks"]
    o = "CE" if d > 0 else "PE"
    side = "up" if d > 0 else "down"
    kind = struct[0]
    if kind == "long":
        k = atm if struct[1] == 0 else pick(ks[o], s0 + d * struct[1] * em, side)
        return [(o, k, 1)]
    if kind == "debit":
        k2 = pick(ks[o], atm + d * struct[1] * em, side)
        return [(o, atm, 1), (o, k2, -1)] if k2 != atm else None
    if kind == "credit":
        o = "PE" if d > 0 else "CE"                       # bull put / bear call
        side = "down" if d > 0 else "up"
        k1 = atm if struct[1] == 0 else pick(ks[o], s0 - d * struct[1] * em, side)
        k2 = pick(ks[o], k1 - d * struct[2] * em, side)
        return [(o, k1, -1), (o, k2, 1)] if k2 != k1 else None
    raise ValueError(struct)


def evaluate(trades, sym, sig, struct, exit_, slip_mult=1.0, vpct=None):
    sa, sp = SLIP[sym]
    rows = []
    for t in trades:
        d = sig.get(t["e"], 0.0)
        if d == 0 or not np.isfinite(d):
            continue
        st = struct
        if struct[0] == "vixswitch":
            vp = vpct.get(t["e"], np.nan) if vpct is not None else np.nan
            if not np.isfinite(vp):
                continue
            st = ("credit", 0.5, 1.0) if vp >= 0.5 else ("debit", 1.0)
        legs = legs_for(t, d, st)
        if legs is None or any(not np.isfinite(k) for _, k, _ in legs):
            continue
        p0 = [t["px"].get((o, k)) for o, k, _ in legs]
        if any(p is None for p in p0):
            continue
        fills = [max(p + max(sa, sp * p) * slip_mult if q > 0 else p - max(sa, sp * p) * slip_mult, 0.0)
                 for p, (_, _, q) in zip(p0, legs)]
        net = sum(q * f for f, (_, _, q) in zip(fills, legs))           # >0 debit paid, <0 credit received
        cost = sum(leg_cost(f, "BUY" if q > 0 else "SELL", t["e"], t["lot"]) for f, (_, _, q) in zip(fills, legs))
        if net > 0:
            maxloss = net + cost
        else:
            width = abs(legs[0][1] - legs[1][1])
            maxloss = width + net + cost
        if maxloss <= 0:
            continue
        exit_px, reason = None, "expiry"
        if exit_ == "managed":
            for dd, pj in t["path"]:
                pv = [pj.get((o, k)) for o, k, _ in legs]
                if any(p is None for p in pv):
                    continue
                val = sum(q * p for p, (_, _, q) in zip(pv, legs))
                if net > 0:
                    hit = val >= 2 * net or val <= 0.5 * net
                else:
                    c = -net
                    hit = (-val) - c >= c or (-val) <= 0.5 * c
                if hit:
                    exit_px = [max(p - max(sa, sp * p) * slip_mult, 0.0) if q > 0 else p + max(sa, sp * p) * slip_mult
                               for p, (_, _, q) in zip(pv, legs)]
                    cost += sum(leg_cost(p, "SELL" if q > 0 else "BUY", dd, t["lot"]) for p, (_, _, q) in zip(exit_px, legs))
                    reason = "managed"
                    break
        if exit_px is None:
            sx = t["sx"]
            exit_px = [max(sx - k, 0.0) if o == "CE" else max(k - sx, 0.0) for o, k, _ in legs]
            cost += sum(0.00125 * p for p, (_, _, q) in zip(exit_px, legs) if q > 0 and p > 0)
        pnl = sum(q * (xp - f) for xp, f, (_, _, q) in zip(exit_px, fills, legs)) - cost
        rows.append((t["e"], t["x"], d, pnl, maxloss, t["lot"], reason))
    return rows


def sim(rows, a, b, cap=CAP):
    rows = [r for r in rows if a <= r[1] <= b and r[0] >= a]
    eq, curve, pnl_rs, taken, skipped, yearly = cap, [cap], [], 0, 0, {}
    for e, x, d, pnl, ml, lot, reason in rows:
        n = int(UTIL * eq // (ml * lot)) if eq > 0 else 0
        if n <= 0:
            skipped += 1
            continue
        p = n * pnl * lot
        start = eq
        eq += p
        taken += 1
        pnl_rs.append(p)
        curve.append(eq)
        y = str(x.year)
        yy = yearly.setdefault(y, {"start": start, "pnl_rs": 0.0, "trades": 0})
        yy["pnl_rs"] += p
        yy["trades"] += 1
        yy["end"] = eq
        if eq <= 0:
            break
    yrs = (b - a).days / 365.25
    c = np.array(curve)
    dd = float((c / np.maximum.accumulate(c) - 1).min())
    pr = np.array(pnl_rs) if pnl_rs else np.array([0.0])
    win, loss = pr[pr > 0].sum(), -pr[pr < 0].sum()
    for y in yearly.values():
        y["ret"] = y["end"] / y["start"] - 1 if y["start"] > 0 else -1.0
    return {"end": float(eq), "cagr": float((eq / cap) ** (1 / yrs) - 1) if eq > 0 else -1.0, "max_dd": dd,
            "pf": float(win / loss) if loss > 0 else (float("inf") if win > 0 else 0.0), "trades": taken, "skipped": skipped,
            "trades_per_year": taken / yrs, "win_rate": float((pr > 0).mean()) if taken else 0.0,
            "worst_rs": float(pr.min()), "best_rs": float(pr.max()),
            "yearly": {k: {"ret": v["ret"], "pnl_rs": v["pnl_rs"], "trades": v["trades"]} for k, v in yearly.items()}}


def meets(s):
    return s["cagr"] > TARGET["cagr"] and s["max_dd"] > TARGET["max_dd"] and s["pf"] > TARGET["pf"]


STRUCTS = [("long", 0.0), ("long", 0.5), ("debit", 0.5), ("debit", 1.0),
           ("credit", 0.0, 0.5), ("credit", 0.0, 1.0), ("credit", 0.5, 0.5), ("credit", 0.5, 1.0), ("vixswitch",)]
EXITS = ["hold", "managed"]
NS = [1, 2, 3, 5]


def sname(st):
    return "_".join(str(x) for x in st)


def main():
    os.makedirs(OUT, exist_ok=True)
    vix = pd.read_parquet("data/cache/idx/VIX.parquet").close
    vix.index = pd.to_datetime(vix.index).astype("datetime64[us]")
    vix = vix[vix.index < LOCK]
    grid, cache = [], {}
    for sym in ("NIFTY", "BANKNIFTY"):
        # local pickle written by research_loop/fo_study.py in this repo (never downloaded)
        C = pickle.load(open(f"data/cache/chains_{sym}.pkl", "rb"))
        S = spot(sym)
        sigs, vpct = signals(S, vix)
        sigd = {k: v.to_dict() for k, v in sigs.items()}
        vpd = vpct.to_dict()
        for n in NS:
            trades = build(C, S, n)
            assert all(t["x"] < LOCK and t["e"] < LOCK for t in trades)
            cache[(sym, n)] = trades
            log(sym, "n", n, "expiries", len(trades))
            for (sn, sig), st, ex in itertools.product(sigd.items(), STRUCTS, EXITS):
                rows = evaluate([t for t in trades if t["x"] <= DESIGN[1]], sym, sig, st, ex, vpct=vpd)
                s = sim(rows, *DESIGN)
                s.pop("yearly")
                grid.append({"sym": sym, "n": n, "signal": sn, "struct": sname(st), "exit": ex, **s})
        del C
        log(sym, "done, configs so far", len(grid))
    g = pd.DataFrame(grid)
    g.to_csv(f"{OUT}/design_grid.csv", index=False)
    ok = g[(g.pf > TARGET["pf"]) & (g.max_dd > TARGET["max_dd"]) & (g.trades >= 30)]
    log("configs", len(g), "meet design targets (excl. CAGR)", len(ok), "meet all three in design", int((ok.cagr > TARGET["cagr"]).sum()))
    ranked = (ok if len(ok) else g[g.trades >= 30]).sort_values("cagr", ascending=False)
    picks, seen = [], set()
    for r in ranked.itertuples():
        key = (r.sym, r.signal, r.struct.split("_")[0])
        if key in seen:
            continue
        seen.add(key)
        picks.append(r)
        if len(picks) == 3:
            break
    res = {"n_configs": int(len(g)), "n_design_pf_dd_ok": int(len(ok)), "n_design_all_three": int((ok.cagr > TARGET["cagr"]).sum()),
           "targets": TARGET, "lockbox": "entries/expiries >= 2026-01-01 never built", "picks": []}
    sts = {sname(s): s for s in STRUCTS}
    for r in picks:
        trades = cache[(r.sym, r.n)]
        S = spot(r.sym)
        sigs, vpct = signals(S, vix)
        sig, vpd = sigs[r.signal].to_dict(), vpct.to_dict()
        out = {"rule": {"sym": r.sym, "n_sessions_before_expiry": int(r.n), "signal": r.signal, "structure": r.struct, "exit": r.exit}}
        for per, (a, b) in (("design", DESIGN), ("validation", VALID)):
            tt = [t for t in trades if a <= t["x"] <= b]
            for sm in (1.0, 2.0):
                s = sim(evaluate(tt, r.sym, sig, sts[r.struct], r.exit, slip_mult=sm, vpct=vpd), a, b)
                s["meets_all"] = meets(s)
                out[f"{per}{'' if sm == 1 else '_slip2x'}"] = s
        res["picks"].append(out)
        log("PICK", out["rule"])
        for k in ("design", "design_slip2x", "validation", "validation_slip2x"):
            s = out[k]
            log(f"   {k:18s} end {s['end']:>11,.0f} CAGR {s['cagr']:7.1%} DD {s['max_dd']:7.1%} PF {s['pf']:.2f} tr/yr {s['trades_per_year']:.0f} "
                f"worst {s['worst_rs']:,.0f} meets {s['meets_all']}")
        log("   validation yearly", {y: round(v["ret"], 3) for y, v in out["validation"]["yearly"].items()})
    json.dump(res, open(f"{OUT}/results.json", "w"), indent=1, default=str)
    top = g.sort_values("cagr", ascending=False).head(15)
    log("top design rows (any constraint)\n" + top[["sym", "n", "signal", "struct", "exit", "cagr", "max_dd", "pf", "trades"]].round(3).to_string())


if __name__ == "__main__":
    main()
