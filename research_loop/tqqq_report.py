"""Full backtest report for G1: TQQQ with a 30% volatility target (rest in BIL), in INR, Rs 50,000.

Rule (unchanged from research_loop/search_global.py, which selected it on 2010-2022 data):
* every Friday close: weight in TQQQ = min(1, 30% / annualised 20-day volatility of TQQQ daily returns);
  the rest goes to BIL (US Treasury bills);
* the trade is placed at the next close and earns from there (one day of delay, no look-ahead);
* costs 0.10% per side + 0.05% slippage on turnover; returns converted to INR with USDINR.

Two simulations:
* "model": fractional weights, percentage costs (the research setting);
* "broker": a real Rs 50,000 account at Interactive Brokers: fractional shares, USD 0.35 minimum commission
  per order (IBKR Pro tiered: USD 0.0035/share), 0.05% slippage, idle cash earns nothing, and orders are
  sent only when the TQQQ weight is more than `band` away from the target.

Run: python -m research_loop.tqqq_report
"""
from __future__ import annotations

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yfinance as yf

OUT = "reports/tqqq"
START, END = "2010-03-12", "2026-12-05"
PERIODS = {"Full 2010-03 to 2026-12": (START, END), "Design 2010-2022": (START, "2022-12-31"),
           "Validation 2023-2025": ("2023-01-01", "2025-12-31"), "Lockbox 2026 (unseen)": ("2026-01-01", END)}
CAP_INR = 50_000.0
COST = 0.0015


def load() -> pd.DataFrame:
    syms = ["TQQQ", "BIL", "QQQ", "INR=X", "^NSEI"]
    d = yf.download(syms, start="2009-06-01", end=END, auto_adjust=True, progress=False)["Close"]
    d = d.dropna(subset=["TQQQ"]).ffill()
    return d


def weights(d, tv=0.30, vl=20, freq="W") -> pd.Series:
    r = d.TQQQ.pct_change()
    vol = r.rolling(vl).std() * np.sqrt(252)
    w = (tv / vol).clip(upper=1.0).fillna(0.0)
    if freq == "W":
        w = w.where(w.index.dayofweek == 4).ffill().fillna(0.0)
    elif freq == "M":
        last = w.groupby(w.index.to_period("M")).transform(lambda s: s.index == s.index.max())
        w = w.where(last.astype(bool)).ffill().fillna(0.0)
    return w


def model(d, w, cost=COST) -> pd.Series:
    W = pd.DataFrame({"TQQQ": w, "BIL": 1 - w})
    held = W.shift(1).fillna(0.0)
    pos = held.shift(1).fillna(0.0)
    ret = d[["TQQQ", "BIL"]].pct_change().fillna(0.0)
    turn = (held - held.shift(1).fillna(0.0)).abs().sum(axis=1)
    usd = (pos * ret).sum(axis=1) - turn * cost
    inr = (1 + usd) * (1 + d["INR=X"].pct_change().fillna(0.0)) - 1
    inr.attrs["turn"] = turn
    return inr


def broker(d, w, start, band=0.05, min_comm=0.35, per_share=0.0035, slip=0.0005, use_bil=False):
    """Fractional-share account starting with Rs 50,000 converted at the start date (orders only the day after
    a Friday decision, and only when the TQQQ weight is more than `band` from target)."""
    d = d[start:]
    w = w[start:]
    fx = d["INR=X"]
    cash = CAP_INR / fx.iloc[0]
    sh = {"TQQQ": 0.0, "BIL": 0.0}
    eq, orders, comm_total = [], 0, 0.0
    target_prev = None
    dates = d.index
    for i, t in enumerate(dates):
        px = {s: d[s].iloc[i] for s in sh}
        # decision made at the previous close is executed at today's close
        if i >= 1 and target_prev is not None and dates[i - 1].dayofweek == 4:
            val = cash + sum(sh[s] * px[s] for s in sh)
            cur_w = sh["TQQQ"] * px["TQQQ"] / val if val > 0 else 0
            if abs(cur_w - target_prev) > band or (target_prev == 0 and sh["TQQQ"] > 0):
                legs = {"TQQQ": target_prev}
                if use_bil:
                    legs["BIL"] = 1 - target_prev
                for s, tw in sorted(legs.items(), key=lambda kv: kv[1] * val - sh[kv[0]] * px[kv[0]]):
                    want = round(tw * val / px[s], 4)
                    dq = want - sh[s]
                    if abs(dq * px[s]) < 1.0:          # below USD 1: not worth an order
                        continue
                    if dq > 0:
                        afford = max((cash - min_comm) / (px[s] * (1 + slip)), 0.0)
                        dq = min(dq, afford)
                        if dq * px[s] < 1.0:
                            continue
                    fee = max(min_comm, per_share * abs(dq))
                    cash -= dq * px[s] * (1 + slip * np.sign(dq)) + fee
                    sh[s] += dq
                    orders += 1
                    comm_total += fee
        eq.append((cash + sum(sh[s] * px[s] for s in sh)) * fx.iloc[i])
        if dates[i].dayofweek == 4:   # Friday close: new target, executed next session
            target_prev = float(w.iloc[i])
    e = pd.Series(eq, index=dates)
    return e, orders, comm_total


