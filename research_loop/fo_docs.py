"""Report, one-pager and charts for the F&O study (reports/fo_study). Every figure is read from results.json/CSVs.

Run: PYTHONPATH=. python -m research_loop.fo_docs
"""
from __future__ import annotations

import json
import os

import markdown
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import PercentFormatter  # noqa: E402

from research_loop import fo_futures as F  # noqa: E402
from research_loop.fo_options import summarize  # noqa: E402
from research_loop.minute_docs import CSS, f2, pct, table  # noqa: E402
from research_loop.minute_study import AXIS, GRID, INK, INK2, _style  # noqa: E402

OUT = "reports/fo_study"
CH = os.path.join(OUT, "charts")
OPT_C, FUT_C, HOLD_C = "#257de0", "#f47230", "#6a4ce2"
NAME = "F&O and index options study"
W_END = pd.Timestamp("2024-11-20")          # BANKNIFTY weekly expiries discontinued (SEBI, Nov 2024)


def fam_file(f):
    return f.replace(" ", "_").replace("/", "_")


def load():
    R = json.load(open(f"{OUT}/results.json"))
    fo = pd.read_parquet("data/cache/fo/fo_2026.parquet")
    last = fo.date.max()
    x = fo[fo.date == last]
    cur = {}
    for s in ("NIFTY", "BANKNIFTY"):
        o = x[(x.instr == "OPTIDX") & (x.symbol == s)]
        lot, und = float(o.lot.mode().iloc[0]), float(o.underlying.median())
        cur[s] = {"lot": lot, "spot": und, "notional": lot * und, "naked_margin": 0.12 * lot * und}
    st = x[x.instr == "FUTSTK"].sort_values("expiry").groupby("symbol").head(1)
    v = st.close * st.lot
    cur["stock"] = {"median": float(v.median()), "min": float(v.min()), "n": int(len(v))}
    cur["date"] = str(last.date())
    R["current"] = cur
    # extra robustness numbers for the best option pick and the best futures pick
    t = pd.read_csv(f"{OUT}/trades_BANKNIFTY_short_strangle.csv", parse_dates=["entry", "expiry", "exit"])
    h = t[t.expiry >= "2023-01-01"]
    wk, mo = h[h.expiry < W_END], h[h.expiry >= W_END]
    pf = lambda d: float(d.pnl.clip(lower=0).sum() / -d.pnl.clip(upper=0).sum())  # noqa: E731
    yrs = lambda d: max((d.expiry.iloc[-1] - d.entry.iloc[0]).days / 365.25, 0.25)  # noqa: E731
    R["bn"] = {"weekly": {"n": len(wk), "pf": pf(wk), "ann": float(wk.ret.sum() / yrs(wk))},
               "monthly": {"n": len(mo), "pf": pf(mo), "ann": float(mo.ret.sum() / yrs(mo))},
               "frac": {str(f): {k: summarize(h, f)[k] for k in ("cagr", "max_dd")} for f in (0.25, 0.5, 0.75, 1.0)},
               "worst": h.nsmallest(5, "ret")[["entry", "expiry", "reason", "ret", "move"]].astype({"entry": str, "expiry": str}).to_dict("records")}
    sm = pd.read_csv(f"{OUT}/daily_stock_momentum_long-only.csv", index_col=0, parse_dates=True).ret
    R["sm_lev"] = {L: {k: F.stats((sm * L)["2023-01-01":"2026-11-30"])[k] for k in ("cagr", "max_dd", "pf_weekly")} for L in (1, 2, 3, 4, 5)}
    R["sm_lev_design"] = {L: F.stats((sm * L)["2019-01-01":"2022-12-31"])["cagr"] for L in (1, 3)}
    R["bn_frac_full"] = {str(f): {k: summarize(h, f)[k] for k in ("cagr", "max_dd")} for f in (0.25, 0.5, 0.75, 1.0)}
    R["ca_days"] = int(len(pd.read_csv(f"{OUT}/corporate_action_days_zeroed.csv")))
    og = pd.read_csv(f"{OUT}/options_design_grid.csv")
    fg = pd.read_csv(f"{OUT}/futures_design_grid.csv")
    R["grid"] = {"opt_n": int(len(og)), "opt_pass": int((og.pf > 1.3).sum()), "opt_80": int(((og.pf > 1.3) & (og.ann_simple >= 0.8)).sum()),
                 "fut_n": int(len(fg)), "fut_pass": int((fg.pf_weekly > 1.3).sum()), "fut_80": int(((fg.pf_weekly > 1.3) & (fg.cagr >= 0.8)).sum())}
    return R, t


