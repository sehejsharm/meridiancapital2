"""Search agent A: crypto spot strategies for a Rs 50,000 account (target >50% CAGR, DD better than -40%, PF > 1.2).

Protocol
  * LOCKBOX: data truncated at 2025-12-31 right after loading; nothing on/after 2026-01-01 is ever touched.
  * Design 2019-01-01..2022-12-31 for every choice. Validation 2023-01-01..2025-12-31: the top 3 design picks
    (best of three different families) are run once each; nothing is re-tuned afterwards.
  * Universe fixed without hindsight: the coins that were top-10 by market cap on 1 Jan 2019 and have Yahoo data
    (BTC, ETH, XRP, BCH, EOS, XLM, LTC, TRX, ADA, BSV, BNB, XMR). SOL/DOGE/LINK are excluded (later winners).
  * Signals at close t, executed at close t+1, P&L from t+1. Costs 0.25% + 0.10% slippage = 0.35% per side of turnover.
    Spot only, gross exposure <= 1x, cash earns 0. 365-day year. Not modelled: 30% tax on gains, 1% TDS.

Run: PYTHONPATH=. python -m research_loop.search_crypto
"""
from __future__ import annotations

import itertools
import json
import os

import numpy as np
import pandas as pd

CACHE, OUT = "data/cache/crypto", "reports/search/crypto"
UNIVERSE = ["BTC", "ETH", "XRP", "BCH", "EOS", "XLM", "LTC", "TRX", "ADA", "BSV", "BNB", "XMR"]
LOCK = pd.Timestamp("2026-01-01")
DESIGN, VALID = ("2019-01-01", "2022-12-31"), ("2023-01-01", "2025-12-31")
COST = 0.0035
CAPITAL = 50_000


def load() -> pd.DataFrame:
    px = {}
    for s in UNIVERSE:
        d = pd.read_parquet(f"{CACHE}/{s}.parquet")
        d = d[d.index < LOCK]                                   # lockbox: truncate immediately
        px[s] = d.close[~d.index.duplicated()]
    P = pd.DataFrame(px).sort_index()
    P = P[P.index < LOCK]
    return P.asfreq("D").ffill(limit=3)


# ----------------------------------------------------------------------------- engine
def run_weights(W: pd.DataFrame, P: pd.DataFrame) -> pd.DataFrame:
    """W: weights decided at close t. Executed at close t+1, earning from t+1 to t+2."""
    R = P.pct_change(fill_method=None).fillna(0.0)
    held = W.shift(1).fillna(0.0)                 # position after execution at close t+1 (index t+1)
    pos = held.shift(1).fillna(0.0)               # position earning the return of day t+2
    gross = (pos * R).sum(axis=1)
    turn = (held - held.shift(1).fillna(0.0)).abs().sum(axis=1)
    cost = turn * COST
    return pd.DataFrame({"ret": gross - cost, "gross": gross, "turnover": turn, "expo": held.abs().sum(axis=1)})


def trades_pf(W: pd.Series, P: pd.Series) -> tuple[float, int]:
    """PF on closed round trips for a single-asset 0/1(ish) book, net of costs."""
    held = W.shift(1).fillna(0.0)
    on = held > 0
    starts = on & ~on.shift(1, fill_value=False)
    ends = ~on & on.shift(1, fill_value=False)
    s_idx, e_idx = list(held.index[starts]), list(held.index[ends])
    pnl = []
    for s in s_idx:
        e = next((x for x in e_idx if x > s), None)
        if e is None:
            continue
        pnl.append(P[e] / P[s] - 1 - 2 * COST)
    pnl = np.array(pnl)
    if len(pnl) == 0 or (pnl < 0).sum() == 0:
        return (np.inf if len(pnl) else np.nan), len(pnl)
    return float(pnl[pnl > 0].sum() / -pnl[pnl < 0].sum()), len(pnl)


def metrics(r: pd.Series, a: str, b: str) -> dict:
    r = r[a:b]
    eq = (1 + r).cumprod()
    yrs = len(r) / 365
    dd = float((eq / eq.cummax() - 1).min())
    wk = (1 + r).resample("W").prod() - 1
    pfw = float(wk[wk > 0].sum() / -wk[wk < 0].sum()) if (wk < 0).any() else np.inf
    yearly = {str(y): float((1 + g).prod() - 1) for y, g in r.groupby(r.index.year)}
    return {"cagr": float(eq.iloc[-1] ** (1 / yrs) - 1), "max_dd": dd, "pf_weekly": pfw,
            "sharpe": float(r.mean() / r.std() * np.sqrt(365)) if r.std() > 0 else 0.0,
            "yearly": yearly, "rs50k_end": float(CAPITAL * eq.iloc[-1])}


# ----------------------------------------------------------------------------- signal families
def sma(x, n):
    return x.rolling(n, min_periods=n).mean()