def stats(r: pd.Series, w: pd.Series | None = None) -> dict:
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    dd = eq / eq.cummax() - 1
    trough = dd.idxmin()
    peak = eq[:trough].idxmax()
    rec = eq[trough:][eq[trough:] >= eq[peak]]
    under = (dd < 0).astype(int)
    runs = under.groupby((under == 0).cumsum()).sum()
    wk = (1 + r).resample("W-FRI").prod() - 1
    mo = (1 + r).resample("ME").prod() - 1
    yr = (1 + r).groupby(r.index.year).prod() - 1
    down = r[r < 0]
    ann_vol = r.std() * np.sqrt(252)
    cagr = eq.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    roll = (1 + r).rolling(252).apply(np.prod, raw=True) - 1
    out = {
        "start": str(r.index[0].date()), "end": str(r.index[-1].date()), "years": round(yrs, 2),
        "total_return": eq.iloc[-1] - 1, "cagr": cagr, "final_rs_50k": CAP_INR * eq.iloc[-1],
        "ann_vol": ann_vol, "sharpe": r.mean() / r.std() * np.sqrt(252),
        "sortino": r.mean() / down.std() * np.sqrt(252) if len(down) else np.nan,
        "max_dd": dd.min(), "max_dd_peak": str(peak.date()), "max_dd_trough": str(trough.date()),
        "max_dd_recovered": str(rec.index[0].date()) if len(rec) else "not yet",
        "longest_underwater_days": int(runs.max()) if len(runs) else 0,
        "calmar": cagr / abs(dd.min()) if dd.min() < 0 else np.nan,
        "pf_weekly": wk[wk > 0].sum() / -wk[wk < 0].sum(),
        "pf_monthly": mo[mo > 0].sum() / -mo[mo < 0].sum() if (mo < 0).any() else np.inf,
        "win_weeks": (wk > 0).mean(), "win_months": (mo > 0).mean(),
        "avg_win_week": wk[wk > 0].mean(), "avg_loss_week": wk[wk < 0].mean(),
        "best_day": r.max(), "worst_day": r.min(), "best_month": mo.max(), "worst_month": mo.min(),
        "best_year": yr.max(), "worst_year": yr.min(), "var95_day": float(np.percentile(r, 5)),
        "rolling_12m_min": roll.min(), "rolling_12m_median": roll.median(), "rolling_12m_max": roll.max(),
        "pct_12m_windows_negative": float((roll.dropna() < 0).mean()) if roll.notna().any() else np.nan,
    }
    if w is not None:
        ww = w.shift(2).reindex(r.index).fillna(0)
        out["avg_tqqq_weight"] = ww.mean()
        out["pct_days_full_100"] = float((ww >= 0.999).mean())
        if "turn" in r.attrs:
            t = r.attrs["turn"].reindex(r.index).fillna(0)
            out["turnover_per_year"] = t.sum() / yrs
            out["cost_drag_per_year"] = t.sum() * COST / yrs
            out["rebalances_per_year"] = float((t > 1e-9).sum() / yrs)
    return out


def bh(d, sym, fx=True):
    r = d[sym].pct_change().fillna(0.0)
    if fx:
        r = (1 + r) * (1 + d["INR=X"].pct_change().fillna(0.0)) - 1
    return r


