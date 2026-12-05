"""Shubh Labh (E3 ETF trend rotation) backtested on the NSE 1-minute ETF tape, 2022-2026.

    python -m research_loop.minute_study --data /path/NSE_ETF_1MIN_OHLCV_2022_2026.parquet

Uses the production strategy class and the production engine (next-open fills,
hard stops, full NSE delivery charges, 0.10% slippage per side).  The minute
tape is aggregated to daily bars by ``data.minute``; the first 200 sessions
(Jan-Oct 2022) warm up the 200-day SMA, so trading starts on 21-Oct-2022.

Writes everything to ``reports/e3_minute/``: results.json (every number in the
report), trades.csv, equity.csv, grid.csv and charts/*.png.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pickle
import time

import numpy as np
import pandas as pd

from backtest import engine, metrics
from backtest import validation as V
from config.settings import DEFAULT
from data import minute as M
from strategies.etf_trend_rotation import ETFTrendRotation

PARAMS = {"lookback": 63, "top_k": 3, "stop_atr": 4.0}      # reports/winner.json
WARMUP = 200
OUT = os.path.join(DEFAULT.reports_dir, "e3_minute")
ETFS = ["NIFTYBEES", "JUNIORBEES", "BANKBEES", "GOLDBEES", "MON100"]
# one colour per entity in every chart (validated: adjacent CVD dE >= 11.8, normal-vision >= 20.5)
COL = {"E3": "#257de0", "NIFTYBEES": "#f47230", "JUNIORBEES": "#00b894", "BANKBEES": "#f2a600",
       "GOLDBEES": "#ee7fac", "MON100": "#6a4ce2", "EW5": "#666666"}
INK, INK2, GRID, AXIS, RED = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#dc3c3d"


# ----------------------------------------------------------------------------- helpers
def run(P, params=None, start=None, settings=None, slippage=None, sig=None):
    st = ETFTrendRotation(**(params or PARAMS))
    sig = sig if sig is not None else st.signals(P)
    res = engine.run(P, sig, start or P.dates[WARMUP - 1], None, settings, slippage)
    return res, metrics.summary(res)


def dd_stats(eq: pd.Series) -> dict:
    dd = eq / eq.cummax() - 1
    trough = dd.idxmin()
    peak = eq[:trough].idxmax()
    rec = eq[trough:][eq[trough:] >= eq[peak]]
    rec_d = rec.index[0] if len(rec) else None
    under = (dd < 0).astype(int)
    runs, cur = [], 0
    for u in under:
        cur = cur + 1 if u else 0
        runs.append(cur)
    return {"max_dd": float(-dd.min()), "peak": str(peak.date()), "trough": str(trough.date()),
            "recovered": str(rec_d.date()) if rec_d is not None else "not recovered",
            "longest_underwater_sessions": int(max(runs) if runs else 0),
            "share_time_underwater": float(under.mean())}


def top_drawdowns(eq: pd.Series, n=5) -> list[dict]:
    dd = eq / eq.cummax() - 1
    out, i, x = [], 0, dd.to_numpy()
    idx = eq.index
    while i < len(x):
        if x[i] < 0:
            j = i
            while j < len(x) and x[j] < 0:
                j += 1
            seg = x[i:j]
            k = i + int(np.argmin(seg))
            out.append({"start": str(idx[i - 1].date()), "trough": str(idx[k].date()),
                        "end": str(idx[j].date()) if j < len(x) else "open", "depth": float(-seg.min()),
                        "sessions": int(j - i + 1)})
            i = j
        else:
            i += 1
    return sorted(out, key=lambda r: -r["depth"])[:n]


def curve_stats(eq: pd.Series, bench: pd.Series | None = None, rf: float = 0.0) -> dict:
    r = eq.pct_change().dropna()
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(252)
    dn = r[r < 0].std() * np.sqrt(252)
    mdd = float(-(eq / eq.cummax() - 1).min())
    mon = eq.resample("ME").last().pct_change().dropna()
    out = {"total_return": float(eq.iloc[-1] / eq.iloc[0] - 1), "cagr": float(cagr), "ann_vol": float(vol),
           "sharpe": float((r.mean() * 252 - rf) / vol) if vol > 0 else np.nan,
           "sortino": float((r.mean() * 252 - rf) / dn) if dn > 0 else np.nan,
           "max_dd": mdd, "calmar": float(cagr / mdd) if mdd > 0 else np.nan,
           "best_day": float(r.max()), "worst_day": float(r.min()),
           "best_month": float(mon.max()), "worst_month": float(mon.min()),
           "pct_positive_months": float((mon > 0).mean()), "skew": float(r.skew()), "kurtosis": float(r.kurt()),
           "var95_daily": float(-np.percentile(r, 5)), "cvar95_daily": float(-r[r <= np.percentile(r, 5)].mean())}
    if bench is not None:
        b = bench.reindex(eq.index).pct_change().dropna()
        rr = r.reindex(b.index).dropna()
        b = b.reindex(rr.index)
        out["beta"] = float(np.cov(rr, b)[0, 1] / b.var())
        out["correlation"] = float(np.corrcoef(rr, b)[0, 1])
        bm = bench.reindex(eq.index).resample("ME").last().pct_change().dropna()
        sm = mon.reindex(bm.index)
        up, dn_ = bm > 0, bm < 0
        out["up_capture"] = float(sm[up].mean() / bm[up].mean())
        out["down_capture"] = float(sm[dn_].mean() / bm[dn_].mean())
    return out


def trade_stats(tr: pd.DataFrame, P) -> dict:
    w, l = tr[tr.net > 0], tr[tr.net <= 0]
    s = (tr.net > 0).astype(int).to_numpy()
    def streak(v):
        best = cur = 0
        for x in s:
            cur = cur + 1 if x == v else 0
            best = max(best, cur)
        return best
    mae, mfe = [], []
    for sym, e, x, px in zip(tr.symbol, tr.entry_date, tr.exit_date, tr.entry_px):
        j, a, b = P.col(sym), P.dates.searchsorted(e), P.dates.searchsorted(x)
        lo, hi = np.nanmin(P.L[a:b + 1, j]), np.nanmax(P.H[a:b + 1, j])
        mae.append(lo / px - 1)
        mfe.append(hi / px - 1)
    tr = tr.assign(mae=mae, mfe=mfe, ret=tr.exit_px / tr.entry_px - 1)
    return {"trades": len(tr), "wins": len(w), "losses": len(l), "win_rate": len(w) / len(tr),
            "avg_win_rs": float(w.net.mean()), "avg_loss_rs": float(l.net.mean()),
            "payoff_ratio": float(w.net.mean() / -l.net.mean()), "expectancy_rs": float(tr.net.mean()),
            "expectancy_r": float(tr.r_multiple.mean()), "median_r": float(tr.r_multiple.median()),
            "largest_win_rs": float(tr.net.max()), "largest_loss_rs": float(tr.net.min()),
            "avg_trade_return": float(tr.ret.mean()), "avg_win_return": float(tr.ret[tr.net > 0].mean()),
            "avg_loss_return": float(tr.ret[tr.net <= 0].mean()),
            "max_consec_wins": streak(1), "max_consec_losses": streak(0),
            "avg_hold_sessions": float(tr.bars.mean()), "avg_hold_win": float(w.bars.mean()),
            "avg_hold_loss": float(l.bars.mean()), "median_hold": float(tr.bars.median()),
            "avg_mae": float(np.mean(mae)), "worst_mae": float(np.min(mae)), "avg_mfe": float(np.mean(mfe)),
            "gross_profit": float(w.net.sum()), "gross_loss": float(-l.net.sum()),
            "charges_rs": float(tr.charges.sum()), "avg_position_rs": float((tr.qty * tr.entry_px).mean())}, tr


def exposure_frame(res, P) -> pd.DataFrame:
    days = res.equity.index
    ex = pd.DataFrame(0.0, index=days, columns=ETFS)
    for sym, e, x, q in zip(res.trades.symbol, res.trades.entry_date, res.trades.exit_date, res.trades.qty):
        a, b = days.searchsorted(e), days.searchsorted(x)
        j = P.col(sym)
        t0 = P.dates.searchsorted(days[0])
        ex.iloc[a:b, ETFS.index(sym)] += q * pd.Series(P.C[t0 + a:t0 + b, j]).ffill().to_numpy()
    return ex.div(res.equity, axis=0)


def buy_hold(P, sym, start) -> pd.Series:
    t0 = P.dates.searchsorted(start)
    c = pd.Series(P.C[t0:, P.col(sym)], index=P.dates[t0:]).ffill()
    return c / c.iloc[0] * DEFAULT.risk.capital


def equal_weight(P, start) -> pd.Series:
    t0 = P.dates.searchsorted(start)
    c = pd.DataFrame(P.C[t0:], index=P.dates[t0:], columns=P.syms)[ETFS].ffill()
    r = c.pct_change().fillna(0)
    val, out = DEFAULT.risk.capital, []
    month = None
    w = None
    for d, row in r.iterrows():
        if d.month != month:
            w = np.full(len(ETFS), val / len(ETFS))
            month = d.month
        else:
            w = w * (1 + row.to_numpy())
        val = w.sum()
        out.append(val)
    return pd.Series(out, index=c.index)


def with_cash_yield(res, annual=0.05) -> pd.Series:
    d, extra, out = annual / 252, 0.0, []
    for c, e in zip(res.cash.to_numpy(), res.equity.to_numpy()):
        extra = extra * (1 + d) + max(c, 0.0) * d
        out.append(e + extra)
    return pd.Series(out, index=res.equity.index)


def monthly_table(eq: pd.Series) -> pd.DataFrame:
    m = eq.resample("ME").last()
    first = pd.Series([eq.iloc[0]], index=[eq.index[0] - pd.Timedelta(days=1)])
    r = pd.concat([first, m]).pct_change().dropna()
    t = pd.DataFrame({"y": r.index.year, "m": r.index.month, "r": r.values}).pivot(index="y", columns="m", values="r")
    yr = eq.groupby(eq.index.year).last()
    prev = yr.shift(1)
    prev.iloc[0] = eq.iloc[0]
    t["Year"] = (yr / prev - 1).values
    return t


def block_bootstrap(r: np.ndarray, n_sims=10000, block=21, seed=3):
    rng = np.random.default_rng(seed)
    T = len(r)
    nb = int(np.ceil(T / block))
    starts = rng.integers(0, T - block, size=(n_sims, nb))
    idx = (starts[:, :, None] + np.arange(block)).reshape(n_sims, -1)[:, :T]
    paths = np.cumprod(1 + r[idx], axis=1)
    yrs = T / 252
    cagr = paths[:, -1] ** (1 / yrs) - 1
    mdd = -(paths / np.maximum.accumulate(paths, axis=1) - 1).min(axis=1)
    return cagr, mdd


def breakeven_slippage(P, sig):
    lo, hi = 0.0, 0.03
    for _ in range(18):
        mid = (lo + hi) / 2
        _, m = run(P, slippage=mid, sig=sig)
        lo, hi = (mid, hi) if m["net_pnl"] > 0 else (lo, mid)
    return (lo + hi) / 2


def auction_stats(d: dict, start) -> pd.DataFrame:
    rows = []
    for s in ETFS:
        x = d[s][d[s].index >= start]
        g = x.Open / x.VWAP_0916_0930 - 1
        rows.append({"etf": s, "sessions": len(g), "median_abs_gap": float(g.abs().median()),
                     "mean_abs_gap": float(g.abs().mean()), "p95_abs_gap": float(g.abs().quantile(0.95)),
                     "share_gt_0_5pct": float((g.abs() > 0.005).mean()), "share_gt_1pct": float((g.abs() > 0.01).mean()),
                     "max_abs_gap": float(g.abs().max()), "median_daily_value_cr": float((x.Value / 1e7).median())})
    return pd.DataFrame(rows)


def auction_cost_on_trades(tr: pd.DataFrame, d: dict) -> dict:
    """Cost of filling at the auction instead of the 09:16-09:30 VWAP (positive = auction worse for us)."""
    buy, sell, pct = 0.0, 0.0, []
    for sym, e, x, q, why in zip(tr.symbol, tr.entry_date, tr.exit_date, tr.qty, tr.reason):
        a = d[sym].loc[pd.Timestamp(e)]
        buy += (a.Open - a.VWAP_0916_0930) * q
        pct.append(a.Open / a.VWAP_0916_0930 - 1)
        if why == "rule":
            b = d[sym].loc[pd.Timestamp(x)]
            sell += (b.VWAP_0916_0930 - b.Open) * q
            pct.append(1 - b.Open / b.VWAP_0916_0930)
    pct = np.array(pct)
    return {"entry_cost_rs": buy, "exit_cost_rs": sell, "total_rs": buy + sell, "fills": len(pct),
            "mean_signed_pct": float(pct.mean()), "std_pct": float(pct.std()), "share_adverse": float((pct > 0).mean()),
            "share_adverse_gt_1pct": float((pct > 0.01).mean()), "worst_pct": float(pct.max())}


# ----------------------------------------------------------------------------- charts
def _style(ax, title=None, ylabel=None):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    if title:
        ax.set_title(title, loc="left", fontsize=11.5, color=INK, fontweight="bold", pad=10)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK2, fontsize=9)


def charts(R: dict, cd: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    from matplotlib.colors import LinearSegmentedColormap
    plt.rcParams.update({"font.family": ["Inter", "DejaVu Sans"], "figure.dpi": 100, "savefig.dpi": 200})
    os.makedirs(cd, exist_ok=True)
    eq, nb, ew = R["_eq"], R["_nifty"], R["_ew"]

    def save(fig, name):
        fig.savefig(os.path.join(cd, name), bbox_inches="tight", facecolor="white")
        plt.close(fig)

    # 1 equity vs benchmarks
    fig, ax = plt.subplots(figsize=(10, 4.6))
    for s, c, lab, ls in ((nb, COL["NIFTYBEES"], "NIFTYBEES buy & hold", "-"), (ew, COL["EW5"], "5-ETF equal weight", "--"),
                          (eq, COL["E3"], "Shubh Labh (E3)", "-")):
        ax.plot(s.index, s.values, color=c, lw=2 if lab.startswith("Shubh") else 1.5, ls=ls, label=lab)
        ax.annotate(f"{lab.split(' (')[0]}  Rs {s.iloc[-1]:,.0f}", (s.index[-1], s.iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=8.5, color=INK)
    _style(ax, "Equity, Rs 50,000 start (after all charges and slippage)", "Rs")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1000:.0f}k"))
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    ax.set_xlim(eq.index[0], eq.index[-1] + pd.Timedelta(days=170))
    save(fig, "equity.png")
    fig, ax = plt.subplots(figsize=(12, 3.3))      # short version for the one-page summary
    for s, c, lab, ls in ((nb, COL["NIFTYBEES"], "NIFTYBEES buy & hold", "-"), (ew, COL["EW5"], "5-ETF equal weight", "--"),
                          (eq, COL["E3"], "Shubh Labh (E3)", "-")):
        ax.plot(s.index, s.values, color=c, lw=2 if lab.startswith("Shubh") else 1.4, ls=ls, label=lab)
        ax.annotate(f"{lab.split(' (')[0]}  Rs {s.iloc[-1]:,.0f}", (s.index[-1], s.iloc[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", fontsize=9, color=INK)
    _style(ax, "Equity of Rs 50,000 after all charges and slippage")
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1000:.0f}k"))
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    ax.set_xlim(eq.index[0], eq.index[-1] + pd.Timedelta(days=150))
    save(fig, "equity_wide.png")

    # 2 drawdowns
    fig, ax = plt.subplots(figsize=(10, 3))
    for s, c, lab in ((nb, COL["NIFTYBEES"], "NIFTYBEES buy & hold"), (eq, COL["E3"], "Shubh Labh (E3)")):
        dd = (s / s.cummax() - 1) * 100
        ax.plot(dd.index, dd.values, color=c, lw=1.5, label=lab)
        ax.fill_between(dd.index, dd.values, 0, color=c, alpha=0.12, lw=0)
    _style(ax, "Drawdown from previous peak", "%")
    ax.legend(frameon=False, fontsize=9, loc="lower left")
    save(fig, "drawdown.png")

    # 3 monthly heatmap (diverging blue / red, grey midpoint)
    mt = R["_monthly"]
    cmap = LinearSegmentedColormap.from_list("div", ["#dc3c3d", "#f4b3b3", "#efefef", "#9dc8f7", "#1b64be"])
    vals = mt.drop(columns="Year").to_numpy() * 100
    lim = np.nanmax(np.abs(vals))
    fig, ax = plt.subplots(figsize=(10, 2.6))
    ax.imshow(np.ma.masked_invalid(vals), cmap=cmap, vmin=-lim, vmax=lim, aspect="auto")
    for i in range(vals.shape[0]):
        for j in range(vals.shape[1]):
            if np.isfinite(vals[i, j]):
                ax.text(j, i, f"{vals[i, j]:+.1f}", ha="center", va="center", fontsize=8.5, color=INK)
        ax.text(12.2, i, f"{mt['Year'].iloc[i] * 100:+.1f}%", ha="left", va="center", fontsize=9, color=INK, fontweight="bold")
    ax.set_xticks(range(12), ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    ax.set_yticks(range(len(mt.index)), mt.index)
    ax.tick_params(length=0, colors=INK2, labelsize=9)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("Monthly returns, % (right: calendar-year return; 2022 and 2026 are part years)", loc="left",
                 fontsize=11.5, color=INK, fontweight="bold", pad=10)
    save(fig, "monthly.png")

    # 4 allocation stack
    ex = R["_exposure"] * 100
    fig, ax = plt.subplots(figsize=(10, 3.4))
    ax.stackplot(ex.index, [ex[s].values for s in ETFS], colors=[COL[s] for s in ETFS], labels=ETFS,
                 edgecolor="white", linewidth=0.4)
    _style(ax, "Capital deployed by ETF, % of equity (white = cash)", "%")
    ax.set_ylim(0, 100)
    ax.legend(frameon=False, fontsize=8.5, ncol=5, loc="upper left")
    save(fig, "allocation.png")

    # 5 small multiples: price, SMA200, holding periods
    P, tr = R["_panel"], R["_trades"]
    t0 = P.dates.searchsorted(eq.index[0])
    fig, axs = plt.subplots(5, 1, figsize=(10, 9), sharex=True)
    from backtest import indicators as I
    sma = I.sma(P.C, 200)
    for ax, s in zip(axs, ETFS):
        j = P.col(s)
        ax.plot(P.dates[t0:], P.C[t0:, j], color=COL[s], lw=1.3)
        ax.plot(P.dates[t0:], sma[t0:, j], color=INK2, lw=1, ls="--")
        for e, x in zip(tr[tr.symbol == s].entry_date, tr[tr.symbol == s].exit_date):
            ax.axvspan(e, x, color=COL[s], alpha=0.16, lw=0)
        _style(ax)
        ax.text(0.005, 0.86, s, transform=ax.transAxes, fontsize=9.5, fontweight="bold", color=INK)
    axs[0].set_title("Prices (line), 200-day SMA (dashed) and periods held by the strategy (shaded)", loc="left",
                     fontsize=11.5, color=INK, fontweight="bold", pad=10)
    save(fig, "holdings.png")

    # 6 P&L by ETF
    by = R["by_etf"]
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    ys = [b["net"] for b in by]
    ax.bar([b["etf"] for b in by], ys, color=[COL[b["etf"]] for b in by], width=0.6)
    for i, v in enumerate(ys):
        ax.text(i, v + (150 if v >= 0 else -150), f"Rs {v:,.0f}", ha="center", va="bottom" if v >= 0 else "top", fontsize=8.5, color=INK)
    ax.axhline(0, color=AXIS, lw=1)
    _style(ax, "Net P&L by ETF (Rs, after charges)")
    ax.margins(y=0.18)
    save(fig, "pnl_by_etf.png")

    # 7 R-multiple distribution
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    r = tr.r_multiple
    bins = np.arange(np.floor(r.min() * 2) / 2, np.ceil(r.max() * 2) / 2 + 0.5, 0.25)
    ax.hist(r[r <= 0], bins=bins, color=RED, alpha=0.85, label="losing trades", edgecolor="white")
    ax.hist(r[r > 0], bins=bins, color=COL["E3"], alpha=0.85, label="winning trades", edgecolor="white")
    _style(ax, "Trade outcomes in R (1R = risk at the stop)", "trades")
    ax.legend(frameon=False, fontsize=8.5)
    save(fig, "r_distribution.png")

    # 8 parameter heatmaps
    g = R["_grid"]
    seq = LinearSegmentedColormap.from_list("seq", ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.4))
    fig.subplots_adjust(wspace=0.25)
    for ax, (metric, lab, fmt) in zip(axs, (("profit_factor", "Profit factor", "{:.2f}"), ("cagr", "CAGR", "{:.1%}"))):
        piv = g[g.stop_atr == 4.0].pivot(index="top_k", columns="lookback", values=metric)
        arr = piv.to_numpy()
        vmin, vmax = np.nanmin(arr), np.nanpercentile(arr, 90)     # cap: one 12-trade cell would wash out the scale
        ax.imshow(np.clip(arr, vmin, vmax), cmap=seq, vmin=vmin, vmax=vmax, aspect="auto")
        for i in range(piv.shape[0]):
            for j in range(piv.shape[1]):
                v = arr[i, j]
                dark = (min(v, vmax) - vmin) / (vmax - vmin) > 0.6
                ax.text(j, i, fmt.format(v), ha="center", va="center", fontsize=8.5, color="white" if dark else INK,
                        fontweight="bold" if (piv.index[i] == 3 and piv.columns[j] == 63) else None)
        ax.set_xticks(range(piv.shape[1]), piv.columns)
        ax.set_yticks(range(piv.shape[0]), piv.index)
        ax.set_xlabel("lookback (sessions)", color=INK2, fontsize=9)
        ax.set_ylabel("top_k", color=INK2, fontsize=9)
        ax.tick_params(length=0, colors=INK2, labelsize=9)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(f"{lab}, stop 4 x ATR (bold = chosen)", loc="left", fontsize=10.5, color=INK, fontweight="bold")
    save(fig, "grid.png")

    # 9 cost stress: two small charts, one axis each
    cs = pd.DataFrame(R["cost_stress_slippage"])
    fig, axs = plt.subplots(1, 2, figsize=(10, 3))
    for ax, (k, lab, f) in zip(axs, (("profit_factor", "Profit factor", lambda v: f"{v:.2f}"), ("cagr", "CAGR", lambda v: f"{v:.1%}"))):
        ax.plot(cs.slippage * 100, cs[k], color=COL["E3"], lw=2, marker="o", ms=5)
        for x, v in zip(cs.slippage * 100, cs[k]):
            ax.annotate(f(v), (x, v), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8, color=INK)
        _style(ax, f"{lab} vs slippage per side")
        ax.set_xlabel("slippage per side, %", color=INK2, fontsize=9)
        ax.margins(y=0.2)
        if k == "cagr":
            ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    axs[0].axhline(1.3, color=INK2, ls=":", lw=1)
    axs[0].text(cs.slippage.max() * 100, 1.3, "PF gate 1.30 ", ha="right", va="bottom", fontsize=8, color=INK2)
    save(fig, "cost_stress.png")

    # 10 execution variants
    ev = pd.DataFrame(R["execution_variants"])
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.2))
    for ax, (k, lab, f) in zip(axs, (("cagr", "CAGR", "{:.1%}"), ("profit_factor", "Profit factor", "{:.2f}"))):
        ax.barh(ev.label, ev[k], color=[COL["E3"] if i == 0 else "#84b9f3" for i in range(len(ev))], height=0.6)
        for i, v in enumerate(ev[k]):
            ax.text(v, i, " " + f.format(v), va="center", fontsize=8.5, color=INK)
        _style(ax, lab)
        ax.grid(axis="x", color=GRID)
        ax.grid(axis="y", visible=False)
        ax.invert_yaxis()
        ax.margins(x=0.22)
        if k == "cagr":
            ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    axs[1].set_yticklabels([])
    save(fig, "execution.png")

    # 11 Monte Carlo
    mc = R["_mc"]
    fig, axs = plt.subplots(1, 2, figsize=(10, 3))
    for ax, (x, lab, base) in zip(axs, ((mc[0] * 100, "CAGR, %", R["base_curve"]["cagr"] * 100),
                                        (mc[1] * 100, "Max drawdown, %", R["base_curve"]["max_dd"] * 100))):
        ax.hist(x, bins=60, color="#84b9f3", edgecolor="white", lw=0.3)
        ax.axvline(base, color=INK, lw=1.5)
        ax.text(base, ax.get_ylim()[1] * 0.95, f" actual {base:.1f}", fontsize=8.5, color=INK, va="top")
        for p, h in ((5, 0.62), (95, 0.78)):
            v = np.percentile(x, p)
            ax.axvline(v, color=INK2, lw=1, ls="--")
            ax.text(v, ax.get_ylim()[1] * h, f" p{p} {v:.1f}", fontsize=8, color=INK2)
        _style(ax, f"{lab}: 10,000 block-bootstrap paths")
    save(fig, "monte_carlo.png")

    # 12 yearly bars: E3 vs NIFTYBEES (grouped, 2px gap)
    yt = pd.DataFrame(R["yearly_vs_bench"])
    fig, ax = plt.subplots(figsize=(8, 3.2))
    x = np.arange(len(yt))
    for k, (c, lab, off) in enumerate(((COL["E3"], "Shubh Labh (E3)", -0.2), (COL["NIFTYBEES"], "NIFTYBEES", 0.2))):
        v = yt["e3" if k == 0 else "nifty"] * 100
        ax.bar(x + off, v, width=0.38, color=c, label=lab)
        for xi, vi in zip(x + off, v):
            ax.text(xi, vi + (0.4 if vi >= 0 else -0.4), f"{vi:+.1f}", ha="center", va="bottom" if vi >= 0 else "top", fontsize=8, color=INK)
    ax.set_xticks(x, yt.label)
    ax.axhline(0, color=AXIS, lw=1)
    _style(ax, "Return by calendar year, %", "%")
    ax.legend(frameon=False, fontsize=8.5)
    ax.margins(y=0.15)
    save(fig, "yearly.png")

    # 13 auction dislocation
    au = pd.DataFrame(R["auction"])
    fig, ax = plt.subplots(figsize=(8, 3))
    xs = np.arange(len(au))
    ax.bar(xs - 0.2, au.median_abs_gap * 100, width=0.38, color="#84b9f3", label="median day")
    ax.bar(xs + 0.2, au.p95_abs_gap * 100, width=0.38, color="#1b64be", label="worst 5% of days")
    for xi, a, b in zip(xs, au.median_abs_gap * 100, au.p95_abs_gap * 100):
        ax.text(xi - 0.2, a, f"{a:.2f}", ha="center", va="bottom", fontsize=8, color=INK)
        ax.text(xi + 0.2, b, f"{b:.2f}", ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(xs, au.etf)
    _style(ax, "Opening auction vs 09:16-09:30 VWAP: absolute gap, %", "%")
    ax.legend(frameon=False, fontsize=8.5)
    save(fig, "auction.png")


# ----------------------------------------------------------------------------- main study
def study(data_path: str, cache: str | None = None) -> dict:
    t_start = time.time()
    # the cache is a local pickle this function wrote itself (never a downloaded file)
    if cache and os.path.exists(cache):
        m, d, qa = pickle.load(open(cache, "rb"))
    else:
        qa = {}
        m = M.load_minutes(data_path, qa)
        d = M.daily_bars(m)
        if cache:
            pickle.dump((m, d, qa), open(cache, "wb"))
    P = M.to_panel(d, WARMUP, qa=qa)
    start = P.dates[WARMUP - 1]
    st = ETFTrendRotation(**PARAMS)
    sig = st.signals(P)
    R: dict = {"params": PARAMS, "rules": st.rules(), "qa": {k: v for k, v in qa.items() if k != "degraded_dates"},
               "degraded_dates": qa.get("degraded_dates", {}), "settings": DEFAULT.to_dict()}

    # base case
    res, m0 = run(P, sig=sig)
    eq = res.equity
    nifty, ew = buy_hold(P, "NIFTYBEES", start), equal_weight(P, start)
    R["window"] = {"start": str(res.start.date()), "end": str(res.end.date()), "years": m0["years"], "sessions": len(eq),
                   "data_start": str(P.dates[0].date())}
    R["base"] = m0
    R["base_curve"] = curve_stats(eq, nifty)
    dr = eq.pct_change().dropna()
    R["significance"] = {"t_stat_mean_daily_return": float(dr.mean() / dr.std() * np.sqrt(len(dr))),
                         "note": "t > 2 would mean the mean daily return is distinguishable from zero at ~5%"}
    ew_r = equal_weight(P, start).pct_change().dropna()
    diff = (dr - ew_r.reindex(dr.index)).dropna()
    R["significance"]["t_stat_vs_equal_weight"] = float(diff.mean() / diff.std() * np.sqrt(len(diff)))
    R["drawdown"] = dd_stats(eq)
    R["top_drawdowns"] = top_drawdowns(eq)
    ts, trx = trade_stats(res.trades, P)
    R["trade_stats"] = ts
    R["exit_reasons"] = res.trades.reason.value_counts().to_dict()
    ex = exposure_frame(res, P)
    R["exposure"] = {"avg_invested": float(ex.sum(axis=1).mean()), "max_invested": float(ex.sum(axis=1).max()),
                     "share_days_all_cash": float((ex.sum(axis=1) < 1e-9).mean()),
                     "avg_positions": float((ex > 0).sum(axis=1).mean()),
                     "by_etf_avg": {s: float(ex[s].mean()) for s in ETFS}}
    buys = (res.trades.qty * res.trades.entry_px).sum()
    R["turnover_x_per_year"] = float(buys / eq.mean() / m0["years"])
    R["bootstrap_pf_5_50_95"] = V.bootstrap_pf(res.trades)
    R["post_tax_net"] = metrics.post_tax_net(res.trades)
    cy5 = with_cash_yield(res, 0.05)
    cy65 = with_cash_yield(res, 0.065)
    R["cash_yield"] = {"cagr_5pct": curve_stats(cy5)["cagr"], "cagr_6_5pct": curve_stats(cy65)["cagr"],
                       "max_dd_5pct": curve_stats(cy5)["max_dd"], "sharpe_5pct": curve_stats(cy5)["sharpe"]}

    # by ETF
    by = []
    for s in ETFS:
        t = res.trades[res.trades.symbol == s]
        if len(t):
            gp, gl = t.net[t.net > 0].sum(), -t.net[t.net <= 0].sum()
            by.append({"etf": s, "trades": len(t), "net": float(t.net.sum()), "win_rate": float((t.net > 0).mean()),
                       "pf": float(gp / gl) if gl > 0 else None, "avg_hold": float(t.bars.mean()),
                       "best": float(t.net.max()), "worst": float(t.net.min()),
                       "avg_exposure": R["exposure"]["by_etf_avg"][s]})
    R["by_etf"] = by

    # benchmarks
    bench = {"Shubh Labh (E3)": eq, "E3 + idle cash at 5%": cy5, "NIFTYBEES buy & hold": nifty, "5-ETF equal weight (monthly)": ew}
    for s in ETFS[1:]:
        bench[f"{s} buy & hold"] = buy_hold(P, s, start)
    R["benchmarks"] = [{"name": k, **{kk: v[kk] for kk in ("total_return", "cagr", "ann_vol", "sharpe", "sortino", "max_dd", "calmar")},
                        **({"beta": None} if k not in ("Shubh Labh (E3)",) else {})}
                       for k, v in ((k, curve_stats(v)) for k, v in bench.items())]

    # yearly
    yt = metrics.yearly(res).reset_index()
    R["yearly"] = yt.to_dict(orient="records")
    yv = []
    for y in sorted(set(eq.index.year)):
        e, n = eq[eq.index.year == y], nifty[nifty.index.year == y]
        pe = eq[eq.index.year < y]
        pn = nifty[nifty.index.year < y]
        e0 = pe.iloc[-1] if len(pe) else eq.iloc[0]
        n0 = pn.iloc[-1] if len(pn) else nifty.iloc[0]
        lab = f"{y}*" if y in (eq.index[0].year, eq.index[-1].year) else str(y)
        yv.append({"label": lab, "e3": float(e.iloc[-1] / e0 - 1), "nifty": float(n.iloc[-1] / n0 - 1),
                   "e3_dd": float(-(e / e.cummax() - 1).min())})
    R["yearly_vs_bench"] = yv
    mt = monthly_table(eq)
    R["monthly"] = {str(k): {str(c): (None if pd.isna(v) else float(v)) for c, v in row.items()} for k, row in mt.iterrows()}

    # halves and regimes
    mid = eq.index[len(eq) // 2]
    halves = []
    for lab, a, b in (("First half", eq.index[0], mid), ("Second half", mid, eq.index[-1])):
        r_, m_ = engine.run(P, sig, a, b), None
        m_ = metrics.summary(r_)
        halves.append({"label": lab, "start": str(a.date()), "end": str(b.date()), **{k: m_[k] for k in ("trades", "profit_factor", "win_rate", "max_dd", "cagr", "net_pnl")},
                       "nifty_cagr": curve_stats(nifty[a:b])["cagr"]})
    R["halves"] = halves
    em = eq.resample("ME").last().pct_change().dropna()
    nm = nifty.resample("ME").last().pct_change().reindex(em.index)
    R["regimes"] = {"nifty_up_months": int((nm > 0).sum()), "nifty_down_months": int((nm <= 0).sum()),
                    "e3_avg_in_up": float(em[nm > 0].mean()), "e3_avg_in_down": float(em[nm <= 0].mean()),
                    "nifty_avg_in_up": float(nm[nm > 0].mean()), "nifty_avg_in_down": float(nm[nm <= 0].mean()),
                    "e3_hit_in_down": float((em[nm <= 0] > 0).mean())}

    # sizing variants
    siz = []
    for lab, r in (("1.0% risk (live default)", 0.01), ("1.5% risk", 0.015), ("2.0% risk", 0.02), ("Full allocation (1/3 per slot)", 1.0)):
        s2 = copy.deepcopy(DEFAULT)
        s2.risk.risk_per_trade = r
        rr, mm = run(P, settings=s2, sig=sig)
        cs = curve_stats(rr.equity)
        siz.append({"label": lab, **{k: mm[k] for k in ("trades", "profit_factor", "max_dd", "cagr", "net_pnl", "exposure")},
                    "sharpe": cs["sharpe"], "calmar": cs["calmar"]})
    R["sizing"] = siz

    # parameter grid
    rows = []
    for lb in (21, 42, 63, 84, 126, 189, 252):
        for k in (1, 2, 3):
            for sa in (2.0, 3.0, 4.0, 6.0):
                _, mm = run(P, {"lookback": lb, "top_k": k, "stop_atr": sa})
                rows.append({"lookback": lb, "top_k": k, "stop_atr": sa, **{x: mm[x] for x in ("trades", "profit_factor", "max_dd", "cagr", "net_pnl", "sharpe")}})
    grid = pd.DataFrame(rows)
    grid.to_csv(os.path.join(OUT, "grid.csv"), index=False)
    R["grid_summary"] = {"runs": len(grid), "share_pf_gt_1": float((grid.profit_factor > 1).mean()),
                         "share_pf_gt_1_3": float((grid.profit_factor > 1.3).mean()),
                         "share_net_positive": float((grid.net_pnl > 0).mean()),
                         "median_pf": float(grid.profit_factor.median()), "median_cagr": float(grid.cagr.median()),
                         "chosen_pf_rank": int((grid.profit_factor > m0["profit_factor"]).sum() + 1),
                         "best": grid.sort_values("profit_factor", ascending=False).head(5).to_dict(orient="records"),
                         "worst": grid.sort_values("profit_factor").head(5).to_dict(orient="records")}
    nb_ = grid[(grid.lookback.isin([42, 63, 84])) & (grid.top_k.isin([2, 3])) & (grid.stop_atr.isin([3.0, 4.0, 6.0]))]
    R["neighbourhood"] = {"runs": len(nb_), "pf_min": float(nb_.profit_factor.min()), "pf_median": float(nb_.profit_factor.median()),
                          "pf_max": float(nb_.profit_factor.max()), "cagr_min": float(nb_.cagr.min()), "cagr_max": float(nb_.cagr.max())}

    # cost stress
    cs = []
    for sl in (0.0, 0.0005, 0.001, 0.002, 0.003, 0.005):
        _, mm = run(P, slippage=sl, sig=sig)
        cs.append({"slippage": sl, **{k: mm[k] for k in ("profit_factor", "cagr", "max_dd", "net_pnl", "charges")}})
    R["cost_stress_slippage"] = cs
    other = []
    s2 = copy.deepcopy(DEFAULT); s2.costs.delivery_brokerage_per_order = 20.0
    _, mm = run(P, settings=s2, sig=sig); other.append({"label": "Rs 20 brokerage per order", **{k: mm[k] for k in ("profit_factor", "cagr", "max_dd", "net_pnl")}})
    s2 = copy.deepcopy(DEFAULT); s2.costs.stt_delivery_pct = 0.00001 / 2
    _, mm = run(P, settings=s2, sig=sig); other.append({"label": "Actual ETF STT (~0.001% on sells)", **{k: mm[k] for k in ("profit_factor", "cagr", "max_dd", "net_pnl")}})
    s2 = copy.deepcopy(DEFAULT)
    for f in ("stt_delivery_pct", "exchange_txn_pct", "sebi_fee_pct", "stamp_delivery_buy_pct", "dp_charge_per_sell"):
        setattr(s2.costs, f, 0.0)
    _, mm = run(P, settings=s2, slippage=0.0, sig=sig); other.append({"label": "Frictionless (no charges, no slippage)", **{k: mm[k] for k in ("profit_factor", "cagr", "max_dd", "net_pnl")}})
    R["cost_stress_other"] = other
    R["breakeven_slippage"] = breakeven_slippage(P, sig)

    # execution variants (minute data)
    ev = [{"label": "Official open / auction (base)", **{k: m0[k] for k in ("trades", "profit_factor", "cagr", "max_dd", "net_pnl")}}]
    for lab, oc, cc in (("09:16-09:30 VWAP fill", "VWAP_0916_0930", "Close"), ("09:16-10:15 VWAP fill", "VWAP_0916_1015", "Close"),
                        ("Signal on 15:29 last trade", "Open", "CloseLast")):
        Pv = M.to_panel(d, WARMUP, open_col=oc, close_col=cc)
        _, mm = run(Pv)
        ev.append({"label": lab, **{k: mm[k] for k in ("trades", "profit_factor", "cagr", "max_dd", "net_pnl")}})
    Pa = M.to_panel(d, WARMUP, high_col="HighCont", low_col="LowCont")
    _, mm = run(Pa)
    ev.append({"label": "ATR & stops without auction print*", **{k: mm[k] for k in ("trades", "profit_factor", "cagr", "max_dd", "net_pnl")},
               "exposure": mm["exposure"]})
    Ps = M.segment_panel(m, WARMUP)
    _, mm = run(Ps)
    ev.append({"label": "Same day: 15:15 signal, 15:20-15:29 VWAP", **{k: mm[k] for k in ("trades", "profit_factor", "cagr", "max_dd", "net_pnl")}})
    R["execution_variants"] = ev
    au = auction_stats(d, start)
    R["auction"] = au.to_dict(orient="records")
    R["auction_cost_on_trades"] = auction_cost_on_trades(res.trades, d)

    # universe dropout
    drop = []
    for s in ETFS:
        Pd = M.to_panel({k: v for k, v in d.items() if k != s}, WARMUP)
        _, mm = run(Pd)
        drop.append({"label": f"without {s}", **{k: mm[k] for k in ("trades", "profit_factor", "cagr", "max_dd", "net_pnl")}})
    R["dropout"] = drop

    # Monte Carlo
    r = eq.pct_change().dropna().to_numpy()
    mc = block_bootstrap(r)
    R["monte_carlo"] = {"sims": 10000, "block": 21, "cagr_p5": float(np.percentile(mc[0], 5)), "cagr_p50": float(np.percentile(mc[0], 50)),
                        "cagr_p95": float(np.percentile(mc[0], 95)), "prob_loss": float((mc[0] < 0).mean()),
                        "mdd_p50": float(np.percentile(mc[1], 50)), "mdd_p95": float(np.percentile(mc[1], 95)),
                        "prob_mdd_gt_15": float((mc[1] > 0.15).mean()), "prob_cagr_below_nifty": float((mc[0] < R['benchmarks'][2]['cagr']).mean())}

    # cross-check against the repo's Yahoo-based run
    yp = os.path.join(DEFAULT.reports_dir, "trades_E3_etf_trend_rotation.csv")
    if os.path.exists(yp):
        y = pd.read_csv(yp)
        y = y[(y.entry_date >= str(start.date())) & (y.entry_date <= str(P.dates[-1].date()))]
        a = set(zip(res.trades.symbol, res.trades.entry_date.astype(str).str[:10]))
        b = set(zip(y.symbol, y.entry_date))
        near = sum(1 for s, e in a - b if any(s == s2 and abs((pd.Timestamp(e) - pd.Timestamp(e2)).days) <= 3 for s2, e2 in b - a))
        R["cross_check_yahoo"] = {"minute_trades": len(a), "yahoo_trades": len(b), "same_entry_day": len(a & b),
                                  "within_3_days": len(a & b) + near}

    # current positioning (last session)
    t = len(P.dates) - 1
    from backtest import indicators as I
    mom = I.roc(P.C, PARAMS["lookback"])[t]
    sma = I.sma(P.C, 200)[t]
    st_rank = -sig.score[t]
    held = set(res.trades[res.trades.reason == "end"].symbol)
    R["current"] = {"date": str(P.dates[t].date()), "rows": [
        {"etf": s, "close": float(P.C[t, P.col(s)]), "ret_63d": float(mom[P.col(s)]), "sma200": float(sma[P.col(s)]),
         "above_sma": bool(P.C[t, P.col(s)] > sma[P.col(s)]), "rank": (int(st_rank[P.col(s)]) if np.isfinite(st_rank[P.col(s)]) else None),
         "held_at_end": s in held} for s in ETFS]}

    # files
    res.trades.to_csv(os.path.join(OUT, "trades.csv"), index=False)
    trx[["symbol", "entry_date", "exit_date", "mae", "mfe", "ret"]].to_csv(os.path.join(OUT, "trade_excursions.csv"), index=False)
    pd.DataFrame({"e3": eq, "e3_cash5": cy5, "niftybees": nifty, "equal_weight": ew, "cash": res.cash}).to_csv(os.path.join(OUT, "equity.csv"))
    mt.to_csv(os.path.join(OUT, "monthly.csv"))
    R["runtime_s"] = round(time.time() - t_start, 1)
    R.update({"_eq": eq, "_nifty": nifty, "_ew": ew, "_monthly": mt, "_exposure": ex, "_panel": P, "_trades": res.trades,
              "_grid": grid, "_mc": mc})
    charts(R, os.path.join(OUT, "charts"))
    clean = {k: v for k, v in R.items() if not k.startswith("_")}
    with open(os.path.join(OUT, "results.json"), "w") as f:
        json.dump(clean, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    return clean


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True, help="NSE_ETF_1MIN_OHLCV parquet or CSV")
    ap.add_argument("--cache", default=None, help="optional pickle cache of the cleaned minute + daily frames")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    R = study(a.data, a.cache)
    b, c = R["base"], R["base_curve"]
    print(f"{R['window']['start']} -> {R['window']['end']}  trades {b['trades']}  PF {b['profit_factor']}  CAGR {c['cagr']:.2%}  "
          f"maxDD {c['max_dd']:.2%}  Sharpe {c['sharpe']:.2f}  ({R['runtime_s']} s)")


if __name__ == "__main__":
    main()
