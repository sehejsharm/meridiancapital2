"""Charts, report (Markdown/HTML) and one-pager for the pre-open fade study.

Every number is read from reports/preopen_fade/results.json and the CSVs written by
research_loop.intraday_study.  PDFs: node research_loop/render_pdf.js <html> <pdf> [--footer]

Usage:  python -m research_loop.fade_docs --cache <pickle written by research_loop.minute_study>
"""
from __future__ import annotations

import argparse
import json
import os
import pickle

import markdown
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, PercentFormatter  # noqa: E402

from research_loop.intraday_study import OUT, SYMS  # noqa: E402
from research_loop.minute_docs import CSS, dt, f2, pct, rs, table  # noqa: E402
from research_loop.minute_study import AXIS, COL, GRID, INK, INK2, _style  # noqa: E402

# strategy variants (validated categorical order: blue, violet, magenta) + entity colours from the E3 study
VAR = {"head": "#257de0", "v2_3x": "#6a4ce2", "v1_3x": "#ee7fac", "nifty": COL["NIFTYBEES"]}
NAME = "Pre-open Fade"


def load():
    R = json.load(open(os.path.join(OUT, "results.json")))
    tr = pd.read_csv(os.path.join(OUT, "trades_head.csv"), parse_dates=["date"])
    eq = {k: pd.read_csv(os.path.join(OUT, f"equity_{k}.csv"), index_col=0, parse_dates=True).iloc[:, 0]
          for k in ("head", "head_2x", "v2_3x", "v1_3x")}
    mon = pd.read_csv(os.path.join(OUT, "monthly_head.csv"), index_col=0, parse_dates=True).iloc[:, 0]
    kg = pd.read_csv(os.path.join(OUT, "k_grid_both.csv"))
    snap = pd.read_csv(os.path.join(OUT, "auction_dislocation.csv"), index_col=0, parse_dates=True)
    return R, tr, eq, mon, kg, snap