def pct(x, nd=1):
    return "-" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{100 * x:.{nd}f}%"


def main():
    os.makedirs(OUT, exist_ok=True)
    d = load()
    w = weights(d)
    r = model(d, w)
    r_full = r[START:END]
    r_full.attrs["turn"] = r.attrs["turn"]
    nifty = d["^NSEI"].pct_change().fillna(0.0)
    benches = {"QQQ buy & hold (INR)": bh(d, "QQQ"), "TQQQ buy & hold (INR)": bh(d, "TQQQ"),
               "NIFTY 50 index (price)": nifty}

    rep = {"rule": "Weekly: TQQQ weight = min(1, 30% / 20-day annualised vol of TQQQ); rest BIL. Next-close fill. "
                   "0.15% cost on turnover. INR via USDINR.", "periods": {}, "benchmarks": {}}
    for nm, (a, b) in PERIODS.items():
        x = r[a:b].copy()
        x.attrs["turn"] = r.attrs["turn"]
        rep["periods"][nm] = stats(x, w)
        rep["benchmarks"][nm] = {k: {m: v for m, v in stats(s[a:b]).items() if m in ("cagr", "total_return", "max_dd", "sharpe", "ann_vol")}
                                 for k, s in benches.items()}
    full = rep["periods"]["Full 2010-03 to 2026-12"]

    yearly = pd.DataFrame({"Strategy": (1 + r_full).groupby(r_full.index.year).prod() - 1,
                           **{k: (1 + s[START:END]).groupby(s[START:END].index.year).prod() - 1 for k, s in benches.items()}})
    yearly["Avg TQQQ weight"] = w.shift(2)[START:END].groupby(w[START:END].index.year).mean()
    yearly["Strategy max DD"] = [((1 + r_full[str(y)]).cumprod() / (1 + r_full[str(y)]).cumprod().cummax() - 1).min() for y in yearly.index]
    monthly = ((1 + r_full).resample("ME").prod() - 1)
    mtab = monthly.groupby([monthly.index.year, monthly.index.month]).first().unstack()

    # sensitivity (each run once over the full period; the rule was fixed at 30% / 20 days / weekly)
    sens = []
    for tv in (0.20, 0.25, 0.30, 0.35, 0.40):
        s = stats(model(d, weights(d, tv=tv))[START:END])
        sens.append({"case": f"vol target {tv:.0%}", **{k: s[k] for k in ("cagr", "max_dd", "sharpe", "pf_weekly")}})
    for vl in (10, 40, 60):
        s = stats(model(d, weights(d, vl=vl))[START:END])
        sens.append({"case": f"vol lookback {vl} days", **{k: s[k] for k in ("cagr", "max_dd", "sharpe", "pf_weekly")}})
    for fq, lab in (("D", "daily rebalance"), ("M", "monthly rebalance")):
        s = stats(model(d, weights(d, freq=fq))[START:END])
        sens.append({"case": lab, **{k: s[k] for k in ("cagr", "max_dd", "sharpe", "pf_weekly")}})
    for c in (0.0, 0.003, 0.005):
        s = stats(model(d, w, cost=c)[START:END])
        sens.append({"case": f"cost {c:.2%} per unit turnover", **{k: s[k] for k in ("cagr", "max_dd", "sharpe", "pf_weekly")}})
    rep["sensitivity"] = sens

    # real Rs 50,000 IBKR account
    acct = []
    for band, bil in ((0.0, True), (0.05, False), (0.10, False)):
        e, n, fee = broker(d, w, START, band=band, use_bil=bil)
        x = e.pct_change().dropna()
        s = stats(x)
        acct.append({"case": f"band {band:.0%}, {'TQQQ + BIL' if bil else 'TQQQ + idle cash'}", "orders": n,
                     "orders_per_year": n / s["years"], "commissions_usd": fee, "final_rs": e.iloc[-1],
                     **{k: s[k] for k in ("cagr", "max_dd", "sharpe", "pf_weekly")}})
    rep["broker_account"] = acct
    rep["yearly"] = {int(k): {c: (None if pd.isna(v) else float(v)) for c, v in row.items()} for k, row in yearly.iterrows()}
    rep["latest"] = {"date": str(d.index[-1].date()), "tqqq_weight_target": float(w.iloc[-1]),
                     "tqqq_20d_vol": float(d.TQQQ.pct_change().rolling(20).std().iloc[-1] * np.sqrt(252))}
    with open(f"{OUT}/results.json", "w") as f:
        json.dump(rep, f, indent=1, default=float)
    pd.DataFrame({"strategy_inr": r_full, "tqqq_weight_held": w.shift(2)[START:END]}).to_csv(f"{OUT}/daily_returns.csv")

    # ---------------------------------------------------------------- charts
    eq = CAP_INR * (1 + r_full).cumprod()
    fig, ax = plt.subplots(4, 1, figsize=(11, 13), gridspec_kw={"height_ratios": [3, 1.2, 1, 1.4]})
    ax[0].plot(eq, color="#1f4e79", lw=1.6, label="Strategy (TQQQ vol-target 30%)")
    for (k, s), c in zip(benches.items(), ["#888888", "#d08c2b", "#5a9e6f"]):
        ax[0].plot(CAP_INR * (1 + s[START:END]).cumprod(), color=c, lw=1, label=k)
    ax[0].set_yscale("log"); ax[0].set_ylabel("Rs (log scale)"); ax[0].legend(loc="upper left", frameon=False)
    for nm, (a, b) in list(PERIODS.items())[2:]:
        ax[0].axvspan(pd.Timestamp(a), pd.Timestamp(b), color="#e8f0e0" if "Valid" in nm else "#f6e3e3", zorder=0)
    ax[0].set_title("Rs 50,000 in TQQQ 30% vol-target vs benchmarks (INR, after costs). Green: validation, red: 2026 lockbox")
    ddd = (1 + r_full).cumprod(); ddd = ddd / ddd.cummax() - 1
    ax[1].fill_between(ddd.index, 100 * ddd, 0, color="#c0504d", alpha=.6); ax[1].set_ylabel("drawdown %")
    ax[2].plot(100 * w.shift(2)[START:END], color="#1f4e79", lw=.7); ax[2].set_ylabel("TQQQ weight %"); ax[2].set_ylim(0, 105)
    yy = yearly["Strategy"]; ax[3].bar(yy.index.astype(str), 100 * yy, color=["#5a9e6f" if v > 0 else "#c0504d" for v in yy])
    ax[3].bar(yy.index.astype(str), 100 * yearly["QQQ buy & hold (INR)"], color="none", edgecolor="#555", lw=1, label="QQQ B&H")
    ax[3].set_ylabel("year return %"); ax[3].legend(frameon=False); ax[3].tick_params(axis="x", rotation=60)
    fig.tight_layout(); fig.savefig(f"{OUT}/tqqq_backtest.png", dpi=130); plt.close(fig)

    fig, axh = plt.subplots(figsize=(11, 6))
    m = 100 * mtab.values
    axh.imshow(np.clip(m, -25, 25), cmap="RdYlGn", aspect="auto", vmin=-25, vmax=25)
    axh.set_xticks(range(12), ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    axh.set_yticks(range(len(mtab.index)), mtab.index)
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            if np.isfinite(m[i, j]):
                axh.text(j, i, f"{m[i, j]:.0f}", ha="center", va="center", fontsize=7)
    axh.set_title("Monthly returns % (INR, after costs)"); fig.tight_layout(); fig.savefig(f"{OUT}/monthly_heatmap.png", dpi=130); plt.close(fig)

    write_md(rep, yearly, mtab)
    print(open(f"{OUT}/TQQQ_backtest_report.md").read())


def write_md(rep, yearly, mtab):
    P = rep["periods"]
    names = list(P)
    rows = [("Start → end", lambda s: f"{s['start']} → {s['end']}"), ("Years", lambda s: f"{s['years']}"),
            ("Rs 50,000 becomes", lambda s: f"Rs {s['final_rs_50k']:,.0f}"), ("Total return", lambda s: pct(s["total_return"], 0)),
            ("CAGR", lambda s: pct(s["cagr"])), ("Max drawdown", lambda s: pct(s["max_dd"])),
            ("Max DD peak → trough → recovered", lambda s: f"{s['max_dd_peak']} → {s['max_dd_trough']} → {s['max_dd_recovered']}"),
            ("Longest time under water", lambda s: f"{s['longest_underwater_days']} days"),
            ("Annual volatility", lambda s: pct(s["ann_vol"])), ("Sharpe (rf 0)", lambda s: f"{s['sharpe']:.2f}"),
            ("Sortino", lambda s: f"{s['sortino']:.2f}"), ("Calmar (CAGR / max DD)", lambda s: f"{s['calmar']:.2f}"),
            ("Profit factor, weekly", lambda s: f"{s['pf_weekly']:.2f}"), ("Profit factor, monthly", lambda s: f"{s['pf_monthly']:.2f}"),
            ("Winning weeks / months", lambda s: f"{pct(s['win_weeks'], 0)} / {pct(s['win_months'], 0)}"),
            ("Avg winning / losing week", lambda s: f"{pct(s['avg_win_week'], 2)} / {pct(s['avg_loss_week'], 2)}"),
            ("Best / worst day", lambda s: f"{pct(s['best_day'])} / {pct(s['worst_day'])}"),
            ("Best / worst month", lambda s: f"{pct(s['best_month'])} / {pct(s['worst_month'])}"),
            ("Best / worst calendar year", lambda s: f"{pct(s['best_year'])} / {pct(s['worst_year'])}"),
            ("1-day VaR 95%", lambda s: pct(s["var95_day"], 2)),
            ("Rolling 12 months: min / median / max", lambda s: f"{pct(s['rolling_12m_min'], 0)} / {pct(s['rolling_12m_median'], 0)} / {pct(s['rolling_12m_max'], 0)}"),
            ("Share of 12-month windows that lost money", lambda s: pct(s["pct_12m_windows_negative"], 0)),
            ("Average TQQQ weight", lambda s: pct(s.get("avg_tqqq_weight"), 0)),
            ("Days at 100% TQQQ", lambda s: pct(s.get("pct_days_full_100"), 0)),
            ("Rebalances per year", lambda s: f"{s.get('rebalances_per_year', 0):.0f}"),
            ("Turnover per year (x capital)", lambda s: f"{s.get('turnover_per_year', 0):.1f}"),
            ("Cost drag per year", lambda s: pct(s.get("cost_drag_per_year"), 2))]
    L = ["# Backtest report: G1, TQQQ with a 30% volatility target", "",
         f"Generated by `python -m research_loop.tqqq_report` on data to {rep['latest']['date']}. Rs 50,000 start, returns in INR, after costs.", "",
         "## The rule", "",
         "- **Every Friday after the US close**, measure how much TQQQ has swung over the last 20 trading days (annualised volatility).",
         "- **TQQQ weight = 30% ÷ that volatility**, capped at 100%. Calm market → more TQQQ; wild market → less.",
         "- **The rest goes into BIL** (1–3 month US Treasury bills, close to cash).",
         "- **Orders go in at the next close**, so a decision never uses a price it could not have seen.",
         "- **Costs:** 0.10% commission + 0.05% slippage on every rupee traded. Returns are converted to INR with USDINR daily.",
         "- **No stop-loss and no trend filter.** The only defence is cutting size when volatility rises.", "",
         "The rule was chosen on 2010–2022 data, checked on 2023–2025, and then run once on 2026, which no part of the search had seen.", "",
         "## All metrics", "", "| Metric | " + " | ".join(names) + " |", "|---|" + "---:|" * len(names)]
    for lab, f in rows:
        L.append(f"| {lab} | " + " | ".join(f(P[n]) for n in names) + " |")
    L += ["", "## Benchmarks (same periods, INR)", "", "| Period | Series | CAGR | Total return | Max DD | Sharpe | Volatility |", "|---|---|---:|---:|---:|---:|---:|"]
    for n in names:
        L.append(f"| {n} | **Strategy** | **{pct(P[n]['cagr'])}** | **{pct(P[n]['total_return'], 0)}** | **{pct(P[n]['max_dd'])}** | **{P[n]['sharpe']:.2f}** | **{pct(P[n]['ann_vol'])}** |")
        for k, s in rep["benchmarks"][n].items():
            L.append(f"| | {k} | {pct(s['cagr'])} | {pct(s['total_return'], 0)} | {pct(s['max_dd'])} | {s['sharpe']:.2f} | {pct(s['ann_vol'])} |")
    L += ["", "![backtest](tqqq_backtest.png)", "", "## Year by year", "",
          "| Year | Strategy | Strategy max DD | Avg TQQQ weight | QQQ B&H | TQQQ B&H | NIFTY 50 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for y, row in yearly.iterrows():
        L.append(f"| {y} | **{pct(row['Strategy'])}** | {pct(row['Strategy max DD'])} | {pct(row['Avg TQQQ weight'], 0)} | "
                 f"{pct(row['QQQ buy & hold (INR)'])} | {pct(row['TQQQ buy & hold (INR)'])} | {pct(row['NIFTY 50 index (price)'])} |")
    L += ["", "2010 starts on 12 March and 2026 ends on " + rep["latest"]["date"] + ".", "", "## Monthly returns (%)", "",
          "| Year | " + " | ".join(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]) + " |", "|---|" + "---:|" * 12]
    for y, row in mtab.iterrows():
        L.append(f"| {y} | " + " | ".join("" if not np.isfinite(v) else f"{100 * v:.1f}" for v in row.values) + " |")
    L += ["", "![monthly](monthly_heatmap.png)", "", "## Sensitivity (full period; the rule itself is 30% / 20 days / weekly / 0.15%)", "",
          "| Case | CAGR | Max DD | Sharpe | PF weekly |", "|---|---:|---:|---:|---:|"]
    for s in rep["sensitivity"]:
        L.append(f"| {s['case']} | {pct(s['cagr'])} | {pct(s['max_dd'])} | {s['sharpe']:.2f} | {s['pf_weekly']:.2f} |")
    L += ["", "## A real Rs 50,000 account at Interactive Brokers", "",
          "Fractional shares, USD 0.35 minimum commission per order, 0.05% slippage, Friday decision executed at the next close. "
          "With about USD 600–900 in the account, the 0.35 minimum is large, so the variants trade only when the TQQQ weight drifts "
          "more than the band from target, and park the rest in cash instead of BIL (one order instead of two).", "",
          "| Variant | Orders | Orders / year | Commissions (USD) | Rs 50,000 becomes | CAGR | Max DD | Sharpe | PF weekly |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for a in rep["broker_account"]:
        L.append(f"| {a['case']} | {a['orders']} | {a['orders_per_year']:.0f} | {a['commissions_usd']:,.0f} | Rs {a['final_rs']:,.0f} | "
                 f"{pct(a['cagr'])} | {pct(a['max_dd'])} | {a['sharpe']:.2f} | {a['pf_weekly']:.2f} |")
    lt = rep["latest"]
    L += ["", "## Current position", "",
          f"On {lt['date']}, TQQQ's 20-day volatility is {pct(lt['tqqq_20d_vol'], 0)}, so the target is "
          f"**{pct(lt['tqqq_weight_target'], 0)} TQQQ and {pct(1 - lt['tqqq_weight_target'], 0)} BIL/cash**.", "",
          "## What is not in these numbers", "",
          "- **Remittance:** bank FX markup and wire fees (roughly Rs 500–1,500 per transfer) when money goes to the US and comes back.",
          "- **Tax:** Indian tax on gains (foreign ETFs: slab rate if held up to 24 months), and US 25% withholding on BIL/TQQQ dividends.",
          "- **TCS:** LRS remittances above Rs 10 lakh a year; none at Rs 50,000.",
          "- **Data:** Yahoo adjusted closes; fills assume the closing price.", "",
          "## Honest reading", "",
          "- **The 2023–2025 numbers are flattering.** The Nasdaq had an exceptional run; 2010–2022 is the better guide.",
          "- **Expect deep falls.** TQQQ is 3x leveraged; even with volatility sizing the strategy has fallen more than 30% "
          "more than once. A fall like that will happen again.",
          "- **The choice of US tech is hindsight.** It was the best market of the last 15 years; that may not repeat.",
          "- **The rule was picked from 588 tested configurations.** Some of its edge on past data is luck. The 2026 lockbox, "
          "which nothing was tuned on, is the most honest single result.", ""]
    with open(f"{OUT}/TQQQ_backtest_report.md", "w") as f:
        f.write("\n".join(L))


if __name__ == "__main__":
    main()