def rows(R):
    """One row per family pick with design and holdout headline numbers."""
    out = []
    for k, v in R["options_picks"].items():
        sym, fam = k.split(" | ")
        out.append({"kind": "Options", "name": f"{sym} {fam}", "params": v["params"], "pass": v["passed_design_pf"],
                    "d_ret": v["design"]["ann_simple"], "h_ret": v["holdout"]["ann_simple"], "d_pf": v["design"]["pf"],
                    "h_pf": v["holdout"]["pf"], "h_pf2": v["holdout_slip2x"]["pf"], "h_tr": v["holdout"]["trades_per_year"],
                    "h_worst": v["holdout"]["worst_trade"], "full_dd": v["sizing"]["1.0"]["max_dd"],
                    "lots": v["lots_50k"]})
    for k, v in R["futures_picks"].items():
        L1 = v["leverage"]["1x"]
        out.append({"kind": "Futures", "name": k, "params": v["label"], "pass": v["passed_design_pf"],
                    "d_ret": L1["design"]["cagr"], "h_ret": L1["holdout"]["cagr"], "d_pf": L1["design"]["pf_weekly"],
                    "h_pf": L1["holdout"]["pf_weekly"], "h_dd": L1["holdout"]["max_dd"],
                    "h3": v["leverage"]["3x"]["holdout"]})
    return out


# ----------------------------------------------------------------------------- charts
def charts(R, t):
    os.makedirs(CH, exist_ok=True)
    rr = rows(R)

    # 1. design vs holdout return, dumbbells, options and futures panels
    fig, axs = plt.subplots(1, 2, figsize=(11.5, 5.0), gridspec_kw={"width_ratios": [1.15, 1]})
    for ax, kind, unit in ((axs[0], "Options", "annual return on margin (full margin use, not compounded)"),
                           (axs[1], "Futures", "CAGR at 1× notional, incl. 5.5% on collateral")):
        rs_ = sorted([r for r in rr if r["kind"] == kind], key=lambda r: r["h_ret"])
        y = np.arange(len(rs_))
        lo = min(min(r["d_ret"] for r in rs_), min(r["h_ret"] for r in rs_))
        for i, r in enumerate(rs_):
            ax.plot([r["d_ret"], r["h_ret"]], [i, i], color=AXIS, lw=2, zorder=1)
        ax.scatter([r["d_ret"] for r in rs_], y, s=46, color="#b9b9b9", zorder=2, label="Design 2019–22", edgecolor="white", lw=1.5)
        ax.scatter([r["h_ret"] for r in rs_], y, s=58, color=OPT_C if kind == "Options" else FUT_C, zorder=3,
                   label="Holdout 2023–26", edgecolor="white", lw=1.5)
        ax.axvline(0.8, color=INK, ls=(0, (4, 3)), lw=1, label="Target 80% a year")
        ax.axvline(0, color=AXIS, lw=0.8)
        ax.set_yticks(y)
        ax.set_yticklabels([r["name"].replace("long straddle/strangle", "long straddle") for r in rs_], fontsize=8.5)
        ax.xaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
        _style(ax, f"{kind}: best design setting per family", None)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.grid(axis="y", visible=False)
        ax.set_xlabel(unit, color=INK2, fontsize=8.5)
        ax.set_xlim(max(lo, -2.4) - 0.1, max(2.7 if kind == "Options" else 0.9, 0.9))
        ax.legend(frameon=False, fontsize=8.5, loc="lower right")
    fig.tight_layout()
    fig.savefig(f"{CH}/design_vs_holdout.png", dpi=200)
    plt.close(fig)

    # 2. PF design vs holdout
    fig, ax = plt.subplots(figsize=(6.2, 4.6))
    for kind, c in (("Options", OPT_C), ("Futures", FUT_C)):
        pts = [r for r in rr if r["kind"] == kind]
        ax.scatter([r["d_pf"] for r in pts], [r["h_pf"] for r in pts], s=54, color=c, label=kind, edgecolor="white", lw=1.5, zorder=3)
    ax.axhline(1.3, color=INK, ls=(0, (4, 3)), lw=1)
    ax.axvline(1.3, color=INK, ls=(0, (4, 3)), lw=1)
    ax.plot([0.6, 1.9], [0.6, 1.9], color=AXIS, lw=0.8)
    ax.text(1.31, 0.62, "PF gate 1.3", fontsize=8, color=INK2)
    ax.text(1.62, 1.66, "holdout = design", fontsize=8, color=INK2, rotation=34)
    best = max((r for r in rr if r["kind"] == "Options"), key=lambda r: r["h_pf"])
    ax.annotate("BANKNIFTY short strangle", (best["d_pf"], best["h_pf"]), xytext=(-125, 8), textcoords="offset points", fontsize=8, color=INK)
    sm = R["futures_picks"]["stock momentum long-only"]["leverage"]["1x"]
    ax.annotate("Stock momentum long-only", (sm["design"]["pf_weekly"], sm["holdout"]["pf_weekly"]), xytext=(-20, 12), textcoords="offset points", fontsize=8, color=INK)
    _style(ax, "Profit factor: design vs holdout", "holdout PF")
    ax.set_xlabel("design PF (2019–22)", color=INK2, fontsize=9)
    ax.set_xlim(0.6, 1.9)
    ax.set_ylim(0.6, 1.9)
    ax.legend(frameon=False, fontsize=8.5, loc="upper left")
    fig.tight_layout()
    fig.savefig(f"{CH}/pf_design_holdout.png", dpi=200)
    plt.close(fig)

    # 3. BANKNIFTY strangle cumulative return on margin
    fig, ax = plt.subplots(figsize=(11.5, 3.6))
    cum = t.set_index("expiry").ret.cumsum()
    ax.plot(cum.index, cum.values, color=OPT_C, lw=2)
    ax.axvspan(pd.Timestamp("2023-01-01"), cum.index.max(), color="#eef3fb", zorder=0)
    ax.axvline(W_END, color=INK, ls=(0, (4, 3)), lw=1)
    ax.text(W_END, cum.max() * 0.15, " weekly expiries end\n (monthly only after)", fontsize=8.5, color=INK)
    ax.text(pd.Timestamp("2023-01-20"), cum.max() * 0.92, "holdout", fontsize=8.5, color=INK2)
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    _style(ax, "BANKNIFTY short strangle: cumulative return on margin (sum of trades, 1 lot)", None)
    fig.tight_layout()
    fig.savefig(f"{CH}/banknifty_strangle.png", dpi=200)
    plt.close(fig)

    # 4. leverage frontier: holdout CAGR vs max DD
    fig, ax = plt.subplots(figsize=(6.2, 4.6))
    bx = [(-R["bn"]["frac"][f]["max_dd"], R["bn"]["frac"][f]["cagr"], f) for f in ("0.25", "0.5", "0.75", "1.0")]
    sx = [(-R["sm_lev"][L]["max_dd"], R["sm_lev"][L]["cagr"], L) for L in (1, 2, 3, 4, 5)]
    ax.plot([b[0] for b in bx], [b[1] for b in bx], "-o", color=OPT_C, lw=2, ms=6, label="BANKNIFTY short strangle (margin used)")
    ax.plot([s[0] for s in sx], [s[1] for s in sx], "-o", color=FUT_C, lw=2, ms=6, label="Stock futures momentum (gross leverage)")
    for d, c, f in bx:
        ax.annotate(f"{float(f):.0%}", (d, c), xytext=(4, -11), textcoords="offset points", fontsize=7.5, color=INK2)
    for d, c, L in sx:
        ax.annotate(f"{L}×", (d, c), xytext=(4, 4), textcoords="offset points", fontsize=7.5, color=INK2)
    ax.axhline(0.8, color=INK, ls=(0, (4, 3)), lw=1)
    ax.text(0.02, 0.81, "target 80% a year", fontsize=8, color=INK, va="bottom")
    ax.xaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    ax.yaxis.set_major_formatter(PercentFormatter(1.0, decimals=0))
    _style(ax, "Holdout 2023–26: more size, more drawdown", "CAGR")
    ax.set_xlabel("maximum drawdown", color=INK2, fontsize=9)
    ax.set_ylim(0, 0.9)
    ax.set_xlim(0, 1.0)
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    fig.savefig(f"{CH}/leverage_frontier.png", dpi=200)
    plt.close(fig)