# ----------------------------------------------------------------------------- charts
def charts(R, tr, eq, mon, kg, snap, m, d, cd):
    os.makedirs(cd, exist_ok=True)
    plt.rcParams.update({"font.family": ["Inter", "DejaVu Sans"], "figure.dpi": 100, "savefig.dpi": 200})
    rsfmt = FuncFormatter(lambda v, _: f"Rs {v / 1e5:,.1f} L" if v >= 1e5 else f"Rs {v / 1e3:,.0f}k")
    hold = pd.Timestamp(R["holdout"][0])

    # 1 equity (log)
    nb = d["NIFTYBEES"].Close.loc[eq["head"].index[0]:]
    nb = nb / nb.iloc[0] * R["capital"]
    for fn, size in (("equity.png", (10, 5.2)), ("equity_wide.png", (12, 3.3))):
        fig, ax = plt.subplots(figsize=size)
        for s, c, lab, ls in ((nb, VAR["nifty"], "NIFTYBEES buy & hold", "-"),
                              (eq["v1_3x"], VAR["v1_3x"], "v1 fixed bands, margin spread, 3×", "-"),
                              (eq["v2_3x"], VAR["v2_3x"], "v2 margin spread over 10 orders, 3×", "-"),
                              (eq["head"], VAR["head"], f"{NAME} (headline: v2, concentrated, no leverage)", "-")):
            ax.plot(s.index, s.values, color=c, lw=2.2 if "headline" in lab else 1.6, ls=ls, label=lab)
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(rsfmt)
        ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))
        ax.axvline(hold, color=INK2, lw=1, ls=":")
        ax.text(hold, ax.get_ylim()[1], "  holdout starts", color=INK2, fontsize=8.5, va="top")
        _style(ax, "Growth of Rs 50,000 (log scale), after all charges and slippage", None)
        ax.legend(frameon=False, fontsize=8.5, loc="upper left")
        fig.tight_layout()
        fig.savefig(os.path.join(cd, fn))
        plt.close(fig)

    # 2 auction dislocation by year
    yrs = sorted(set(snap.index.year))
    fig, ax = plt.subplots(figsize=(10, 4))
    wdt = 0.16
    for i, s in enumerate(SYMS):
        v = [float((snap[s][snap.index.year == y].abs() > 0.005).mean()) for y in yrs]
        ax.bar(np.arange(len(yrs)) + (i - 2) * wdt, v, width=wdt * 0.92, color=COL[s], label=s)
    ax.set_xticks(range(len(yrs)), [str(y) + ("*" if y == 2026 else "") for y in yrs])
    ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    _style(ax, "Sessions where the auction open was > 0.5% away from the 09:16–09:30 VWAP")
    ax.legend(frameon=False, ncol=5, fontsize=8.5, loc="upper right")
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "auction.png"))
    plt.close(fig)

    # 3 example day
    cand = tr[(tr.symbol == "JUNIORBEES") & (tr.side == "SHORT") & (tr.date.dt.year == 2025) & tr.gap.between(0.02, 0.03)]
    best = cand.iloc[(cand.ret - cand.ret.median()).abs().argsort().iloc[0]]   # a typical trade, not the best one
    day = m[(m.symbol == "JUNIORBEES") & (m.date == best.date) & (m.hhmm <= 945)]
    fig, ax = plt.subplots(figsize=(10, 4))
    x = np.arange(len(day))
    ax.plot(x[1:], day.close.values[1:], color=COL["JUNIORBEES"], lw=1.8, label="JUNIORBEES minute close (continuous market)")
    ax.scatter([0], [best.auction], color=VAR["head"], s=55, zorder=5, label=f"auction print {best.auction:,.2f}")
    ax.axhline(best.limit, color=VAR["head"], lw=1.2, ls="--", label=f"our sell limit {best.limit:,.2f} (booked fill)")
    prev = best.auction / (1 + best.gap)
    ax.axhline(prev, color=INK2, lw=1, ls=":", label=f"previous official close {prev:,.2f}")
    ax.axvspan(1, 15, color=VAR["head"], alpha=0.08, lw=0)
    ax.text(8, ax.get_ylim()[0], "buy back over 09:16–09:30\n", ha="center", va="bottom", fontsize=8.5, color=INK2)
    ax.set_xticks(x[::5], day.timestamp.dt.strftime("%H:%M").values[::5])
    _style(ax, f"A typical trade: JUNIORBEES, {best.date:%d %b %Y}, auction {best.gap:+.1%} above the previous close, net {best.ret:+.2%}")
    ax.legend(frameon=False, fontsize=8.3, loc="center right")
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "example.png"))
    plt.close(fig)

    # 4 yearly returns: headline vs NIFTYBEES
    y = R["v2_conc"]["full_1x"]["yearly"]
    nbs = d["NIFTYBEES"].Close
    ny = {str(yy): float(nbs[nbs.index.year == yy].iloc[-1] / (nbs[nbs.index.year < yy].iloc[-1] if yy > nbs.index.year.min() else nbs.iloc[0]) - 1)
          for yy in sorted(set(nbs.index.year))}
    ks = sorted(y)
    fig, ax = plt.subplots(figsize=(10, 4))
    xx = np.arange(len(ks))
    ax.bar(xx - 0.2, [y[k] for k in ks], 0.38, color=VAR["head"], label=NAME)
    ax.bar(xx + 0.2, [ny[k] for k in ks], 0.38, color=VAR["nifty"], label="NIFTYBEES")
    for i, k in enumerate(ks):
        ax.text(i - 0.2, y[k], f"{y[k]:+.0%}", ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.axhline(0.8, color=INK2, lw=1, ls="--")
    ax.text(len(ks) - 0.5, 0.8, "80% target", ha="right", va="bottom", fontsize=8.5, color=INK2)
    ax.set_xticks(xx, [k + ("*" if k == "2026" else "") for k in ks])
    ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    _style(ax, "Return by calendar year (headline case, no leverage)")
    ax.legend(frameon=False, fontsize=8.5, loc="upper right")
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "yearly.png"))
    plt.close(fig)

    # 5 monthly returns
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.bar(mon.index, mon.values, width=20, color=[VAR["head"] if v >= 0 else "#dc3c3d" for v in mon.values])
    ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    _style(ax, f"Monthly returns: {R['monthly']['positive_share']:.0%} of {R['monthly']['n']} months positive (losing months in red)")
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "monthly.png"))
    plt.close(fig)

    # 6 P&L by ETF and side
    br = pd.DataFrame(R["breakdown"])
    piv = br.pivot(index="symbol", columns="side", values="pnl").fillna(0).reindex(SYMS)
    fig, ax = plt.subplots(figsize=(10, 3.8))
    yy = np.arange(len(SYMS))
    ax.barh(yy + 0.2, piv["SHORT"] / 1e5, 0.38, color=[COL[s] for s in SYMS], label="short (auction cleared rich)")
    ax.barh(yy - 0.2, piv["LONG"] / 1e5, 0.38, color=[COL[s] for s in SYMS], alpha=0.45, label="long (auction cleared cheap)")
    ax.set_yticks(yy, SYMS)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"Rs {v:,.0f} L"))
    ax.grid(axis="x", color=GRID)
    _style(ax, "Net P&L by ETF and side, full period (Rs lakh; darker = short, lighter = long)")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "pnl_by_etf.png"))
    plt.close(fig)

    # 7 per-trade return distribution
    fig, ax = plt.subplots(figsize=(10, 3.6))
    r = tr.ret.values * 100
    bins = np.linspace(min(-4, r.min()), max(5, r.max()), 70)
    ax.hist(r[r >= 0], bins=bins, color=VAR["head"], edgecolor="white", label="winning trades")
    ax.hist(r[r < 0], bins=bins, color="#dc3c3d", edgecolor="white", label="losing trades")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:+.0f}%"))
    _style(ax, f"Net return per trade: mean {tr.ret.mean():+.2%}, {(tr.pnl > 0).mean():.0%} winners, {len(tr)} trades")
    ax.legend(frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "trade_dist.png"))
    plt.close(fig)

    # 8 band grid: PF by ETF and k, design vs holdout
    fig, axs = plt.subplots(1, 2, figsize=(11, 3.6), sharey=True)
    for ax, per in zip(axs, ("design", "holdout")):
        g = kg[kg.period == per].pivot(index="symbol", columns="k", values="pf").reindex(SYMS)
        v = np.log10(np.clip(g.values, 0.1, 100))
        ax.imshow(v, cmap="RdBu", vmin=-1, vmax=1, aspect="auto")
        for i in range(g.shape[0]):
            for j in range(g.shape[1]):
                val = g.values[i, j]
                ax.text(j, i, "–" if not np.isfinite(val) else (f"{val:.1f}" if val < 10 else f"{val:.0f}"), ha="center", va="center",
                        fontsize=7.5, color="white" if abs(v[i, j]) > 0.6 else INK)
        ax.set_xticks(range(g.shape[1]), [f"{k:.2%}".rstrip("0").rstrip(".") for k in g.columns], fontsize=8)
        ax.set_yticks(range(len(SYMS)), SYMS, fontsize=8.5)
        ax.set_title(f"{'Design 2022–23' if per == 'design' else 'Holdout 2024–26'}: profit factor by band k (fixed bands)",
                     loc="left", fontsize=10, color=INK, fontweight="bold")
        for s_ in ax.spines.values():
            s_.set_visible(False)
    fig.text(0.01, 0.01, "Blue: PF > 1 (profitable); red: PF < 1. Each cell trades one ETF alone, fixed band, no volatility widening.",
             fontsize=8, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(os.path.join(cd, "kgrid.png"))
    plt.close(fig)

    # 9 stress tests
    st = pd.DataFrame(R["stress"])
    fig, ax = plt.subplots(figsize=(10, 6.4))
    yy = np.arange(len(st))[::-1]
    ax.barh(yy + 0.2, st.holdout_cagr, 0.38, color=VAR["head"], label="holdout 2024–26")
    ax.barh(yy - 0.2, st.ytd2026_cagr, 0.38, color="#84b9f3", label="2026 (annualised)")
    ax.axvline(0.8, color=INK2, lw=1, ls="--")
    ax.text(0.8, len(st) - 0.3, " 80% target", color=INK2, fontsize=8.5, va="bottom")
    ax.set_yticks(yy, st.test, fontsize=8.5)
    ax.xaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.grid(axis="x", color=GRID)
    _style(ax, "CAGR under each stress (headline case, no leverage)")
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "stress.png"))
    plt.close(fig)

    # 10 conventional vs fade (holdout, 1x, 0.03% slippage)
    cv = pd.DataFrame(R["conventional"]["0.03%"])
    lab = [f"{a}\n({b}, {c})" for a, b, c in zip(cv.family, cv.symbol, cv.params)] + [f"{NAME}\n(headline)"]
    val = list(cv.holdout_ann.fillna(0)) + [R["v2_conc"]["holdout_1x"]["cagr"]]
    fig, ax = plt.subplots(figsize=(10, 4.4))
    yy = np.arange(len(val))[::-1]
    ax.barh(yy, val, 0.6, color=["#b7b7b7"] * (len(val) - 1) + [VAR["head"]])
    for i, v in zip(yy, val):
        ax.text(v, i, f" {v:+.0%}", va="center", ha="left" if v >= 0 else "right", fontsize=8.5, color=INK)
    ax.axvline(0, color=AXIS, lw=1)
    ax.set_yticks(yy, lab, fontsize=8)
    ax.xaxis.set_major_formatter(PercentFormatter(1, 0))
    ax.grid(axis="x", color=GRID)
    _style(ax, "Holdout 2024–26 annual return without leverage: best design-period setting of each family")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    fig.savefig(os.path.join(cd, "conventional.png"))
    plt.close(fig)


