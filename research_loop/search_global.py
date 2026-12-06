"""Search agent B: US/global ETF strategies (incl. 3x leveraged ETFs) for an Indian investor (LRS), returns in INR.

Protocol
--------
* LOCKBOX: nothing on/after 2026-01-01 is loaded (data truncated at 2025-12-31 on load).
* Design 2010-03-12 .. 2022-12-31 (common start once SOXL trades): all tuning and selection.
* Validation 2023-01-01 .. 2025-12-31: top 3 design picks (best per family, ranked by design CAGR among those meeting
  DD > -40% and PF > 1.2 on design), each run once. No re-tuning after.
* Signals at close t, positions taken at close t+1 (earn from t+1 -> t+2). Costs 0.10% per side + 0.05% slippage on
  turnover. Returns converted to INR with USDINR (INR=X). Indian tax, LRS/TCS and remittance fees are NOT modelled.

Run: PYTHONPATH=. python -m research_loop.search_global
"""
from __future__ import annotations

import itertools
import json
import os

import numpy as np
import pandas as pd

D = "data/cache/global"
OUT = "reports/search/global"
LOCK = pd.Timestamp("2026-01-01")
DES = ("2010-03-12", "2022-12-31")
VAL = ("2023-01-01", "2025-12-31")
COST = 0.0015
CAP = 50_000
SYMS = ["QQQ", "SPY", "SMH", "TQQQ", "UPRO", "SOXL", "TECL", "TMF", "TLT", "GLD", "UGL", "BIL", "INR=X"]
UNDER = {"TQQQ": "QQQ", "TECL": "QQQ", "UPRO": "SPY", "SOXL": "SMH"}


def load():
    adj, raw = {}, {}
    for s in SYMS:
        df = pd.read_parquet(f"{D}/{s.replace('=', '_')}.parquet")
        df = df[df.index < LOCK]                               # lockbox
        adj[s], raw[s] = df.adj, df.close
    A, R = pd.DataFrame(adj), pd.DataFrame(raw)
    idx = A.dropna(subset=["SOXL", "TQQQ"]).index
    A, R = A.reindex(idx).ffill(), R.reindex(idx).ffill()
    fx = A.pop("INR=X")
    R.pop("INR=X")
    assert A.index.max() < LOCK
    return A, R, fx


# --------------------------------------------------------------------------- engine
def backtest(W: pd.DataFrame, A: pd.DataFrame, fx: pd.Series, start, end) -> pd.Series:
    """W: target weights decided at close t (rows sum <= 1, remainder in cash earning 0 beyond BIL if used).
    Held from close t+1. Daily INR return series over [start, end]."""
    W = W.reindex(A.index).fillna(0.0)
    held = W.shift(1).fillna(0.0)                      # position established at close t+1 ...
    pos = held.shift(1).fillna(0.0)                    # ... earns the t+1 -> t+2 return
    r = A[W.columns].pct_change().fillna(0.0)
    usd = (pos * r).sum(axis=1)
    turn = (held - held.shift(1).fillna(0.0)).abs().sum(axis=1)
    usd = usd - turn * COST
    fxr = fx.pct_change().fillna(0.0)
    inr = (1 + usd) * (1 + fxr) - 1                     # all capital sits in USD after remittance (cash too)
    out = inr[start:end]
    out.attrs["turn"] = turn[start:end]
    return out


def trades_pf(W: pd.DataFrame, daily: pd.Series) -> tuple[float, int]:
    """PF over closed 'in-market' spells of a single risky asset (weight change events delimit trades)."""
    w = W.reindex(daily.index).fillna(0.0).shift(2).fillna(0.0)
    key = w.round(6).astype(str).agg("|".join, axis=1)
    spell = (key != key.shift()).cumsum()
    g = (1 + daily).groupby(spell).prod() - 1
    active = key.groupby(spell).first().map(lambda k: any(float(x) > 0 for x in k.split("|")))
    g = g[active.values]
    win, loss = g[g > 0].sum(), -g[g < 0].sum()
    return (float(win / loss) if loss > 0 else float("inf")), int(len(g))