def vol_scale(W: pd.DataFrame, P: pd.DataFrame, target: float | None, look: int = 30) -> pd.DataFrame:
    if target is None:
        return W
    R = P.pct_change(fill_method=None)
    port = (W.shift(1) * R).sum(axis=1)                          # realised vol of the unscaled book (lagged)
    vol = port.rolling(look, min_periods=look).std() * np.sqrt(365)
    k = (target / vol).clip(upper=1.0).fillna(0.0)
    return W.mul(k, axis=0)


def single_trend(P, sym, kind, a, b, vt):
    x = P[sym]
    if kind == "sma_cross":
        sig = (sma(x, a) > sma(x, b)).astype(float)
    elif kind == "above_sma":
        sig = (x > sma(x, a)).astype(float)
    elif kind == "donchian":
        hi, lo = x.rolling(a).max().shift(1), x.rolling(b).min().shift(1)
        s = pd.Series(np.nan, index=x.index)
        s[x > hi] = 1.0
        s[x < lo] = 0.0
        sig = s.ffill().fillna(0.0)
    elif kind == "tsmom":
        sig = (x / x.shift(a) - 1 > 0).astype(float)
    W = pd.DataFrame(0.0, index=P.index, columns=P.columns)
    W[sym] = sig.where(x.notna(), 0.0)
    return vol_scale(W, P, vt)


def basket_trend(P, n, regime, vt):
    """Equal-weight across coins whose price is above their n-day SMA; optional BTC regime filter."""
    above = (P > sma(P, n)) & P.notna()
    if regime:
        above = above & (P["BTC"] > sma(P["BTC"], regime)).values[:, None]
    k = above.sum(axis=1).replace(0, np.nan)
    W = above.astype(float).div(len(P.columns), axis=0)     # 1/N each -> scales down when few are on
    return vol_scale(W.fillna(0.0), P, vt)


def xs_mom(P, look, k, reb, regime, vt, abs_filter):
    """Top-k by look-day return every `reb` days; hold only if BTC > SMA(regime) (if set) and own momentum > 0."""
    mom = P / P.shift(look) - 1
    W = pd.DataFrame(np.nan, index=P.index, columns=P.columns)
    btc_on = (P["BTC"] > sma(P["BTC"], regime)) if regime else pd.Series(True, index=P.index)
    for i, d in enumerate(P.index):
        if i % reb:
            continue
        m = mom.loc[d].dropna()
        row = pd.Series(0.0, index=P.columns)
        if len(m) >= k and btc_on.loc[d]:
            top = m.nlargest(k)
            if abs_filter:
                top = top[top > 0]
            row[top.index] = 1.0 / k
        W.loc[d] = row
    W = W.ffill().fillna(0.0)
    if regime:   # regime exit is checked daily, not only on rebalance days
        W = W.mul(btc_on.astype(float), axis=0)
    return vol_scale(W, P, vt)