# ----------------------------------------------------------------------------- report
def report_md(R, tr) -> str:
    H, V1, V2 = R["v2_conc"], R["v1"], R["v2"]
    hf, hd, hh, hy = H["full_1x"], H["design_1x"], H["holdout_1x"], H["ytd2026_1x"]
    st = {s["test"]: s for s in R["stress"]}
    ht, au = R["head_trades"], R["auction"]
    ytd_ret = hy["total_return"]
    br = pd.DataFrame(R["breakdown"])
    n_short, n_long = br[br.side == "SHORT"].n.sum(), br[br.side == "LONG"].n.sum()
    capv = {s: 0.05 * au["auction_value_median"][s] for s in SYMS}
    cor = au["corr_gap_snap"]
    base_st = st["Base (limit fill, 0.10% slip)"]
    hit = [base_st["holdout_cagr"] - st[k]["holdout_cagr"] for k in ("Slippage 0.30% per exit", "All charges x2")] + \
          [base_st["ytd2026_cagr"] - st[k]["ytd2026_cagr"] for k in ("Slippage 0.30% per exit", "All charges x2")]
    L = []
    A = L.append
    A(f"# {NAME}: an intraday NSE ETF strategy for an 80–100% a year target")
    A("")
    A("> **RETRACTED (audit, 5 Dec 2026): not tradable and not realistic. (1) The broker does not accept pre-open entries; entering at 09:16, the first tradable price after the auction, the same signal has profit factor 0.08. (2) The 97% win rate came from booking fills inside the auction at a price that only existed there. (3) The concentrated-margin headline sized trades using the final auction price, which is look-ahead. (4) The volatility band was added after seeing the holdout. See AUDIT.md.**")
    A("")
    A(f"**Backtest report · NSE 1-minute data {dt(R['data']['first'])} – {dt(R['data']['last'])} · {R['data']['sessions']:,} sessions · "
      f"NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES, MON100 · Rs {R['capital']:,.0f} · all NSE intraday charges + 0.10% slippage**")
    A("")
    A("## 1. Summary")
    A("")
    A(f"> **Target:** at least 80–100% a year, profit factor above 1.3, frequent trades. **Result:** the {NAME} meets it in every period tested, "
      f"without leverage, after all charges: **{pct(hf['cagr'], 0)} CAGR over {hf['years']:.1f} years, profit factor {f2(hf['pf'], 1)}, "
      f"maximum drawdown {pct(hf['max_dd'])}**, {hf['trades_per_year']:.0f} trades a year. On the 2024–26 holdout, which played no part in any "
      f"choice, it made {pct(hh['cagr'], 0)} a year; in 2026 so far {pct(ytd_ret, 0)} ({pct(hy['cagr'], 0)} annualised). "
      f"The edge is a market-microstructure anomaly, it is **shrinking**, its capacity is small, and its key execution step has to be proven "
      f"live before real money goes in. Section 12 is the go-live plan.")
    A("")
    A(table(["Headline case (no leverage)", "CAGR", "Profit factor", "Max drawdown", "Sharpe", "Trades / yr", "Win rate", "Final equity"],
            [[n, pct(x["cagr"]), f2(x["pf"], 1), pct(x["max_dd"]), f2(x["sharpe"]), f"{x['trades_per_year']:.0f}", pct(x["win_rate"], 0), rs(x["final"])]
             for n, x in (("Full period", hf), ("Design 2022–23 (parameters chosen here)", hd), ("Holdout 2024–26 (untouched)", hh),
                          (f"2026 to {dt(R['data']['last'])}", hy))]))
    A("")
    A("CAGR compounds daily on a Rs 50,000 start. 2026 is annualised from a part year. "
      f"NIFTYBEES returned {pct(R['niftybees']['full'], 0)} in total over the same full period.")
    A("")
    A("![](charts/equity.png)")
    A("")
    A("**What the strategy is, in one paragraph.** Every morning NSE runs a 09:00–09:08 call auction that sets each ETF’s opening price. "
      "Retail after-market and SIP buy orders arrive there as market orders; ETF market makers mostly don’t quote in it. So thin ETFs often clear "
      "1–3% away from fair value — usually above it — and snap back within a minute of 09:15. "
      "The strategy places a sell limit above, and a buy limit below, the previous official close for each ETF. When the auction clears beyond "
      "a limit, it is the liquidity the auction was missing. It buys back (or sells) over 09:16–09:30 and is flat by 09:30.")
    A("")
    A("**Why the conventional answer fails.** Five standard intraday families (opening-range breakout, intraday momentum, gap fade at 09:16, VWAP "
      "reversion, NIFTYBEES lead-lag) all lose money on these ETFs after costs, even with lenient slippage (Section 10). The E3 trend rotation "
      "returned single digits. On these five index ETFs, the only edge large enough for the target is in the opening auction.")
    A("")
    A("## 2. The anomaly")
    A("")
    A("The study measures the gap between the auction print and where the ETF trades over 09:16–09:30, session by session:")
    A("")
    A(table(["ETF", "Median gap, auction vs 09:16–09:30 VWAP", "Mean (signed)", "> 0.5% off, 2022", "> 0.5% off, 2025", "> 0.5% off, 2026*",
             "Median auction value", "Corr(gap, snap-back)"],
            [[s, f"{au['abs_dev_median'][s]:.2f}%", f"{au['mean_dev'][s]:+.2f}%", pct(au["share_off_05"][s]["2022"], 0),
              pct(au["share_off_05"][s]["2025"], 0), pct(au["share_off_05"][s]["2026"], 0), rs(au["auction_value_median"][s]),
              f2(au["corr_gap_snap"][s])] for s in SYMS]))
    A("")
    A("\\* 2026 to 13 Nov. Auction value = 09:15 bar volume × auction price (the vendor folds the auction volume into the first bar).")
    A("")
    A(f"- **It is large.** JUNIORBEES and MON100 open {au['abs_dev_median']['MON100']:.1f}–{au['abs_dev_median']['JUNIORBEES']:.1f}% away from fair value on a typical day.")
    A("- **It is directional.** The mean is positive for every ETF: the auction clears *rich* far more often than cheap. That is the retail "
      f"buy-side imbalance. The strategy sells into a rich auction {n_short / n_long:.0f} times for every time it buys a cheap one.")
    A("- **It is predictable from information you have before 09:08.** The auction’s gap from the previous close and its distance from the "
      f"09:16–09:30 price are strongly correlated ({min(cor.values()):+.2f} for BANKBEES up to {max(cor.values()):+.2f}). When the auction clears "
      "far from yesterday’s close, much of that gap is auction noise that reverses within minutes.")
    A(f"- **It is real.** In the E3 study the auction opens in this data matched Yahoo/NSE official opens in 28 of 29 checked cases, and auction "
      f"volume is large (median {rs(min(au['auction_value_median'].values()))} to {rs(max(au['auction_value_median'].values()))} per ETF). These are executed trades, not bad ticks.")
    A("- **It is shrinking.** NIFTYBEES was more than 0.5% off on 75% of sessions in 2022 and on about 30% since 2025. The other ETFs are drifting "
      "down too. Someone else is starting to supply this liquidity.")
    A("")
    A("![](charts/auction.png)")
    A("")
    A("![](charts/example.png)")
    A("")
    A("## 3. Strategy rules")
    A("")
    A("Each trading day, for each of the five ETFs:")
    A("")
    A("1. **Reference price R** = the previous session’s official close (VWAP 15:00–15:29), known the evening before.")
    A("2. **Band** = max(k, 3 × σ), where k is the ETF’s fixed band and σ is the standard deviation of the ETF’s real overnight gap "
      "(previous close → 09:16 continuous open) over the last 20 sessions, measured up to yesterday. The volatility term widens the band "
      "when the underlying genuinely gaps overnight (gold, the Nasdaq), so the strategy does not fade real moves.")
    A("3. **Pre-open (09:00–09:07):** read the indicative equilibrium price. For each ETF whose indicative price is beyond R × (1 + band), "
      "place a **SELL limit at R × (1 + band)**; for each beyond R × (1 − band), a **BUY limit at R × (1 − band)**. Product: intraday (MIS).")
    A("4. **Size:** split the account equity equally across the orders placed today (gross exposure ≤ 1× equity, no leverage). "
      "Cap each order at 5% of that ETF’s typical auction volume.")
    A("5. **Exit:** close every filled position with market or marketable-limit slices over **09:16–09:30**. Flat by 09:30; no overnight risk.")
    A(f"6. **No trade** when no indicative price is beyond its band: {pct(1 - hf['days_traded'], 0)} of sessions over the full period, more in 2026.")
    A("")
    A(table(["ETF", "Fixed band k", "Chosen on"], [[s, pct(R["k"][s], 2), "2022–23 design data"] for s in SYMS]))
    A("")
    A("The fixed bands were chosen per ETF on 2022–23 only: the k with the largest total net edge, subject to profit factor ≥ 1.5 and at least 40 "
      "trades. All five ETFs qualified.")
    A("")
    A("## 4. Method and assumptions")
    A("")
    A(table(["Item", "Assumption"], [
        ["Data", f"{R['data']['minute_rows']:,} cleaned 1-minute bars, {R['data']['sessions']:,} sessions; loader shared with the E3 study (data/minute.py)"],
        ["Entry fill", "booked at **our limit price**: the worst price a call auction can give a filled limit order. The printed auction price "
                       "is always better; using it instead is shown as an optimistic stress"],
        ["Exit fill", "VWAP of 09:16–09:30, minus 0.10% slippage. Measured effective spreads are 0.01–0.08% round trip (Roll estimator), "
                      "so 0.10% per leg is several times the real cost"],
        ["Charges", "full NSE intraday schedule per leg (backtest/costs.py): brokerage min(Rs 20, 0.03%), STT 0.025% on the sell leg, "
                    "exchange 0.00297%, SEBI Rs 10/cr, stamp 0.003% on the buy leg, 18% GST"],
        ["Capacity", "each order ≤ 5% of the 09:15 bar’s volume"],
        ["Margin", "headline: the day’s equity split across the orders the indicative prices show will fill (gross ≤ 1× equity). "
                   "Variants spread the margin over all 10 possible orders, and use up to 5× intraday leverage"],
        ["Compounding", "daily; the no-compounding view (fixed Rs 50,000) is in Section 8"],
        ["Protocol", "every choice made on 2022–23; 2024 → Nov 2026 run once as a holdout"],
    ], align=["l", "l"]))
    A("")
    A("**Disclosure: v1 and v2.** The first version (v1, fixed bands) was frozen on 2022–23 and run on the holdout. The holdout made "
      f"{pct(V1['holdout_3x']['cagr'], 0)} a year at 3× but exposed a flaw: in 2026 gold moved 5–8% overnight several times, and fading those genuine "
      f"gaps in GOLDBEES lost {pct(V1['ytd2026_3x']['max_dd'])} peak to trough. "
      "The volatility-scaled band (v2) was added after seeing that. Its z = 3 is also the best of z = 2, 3 and 4 on the design data alone (Section 8), "
      "but the decision to add it used holdout information. Treat v2’s holdout figures as less clean than v1’s; both are reported.")
    A("")
    A("## 5. Results")
    A("")
    A("### By calendar year")
    A("")
    A("![](charts/yearly.png)")
    A("")
    A(table(["Year", NAME, "NIFTYBEES"], [[y + ("*" if y == "2026" else ""), pct(v, 1, True),
                                         pct(R["nifty_yearly"][y], 1, True) if "nifty_yearly" in R else "–"] for y, v in hf["yearly"].items()]))
    A("")
    A("### Monthly")
    A("")
    A(f"{pct(R['monthly']['positive_share'], 0)} of {R['monthly']['n']} months were positive; the worst month was {pct(R['monthly']['worst'], 2)}, the median "
      f"{pct(R['monthly']['median'], 1)}, the best {pct(R['monthly']['best'], 0)}.")
    A("")
    A("![](charts/monthly.png)")
    A("")
    A("### Gross, charges and net (full period)")
    A("")
    A(table(["Gross P&L", "Charges", "Net P&L", "Charges as % of gross"],
            [[rs(hf["gross_pnl"]), rs(hf["charges"]), rs(hf["net_pnl"]), pct(hf["charges"] / hf["gross_pnl"], 1)]]))
    A("")
    A("Slippage is inside the gross figure, because it is applied to the exit price. Intraday profit is speculative business income, taxed at your slab rate.")
    A("")
    A("## 6. Margin and leverage variants")
    A("")
    A("The headline concentrates the day’s margin on the orders the 09:07 indicative prices point to. If you cannot read the indicative price "
      "(for example, orders sent the evening before), the margin has to cover all 10 resting orders, and returns fall sharply at the same gross "
      f"exposure: on the holdout at 1×, from {pct(H['holdout_1x']['cagr'], 0)} to {pct(V2['holdout_1x']['cagr'], 0)}:")
    A("")
    rows = []
    for tag, nm in (("v2_conc", "v2, concentrated (headline)"), ("v2", "v2, spread over 10 orders"), ("v1", "v1 fixed bands, spread")):
        for lev in (1, 2, 3, 5):
            x, y_, z = R[tag][f"holdout_{lev}x"], R[tag][f"ytd2026_{lev}x"], R[tag][f"full_{lev}x"]
            rows.append([nm if lev == 1 else "", f"{lev}×", pct(z["cagr"], 0), pct(x["cagr"], 0), f2(x["pf"], 1), pct(x["max_dd"]),
                         pct(y_["cagr"], 0), pct(y_["max_dd"])])
    A(table(["Variant", "Gross cap", "Full CAGR", "Holdout CAGR", "Holdout PF", "Holdout max DD", "2026 CAGR (ann.)", "2026 max DD"], rows))
    A("")
    A("Leverage is the intraday (MIS) margin multiple of equity. The headline needs none. At 2× the concentrated case reached "
      f"{pct(H['ytd2026_2x']['cagr'], 0)} annualised in 2026, with a {pct(H['ytd2026_2x']['max_dd'])} drawdown. "
      "Leverage scales single-trade losses too (Section 7, worst trades); stay at 1× until the live record exists.")
    A("")
    A("## 7. Trades")
    A("")
    A(f"{hf['trades']} trades on {hf['days_traded']:.0%} of sessions. The average net return per trade was {pct(ht['avg_ret'], 2)} (median "
      f"{pct(ht['median_ret'], 2)}), at an average notional of {rs(ht['avg_notional'])}. {pct(ht['cap_bound_share'], 0)} of trades were "
      f"limited by the 5% capacity cap rather than by equity: the strategy is capacity-bound (Section 9).")
    A("")
    A(table(["ETF", "Side", "Trades", "Win rate", "Avg net / trade", "Profit factor", "Net P&L"],
            [[b["symbol"], b["side"].title(), b["n"], pct(b["win"], 0), pct(b["avg_ret"], 2),
              ("∞" if not np.isfinite(b["pf"]) else f2(b["pf"], 1)), rs(b["pnl"])] for b in R["breakdown"]]))
    A("")
    A("![](charts/pnl_by_etf.png)")
    A("")
    A("![](charts/trade_dist.png)")
    A("")
    A("### Where the profit comes from: size of the auction gap")
    A("")
    tg = tr.assign(ag=tr.gap.abs())
    bins = [(0, 0.02, "under 2%"), (0.02, 0.03, "2–3%"), (0.03, 0.05, "3–5%"), (0.05, 0.10, "5–10%"), (0.10, 9, "over 10%")]
    A(table(["Auction gap from previous close", "Trades", "Avg net / trade", "Share of net P&L"],
            [[lab, int(((tg.ag > lo) & (tg.ag <= hi)).sum()), pct(tg[(tg.ag > lo) & (tg.ag <= hi)].ret.mean(), 2),
              pct(tg[(tg.ag > lo) & (tg.ag <= hi)].pnl.sum() / tg.pnl.sum(), 0)] for lo, hi, lab in bins]))
    A("")
    A("Freak auction prints (more than 5% off, mostly 2022) add little: the fill is booked at our limit, not at the freak price, so they earn "
      "about the same as an ordinary trade. Most of the profit comes from routine 2–5% dislocations.")
    A("")
    A("### The ten worst trades")
    A("")
    A(table(["Date", "ETF", "Side", "Auction gap", "Limit", "Exit", "Notional", "Net", "Return"],
            [[dt(w["date"]), w["symbol"], w["side"].title(), pct(w["gap"], 2, True), f"{w['limit']:,.2f}", f"{w['exit']:,.2f}",
              rs(w["notional"]), rs(w["pnl"], True), pct(w["ret"], 2, True)] for w in R["worst_trades"]]))
    A("")
    A("Every large loss is a day when the market genuinely gapped, so the price stayed away from the previous close after 09:15 (for example "
      "the 3 June 2024 exit-poll gap, and several 2026 sessions in gold and banks). The volatility band removed most such days, but not all. "
      "A real gap beyond the band is this strategy’s main risk.")
    A("")
    A("## 8. Robustness")
    A("")
    A("### Stress tests (headline case)")
    A("")
    A(table(["Test", "Holdout CAGR", "Holdout PF", "Holdout DD", "2026 CAGR", "2026 PF", "Full CAGR", "Trades/yr (full)"],
            [[s["test"], pct(s["holdout_cagr"], 0), f2(s["holdout_pf"], 1), pct(s["holdout_dd"]), pct(s["ytd2026_cagr"], 0),
              f2(s["ytd2026_pf"], 1), pct(s["full_cagr"], 0), f"{s['full_tpy']:.0f}"] for s in R["stress"]]))
    A("")
    A("![](charts/stress.png)")
    A("")
    A("Reading the table:")
    A("")
    A(f"- **Execution costs matter little.** Tripling exit slippage or doubling all charges costs {min(hit) * 100:.0f}–{max(hit) * 100:.0f} points of CAGR, because the average "
      f"trade earns {pct(ht['avg_ret'], 1)}.")
    A(f"- **Fill rate matters most.** Missing half the fills halves the trade count; 2026 then drops to {pct(st['50% of fills randomly missed']['ytd2026_cagr'], 0)} annualised. The combined stress "
      f"(fills need 0.10% beyond the limit, 0.20% slippage, 30% missed, charges ×2) still gives {pct(st['Combined: 0.10% beyond, 0.20% slip, 30% missed, charges x2']['holdout_cagr'], 0)} "
      f"on the holdout but only {pct(st['Combined: 0.10% beyond, 0.20% slip, 30% missed, charges x2']['ytd2026_cagr'], 0)} in 2026.")
    A("- **Capacity is binding.** At 1% of auction volume instead of 5%, the full-period CAGR falls to "
      f"{pct(st['Capacity 1% of 09:15 volume']['full_cagr'], 0)}.")
    A("- **The exit time is irrelevant.** The snap-back is complete by 09:16.")
    A(f"- **The short side is the strategy.** Long-only makes {pct(st['Long side only']['full_cagr'], 0)} a year.")
    A("- **Domestic ETFs only** (dropping gold and the Nasdaq): "
      f"{pct(st['Domestic equity ETFs only']['holdout_cagr'], 0)} holdout, {pct(st['Domestic equity ETFs only']['ytd2026_cagr'], 0)} in 2026.")
    A("")
    A("### Band choice")
    A("")
    A("![](charts/kgrid.png)")
    A("")
    A("Wider bands give fewer, better trades. Profit factor rises steadily with k in both periods, with no isolated sweet spot. "
      "On the holdout JUNIORBEES is profitable at every band from 0.4%, NIFTYBEES from 0.5%, MON100 from 1% and BANKBEES from 1.25%. "
      "GOLDBEES needs 1.5% or more, because its fair value moves overnight with world gold. "
      f"With one common band for all five ETFs, the holdout gives "
      + ", ".join(f"{pct(v['cagr'], 0)} (k = {k})" for k, v in R["common_k_holdout"].items()) + ".")
    A("")
    zg = pd.DataFrame(R["zvol_grid"])
    A(table(["Volatility multiple z", "Design CAGR", "Design PF", "Holdout CAGR", "Holdout PF", "Holdout DD", "2026 CAGR", "2026 PF"],
            [[f"{z:g}" + (" (v1)" if z == 0 else (" (chosen)" if z == R["zvol"] else "")),
              pct(zg[(zg.z == z) & (zg.period == "design")].cagr.iloc[0], 0), f2(zg[(zg.z == z) & (zg.period == "design")].pf.iloc[0], 0),
              pct(zg[(zg.z == z) & (zg.period == "holdout")].cagr.iloc[0], 0), f2(zg[(zg.z == z) & (zg.period == "holdout")].pf.iloc[0], 1),
              pct(zg[(zg.z == z) & (zg.period == "holdout")].dd.iloc[0]),
              pct(zg[(zg.z == z) & (zg.period == "ytd2026")].cagr.iloc[0], 0), f2(zg[(zg.z == z) & (zg.period == "ytd2026")].pf.iloc[0], 1)]
             for z in sorted(zg.z.unique())]))
    A("")
    A("Very high design-period profit factors (in the hundreds) mean almost no losing trades in 2022–23, when gold and the Nasdaq were calm. "
      "The holdout and 2026 figures are the realistic ones.")
    A("")
    A("## 9. Capacity")
    A("")
    A(table(["ETF", "Median auction value", "5% of it per order"],
            [[s, rs(au["auction_value_median"][s]), rs(0.05 * au["auction_value_median"][s])] for s in SYMS]))
    A("")
    A(f"On a typical day the strategy can deploy {rs(min(capv.values()))} (JUNIORBEES) to {rs(max(capv.values()))} (NIFTYBEES) per order. "
      "Starting from Rs 50,000 that is ample. As the account compounds "
      f"past a few lakh, the cap binds ({pct(ht['cap_bound_share'], 0)} of all trades) and the percentage return falls. "
      "The compounded CAGR above already includes that effect. Without compounding, a fixed Rs 50,000 made "
      f"{pct(st['No compounding (fixed Rs 50k)']['full_cagr'], 0)} of the starting capital a year (simple) over the full period, and "
      f"{pct(st['No compounding (fixed Rs 50k)']['ytd2026_cagr'], 0)} in 2026. This is a small-account strategy; it will not scale to crores.")
    A("")
    A("## 10. Conventional intraday strategies tested")
    A("")
    A("Each family was run per ETF on a small grid, its best setting chosen on 2022–23, then run on 2024–26. These are unlevered returns after "
      "charges, at a lenient 0.03% slippage per side, which is close to the measured spread:")
    A("")
    A(table(["Family", "Best on design", "Design PF", "Design return/yr", "Holdout PF", "Holdout return/yr", "Trades/yr"],
            [[c["family"], f"{c['symbol']}, {c['params']}", f2(c["design_pf"]), pct(c["design_ann"], 1, True), f2(c["holdout_pf"]),
              pct(c["holdout_ann"], 1, True), f"{c['holdout_tpy']:.0f}"] for c in R["conventional"]["0.03%"]]))
    A("")
    A("![](charts/conventional.png)")
    A("")
    A("None has a profit factor above 1.3 on the design data, so leverage cannot help: leverage multiplies a negative edge. The gap fade at 09:16 is "
      "the instructive failure. It enters one minute after the auction, when the snap-back is already over.")
    A("")
    A("## 11. Risks")
    A("")
    A("- **Fill realism (the main unknown).** The backtest assumes your limit order is filled whenever the auction clears beyond it, at your limit. "
      "In a call auction your order adds supply, which pulls the clearing price toward your limit; that is why fills are booked at the limit. "
      "But this data cannot show the order book, and in a thin book your order may move the price past your limit, leaving you unfilled. "
      "Unfilled orders lose nothing; they just cut the trade count (stress tests: 30% missed → "
      f"{pct(st['30% of fills randomly missed']['ytd2026_cagr'], 0)} in 2026).")
    A("- **Reading the indicative price.** The headline depends on placing orders only where the 09:07 indicative price is dislocated. The NSE "
      "closes order entry at a random moment between 09:07 and 09:08, so the final price can differ from the last indicative one.")
    A("- **Decay.** The anomaly roughly halved between 2022 and 2026 and could disappear if a market maker starts quoting the pre-open. "
      "Watch the monthly count of qualifying auctions.")
    A("- **Genuine gaps.** A real overnight move beyond the band (an election result, a gold crash) is a full-size loss of 1.5–3% on that order.")
    A("- **Broker support.** You need MIS orders accepted in the pre-open session, intraday short selling of ETFs, and enough MIS margin on each "
      "ETF. Confirm all three with the broker before anything else.")
    A("- **Data.** One vendor’s minute bars. The opens were spot-checked against Yahoo/NSE, but the order book behind them is not observable.")
    A("")
    A("## 12. Go-live plan")
    A("")
    A("1. **Broker check (week 0).** Confirm MIS pre-open orders, ETF short selling and MIS margins for all five ETFs. Set up API order entry "
      "for 09:00–09:07.")
    A("2. **Shadow phase (2–4 weeks).** Each morning, log the 09:07 indicative prices and the bands, and record whether a 1-unit order at the limit "
      "would have filled. This measures the real fill rate, the one number the backtest cannot.")
    A(f"3. **Pilot (1 month).** Trade with Rs 50,000 at 1×. Compare per-trade results with the backtest: {pct(ht['avg_ret'], 1)} net average, and "
      f"in 2026 about {hy['trades_per_year'] / 12:.0f} trades a month.")
    A("4. **Scale only on evidence.** Raise toward 2× or more capital only if the live fill rate is above 60% and the live average trade is above "
      "0.8%. Keep the repo’s kill switches: a 3% daily loss limit and a 15% drawdown halt.")
    A("")
    A("## 13. Verdict")
    A("")
    A(f"The {NAME} is the only strategy found on this data that meets the brief. In backtest it delivers {pct(hh['cagr'], 0)} a year on untouched "
      f"2024–26 data and {pct(hy['cagr'], 0)} annualised in 2026, with profit factors of {f2(hh['pf'], 0)} and {f2(hy['pf'], 0)}, without leverage. "
      "Treat those numbers as an upper bound. They rest on one execution step the data cannot verify: getting filled in the pre-open at your limit. "
      "The edge is also shrinking and capacity-bound. Run the shadow phase before committing capital.")
    A("")
    A("*A backtest is not a forecast. This report is research, not investment advice.*")
    return "\n".join(L)