def stats(daily: pd.Series, W: pd.DataFrame | None = None) -> dict:
    eq = (1 + daily).cumprod()
    yrs = len(daily) / 252
    dd = float((eq / eq.cummax() - 1).min())
    wk = (1 + daily).resample("W-FRI").prod() - 1
    pfw = float(wk[wk > 0].sum() / -wk[wk < 0].sum())
    out = {"cagr": float(eq.iloc[-1] ** (1 / yrs) - 1), "max_dd": dd, "pf_weekly": pfw,
           "sharpe": float(daily.mean() / daily.std() * np.sqrt(252)),
           "yearly": {str(k): float(v) for k, v in ((1 + daily).groupby(daily.index.year).prod() - 1).items()},
           "turnover_per_year": float(daily.attrs.get("turn", pd.Series(0)).sum() / yrs) if "turn" in daily.attrs else None}
    if W is not None:
        pft, n = trades_pf(W, daily)
        out.update(pf_trades=pft, trades=n, trades_per_year=n / yrs)
    return out


# --------------------------------------------------------------------------- strategy families
def fam_trend(A, lev, sig, ma, buf, off):
    s = A[sig]
    m = s.rolling(ma).mean()
    state = pd.Series(np.nan, index=A.index)
    state[s > m * (1 + buf)] = 1.0
    state[s < m * (1 - buf)] = 0.0
    state = state.ffill().fillna(0.0).where(m.notna(), 0.0)
    W = pd.DataFrame(0.0, index=A.index, columns=sorted({lev, off}))
    W[lev] = state
    W[off] = W[off] + (1 - state) if off != lev else W[off]
    return W


def fam_dualmom(A, univ, look, k, absf, freq):
    univ = list(univ)
    mom = A[univ].pct_change(look)
    reb = A.index.to_series().resample(freq).last().dropna().values
    W = pd.DataFrame(np.nan, index=A.index, columns=univ + ["BIL"])
    for d in reb:
        d = pd.Timestamp(d)
        x = mom.loc[d].dropna()
        row = pd.Series(0.0, index=W.columns)
        if len(x):
            top = x.nlargest(k)
            for s, v in top.items():
                if absf and v <= 0:
                    row["BIL"] += 1 / k
                else:
                    row[s] += 1 / k
        else:
            row["BIL"] = 1.0
        W.loc[d] = row
    return W.ffill().fillna(0.0).loc[:, lambda w: w.columns]


def fam_voltarget(A, lev, tv, vl, use_ma):
    r = A[lev].pct_change()
    vol = r.rolling(vl).std() * np.sqrt(252)
    w = (tv / vol).clip(upper=1.0)
    if use_ma:
        u = A[UNDER[lev]]
        w = w.where(u > u.rolling(200).mean(), 0.0)
    w = w.fillna(0.0)
    # rebalance only weekly (Fridays) to keep turnover sane
    w = w.where(w.index.dayofweek == 4).ffill().fillna(0.0)
    W = pd.DataFrame({lev: w, "BIL": 1 - w})
    return W


def fam_mix(A, eq_, bond, we, freq, use_ma):
    reb = A.index.to_series().resample(freq).last().dropna().values
    u = A[UNDER[eq_]]
    on = u > u.rolling(200).mean()
    W = pd.DataFrame(np.nan, index=A.index, columns=[eq_, bond, "BIL"])
    for d in reb:
        d = pd.Timestamp(d)
        if use_ma and not on.loc[d]:
            W.loc[d] = [0.0, 1 - we, we]
        else:
            W.loc[d] = [we, 1 - we, 0.0]
    if use_ma:   # trend exits also act immediately, not only at rebalance dates
        W.loc[~on & W[eq_].isna(), :] = np.nan
    W = W.ffill()
    if use_ma:
        off = ~on
        W.loc[off, "BIL"] = W.loc[off, "BIL"].fillna(0) + W.loc[off, eq_].fillna(0)
        W.loc[off, eq_] = 0.0
    return W.fillna(0.0)


def fam_trend_rot(A, lev, ma, look):
    """3x equity when underlying > MA; otherwise the better of TMF/UGL/BIL by `look`-day momentum (BIL if both < 0)."""
    u = A[UNDER[lev]]
    on = (u > u.rolling(ma).mean())
    mom = A[["TMF", "UGL"]].pct_change(look).fillna(-1.0)
    W = pd.DataFrame(0.0, index=A.index, columns=[lev, "TMF", "UGL", "BIL"])
    best = mom.idxmax(axis=1)
    bestv = mom.max(axis=1)
    for c in ["TMF", "UGL"]:
        W[c] = ((~on) & (best == c) & (bestv > 0)).astype(float)
    W[lev] = on.astype(float)
    W["BIL"] = 1 - W[[lev, "TMF", "UGL"]].sum(axis=1)
    # weekly decisions
    fri = pd.Series(W.index.dayofweek == 4, index=W.index)
    W = W.where(fri, axis=0).ffill().fillna(0.0)
    return W