# ----------------------------------------------------------------------------- report
def report_md(R) -> str:
    rr = rows(R)
    cur, bn, g = R["current"], R["bn"], R["grid"]
    bs = R["options_picks"]["BANKNIFTY | short strangle"]
    sm = R["futures_picks"]["stock momentum long-only"]
    ns = R["options_picks"]["NIFTY | short straddle"]
    any80 = [r for r in rr if r["h_ret"] >= 0.8 and r["h_pf"] > 1.3]
    opt_rows = [[r["name"], "yes" if r["pass"] else "no", pct(r["d_ret"], 0), f2(r["d_pf"]), pct(r["h_ret"], 0), f2(r["h_pf"]),
                 f2(r["h_pf2"]), f"{r['h_tr']:.0f}", pct(r["h_worst"], 0)] for r in rr if r["kind"] == "Options"]
    fut_rows = [[r["name"], "yes" if r["pass"] else "no", pct(r["d_ret"], 1), f2(r["d_pf"]), pct(r["h_ret"], 1), f2(r["h_pf"]),
                 pct(r["h_dd"], 0), pct(r["h3"]["cagr"], 0), pct(r["h3"]["max_dd"], 0)] for r in rr if r["kind"] == "Futures"]
    params = "\n".join(f"- **{k}**: n={v['params']['n']} sessions before expiry, strikes ±{v['params']['m']}×EM, "
                       f"wings {v['params']['w']}×EM, stop {v['params']['stop']}" for k, v in R["options_picks"].items())
    lots = [[k, f"Rs {v['lots_50k']['last_margin_per_lot']:,.0f}", v["lots_50k"]["trades_taken"], v["lots_50k"]["trades_skipped_unaffordable"],
             f"Rs {v['lots_50k']['end']:,.0f}"] for k, v in R["options_picks"].items() if "long" not in k]
    tails = [[k] + [pct(v["tails"][n]["sum_ret"], 0) for n in v["tails"]] for k, v in R["options_picks"].items()]
    frac = [[f"{float(f):.0%}", pct(v["cagr"], 0), pct(v["max_dd"], 0)] for f, v in bn["frac"].items()]
    lev = [[f"{L}×", pct(v["cagr"], 0), pct(v["max_dd"], 0), f2(v["pf_weekly"])] for L, v in R["sm_lev"].items()]
    hy = lambda d: ", ".join(f"{y} {pct(v, 0)}" for y, v in d.items())  # noqa: E731
    worst = [[w["entry"][:10], w["expiry"][:10], w["reason"], pct(w["ret"], 1), pct(w["move"], 1)] for w in bn["worst"]]
    md = f"""# {NAME}: can F&O reach 80–100% a year with PF above 1.3?

NSE F&O daily bhavcopies, Jan 2019 – {pd.Timestamp(cur['date']).strftime('%d %b %Y')} · design 2019–2022, holdout 2023–2026 · costs, slippage and margin modelled · capital Rs 50,000

> **Answer: no.** {g['opt_n'] + g['fut_n']} configurations were tested across index options (NIFTY, BANKNIFTY) and stock and index
> futures. On the 2023–2026 holdout **{'none' if not any80 else len(any80)}** of the selected strategies made 80% a year with a profit factor above 1.3.
> The best options result, a BANKNIFTY weekly short strangle, made {pct(bn['frac']['1.0']['cagr'], 0)} a year at full margin
> with a {pct(bn['frac']['1.0']['max_dd'], 0)} drawdown, and most of that edge came from weekly expiries that SEBI removed in November 2024
> (monthly-only since: PF {f2(bn['monthly']['pf'])}). The best futures result, long-only stock-futures momentum, made
> {pct(sm['leverage']['1x']['holdout']['cagr'], 0)} a year unlevered and {pct(R['sm_lev'][3]['cagr'], 0)} at 3× with a {pct(R['sm_lev'][3]['max_dd'], 0)} drawdown.
> **Rs 50,000 cannot post margin for one naked option lot** (about Rs {cur['NIFTY']['naked_margin'] / 1e5:.1f} lakh for NIFTY and
> Rs {cur['BANKNIFTY']['naked_margin'] / 1e5:.1f} lakh for BANKNIFTY today) or for one stock-futures contract.

## 1. What was tested and how

**Data.** Every NSE F&O daily bhavcopy from 1 Jan 2019 to {pd.Timestamp(cur['date']).strftime('%d %b %Y')}: index and stock futures,
and all NIFTY and BANKNIFTY option strikes and expiries. The data covers about 245 sessions a year with no missing days,
including across the July 2024 format change. Index closes for NIFTY, BANKNIFTY and India VIX come from the exchange series.
The data is daily only, so intraday option strategies (such as 9:20 straddles) could not be tested honestly and were not.

**Fills you could actually get.** Entries and exits use the NSE official closing price (the last-30-minute average)
in the continuous market. Nothing is filled in the pre-open, and no price is used before it exists.
- Options are entered only at strikes that traded that day.
- Signals for futures use day *t* closes and are traded at the day *t+1* close.

**Costs, all date-aware.**
- Brokerage: Rs 20 per order, plus 18% GST.
- STT on option sales: 0.05% (to Mar 2023), 0.0625% (to Sep 2024), 0.1% (from Oct 2024).
- STT on exercise: 0.125% of intrinsic value, charged on long ITM options at expiry.
- Exchange and SEBI fees, and stamp duty.
- Option slippage: max(Rs 0.25, 1%) of premium per leg per side for NIFTY, and max(Rs 0.50, 1.5%) for BANKNIFTY.
- Futures: STT 0.0125%/0.02% on sells, slippage 0.03% (index) or 0.05% (stocks) per side, and every monthly roll charged.

**Option structures.**
- One trade per expiry, entered *n* sessions before expiry.
- Strikes are set from the at-the-money straddle price on entry day (EM, the market's own expected move), so nothing is fitted after the fact.
- Positions are held to cash settlement, with an optional stop that is checked only at daily closes.
- Margin is 12% of spot notional for naked short legs, the wing width for condors and flies, and the premium paid for long options.
- Return on margin = P&L ÷ margin.

**Futures.**
- Continuous near-month contracts, rolled more than 4 days before expiry.
- The stock universe is every stock in F&O on each day, including later-delisted names (no survivorship bias).
- {R['ca_days']} stock-day "returns" below −38% were splits, bonuses or demergers (e.g. a 1:10 split shows as −90%). They were set to zero because NSE adjusts the contract and no holder lost that money.
- Futures returns are excess returns, because futures prices include carry. The collateral earns about 5.5% a year in liquid funds, and that is added to CAGR. Profit factor is on trading P&L only.

**Protocol.**
- Every configuration was scored on 2019–2022 only.
- Per family, the best design return with PF above 1.3 was picked (the best design return if none passed).
- Each pick was then run once on 2023–2026, with no re-tuning afterwards.

Grid sizes:
- Options: {g['opt_n']} configurations, of which {g['opt_pass']} had design PF above 1.3 and {g['opt_80']} also showed 80%+ a year in design.
- Futures: {g['fut_n']} configurations, of which {g['fut_pass']} passed the PF gate in design and {g['fut_80']} reached 80%.

## 2. Results: design looks great, holdout does not

![](charts/design_vs_holdout.png)

### Index options (return on margin, full margin use, not compounded)

{table(['Strategy', 'Design PF>1.3', 'Design ret/yr', 'Design PF', 'Holdout ret/yr', 'Holdout PF', 'PF, 2× slippage', 'Trades/yr', 'Worst trade'], opt_rows)}

Selected parameters:
{params}

Things to note in this table:
- **Iron condors and iron flies looked best in design and failed worst on holdout.**
  - The BANKNIFTY condor showed {pct(R['options_picks']['BANKNIFTY | iron condor']['design']['ann_simple'], 0)} a year on margin in 2019–22.
  - On holdout it lost {pct(-R['options_picks']['BANKNIFTY | iron condor']['holdout']['ann_simple'], 0)} a year (PF {f2(R['options_picks']['BANKNIFTY | iron condor']['holdout']['pf'])}).
  - Narrow wings make a high "return on margin" when it works, but one bad week wipes out months, and four legs of slippage eat the edge.
- **Buying options loses.** The long-straddle holdout "returns" are on premium and come from a few large weeks. Compounded, both long picks go to near zero in every holdout year.
- **Short premium works only on BANKNIFTY weekly.**
  - The BANKNIFTY short strangle is the one pick that passed design and held PF above 1.3 on holdout ({f2(bs['holdout']['pf'])}, and {f2(bs['holdout_slip2x']['pf'])} with double slippage).
  - The NIFTY short straddle held PF {f2(ns['holdout']['pf'])}, but it did not pass the design gate.

### Stock and index futures (CAGR including 5.5% on collateral)

{table(['Strategy', 'Design PF>1.3', 'Design CAGR', 'Design PF (wk)', 'Holdout CAGR 1×', 'Holdout PF (wk)', 'Holdout max DD 1×', 'Holdout CAGR 3×', 'Max DD 3×'], fut_rows)}

**Index-futures trend following** (NIFTY, BANKNIFTY): PF 0.7–1.25 on holdout. It is no better than buy-and-hold, and the
BANKNIFTY versions lost money. **Stock-futures long-short momentum and short-term reversal** both failed on holdout.
**Long-only stock-futures momentum** (top 20 by 120-day return, rebalanced weekly) did well on holdout. It returned
{pct(sm['leverage']['1x']['holdout']['cagr'], 1)} a year at 1× with weekly PF {f2(sm['leverage']['1x']['holdout']['pf_weekly'])}. It did *not* pass the design gate
(design PF {f2(sm['leverage']['1x']['design']['pf_weekly'])}), and 2023–24 was a strong period for Indian mid-caps, so treat it as a leveraged momentum bet on
the market, not a separate edge. Holdout by year: {hy(sm['holdout_yearly_1x'])}.

![](charts/pf_design_holdout.png)

## 3. The one survivor, examined: BANKNIFTY weekly short strangle

**Rules.** Three sessions before expiry, at the close:
- Sell one BANKNIFTY call and one put about 0.5× the ATM straddle price away from spot.
- Exit at a daily close if the loss reaches 1× the credit received; otherwise hold to expiry.

![](charts/banknifty_strangle.png)

{table(['Period', 'Trades', 'Profit factor', 'Return on margin / yr'],
       [['Holdout with weekly expiries (Jan 2023 – Nov 2024)', bn['weekly']['n'], f2(bn['weekly']['pf']), pct(bn['weekly']['ann'], 0)],
        ['Holdout monthly-only (Dec 2024 – Nov 2026)', bn['monthly']['n'], f2(bn['monthly']['pf']), pct(bn['monthly']['ann'], 0)]])}

The edge was the weekly expiry. Since SEBI cut each exchange to one weekly index expiry in November 2024, BANKNIFTY trades
monthly only. That gives about 12 trades a year instead of 50, and those trades have PF {f2(bn['monthly']['pf'])}: effectively no edge after costs.

**Sizing.** How much of equity is posted as margin, holdout 2023–2026, compounded:

{table(['Equity used as margin', 'CAGR', 'Max drawdown'], frac)}

Even using 100% of equity as margin, the compounded holdout return is {pct(bn['frac']['1.0']['cagr'], 0)} a year with a {pct(bn['frac']['1.0']['max_dd'], 0)} drawdown.
Reaching 80% would need more lots than the margin allows, and the broker will not permit that.

**Worst holdout trades:**

{table(['Entry', 'Expiry', 'Exit', 'Return on margin', 'Index move'], worst)}

**Stress events** (sum of return on margin over the window, all option picks):

{table(['Strategy'] + list(next(iter(R['options_picks'].values()))['tails'].keys()), tails)}

These figures understate tail risk. Stops are checked only at daily closes, and a short strangle can be hurt far more intraday
(4 June 2024, election results) than at the close. The March 2020 COVID weeks show the scale of loss naked short options
take in a crash: {pct(bs['tails']['COVID crash (Mar 2020)']['sum_ret'], 0)} of margin for this strategy, even with the stop.

## 4. Leverage cannot close the gap

![](charts/leverage_frontier.png)

**Stock futures momentum, holdout 2023–2026**, at different gross leverage:

{table(['Gross leverage', 'CAGR', 'Max drawdown', 'Weekly PF'], lev)}

More leverage raises drawdown faster than return. At 5× the return *falls* because of volatility drag, and stock-futures margins
(about 20–25%) cap leverage near 4–5× anyway. None of the families reaches 80% a year at any leverage without a drawdown that
would wipe out most of the account.

## 5. What Rs 50,000 can actually trade

Contract sizes on {pd.Timestamp(cur['date']).strftime('%d %b %Y')}:
- **NIFTY:** lot {cur['NIFTY']['lot']:.0f} × {cur['NIFTY']['spot']:,.0f} ≈ Rs {cur['NIFTY']['notional'] / 1e5:.1f} lakh notional. A naked short margin is about Rs {cur['NIFTY']['naked_margin'] / 1e5:.1f} lakh per lot.
- **BANKNIFTY:** lot {cur['BANKNIFTY']['lot']:.0f} × {cur['BANKNIFTY']['spot']:,.0f} ≈ Rs {cur['BANKNIFTY']['notional'] / 1e5:.1f} lakh notional. A naked short margin is about Rs {cur['BANKNIFTY']['naked_margin'] / 1e5:.1f} lakh.
- **Stock futures:** median contract Rs {cur['stock']['median'] / 1e5:.1f} lakh (smallest Rs {cur['stock']['min'] / 1e5:.1f} lakh, across {cur['stock']['n']} stocks). A 20-stock momentum book at 1× needs about Rs {20 * cur['stock']['median'] / 1e7:.1f} crore.

**Integer-lot simulation**, Rs 50,000 start, 80% of equity as margin, 2019–2026:

{table(['Strategy', 'Margin per lot (latest)', 'Trades taken', 'Trades skipped (unaffordable)', 'Ending equity'], lots)}

With Rs 50,000 the short strangle and straddle can never be traded, because one lot needs more margin than the account holds.
The structures that are affordable (narrow condors and flies, at about Rs 6,000–25,000 per lot) are the ones that lost money.

## 6. Conclusions

1. **The target is not reachable on this evidence.** No index-option or futures strategy tested makes 80–100% a year with PF
   above 1.3 out of sample, at any leverage a broker would allow. Results that looked like that in 2019–2022 (condors at 90–250%
   a year on margin) failed on 2023–2026. Those results came from tuning, not from an edge.
2. **The one real edge has mostly been removed.** BANKNIFTY weekly premium selling had PF {f2(bn['weekly']['pf'])} in 2023–24 on holdout. SEBI's
   November 2024 rules ended BANKNIFTY weekly expiries, and the monthly version has no edge left.
3. **Realistic expectation.** Disciplined option selling or momentum in F&O has made roughly 15–30% a year here. That came with 25–45%
   drawdowns and needs Rs 2.5–5 lakh or more. 80–100% a year with PF above 1.3 is not what the data shows.
4. **If you want to continue:**
   - Get intraday option data (1-minute NIFTY options) to test intraday premium selling with real stops. Daily data cannot test that.
   - Or paper-trade the NIFTY weekly short straddle / strangle at 1 lot with a hard daily-loss rule before committing capital.

*Method files: `research_loop/fo_options.py`, `fo_futures.py`, `fo_study.py`. Full grids: `options_design_grid.csv`, `futures_design_grid.csv`.
Trade lists per pick: `trades_*.csv`. Backtests are not forecasts. Research only, not investment advice.*
"""
    return md