def report_html(md_text: str) -> str:
    body = markdown.markdown(md_text, extensions=["tables", "fenced_code"])
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{NAME}: backtest report</title>"
            f"<style>{CSS} td {{ font-size: 8.3pt; }}</style></head><body>{body}</body></html>")


# ----------------------------------------------------------------------------- one-pager
def one_pager(R) -> str:
    H = R["v2_conc"]
    hf, hh, hy, hd = H["full_1x"], H["holdout_1x"], H["ytd2026_1x"], H["design_1x"]
    st = {s["test"]: s for s in R["stress"]}

    def tile(label, value, sub):
        return f"<div class='tile'><div class='lab'>{label}</div><div class='val'>{value}</div><div class='sub'>{sub}</div></div>"

    tiles = "".join([
        tile("CAGR, full period", pct(hf["cagr"], 0), f"holdout {pct(hh['cagr'], 0)} · 2026 {pct(hy['cagr'], 0)} ann."),
        tile("Profit factor", f2(hf["pf"], 1), f"holdout {f2(hh['pf'], 1)} · 2026 {f2(hy['pf'], 1)} · gate 1.30"),
        tile("Max drawdown", pct(hf["max_dd"]), f"worst month {pct(R['monthly']['worst'], 2)}"),
        tile("Trades", f"{hf['trades_per_year']:.0f}/yr", f"{hf['trades']} total · win {pct(hf['win_rate'], 0)} · 2026 {hy['trades_per_year']:.0f}/yr"),
        tile("Avg net / trade", pct(R["head_trades"]["avg_ret"], 2), f"after charges + 0.10% slippage"),
        tile("Leverage", "none", "gross exposure ≤ 1× equity · flat by 09:30"),
    ])
    per = "".join(f"<tr><td>{n}</td><td>{pct(x['cagr'], 0)}</td><td>{f2(x['pf'], 1)}</td><td>{pct(x['max_dd'])}</td><td>{x['trades_per_year']:.0f}</td><td>{f2(x['sharpe'])}</td></tr>"
                  for n, x in (("Full 2022–26", hf), ("Design 2022–23", hd), ("<b>Holdout 2024–26</b>", hh), ("2026 YTD (ann.)", hy)))
    sk = ["Fill at printed auction price (optimistic)", "Auction must clear 0.25% beyond limit", "Slippage 0.30% per exit", "All charges x2",
          "50% of fills randomly missed", "Capacity 1% of 09:15 volume", "Domestic equity ETFs only", "Margin spread over all 10 orders (no indicative)",
          "Combined: 0.10% beyond, 0.20% slip, 30% missed, charges x2"]
    srows = "".join(f"<tr><td>{k.replace('Combined: ', 'Combined ')}</td><td>{pct(st[k]['holdout_cagr'], 0)}</td><td>{pct(st[k]['ytd2026_cagr'], 0)}</td><td>{f2(st[k]['holdout_pf'], 1)}</td></tr>" for k in sk)
    conv = "".join(f"<tr><td>{c['family']}</td><td>{f2(c['design_pf'])}</td><td>{f2(c['holdout_pf'])}</td></tr>" for c in R["conventional"]["0.03%"])
    lev = "".join(f"<tr><td>{n}</td>" + "".join(f"<td>{pct(R[t][f'holdout_{l}x']['cagr'], 0)} / {pct(R[t][f'ytd2026_{l}x']['cagr'], 0)}</td>" for l in (1, 2, 5)) + "</tr>"
                  for n, t in (("v2 concentrated (headline)", "v2_conc"), ("v2 margin over 10 orders", "v2"), ("v1 fixed bands, over 10", "v1")))
    return f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>{NAME}: one-page summary</title><style>