def configs():
    cs = []
    for lev, sigt, ma, buf, off in itertools.product(["TQQQ", "UPRO", "SOXL", "TECL"], ["under", "self"],
                                                    [50, 100, 150, 200, 250], [0.0, 0.01, 0.03], ["BIL", "TLT", "GLD"]):
        cs.append(("trend", dict(lev=lev, sig=UNDER[lev] if sigt == "under" else lev, ma=ma, buf=buf, off=off)))
    univs = {"3x_eq": ("TQQQ", "UPRO", "SOXL", "TECL"), "3x_all": ("TQQQ", "UPRO", "SOXL", "TECL", "TMF", "UGL"),
             "3x_core": ("TQQQ", "UPRO", "TMF", "UGL")}
    for (un, u), look, k, absf, freq in itertools.product(univs.items(), [21, 63, 126, 252], [1, 2], [True, False], ["W-FRI", "ME"]):
        cs.append(("dualmom", dict(univ=u, uname=un, look=look, k=k, absf=absf, freq=freq)))
    for lev, tv, vl, use_ma in itertools.product(["TQQQ", "UPRO", "SOXL"], [0.2, 0.3, 0.4, 0.5, 0.6], [20, 60], [False, True]):
        cs.append(("voltarget", dict(lev=lev, tv=tv, vl=vl, use_ma=use_ma)))
    for eq_, we, freq, use_ma in itertools.product(["UPRO", "TQQQ"], [0.4, 0.55, 0.7], ["ME", "QE"], [False, True]):
        cs.append(("mix", dict(eq_=eq_, bond="TMF", we=we, freq=freq, use_ma=use_ma)))
    for lev, ma, look in itertools.product(["TQQQ", "UPRO", "SOXL", "TECL"], [100, 150, 200, 250], [21, 63, 126]):
        cs.append(("trend_rot", dict(lev=lev, ma=ma, look=look)))
    return cs


def build(A, fam, p):
    if fam == "trend":
        return fam_trend(A, p["lev"], p["sig"], p["ma"], p["buf"], p["off"])
    if fam == "dualmom":
        return fam_dualmom(A, p["univ"], p["look"], p["k"], p["absf"], p["freq"])
    if fam == "voltarget":
        return fam_voltarget(A, p["lev"], p["tv"], p["vl"], p["use_ma"])
    if fam == "mix":
        return fam_mix(A, p["eq_"], p["bond"], p["we"], p["freq"], p["use_ma"])
    if fam == "trend_rot":
        return fam_trend_rot(A, p["lev"], p["ma"], p["look"])
    raise ValueError(fam)


def describe(fam, p):
    if fam == "trend":
        return (f"Hold {p['lev']} while {p['sig']} closes above its {p['ma']}-day SMA (enter above SMA x (1+{p['buf']:.0%}), "
                f"exit below SMA x (1-{p['buf']:.0%})); otherwise hold {p['off']}.")
    if fam == "dualmom":
        return (f"{'Weekly' if p['freq'] == 'W-FRI' else 'Monthly'}: hold top {p['k']} of {list(p['univ'])} by {p['look']}-day return"
                f"{' (any with return <= 0 replaced by BIL)' if p['absf'] else ''}, equal weight.")
    if fam == "voltarget":
        return (f"Weekly: weight in {p['lev']} = min(1, {p['tv']:.0%} / {p['vl']}-day realised vol), rest BIL"
                f"{'; 0% when ' + UNDER[p['lev']] + ' < 200-day SMA' if p['use_ma'] else ''}.")
    if fam == "mix":
        return (f"{p['we']:.0%} {p['eq_']} / {1 - p['we']:.0%} TMF, rebalanced {'monthly' if p['freq'] == 'ME' else 'quarterly'}"
                f"{'; equity sleeve to BIL when ' + UNDER[p['eq_']] + ' < 200-day SMA' if p['use_ma'] else ''}.")
    if fam == "trend_rot":
        return (f"Weekly: hold {p['lev']} while {UNDER[p['lev']]} > {p['ma']}-day SMA; otherwise the better of TMF/UGL by "
                f"{p['look']}-day return (BIL if both negative).")