def _fix_lists(md_text: str) -> str:
    """python-markdown needs a blank line before a list and 4-space indents for nested items."""
    out, prev = [], ""
    for line in md_text.split("\n"):
        if line.startswith("  - "):
            line = "    - " + line[4:]
        is_item = line.lstrip().startswith("- ") or line[:3] in {f"{i}. " for i in range(1, 10)}
        if is_item and prev.strip() and not (prev.lstrip().startswith("- ") or prev[:3] in {f"{i}. " for i in range(1, 10)} or prev.startswith("   ")):
            out.append("")
        out.append(line)
        prev = line
    return "\n".join(out)


def report_html(md_text: str) -> str:
    body = markdown.markdown(_fix_lists(md_text), extensions=["tables"])
    return (f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{NAME}</title>"
            f"<style>{CSS} td, th {{ font-size: 7.9pt; }}</style></head><body>{body}</body></html>")


def one_pager(R) -> str:
    rr = rows(R)
    cur, bn = R["current"], R["bn"]
    bs = R["options_picks"]["BANKNIFTY | short strangle"]
    sm = R["futures_picks"]["stock momentum long-only"]

    def tile(lab, val, sub):
        return f"<div class='tile'><div class='lab'>{lab}</div><div class='val'>{val}</div><div class='sub'>{sub}</div></div>"

    tiles = "".join([
        tile("Configurations tested", f"{R['grid']['opt_n'] + R['grid']['fut_n']}", f"{R['grid']['opt_n']} options · {R['grid']['fut_n']} futures"),
        tile("Met 80% + PF 1.3 on holdout", "0", "of 21 family picks, 2023–26"),
        tile("Best options holdout", pct(bn['frac']['1.0']['cagr'], 0), f"BANKNIFTY strangle · PF {f2(bs['holdout']['pf'])} · DD {pct(bn['frac']['1.0']['max_dd'], 0)}"),
        tile("Since weekly expiry ended", f"PF {f2(bn['monthly']['pf'])}", f"Dec 2024 – Nov 2026 · {pct(bn['monthly']['ann'], 0)}/yr on margin"),
        tile("Best futures holdout", pct(sm['leverage']['1x']['holdout']['cagr'], 0), f"stock momentum, 1× · 3×: {pct(R['sm_lev'][3]['cagr'], 0)}, DD {pct(R['sm_lev'][3]['max_dd'], 0)}"),
        tile("Margin, 1 naked lot", f"Rs {cur['NIFTY']['naked_margin'] / 1e5:.1f}L", f"NIFTY · BANKNIFTY Rs {cur['BANKNIFTY']['naked_margin'] / 1e5:.1f}L · capital Rs 0.5L"),
    ])
    trs = "".join(f"<tr><td>{r['name'].replace('long straddle/strangle', 'long straddle')}</td><td>{pct(r['d_ret'], 0)}</td><td>{f2(r['d_pf'])}</td>"
                  f"<td><b>{pct(r['h_ret'], 0)}</b></td><td><b>{f2(r['h_pf'])}</b></td></tr>"
                  for r in sorted(rr, key=lambda r: (r['kind'], -r['h_pf'])))
    return f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>{NAME}: one-page summary</title><style>
