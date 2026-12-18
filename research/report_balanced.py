"""Full backtest report for Akshaya Nidhi, the round-17 "balanced" portfolio: 65% momentum (round 16, 3 tranches) and 35%
gold-trend (GOLDBEES while above its 200-day SMA, else cash), rebalanced monthly, Rs 50,000.

Writes reports/balanced/: index.html (charts and tables), equity.csv (daily), monthly.csv, trades.csv,
gold_switches.csv, drawdowns.csv, metrics.csv.

Run with MERIDIAN_DATA=/home/user/meridian_fwd (set END to the data's last day).
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom4 as Q
from research import mom5 as F
from research import sleeves as SL

OUT = os.path.join(os.path.dirname(__file__), "..", "reports", "balanced")
W = {"mom": 0.65, "gold": 0.35, "etf": 0.0, "cash": 0.0}
START, END = M.START, "2026-12-11"
PERIODS = {"Train 2018-07 to 2022-12": (M.START, M.IS_END), "Test 2023-01 to 2026-08": M.OOS,
           "Forward 2026-08-06 to 2026-12-11": Q.FWD, "Full 2018-07 to 2026-12": (START, END)}
CAP = M.CAP


def build_curves(mom_scale=1.0):
    """Sleeve curves over the whole span. mom_scale sizes each momentum tranche (1.0 = Rs 50,000 / 3)."""
    cv, trades = [], []
    for o in (0, 7, 13):
        e, _ = M.sim(dict(Q.R16, reb_off=o, cap=CAP / 3 * mom_scale, brk=0.0), START, END)
        cv.append(e)
        for en, ex, sym, q, basis, pro in M.sim.sells:
            trades.append(dict(tranche=o, entry=en.date(), exit=ex.date(), symbol=sym, qty=int(q),
                               cost_rs=round(basis, 2), proceeds_rs=round(pro, 2), pnl_rs=round(pro - basis, 2),
                               ret_pct=round(100 * (pro / basis - 1), 2), days=(ex - en).days))
        for sym, (q, basis, px) in M.sim.last_book.items():
            trades.append(dict(tranche=o, entry=None, exit=None, symbol=sym + " (open)", qty=int(q),
                               cost_rs=round(basis, 2), proceeds_rs=round(q * px, 2), pnl_rs=round(q * px - basis, 2),
                               ret_pct=round(100 * (q * px / basis - 1), 2), days=None))
    em = pd.concat(cv, axis=1).ffill().sum(axis=1)
    eg, _ = SL.gold_sleeve(CAP, START, END, True)
    d = M.D()
    idx = em.index
    on = d["gold_up"][np.searchsorted(d["dates"], idx)]
    cy = (1 + F.CASH_YIELD) ** (1 / 248) - 1
    rg = eg.reindex(idx).ffill().pct_change().fillna(0.0) + np.where(on, 0.0, cy)
    curves = pd.DataFrame({"mom": em / em.iloc[0], "gold": (1 + rg).cumprod(), "etf": 1.0, "cash": 1.0}, index=idx)
    return curves, pd.DataFrame(trades)


def metrics(e: pd.Series, tr: pd.DataFrame | None):
    m = F.consistency(e)
    r = e.pct_change().dropna()
    dn = r[r < 0]
    m["vol%"] = round(100 * r.std() * np.sqrt(248), 1)
    m["sortino"] = round(r.mean() / dn.std() * np.sqrt(248), 2) if len(dn) else np.nan
    mo = e.resample("ME").last().pct_change().dropna()
    m["best_month%"] = round(100 * mo.max(), 1)
    m["worst_month%"] = round(100 * mo.min(), 1)
    m["total_return%"] = round(100 * (e.iloc[-1] / e.iloc[0] - 1), 1)
    m["end_value_rs"] = round(CAP * e.iloc[-1] / e.iloc[0])
    if tr is not None and len(tr):
        p = tr.pnl_rs
        m["trades"] = int(len(tr))
        m["win%"] = round(100 * (p > 0).mean(), 1)
        m["pf"] = round(p[p > 0].sum() / -p[p < 0].sum(), 2) if (p < 0).any() else np.nan
        m["avg_win%"] = round(tr.ret_pct[p > 0].mean(), 1)
        m["avg_loss%"] = round(tr.ret_pct[p < 0].mean(), 1)
        m["avg_hold_days"] = round(tr.days.mean(), 0)
    return m


def drawdowns(e: pd.Series, n=10):
    dd = e / e.cummax() - 1
    eps, i, x = [], 0, dd.to_numpy()
    while i < len(x):
        if x[i] < 0:
            j = i
            while j < len(x) and x[j] < 0:
                j += 1
            seg = dd.iloc[i:j]
            peak = dd.index[i - 1] if i > 0 else dd.index[i]
            eps.append(dict(peak=peak.date(), trough=seg.idxmin().date(), depth_pct=round(100 * seg.min(), 1),
                            recovered=dd.index[j].date() if j < len(x) else "not yet",
                            days_to_trough=int(np.busday_count(peak.date(), seg.idxmin().date())),
                            days_underwater=int(j - i)))
            i = j
        else:
            i += 1
    return pd.DataFrame(eps).sort_values("depth_pct").head(n)


def gold_switches():
    d = M.D()
    i0, i1 = np.searchsorted(d["dates"], pd.Timestamp(START)), np.searchsorted(d["dates"], pd.Timestamp(END), "right")
    up = d["gold_up"][i0:i1]
    g = d["C"][i0:i1, d["syms"].index("GOLDBEES")]
    rows, inside, px0, dt0 = [], False, None, None
    for k in range(len(up)):
        if bool(up[k]) and not inside:
            inside, px0, dt0 = True, g[k], d["dates"][i0 + k]
        elif not bool(up[k]) and inside:
            inside = False
            rows.append(dict(buy=dt0.date(), sell=d["dates"][i0 + k].date(), ret_pct=round(100 * (g[k] / px0 - 1), 1)))
    if inside:
        rows.append(dict(buy=dt0.date(), sell="open", ret_pct=round(100 * (g[-1] / px0 - 1), 1)))
    return pd.DataFrame(rows)


def main():
    assert os.environ.get("MERIDIAN_DATA") == "/home/user/meridian_fwd"
    build()


def build(out=None, periods=None, marks=None, extra=None, bench_periods=()):
    """Write the report. ``periods``: metric rows (the last one is the headline); ``marks``: where the two
    shaded bands start; ``extra``: more fields for the page (intro, howto, labels, shade_note);
    ``bench_periods``: period names also scored for NIFTYBEES buy and hold."""
    OUT = out or globals()["OUT"]
    PERIODS = periods or globals()["PERIODS"]
    os.makedirs(OUT, exist_ok=True)
    curves, trades = build_curves(1.0)
    e = F.mix(curves, W) * CAP
    curves65, trades65 = build_curves(0.65)        # momentum tranches at their real size (65% of Rs 50,000)
    e65 = F.mix(curves65, W) * CAP
    closed = trades65[trades65.entry.notna()].copy()
    closed["exit"] = pd.to_datetime(closed["exit"])

    rows = []
    for name, (a, b) in PERIODS.items():
        seg = e65.loc[a:b]
        seg = seg / seg.iloc[0] * CAP
        tr = closed[(closed.exit >= pd.Timestamp(a)) & (closed.exit <= pd.Timestamp(b))]
        rows.append(dict(period=name, **metrics(seg, tr)))
    nbx = M.D()["syms"].index("NIFTYBEES")
    nser = pd.Series(M.D()["C"][:, nbx], index=M.D()["dates"]).ffill().reindex(e65.index).ffill()
    for name in bench_periods:
        a, b = PERIODS[name]
        seg = nser.loc[a:b]
        rows.append(dict(period=f"NIFTYBEES buy and hold, {name}", **metrics(seg / seg.iloc[0] * CAP, None)))
    met = pd.DataFrame(rows)
    full_row = json.loads(met.iloc[[len(PERIODS) - 1]].to_json(orient="records"))[0]
    sizing = dict(full_scale=F.consistency(e), real_size=F.consistency(e65))

    mo = e65.resample("ME").last()
    mo = pd.concat([e65.iloc[:1], mo]).pct_change().dropna()
    grid = pd.DataFrame({"year": mo.index.year, "month": mo.index.month, "ret": 100 * mo.values})
    mtab = grid.pivot(index="year", columns="month", values="ret").round(1)
    yr = e65.resample("YE").last()
    yr = pd.concat([e65.iloc[:1], yr]).pct_change().dropna()
    mtab["Year"] = (100 * yr.values).round(1)
    dd = drawdowns(e65)
    gs = gold_switches()
    nb = M.D()["syms"].index("NIFTYBEES")
    dts = M.D()["dates"]
    i0, i1 = np.searchsorted(dts, e65.index[0]), np.searchsorted(dts, e65.index[-1])
    nifty = pd.Series(M.D()["C"][i0:i1 + 1, nb], index=dts[i0:i1 + 1]).ffill()
    nifty = nifty / nifty.iloc[0] * CAP

    eq = pd.DataFrame({"balanced_rs": e65.round(0), "momentum_sleeve_index": curves65.mom.round(4),
                       "gold_trend_sleeve_index": curves65.gold.round(4), "niftybees_rs": nifty.reindex(e65.index).ffill().round(0),
                       "drawdown_pct": (100 * (e65 / e65.cummax() - 1)).round(2)})
    eq.to_csv(f"{OUT}/equity.csv", index_label="date")
    mtab.to_csv(f"{OUT}/monthly.csv")
    trades65.to_csv(f"{OUT}/trades.csv", index=False)
    gs.to_csv(f"{OUT}/gold_switches.csv", index=False)
    dd.to_csv(f"{OUT}/drawdowns.csv", index=False)
    met.to_csv(f"{OUT}/metrics.csv", index=False)

    data = dict(dates=[str(x.date()) for x in e65.index], eq=[round(float(x)) for x in e65],
                nifty=[round(float(x)) for x in eq.niftybees_rs], dd=[float(x) for x in eq.drawdown_pct],
                marks=marks or {"test": "2023-01-02", "fwd": "2026-08-06"}, full=full_row,
                metrics=json.loads(met.to_json(orient="records")), monthly=json.loads(mtab.reset_index().to_json(orient="records")),
                drawdowns=json.loads(dd.astype(str).to_json(orient="records")),
                trades=json.loads(trades65.astype(str).to_json(orient="records")),
                gold=json.loads(gs.astype(str).to_json(orient="records")), sizing=sizing, **(extra or {}))
    with open(os.path.join(os.path.dirname(__file__), "report_balanced.html")) as f:
        html = f.read()
    with open(f"{OUT}/index.html", "w") as f:
        f.write(html.replace("/*DATA*/null", json.dumps(data, default=str)))
    pd.set_option("display.width", 250)
    print(met.to_string(index=False))
    print("sizing check (full span):", sizing)
    print(mtab.to_string())
    print(dd.to_string(index=False))
    print("trades:", len(closed), "closed,", int((trades65.entry.isna()).sum()), "open")


if __name__ == "__main__":
    main()