def whole_share_sim(W, A, R, fx, start, end, cap=CAP):
    """Rs 50k converted to USD at start; whole shares only, bought at each weight change (raw close price);
    holdings then grow with adjusted returns; leftover idle USD cash. Returns ending value in INR."""
    W = W.reindex(A.index).fillna(0.0)
    held = W.shift(1)[start:end]
    A2, R2, fx2 = A[start:end], R[start:end], fx[start:end]
    cash, val, prev = cap / fx2.iloc[0], pd.Series(0.0, index=W.columns), None
    for i, d in enumerate(held.index):
        if i > 0:
            val = val * (A2.loc[d, W.columns] / A2.iloc[i - 1][W.columns])
        tgt = held.loc[d]
        if not tgt.isna().any() and (prev is None or not np.allclose(tgt.values, prev.values)):
            nav = cash + val.sum()
            px = R2.loc[d, W.columns]
            new = np.floor(tgt * nav / px) * px
            cash = nav - new.sum() - (new - val).abs().sum() * COST
            val, prev = new, tgt
    return float((cash + val.sum()) * fx2.iloc[-1])


def main():
    os.makedirs(OUT, exist_ok=True)
    A, R, fx = load()
    cs = configs()
    rows = []
    for fam, p in cs:
        W = build(A, fam, p)
        d = backtest(W, A, fx, *DES)
        s = stats(d, W)
        rows.append({"family": fam, "params": {k: (list(v) if isinstance(v, tuple) else v) for k, v in p.items()},
                     "rule": describe(fam, p), **{k: v for k, v in s.items() if k != "yearly"}})
    g = pd.DataFrame(rows)
    g["pf_gate"] = np.where(g.family.isin(["dualmom", "mix", "voltarget"]), g.pf_weekly, g.pf_trades.fillna(g.pf_weekly))
    g["ok"] = (g.max_dd > -0.40) & (g.pf_gate > 1.2)
    g.drop(columns=["params"]).to_csv(f"{OUT}/design_grid.csv", index=False)
    ok = g[g.ok]
    per_fam = ok.sort_values("cagr", ascending=False).groupby("family").head(1)
    top3 = per_fam.sort_values("cagr", ascending=False).head(3)
    print("configs", len(g), "passing design gates", len(ok), "with CAGR>=50%", int((ok.cagr >= 0.5).sum()))
    print("best design CAGR overall (no gates):", g.sort_values("cagr", ascending=False).head(5)[["family", "rule", "cagr", "max_dd", "pf_gate"]].to_string())
    res = {"n_configs": int(len(g)), "n_pass_design": int(len(ok)), "n_pass_design_50": int((ok.cagr >= 0.5).sum()),
           "design": DES, "validation": VAL, "top3": []}
    for _, r in top3.iterrows():
        fam, p = r.family, next(pp for ff, pp in cs if ff == r.family and describe(ff, pp) == r.rule)
        W = build(A, fam, p)
        sd, sv = stats(backtest(W, A, fx, *DES), W), stats(backtest(W, A, fx, *VAL), W)
        meets = lambda s: bool(s["cagr"] > 0.5 and s["max_dd"] > -0.4 and (s.get("pf_trades") or s["pf_weekly"]) > 1.2)  # noqa: E731
        ent = {"family": fam, "rule": r.rule, "design": sd, "validation": sv,
               "meets_targets_design": meets(sd), "meets_targets_validation": meets(sv),
               "rs50k_whole_shares_validation_end": whole_share_sim(W, A, R, fx, *VAL),
               "rs50k_fractional_validation_end": float(CAP * (1 + backtest(W, A, fx, *VAL)).prod())}
        res["top3"].append(ent)
        print(f"\n[{fam}] {r.rule}\n  design: CAGR {sd['cagr']:.1%} DD {sd['max_dd']:.1%} PFw {sd['pf_weekly']:.2f} PFt {sd.get('pf_trades')}"
              f"\n  valid : CAGR {sv['cagr']:.1%} DD {sv['max_dd']:.1%} PFw {sv['pf_weekly']:.2f} PFt {sv.get('pf_trades')} yearly {sv['yearly']}"
              f"\n  Rs50k frac end {ent['rs50k_fractional_validation_end']:,.0f} whole {ent['rs50k_whole_shares_validation_end']:,.0f}")
    json.dump(res, open(f"{OUT}/results.json", "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