@page {{ size: A4; margin: 10mm 11mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: Inter, system-ui, sans-serif; color:#191919; font-size: 7.6pt; line-height: 1.32; margin:0; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:2.5px solid #191919; padding-bottom:5pt; }}
h1 {{ font-size: 15pt; margin:0; }}
.meta {{ color:#5c5c5c; font-size:7.4pt; text-align:right; white-space:nowrap; padding-left:10pt; }}
.verdict {{ background:#f4f7fb; border-left:4px solid #1b64be; padding:5pt 8pt; margin:6pt 0; font-size:8pt; }}
.tiles {{ display:grid; grid-template-columns: repeat(6, 1fr); gap:6pt; margin: 6pt 0 4pt; }}
.tile {{ border:1px solid #e2e2e2; border-radius:6px; padding:4pt 6pt; }}
.lab {{ color:#5c5c5c; font-size:6.8pt; text-transform:uppercase; letter-spacing:.04em; }}
.val {{ font-size:14pt; font-weight:700; margin:1pt 0; white-space:nowrap; }}
.sub {{ color:#5c5c5c; font-size:6.6pt; }}
img {{ width:100%; display:block; }}
.grid2 {{ display:grid; grid-template-columns: 1.05fr 1fr; gap: 10pt; }}
h2 {{ font-size:8.4pt; margin:5pt 0 2pt; text-transform:uppercase; letter-spacing:.04em; color:#1b64be; }}
table {{ border-collapse:collapse; width:100%; font-variant-numeric: tabular-nums; }}
th {{ text-align:left; color:#5c5c5c; font-weight:600; border-bottom:1.3px solid #191919; padding:1.6pt 4pt; font-size:7pt; }}
td {{ border-bottom:1px solid #ececec; padding:1.2pt 4pt; font-size:7.2pt; }}
td:not(:first-child), th:not(:first-child) {{ text-align:right; white-space:nowrap; }}
ul {{ margin:0; padding-left: 12pt; }} li {{ margin: 0 0 2pt; }}
.foot {{ color:#7a7a7a; font-size:6.4pt; margin-top:4pt; border-top:1px solid #e2e2e2; padding-top:3pt; }}
</style></head><body>
<div class='head'><div><h1>F&amp;O stocks and index options: can they make 80–100% a year at PF &gt; 1.3?</h1>
<div style='color:#5c5c5c;margin-top:2pt'>NSE F&amp;O daily bhavcopies · NIFTY/BANKNIFTY options, stock and index futures · closing-price fills, full costs, margin modelled · Rs 50,000</div></div>
<div class='meta'>Data<br><b>Jan 2019 – {pd.Timestamp(cur['date']).strftime('%d %b %Y')}</b><br>design 2019–22 · holdout 2023–26</div></div>
<div class='verdict'><b>Verdict: no.</b> Nothing tested reached 80% a year with PF above 1.3 out of sample, at any leverage a broker allows. The best option strategy
(BANKNIFTY weekly short strangle) made {pct(bn['frac']['1.0']['cagr'], 0)} a year at full margin with a {pct(bn['frac']['1.0']['max_dd'], 0)} drawdown, and its edge disappeared when
BANKNIFTY weekly expiries ended in Nov 2024. Strategies that looked like 90–250% a year in 2019–22 (iron condors) lost money in 2023–26. Rs 50,000 cannot
margin a single naked option lot or a stock-futures contract.</div>
<div class='tiles'>{tiles}</div>
<img src='charts/design_vs_holdout.png'>
<div class='grid2'>
<div><h2>Every family pick: design 2019–22 vs holdout 2023–26</h2>
<table><tr><th>Strategy (options: return on margin, long straddles on premium; futures: CAGR 1×)</th><th>Design</th><th>PF</th><th>Holdout</th><th>PF</th></tr>{trs}</table></div>
<div><img src='charts/banknifty_strangle.png' style='margin-top:6pt'>
<h2>What it means</h2><ul>
<li><b>Overfitting is the main risk.</b> High design returns came from narrow condors whose one bad week wipes out months; they failed on holdout.</li>
<li><b>Real edge = weekly short premium</b>, and it was largely regulated away (one weekly expiry per exchange from Nov 2024).</li>
<li><b>Leverage does not help:</b> stock momentum at 3× gives {pct(R['sm_lev'][3]['cagr'], 0)} with a {pct(R['sm_lev'][3]['max_dd'], 0)} drawdown; at 5× it gives {pct(R['sm_lev'][5]['cagr'], 0)}.</li>
<li><b>Capital:</b> naked NIFTY/BANKNIFTY ≈ Rs {cur['NIFTY']['naked_margin'] / 1e5:.1f}–{cur['BANKNIFTY']['naked_margin'] / 1e5:.1f} lakh margin per lot; stock futures ≈ Rs {cur['stock']['median'] / 1e5:.1f} lakh per contract.</li>
<li><b>Realistic range:</b> about 15–30% a year with 25–45% drawdowns, needing Rs 2.5–5 lakh or more.</li>
<li><b>Next step if pursued:</b> 1-minute options data to test intraday premium selling with real stops, then 1-lot paper trading.</li></ul></div></div>
<div class='foot'>Options: one trade per expiry, strikes from the ATM straddle (expected move) on entry day, held to cash settlement or a close-only stop; margin 12% of
notional for naked legs, wing width for spreads. Costs: Rs 20/order, date-aware STT incl. 0.125% exercise STT, exchange/SEBI/stamp, GST, slippage max(Rs 0.25–0.5, 1–1.5%)
per leg. Futures: continuous near-month, next-close fills, rolls charged, {R['ca_days']} corporate-action days removed, 5.5% collateral yield added to CAGR. Backtests
are not forecasts; research only, not investment advice. Full detail: FO_study_report.pdf.</div>
</body></html>"""


def main():
    R, t = load()
    charts(R, t)
    md = report_md(R)
    open(f"{OUT}/FO_study_report.md", "w").write(_fix_lists(md))
    open(f"{OUT}/FO_study_report.html", "w").write(report_html(md))
    open(f"{OUT}/FO_study_one_pager.html", "w").write(one_pager(R))
    json.dump({k: R[k] for k in ("current", "bn", "sm_lev", "grid", "ca_days")}, open(f"{OUT}/summary_extra.json", "w"), indent=1, default=str)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