# ----------------------------------------------------------------------------- search
def main():
    os.makedirs(OUT, exist_ok=True)
    P = load()
    assert P.index.max() < LOCK
    rows, books = [], {}

    def add(fam, params, W, single=None):
        bt = run_weights(W, P)
        m = metrics(bt.ret, *DESIGN)
        tpf, ntr = np.nan, 0
        if single:
            Wd = W[single][DESIGN[0]:DESIGN[1]]
            tpf, ntr = trades_pf(Wd, P[single][DESIGN[0]:DESIGN[1]])
        turn_yr = float(bt.turnover[DESIGN[0]:DESIGN[1]].sum() / 4)
        key = f"{fam} {params}"
        rows.append({"family": fam, "params": json.dumps(params), "key": key, **{k: v for k, v in m.items() if k != "yearly"},
                     "pf_trades": tpf, "trades_design": ntr, "turnover_per_year": turn_yr})
        books[key] = (fam, params, W, single)

    vts = [None, 0.4, 0.6, 0.8]
    for sym in ["BTC", "ETH"]:
        for (a, b), vt in itertools.product([(10, 30), (20, 50), (20, 100), (50, 200), (10, 100)], vts):
            add(f"{sym} sma_cross", {"sym": sym, "fast": a, "slow": b, "vol_target": vt}, single_trend(P, sym, "sma_cross", a, b, vt), sym if vt is None else None)
        for a, vt in itertools.product([20, 50, 100, 150, 200], vts):
            add(f"{sym} above_sma", {"sym": sym, "n": a, "vol_target": vt}, single_trend(P, sym, "above_sma", a, 0, vt), sym if vt is None else None)
        for (a, b), vt in itertools.product([(20, 10), (50, 20), (100, 50), (20, 20), (55, 20)], vts):
            add(f"{sym} donchian", {"sym": sym, "entry": a, "exit": b, "vol_target": vt}, single_trend(P, sym, "donchian", a, b, vt), sym if vt is None else None)
        for a, vt in itertools.product([14, 30, 60, 90, 180], vts):
            add(f"{sym} tsmom", {"sym": sym, "look": a, "vol_target": vt}, single_trend(P, sym, "tsmom", a, 0, vt), sym if vt is None else None)
    for n, reg, vt in itertools.product([20, 50, 100, 200], [None, 50, 100, 200], vts):
        add("basket trend", {"n": n, "btc_regime": reg, "vol_target": vt}, basket_trend(P, n, reg, vt))
    for look, k, reb, reg, vt, af in itertools.product([7, 14, 30, 60, 90], [1, 2, 3], [7, 14], [None, 50, 100], [None, 0.6], [False, True]):
        add("xs momentum", {"look": look, "k": k, "rebalance_days": reb, "btc_regime": reg, "vol_target": vt, "abs_filter": af},
            xs_mom(P, look, k, reb, reg, vt, af))
    g = pd.DataFrame(rows)
    g.to_csv(f"{OUT}/design_grid.csv", index=False)
    g["pf_gate"] = np.where(g.pf_trades.notna(), np.minimum(g.pf_trades, g.pf_weekly), g.pf_weekly)
    ok = g[(g.max_dd > -0.40) & (g.pf_gate > 1.2)]
    pool = ok if len(ok) >= 3 else g.assign(calmar=g.cagr / -g.max_dd).sort_values("calmar", ascending=False)
    pool = pool.sort_values("cagr", ascending=False)
    # top 3 = best of three different family groups (single-asset trend, basket trend, xs momentum) where available
    group = lambda f: "single" if f.split(" ")[0] in ("BTC", "ETH") else f  # noqa: E731
    picks, seen = [], set()
    for r in pool.itertuples():
        if group(r.family) in seen:
            continue
        picks.append(r.key)
        seen.add(group(r.family))
        if len(picks) == 3:
            break
    for r in pool.itertuples():
        if len(picks) == 3:
            break
        if r.key not in picks:
            picks.append(r.key)
    out = {"n_configs": int(len(g)), "n_pass_design": int(len(ok)),
           "n_pass_design_50": int(((g.max_dd > -0.40) & (g.pf_gate > 1.2) & (g.cagr > 0.5)).sum()),
           "universe": UNIVERSE, "costs_per_side": COST, "top3": []}
    for key in picks:                                   # validation: run once each
        fam, params, W, single = books[key]
        bt = run_weights(W, P)
        d, v = metrics(bt.ret, *DESIGN), metrics(bt.ret, *VALID)
        tpf_v = trades_pf(W[single][VALID[0]:VALID[1]], P[single][VALID[0]:VALID[1]]) if single else (np.nan, 0)
        tpf_d = trades_pf(W[single][DESIGN[0]:DESIGN[1]], P[single][DESIGN[0]:DESIGN[1]]) if single else (np.nan, 0)
        out["top3"].append({"family": fam, "params": params, "design": d, "validation": v,
                            "pf_trades_design": tpf_d[0], "trades_design": tpf_d[1], "pf_trades_valid": tpf_v[0], "trades_valid": tpf_v[1],
                            "avg_exposure_valid": float(bt.expo[VALID[0]:VALID[1]].mean()),
                            "turnover_per_year_valid": float(bt.turnover[VALID[0]:VALID[1]].sum() / 3)})
        bt.ret.to_frame("ret")[:"2025-12-31"].to_csv(f"{OUT}/daily_{len(out['top3'])}.csv")
    # buy-and-hold BTC reference
    bh = pd.DataFrame(0.0, index=P.index, columns=P.columns)
    bh["BTC"] = 1.0
    rb = run_weights(bh, P).ret
    out["btc_buy_hold"] = {"design": metrics(rb, *DESIGN), "validation": metrics(rb, *VALID)}
    json.dump(out, open(f"{OUT}/results.json", "w"), indent=1, default=lambda o: None if (isinstance(o, float) and np.isnan(o)) else str(o))
    print("configs", out["n_configs"], "pass design", out["n_pass_design"], "pass incl 50%", out["n_pass_design_50"])
    for t in out["top3"]:
        d, v = t["design"], t["validation"]
        print(t["family"], t["params"])
        print(f"   design CAGR {d['cagr']:.1%} DD {d['max_dd']:.1%} PFw {d['pf_weekly']:.2f} PFtr {t['pf_trades_design']} | "
              f"valid CAGR {v['cagr']:.1%} DD {v['max_dd']:.1%} PFw {v['pf_weekly']:.2f} PFtr {t['pf_trades_valid']} | valid yearly "
              + ", ".join(f"{y} {x:.0%}" for y, x in v["yearly"].items()))
    b = out["btc_buy_hold"]
    print(f"BTC B&H design CAGR {b['design']['cagr']:.1%} DD {b['design']['max_dd']:.1%} | valid CAGR {b['validation']['cagr']:.1%} DD {b['validation']['max_dd']:.1%}")


if __name__ == "__main__":
    main()