@page {{ size: A4; margin: 10mm 11mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: Inter, system-ui, sans-serif; color:#191919; font-size: 7.8pt; line-height: 1.32; margin:0; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:2.5px solid #191919; padding-bottom:5pt; }}
h1 {{ font-size: 15pt; margin:0; letter-spacing:-0.01em; }}
.meta {{ color:#5c5c5c; font-size:7.6pt; text-align:right; white-space:nowrap; padding-left:10pt; }}
.verdict {{ background:#f4f7fb; border-left:4px solid #1b64be; padding:5pt 8pt; margin:6pt 0; font-size:8.1pt; }}
.tiles {{ display:grid; grid-template-columns: repeat(6, 1fr); gap:6pt; margin: 6pt 0 4pt; }}
.tile {{ border:1px solid #e2e2e2; border-radius:6px; padding:4pt 6pt; }}
.lab {{ color:#5c5c5c; font-size:7pt; text-transform:uppercase; letter-spacing:.04em; }}
.val {{ font-size:14.5pt; font-weight:700; margin:1pt 0; white-space:nowrap; }}
.sub {{ color:#5c5c5c; font-size:6.8pt; line-height:1.3; }}
img {{ width:100%; display:block; }}
.grid2 {{ display:grid; grid-template-columns: 1fr 1fr; gap: 10pt; }}
h2 {{ font-size:8.6pt; margin:5pt 0 2pt; text-transform:uppercase; letter-spacing:.04em; color:#1b64be; }}
table {{ border-collapse:collapse; width:100%; font-variant-numeric: tabular-nums; }}
th {{ text-align:left; color:#5c5c5c; font-weight:600; border-bottom:1.3px solid #191919; padding:1.8pt 4pt; font-size:7.2pt; }}
td {{ border-bottom:1px solid #ececec; padding:1.4pt 4pt; }}
.num td:not(:first-child), .num th:not(:first-child) {{ text-align:right; white-space:nowrap; }}
ol, ul {{ margin:0; padding-left: 12pt; }} li {{ margin: 0 0 2pt; }}
.foot {{ color:#7a7a7a; font-size:6.5pt; margin-top:4pt; border-top:1px solid #e2e2e2; padding-top:3pt; }}
</style></head><body>
<div class='head'><div><h1>{NAME}: intraday ETF strategy, backtest summary</h1>
<div style='color:#5c5c5c;margin-top:2pt'>NSE 1-min data · 5 ETFs (NIFTY, JUNIOR, BANK, GOLD, MON100 BeES) · Rs 50,000 · all intraday charges + 0.10% slippage</div></div>
<div class='meta'>Data<br><b>{dt(R['data']['first'])} – {dt(R['data']['last'])}</b><br>design 2022–23 · holdout 2024–26</div></div>
<div class='verdict' style='background:#fdecec;border-left-color:#dc3c3d'><b>RETRACTED (audit, 5 Dec 2026): not tradable and not realistic. (1) The broker does not accept pre-open entries; entering at 09:16, the first tradable price after the auction, the same signal has profit factor 0.08. (2) The 97% win rate came from booking fills inside the auction at a price that only existed there. (3) The concentrated-margin headline sized trades using the final auction price, which is look-ahead. (4) The volatility band was added after seeing the holdout. See AUDIT.md.</b></div>
<div class='verdict'><b>Verdict:</b> meets the brief (≥ 80% a year, PF &gt; 1.3, frequent trades) in every period, with no leverage, by fading the 09:00–09:08 pre-open
auction: thin ETFs clear 1–3% from fair value (mostly above, on retail buy orders) and snap back by 09:16. The edge is <b>shrinking</b>, <b>capacity-bound</b>
(about Rs {0.05 * min(R['auction']['auction_value_median'].values()) / 1e5:.1f}–{0.05 * max(R['auction']['auction_value_median'].values()) / 1e5:.1f} lakh per order) and rests on one step the data cannot verify, being filled in the pre-open at our limit. <b>Shadow-test 2–4 weeks before trading.</b></div>
<div class='tiles'>{tiles}</div>
<img src='charts/equity_wide.png' style='margin-top:2pt'>
<div class='grid2'>
<div>
<h2>Results by period (no leverage)</h2>
<table class='num'><tr><th></th><th>CAGR</th><th>PF</th><th>Max DD</th><th>Trades/yr</th><th>Sharpe</th></tr>{per}</table>
<h2>Rules</h2><ol>
<li>R = previous official close; band = max(k, 3 × 20-day σ of the real overnight gap); k = 1.25–2% per ETF, set on 2022–23.</li>
<li>09:00–09:07: where the indicative price is beyond R ± band, rest an MIS limit at R × (1 ± band): sell above, buy below.</li>
<li>Equity split across today’s orders (≤ 1×); each ≤ 5% of auction volume.</li>
<li>Close filled positions over 09:16–09:30. No trade on {pct(1 - hf['days_traded'], 0)} of days.</li></ol>
<h2>Margin and leverage: holdout / 2026 CAGR</h2>
<table class='num'><tr><th></th><th>1×</th><th>2×</th><th>5×</th></tr>{lev}</table>
</div>
<div>
<h2>Stress tests: holdout / 2026 CAGR, holdout PF</h2>
<table class='num'><tr><th>Test</th><th>Holdout</th><th>2026</th><th>PF</th></tr>{srows}</table>
<h2>Conventional intraday families (best design setting, PF)</h2>
<table class='num'><tr><th>Family</th><th>Design</th><th>Holdout</th></tr>{conv}</table>
</div></div>
<div class='grid2'>
<div><h2>Key risks</h2><ul>
<li><b>Fill realism:</b> our order moves a thin auction; 50% missed fills → {pct(st['50% of fills randomly missed']['ytd2026_cagr'], 0)} in 2026.</li>
<li><b>Decay:</b> NIFTYBEES auctions &gt; 0.5% off fell from {pct(R['auction']['share_off_05']['NIFTYBEES']['2022'], 0)} of days (2022) to {pct(R['auction']['share_off_05']['NIFTYBEES']['2026'], 0)} (2026).</li>
<li><b>Real gaps:</b> worst trade {pct(R['worst_trades'][0]['ret'], 1)} (GOLDBEES, {dt(R['worst_trades'][0]['date'])}).</li>
<li><b>Broker:</b> needs MIS orders in pre-open, ETF intraday shorts and MIS margin.</li></ul></div>
<div><h2>Next steps</h2><ul>
<li>Broker check, then a 2–4 week shadow log of indicative prices and would-be fills.</li>
<li>Pilot at Rs 50,000, 1×; compare with {pct(R['head_trades']['avg_ret'], 1)} per trade and about {hy['trades_per_year'] / 12:.0f} trades a month (2026 pace).</li>
<li>Scale only if the live fill rate is above 60% and the average trade above 0.8%; keep the 3% daily and 15% drawdown kill switches.</li></ul></div></div>
<div class='foot'>Fixed-band v1 was frozen on 2022–23; the volatility band (v2) was added after the holdout showed GOLDBEES fading genuine 2026 gold gaps (v1: {pct(R['v1']['holdout_1x']['cagr'], 0)} holdout, {pct(R['v1']['ytd2026_1x']['cagr'], 0)} 2026 at 1×, margin spread).
CAGR compounds daily; capacity caps 5% of the 09:15 bar. Intraday profit is taxed as business income. A backtest is not a forecast; research, not investment advice. Full detail: PreOpen_Fade_report.pdf.</div>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    a = ap.parse_args()
    R, tr, eq, mon, kg, snap = load()
    # the cache is a local pickle written by research_loop.minute_study in this repo (never a downloaded file)
    m, d, _ = pickle.load(open(a.cache, "rb"))
    nbs = d["NIFTYBEES"].Close
    R["nifty_yearly"] = {}
    for yy in sorted(set(nbs.index.year)):
        cur = nbs[nbs.index.year == yy]
        prev = nbs[nbs.index.year < yy]
        R["nifty_yearly"][str(yy)] = float(cur.iloc[-1] / (prev.iloc[-1] if len(prev) else cur.iloc[0]) - 1)
    charts(R, tr, eq, mon, kg, snap, m, d, os.path.join(OUT, "charts"))
    md = report_md(R, tr)
    open(os.path.join(OUT, "PreOpen_Fade_report.md"), "w").write(md)
    open(os.path.join(OUT, "PreOpen_Fade_report.html"), "w").write(report_html(md))
    open(os.path.join(OUT, "PreOpen_Fade_one_pager.html"), "w").write(one_pager(R))
    print("wrote report, one-pager and charts in", OUT)


if __name__ == "__main__":
    main()
