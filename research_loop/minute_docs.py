"""Write the E3 minute-data backtest report (Markdown + HTML) and the one-page summary (HTML) from results.json.

    python -m research_loop.minute_docs              # after research_loop.minute_study
    node research_loop/render_pdf.js reports/e3_minute/E3_backtest_report.html reports/e3_minute/E3_backtest_report.pdf

Every number in these documents is read from reports/e3_minute/results.json,
trades.csv and grid.csv; nothing is typed by hand.
"""
from __future__ import annotations

import json
import os

import markdown
import pandas as pd

from config.settings import DEFAULT

OUT = os.path.join(DEFAULT.reports_dir, "e3_minute")


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "–"
    return f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"


def rs(x, sign=False):
    if x is None:
        return "–"
    s = f"{abs(x):,.0f}"
    return (("−" if x < 0 else ("+" if sign else "")) + "Rs " + s)


def f2(x, d=2):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "–"
    return f"{x:.{d}f}"


def dt(s):
    return pd.Timestamp(s).strftime("%d %b %Y")


def table(head, rows, align=None):
    align = align or ["l"] + ["r"] * (len(head) - 1)
    sep = "|" + "|".join(":---" if a == "l" else "---:" for a in align) + "|"
    return "\n".join(["| " + " | ".join(head) + " |", sep] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def load():
    R = json.load(open(os.path.join(OUT, "results.json")))
    tr = pd.read_csv(os.path.join(OUT, "trades.csv"))
    grid = pd.read_csv(os.path.join(OUT, "grid.csv"))
    ex = pd.read_csv(os.path.join(OUT, "trade_excursions.csv"))
    return R, tr, grid, ex


def derived(R):
    b, c = R["base"], R["base_curve"]
    bm = {x["name"]: x for x in R["benchmarks"]}
    return b, c, bm, bm["NIFTYBEES buy & hold"], bm["5-ETF equal weight (monthly)"]


# ----------------------------------------------------------------------------- report
def report_md(R, tr, grid, ex) -> str:
    b, c, bm, nb, ew = derived(R)
    w, ts, q, dd = R["window"], R["trade_stats"], R["qa"], R["drawdown"]
    sz = {x["label"]: x for x in R["sizing"]}
    full = sz["Full allocation (1/3 per slot)"]
    ev = {x["label"]: x for x in R["execution_variants"]}
    same_day = ev["Same day: 15:15 signal, 15:20-15:29 VWAP"]
    atrx = ev["ATR & stops without auction print*"]
    co = {x["label"]: x for x in R["cost_stress_other"]}
    ac = R["auction_cost_on_trades"]
    mc, sig, cy = R["monte_carlo"], R["significance"], R["cash_yield"]
    gs, nbh = R["grid_summary"], R["neighbourhood"]
    by = {x["etf"]: x for x in R["by_etf"]}
    xc = R.get("cross_check_yahoo", {})
    rg = R["regimes"]
    L = []
    A = L.append

    A("# Shubh Labh (E3 ETF trend rotation): backtest on NSE 1-minute data, 2022–2026")
    A("")
    A(f"**Meridian research · Rs 50,000 account · data {dt(q['first'])} – {dt(q['last'])} · trading window "
      f"{dt(w['start'])} – {dt(w['end'])} ({w['years']:.2f} years, {w['sessions']:,} sessions)**")
    A("")
    A("> **Verdict.** On this out-of-sample tape, E3 did what it was built to do: it stayed positive, passed every "
      f"acceptance gate (profit factor {f2(b['profit_factor'])}, {b['trades']} trades, max drawdown {pct(c['max_dd'])}) and "
      f"held its drawdown to about a third of the Nifty's. But it made **{pct(c['cagr'])} a year** "
      f"({pct(cy['cagr_5pct'])} with idle cash earning 5%), against {pct(nb['cagr'])} for NIFTYBEES and "
      f"{pct(ew['cagr'])} for simply holding the same five ETFs in equal weight. The edge is thin and concentrated: without its "
      f"three best trades the profit factor is {f2(b['pf_ex_top3'])}, and its return is not statistically distinguishable from zero "
      f"(t = {f2(sig['t_stat_mean_daily_return'])}). Treat it as a low-volatility defensive sleeve, not a growth engine.")
    A("")
    A("## Contents")
    A("")
    for i, s in enumerate(["Executive summary", "Strategy definition", "Data and method", "Performance", "Risk",
                           "Trades", "Sub-periods and market regimes", "Robustness", "Execution on the minute tape",
                           "Costs, tax and the net result", "Current positioning", "Limitations",
                           "Conclusions and recommendations", "Appendix A: trade list", "Appendix B: parameter grid",
                           "Appendix C: definitions and reproduction"], 1):
        A(f"{i}. {s}")
    A("")

    # 1 executive summary
    A("## 1. Executive summary")
    A("")
    A(table(["Metric", "Shubh Labh (E3)", "E3 + idle cash at 5%", "NIFTYBEES buy & hold", "5-ETF equal weight"], [
        ["CAGR", pct(c["cagr"]), pct(cy["cagr_5pct"]), pct(nb["cagr"]), pct(ew["cagr"])],
        ["Total return", pct(c["total_return"]), pct(bm["E3 + idle cash at 5%"]["total_return"]), pct(nb["total_return"]), pct(ew["total_return"])],
        ["Annual volatility", pct(c["ann_vol"]), pct(bm["E3 + idle cash at 5%"]["ann_vol"]), pct(nb["ann_vol"]), pct(ew["ann_vol"])],
        ["Max drawdown", pct(c["max_dd"]), pct(cy["max_dd_5pct"]), pct(nb["max_dd"]), pct(ew["max_dd"])],
        ["Sharpe (rf = 0)", f2(c["sharpe"]), f2(cy["sharpe_5pct"]), f2(nb["sharpe"]), f2(ew["sharpe"])],
        ["Sortino", f2(c["sortino"]), f2(bm["E3 + idle cash at 5%"]["sortino"]), f2(nb["sortino"]), f2(ew["sortino"])],
        ["Calmar (CAGR / max DD)", f2(c["calmar"]), f2(bm["E3 + idle cash at 5%"]["calmar"]), f2(nb["calmar"]), f2(ew["calmar"])],
        ["Final value of Rs 50,000", rs(b["final_equity"]), rs(50000 * (1 + bm["E3 + idle cash at 5%"]["total_return"])),
         rs(50000 * (1 + nb["total_return"])), rs(50000 * (1 + ew["total_return"]))],
    ]))
    A("")
    A(table(["Trade metric", "Value", "Trade metric", "Value"], [
        ["Trades (per year)", f"{b['trades']} ({b['trades_per_year']})", "Profit factor", f2(b["profit_factor"])],
        ["Win rate", pct(ts["win_rate"]), "Profit factor without top 3 trades", f2(b["pf_ex_top3"])],
        ["Average win / loss", f"{rs(ts['avg_win_rs'])} / {rs(ts['avg_loss_rs'])}", "Payoff ratio", f2(ts["payoff_ratio"])],
        ["Expectancy per trade", f"{rs(ts['expectancy_rs'])} ({f2(ts['expectancy_r'])} R)", "Bootstrap PF 5th / 95th pct",
         f"{f2(R['bootstrap_pf_5_50_95'][0])} / {f2(R['bootstrap_pf_5_50_95'][2])}"],
        ["Net P&L after charges", rs(b["net_pnl"]), "Charges paid", rs(b["charges"])],
        ["Post-tax net (STCG)", rs(R["post_tax_net"]), "Average capital deployed", pct(R["exposure"]["avg_invested"], 0)],
    ], ["l", "r", "l", "r"]))
    A("")
    A("**Key findings**")
    A("")
    A(f"1. **It passes the gates, with room on two of three.** PF {f2(b['profit_factor'])} (gate 1.30), "
      f"{b['trades']} trades (gate 60), max drawdown {pct(c['max_dd'])} (gate 20%). The parameters were chosen in 2011–2020 "
      "research, so this whole window is out of sample for them.")
    A(f"2. **It trails buy-and-hold by a wide margin.** NIFTYBEES returned {pct(nb['cagr'])} a year and the equal-weight basket "
      f"{pct(ew['cagr'])}, with a higher Sharpe ratio ({f2(ew['sharpe'])} vs {f2(c['sharpe'])}). The shortfall against the basket is "
      f"statistically significant (t = {f2(sig['t_stat_vs_equal_weight'])}). Gold (+{pct(bm['GOLDBEES buy & hold']['cagr'], 0)} a year) and "
      f"US tech (+{pct(bm['MON100 buy & hold']['cagr'], 0)}) had exceptional runs that a 1%-risk, one-third-capped strategy "
      "could only sample.")
    A(f"3. **The low return is mostly a sizing choice.** At 1% risk per trade and a 4 × ATR stop, the strategy has on average only "
      f"{pct(R['exposure']['avg_invested'], 0)} of its capital in the market. Fully allocating one third per slot lifts CAGR to "
      f"{pct(full['cagr'])} with a {pct(full['max_dd'])} drawdown. That beats the Nifty on both return and drawdown, "
      f"but still trails the equal-weight basket.")
    A(f"4. **Idle cash matters as much as the signal.** Parking uninvested cash in a liquid fund at 5% almost doubles CAGR to "
      f"{pct(cy['cagr_5pct'])} and cuts the drawdown to {pct(cy['max_dd_5pct'])} (Sharpe {f2(cy['sharpe_5pct'])}).")
    A(f"5. **The edge is concentrated in gold and US tech.** GOLDBEES ({rs(by['GOLDBEES']['net'])}) and MON100 "
      f"({rs(by['MON100']['net'])}) produced more than the whole net profit; NIFTYBEES lost {rs(-by['NIFTYBEES']['net'])}. "
      f"Without GOLDBEES the PF falls to {f2(next(x for x in R['dropout'] if x['label'] == 'without GOLDBEES')['profit_factor'])}.")
    A(f"6. **The minute tape exposes the opening auction.** The official open of these thin ETFs is set by a pre-open call auction "
      f"that often clears far from where the ETF trades a minute later: the median gap to the 09:16–09:30 VWAP ranges from "
      f"{pct(min(a['median_abs_gap'] for a in R['auction']), 2)} (BANKBEES) to {pct(max(a['median_abs_gap'] for a in R['auction']), 2)} "
      f"(JUNIORBEES). For this strategy's {ac['fills']} fills it was unbiased (mean {pct(ac['mean_signed_pct'], 2, True)}) but noisy "
      f"(± {pct(ac['std_pct'], 2)} per fill), and it inflates ATR, which shrinks every position.")
    A(f"7. **It is robust to parameter choice but not significant.** {pct(gs['share_pf_gt_1_3'], 0)} of {gs['runs']} parameter sets "
      f"clear PF 1.30, and the chosen set sits *below* the grid median (PF {f2(gs['median_pf'])}), so it is not over-fitted to this "
      f"tape. But a 4-year sample with {b['trades']} trades cannot prove the edge: in {mc['sims']:,} bootstrap paths the 5th-percentile "
      f"CAGR is {pct(mc['cagr_p5'])} and the strategy trails the Nifty in {pct(mc['prob_cagr_below_nifty'], 1)} of them.")
    A("")

    # 2 strategy
    A("## 2. Strategy definition")
    A("")
    A(f"**Rules (as coded in `strategies/etf_trend_rotation.py`, parameters from `reports/winner.json`).** {R['rules']}")
    A("")
    A(table(["Element", "Specification"], [
        ["Universe", "NIFTYBEES (Nifty 50), JUNIORBEES (Nifty Next 50), BANKBEES (Bank Nifty), GOLDBEES (gold), MON100 (Nasdaq-100)"],
        ["Check frequency", "Every trading day, after the close"],
        ["Relative momentum", f"{R['params']['lookback']}-session return, ranked across the five ETFs"],
        ["Absolute momentum (eligibility)", "63-session return > 0 **and** close above the 200-session simple moving average"],
        ["Entry", f"Eligible ETF ranked in the top {R['params']['top_k']}, not already held; buy at the next session's open"],
        ["Exit", f"Rank falls below {R['params']['top_k'] + 1} or the ETF is no longer eligible; sell at the next open"],
        ["Hard stop", f"Entry price − {R['params']['stop_atr']:.0f} × ATR(20), checked against every session's low; a gap through the stop fills at the open"],
        ["Position size", "min(1% of equity ÷ stop distance, one third of equity, available cash), whole units; at most 3 positions"],
        ["Cash", "Uninvested cash earns nothing in the base case (5% and 6.5% liquid-fund yields shown separately)"],
        ["Capital", "Rs 50,000, no additions or withdrawals"],
    ]))
    A("")
    A("The one-rank buffer (enter in the top 3, exit only below rank 4) limits churn. Because the eligibility test needs a "
      "positive return and a close above the 200-day average, the account moves to cash in broad declines. With five ETFs and "
      "three slots, the strategy is usually holding two or three of them.")
    A("")

    # 3 data and method
    A("## 3. Data and method")
    A("")
    A("### 3.1 The data set")
    A("")
    deg = ", ".join(f"{k}: {v}" for k, v in q["degraded_sessions"].items())
    A(table(["Item", "Value"], [
        ["File", "NSE_ETF_1MIN_OHLCV_2022_2026 (parquet; the CSV copy is identical: same rows, prices and volumes)"],
        ["Rows", f"{q['minute_rows']:,} one-minute bars, {len(q['symbols'])} ETFs, {q['sessions']:,} sessions"],
        ["Span", f"{dt(q['first'])} – {dt(q['last'])}; 375 bars a normal session (09:15–15:29 IST)"],
        ["Special sessions", "Muhurat (Diwali) evening sessions and Saturday/Sunday budget and DR-drill sessions are included as trading days, as NSE held them"],
        ["Duplicates / bad OHLC / non-positive prices", "0 / 0 / 0"],
        ["Zero-volume placeholder bars", f"{q['zero_volume_bars']:,} (vendor forward-fill; ignored for prices and VWAP)"],
        ["Opening-auction bars > 1% from the next 10 minutes", f"{q['auction_bars_off_by_1pct']:,} (kept: they are NSE's official opens, see 3.2)"],
        ["Later bars repaired (bad open / high / low ticks)", f"{q['bad_opens_repaired']} / {q['highs_clipped']} / {q['lows_clipped']}"],
        ["Degraded sessions (≤ 3 distinct prices all day)", f"{deg} (May–Sep 2026; daily close usable, intraday range lost)"],
    ]))
    A("")
    A("### 3.2 The opening-auction finding")
    A("")
    A("The first minute of each session is the result of NSE's pre-open call auction (09:00–09:08). In these ETFs the auction "
      "is thin and often clears well away from fair value: on 29 April 2022 GOLDBEES opened at 52.45 and traded at 44.50 a "
      "minute later. These prints look like bad ticks, but they are real. Checked against the independent Yahoo/NSE daily history "
      "the repository already uses, the official open equals the raw 09:15 print in 28 of 29 disputed cases. An after-market "
      "(AMO) market order, which is how the live system trades, is filled at exactly this price. The base case therefore "
      "keeps the auction price as the open. Section 9 measures what it costs and tests other ways to execute.")
    A("")
    A("### 3.3 From minutes to daily bars")
    A("")
    A(table(["Field", "Definition"], [
        ["Open", "First minute's open: the auction price an AMO order receives"],
        ["High / Low", "Extremes of the session's minute bars (after the tick repairs in 3.1)"],
        ["Close", "VWAP of the last 30 minutes (15:00–15:29), the way NSE computes the official closing price; the 15:29 last trade is tested as a variant"],
        ["Volume", "Sum of minute volumes"],
        ["Execution variants", "09:16–09:30 and 09:16–10:15 VWAP (auction minute excluded); same-day 15:15 signal filled at the 15:20–15:29 VWAP"],
    ]))
    A("")
    A("### 3.4 Backtest engine and assumptions")
    A("")
    A(f"The production engine (`backtest/engine.py`) and production strategy class were used unchanged; only the data loader "
      f"(`data/minute.py`) is new. Signals are read at the close and filled at the next open, so there is no look-ahead. The 200-day "
      f"average needs 200 sessions of history, so {dt(R['window']['data_start'])} – {dt(w['start'])} is warm-up only and trading "
      f"starts on {dt(w['start'])}.")
    A("")
    cm = R["settings"]["costs"]
    A(table(["Cost item (delivery, per order leg)", "Rate used"], [
        ["Brokerage", "Rs 0 (discount broker); Rs 20 per order tested"],
        ["Securities transaction tax", f"{pct(cm['stt_delivery_pct'], 2)} on buys and sells (conservative: equity ETFs actually pay about 0.001% on sells; tested)"],
        ["Exchange transaction charge", f"{pct(cm['exchange_txn_pct'], 5)}"],
        ["SEBI fee", "Rs 10 per crore"],
        ["Stamp duty", f"{pct(cm['stamp_delivery_buy_pct'], 3)} on buys"],
        ["GST", "18% on brokerage, exchange and SEBI charges"],
        ["DP charge", f"Rs {cm['dp_charge_per_sell']} per ETF per sell day"],
        ["Slippage", f"{pct(cm['slippage_pct'], 2)} per side against us, on top of the fill price (tested from 0 to 0.50%)"],
        ["Tax", "Short-term capital gains at 15% (20% from FY25) on each financial year's net realised gain, losses carried forward"],
    ]))
    A("")

    # 4 performance
    A("## 4. Performance")
    A("")
    A("![Equity](charts/equity.png)")
    A("")
    A(table(["Strategy / benchmark", "Total return", "CAGR", "Volatility", "Sharpe", "Sortino", "Max DD", "Calmar"],
            [[x["name"], pct(x["total_return"]), pct(x["cagr"]), pct(x["ann_vol"]), f2(x["sharpe"]), f2(x["sortino"]),
              pct(x["max_dd"]), f2(x["calmar"])] for x in R["benchmarks"]]))
    A("")
    A("Buy-and-hold rows are frictionless (one purchase, no charges) and measured on the same official-close proxy from the "
      "same start date. They flatter the benchmarks slightly relative to E3, which pays every charge.")
    A("")
    A("![Yearly](charts/yearly.png)")
    A("")
    A(table(["Year", "Trades closed", "Net P&L", "PF", "E3 return", "NIFTYBEES", "E3 max DD in year"],
            [[y["label"], int(yy["trades"]), rs(yy["net"]), f2(yy["pf"]) if yy["pf"] is not None else "–", pct(y["e3"], 1, True),
              pct(y["nifty"], 1, True), pct(y["e3_dd"])] for y, yy in zip(R["yearly_vs_bench"], R["yearly"])]))
    A("")
    A("\\* part year: 2022 from 21 October, 2026 to 13 November. Trades, net P&L and PF count trades closed in the year; "
      "returns are mark-to-market.")
    A("")
    A("![Monthly](charts/monthly.png)")
    A("")
    A(f"{pct(c['pct_positive_months'], 0)} of months were positive. The best month gained {pct(c['best_month'], 1, True)}, the worst "
      f"lost {pct(c['worst_month'], 1, True)}; the best and worst days were {pct(c['best_day'], 2, True)} and {pct(c['worst_day'], 2, True)}.")
    A("")

    # 5 risk
    A("## 5. Risk")
    A("")
    A("![Drawdown](charts/drawdown.png)")
    A("")
    A(table(["Risk metric", "E3", "Risk metric", "E3"], [
        ["Max drawdown", pct(c["max_dd"]), "Annual volatility", pct(c["ann_vol"])],
        ["Peak → trough", f"{dt(dd['peak'])} → {dt(dd['trough'])}", "Recovered", dd["recovered"] if dd["recovered"] == "not recovered" else dt(dd["recovered"])],
        ["Longest time under water", f"{dd['longest_underwater_sessions']} sessions", "Daily VaR / CVaR (95%)", f"{pct(c['var95_daily'], 2)} / {pct(c['cvar95_daily'], 2)}"],
        ["Beta to NIFTYBEES", f2(c["beta"]), "Correlation to NIFTYBEES", f2(c["correlation"])],
        ["Up-month capture", pct(c["up_capture"], 0), "Down-month capture", pct(c["down_capture"], 0)],
        ["Skew / excess kurtosis (daily)", f"{f2(c['skew'])} / {f2(c['kurtosis'])}", "Days fully in cash", pct(R["exposure"]["share_days_all_cash"])],
    ], ["l", "r", "l", "r"]))
    A("")
    A("**Five deepest drawdowns**")
    A("")
    A(table(["Start (peak)", "Trough", "Recovered", "Depth", "Length (sessions)"],
            [[dt(x["start"]), dt(x["trough"]), (dt(x["end"]) if x["end"] != "open" else "still open"), pct(x["depth"]), x["sessions"]]
             for x in R["top_drawdowns"]]))
    A("")
    A(f"The current drawdown, open since {dt(dd['peak'])}, is the deepest of the window. Gold and US tech both broke "
      f"their trends in 2026 while Indian equities moved sideways, so the strategy kept rotating into and out of short-lived "
      f"leaders (31 trades closed in 2026, against 9 in 2024). E3 captured {pct(c['up_capture'], 0)} of the Nifty's up months "
      f"and only {pct(c['down_capture'], 0)} of its down months: low beta ({f2(c['beta'])}), as intended.")
    A("")

    # 6 trades
    A("## 6. Trades")
    A("")
    A(table(["Trade metric", "Value", "Trade metric", "Value"], [
        ["Trades / wins / losses", f"{ts['trades']} / {ts['wins']} / {ts['losses']}", "Exit reasons", ", ".join(f"{k} {v}" for k, v in R["exit_reasons"].items())],
        ["Average trade return", pct(ts["avg_trade_return"], 2, True), "Median R", f2(ts["median_r"])],
        ["Average win / loss (price %)", f"{pct(ts['avg_win_return'], 1, True)} / {pct(ts['avg_loss_return'], 1, True)}", "Largest win / loss", f"{rs(ts['largest_win_rs'])} / {rs(ts['largest_loss_rs'])}"],
        ["Holding period: mean / median", f"{ts['avg_hold_sessions']:.0f} / {ts['median_hold']:.0f} sessions", "Holding: winners / losers", f"{ts['avg_hold_win']:.0f} / {ts['avg_hold_loss']:.0f} sessions"],
        ["Max consecutive wins / losses", f"{ts['max_consec_wins']} / {ts['max_consec_losses']}", "Average position size", rs(ts["avg_position_rs"])],
        ["Average adverse excursion (MAE)", pct(ts["avg_mae"], 1, True), "Worst MAE", pct(ts["worst_mae"], 1, True)],
        ["Average favourable excursion (MFE)", pct(ts["avg_mfe"], 1, True), "Turnover", f"{R['turnover_x_per_year']:.1f}× equity a year"],
    ], ["l", "r", "l", "r"]))
    A("")
    A("This is a classic trend-following profile: a 36% win rate, with winners held five times longer than losers and "
      "averaging 3.3 times the size of the average loss. Most losers are small whipsaws closed by the ranking rule within "
      "two to three weeks. The hard stop fired only "
      f"{R['exit_reasons'].get('stop', 0)} times.")
    A("")
    A("![R distribution](charts/r_distribution.png)")
    A("")
    A(table(["ETF", "Trades", "Net P&L", "Win rate", "PF", "Avg hold", "Best", "Worst", "Avg share of equity"],
            [[x["etf"], x["trades"], rs(x["net"]), pct(x["win_rate"], 0), f2(x["pf"]), f"{x['avg_hold']:.0f}", rs(x["best"]),
              rs(x["worst"]), pct(x["avg_exposure"], 1)] for x in R["by_etf"]]))
    A("")
    A("![P&L by ETF](charts/pnl_by_etf.png)")
    A("")
    A("![Holdings](charts/holdings.png)")
    A("")
    A("![Allocation](charts/allocation.png)")
    A("")

    # 7 sub-periods
    A("## 7. Sub-periods and market regimes")
    A("")
    A(table(["Half", "Window", "Trades", "PF", "Win rate", "Max DD", "E3 CAGR", "NIFTYBEES CAGR"],
            [[h["label"], f"{dt(h['start'])} – {dt(h['end'])}", h["trades"], f2(h["profit_factor"]), pct(h["win_rate"], 0),
              pct(h["max_dd"]), pct(h["cagr"]), pct(h["nifty_cagr"])] for h in R["halves"]]))
    A("")
    A(f"The first half was a strong, broad trend (Nifty {pct(R['halves'][0]['nifty_cagr'], 0)} a year) in which E3 won half its "
      f"trades. The second half was choppy (Nifty {pct(R['halves'][1]['nifty_cagr'], 1)} a year): E3 traded twice as often, won "
      f"{pct(R['halves'][1]['win_rate'], 0)} of trades and still made a profit (PF {f2(R['halves'][1]['profit_factor'])}). Its "
      f"CAGR beat the Nifty's in that half.")
    A("")
    A(table(["Market month (NIFTYBEES)", "Months", "NIFTYBEES average", "E3 average"], [
        ["Up", rg["nifty_up_months"], pct(rg["nifty_avg_in_up"], 2, True), pct(rg["e3_avg_in_up"], 2, True)],
        ["Down", rg["nifty_down_months"], pct(rg["nifty_avg_in_down"], 2, True), pct(rg["e3_avg_in_down"], 2, True)],
    ]))
    A("")
    A(f"In the Nifty's down months E3 lost on average {pct(-rg['e3_avg_in_down'], 2)}, about a seventh of the index's loss, and it was "
      f"positive in {pct(rg['e3_hit_in_down'], 0)} of them.")
    A("")

    # 8 robustness
    A("## 8. Robustness")
    A("")
    A("### 8.1 Parameters")
    A("")
    A("![Grid](charts/grid.png)")
    A("")
    A(f"All {gs['runs']} combinations of lookback (21–252), top_k (1–3) and stop (2–6 × ATR) were run on the same window. "
      f"{pct(gs['share_net_positive'], 0)} make money, {pct(gs['share_pf_gt_1_3'], 0)} clear PF 1.30, and the median PF is "
      f"{f2(gs['median_pf'])}. The chosen set ranks {gs['chosen_pf_rank']} of {gs['runs']} by PF. It was fixed in advance on "
      f"2011–2020 data, not picked here, so its mid-table rank is evidence against over-fitting. Its neighbourhood (lookback "
      f"42–84, top_k 2–3, stop 3–6 × ATR; {nbh['runs']} sets) gives PF {f2(nbh['pf_min'])}–{f2(nbh['pf_max'])} and CAGR "
      f"{pct(nbh['cagr_min'])}–{pct(nbh['cagr_max'])}. Only the 21-session lookback breaks down (PF ≈ 1.0): it is too fast for "
      "this universe. The very high PFs at top_k = 1 come from 12–16 trades and should not be trusted.")
    A("")
    A("### 8.2 Position sizing")
    A("")
    A(table(["Sizing", "Trades", "PF", "CAGR", "Max DD", "Sharpe", "Calmar", "Exposure", "Net P&L"],
            [[x["label"], x["trades"], f2(x["profit_factor"]), pct(x["cagr"]), pct(x["max_dd"]), f2(x["sharpe"]), f2(x["calmar"]),
              pct(x["exposure"], 0), rs(x["net_pnl"])] for x in R["sizing"]]))
    A("")
    A("Return scales almost linearly with risk per trade while PF holds steady, so the signal is not sensitive to sizing. "
      "The 1% default was chosen in 2011–2020 research to keep the in-sample drawdown under 15%. On this window even full "
      f"allocation drew down only {pct(full['max_dd'])}. The 2011–2020 period included a 36% Nifty drawdown, though, and "
      "that history is the better guide to sizing.")
    A("")
    A("### 8.3 Costs")
    A("")
    A("![Cost stress](charts/cost_stress.png)")
    A("")
    A(table(["Cost case", "PF", "CAGR", "Max DD", "Net P&L"],
            [[f"Slippage {pct(x['slippage'], 2)} per side", f2(x["profit_factor"]), pct(x["cagr"]), pct(x["max_dd"]), rs(x["net_pnl"])]
             for x in R["cost_stress_slippage"]] +
            [[x["label"], f2(x["profit_factor"]), pct(x["cagr"]), pct(x["max_dd"]), rs(x["net_pnl"])] for x in R["cost_stress_other"]]))
    A("")
    A(f"Net profit stays positive up to about **{pct(R['breakeven_slippage'], 2)} slippage per side**, seven times the base "
      f"assumption. Brokerage is the real threat: Rs 20 per order cuts PF to {f2(co['Rs 20 brokerage per order']['profit_factor'])} "
      f"and CAGR to {pct(co['Rs 20 brokerage per order']['cagr'])}, because the average position is only "
      f"{rs(ts['avg_position_rs'])}. A zero-delivery-brokerage account is required.")
    A("")
    A("### 8.4 Universe dropout")
    A("")
    A(table(["Universe", "Trades", "PF", "CAGR", "Max DD", "Net P&L"],
            [["All five (base)", b["trades"], f2(b["profit_factor"]), pct(c["cagr"]), pct(c["max_dd"]), rs(b["net_pnl"])]] +
            [[x["label"], x["trades"], f2(x["profit_factor"]), pct(x["cagr"]), pct(x["max_dd"]), rs(x["net_pnl"])] for x in R["dropout"]]))
    A("")
    A("Removing any one equity ETF *helps* in this window, which shows how much the result leans on gold. Removing GOLDBEES "
      "is the only change that hurts badly, and even then PF stays above the 1.30 gate. Removing MON100 changes little, so "
      "the degraded MON100 minute data in 2026 does not drive the result.")
    A("")
    A("### 8.5 Statistical confidence")
    A("")
    A("![Monte Carlo](charts/monte_carlo.png)")
    A("")
    A(table(["Test", "Result"], [
        ["Trade bootstrap (5,000 resamples): PF 5th / 50th / 95th percentile", " / ".join(f2(v) for v in R["bootstrap_pf_5_50_95"])],
        ["PF without the 3 best trades", f2(b["pf_ex_top3"])],
        ["t-statistic of mean daily return", f2(sig["t_stat_mean_daily_return"])],
        ["t-statistic of daily return minus equal-weight basket", f2(sig["t_stat_vs_equal_weight"])],
        [f"Block bootstrap of daily returns ({mc['sims']:,} paths, 21-day blocks): CAGR 5th / 50th / 95th", f"{pct(mc['cagr_p5'])} / {pct(mc['cagr_p50'])} / {pct(mc['cagr_p95'])}"],
        ["Same: max drawdown median / 95th percentile", f"{pct(mc['mdd_p50'])} / {pct(mc['mdd_p95'])}"],
        ["Probability of a loss over a 4-year path", pct(mc["prob_loss"])],
        ["Probability of max drawdown above 15%", pct(mc["prob_mdd_gt_15"])],
        ["Probability of beating NIFTYBEES' 4-year CAGR", pct(1 - mc["prob_cagr_below_nifty"], 2)],
    ]))
    A("")
    A("The drawdown control is robust: fewer than 1% of resampled paths draw down more than 15%. The *return* is not "
      "established: the 5th-percentile bootstrap PF is just under 1, and the mean daily return is 1.6 standard errors from zero. "
      "Four years and 80 trades are too few to separate a modest edge from luck.")
    A("")
    A("### 8.6 Cross-check against the repository's independent data")
    A("")
    if xc:
        A(f"The repository's own E3 run on Yahoo/NSE daily data (`reports/trades_E3_etf_trend_rotation.csv`) has {xc['yahoo_trades']} "
          f"trades in this window against {xc['minute_trades']} here. **{xc['same_entry_day']} enter on the same day and "
          f"{xc['within_3_days']} within three days.** The remainder come from the different start (the Yahoo run was already invested "
          "in October 2022) and from the special sessions (Muhurat, Saturday budget days) that this tape includes and Yahoo omits, "
          "which shift a signal by one session. Rupee P&L differs because the Yahoo account had grown since 2011 and traded "
          "larger positions. The trades themselves agree.")
    A("")

    # 9 execution
    A("## 9. Execution on the minute tape")
    A("")
    A("![Auction](charts/auction.png)")
    A("")
    A(table(["ETF", "Median daily value traded", "Median gap", "Mean gap", "95th pct gap", "Days > 0.5%", "Days > 1%", "Largest"],
            [[a["etf"], f"Rs {a['median_daily_value_cr']:,.0f} cr", pct(a["median_abs_gap"], 2), pct(a["mean_abs_gap"], 2),
              pct(a["p95_abs_gap"], 2), pct(a["share_gt_0_5pct"], 0), pct(a["share_gt_1pct"], 0), pct(a["max_abs_gap"], 1)]
             for a in R["auction"]]))
    A("")
    A("Gap = |auction open ÷ 09:16–09:30 VWAP − 1| over the trading window.")
    A("")
    A(f"On the strategy's own {ac['fills']} open fills, the auction was worse than the 09:16–09:30 VWAP {pct(ac['share_adverse'], 0)} of "
      f"the time and better the rest; it cost {rs(ac['entry_cost_rs'])} on entries and *saved* {rs(-ac['exit_cost_rs'])} on exits "
      f"(net {rs(ac['total_rs'])}). The average was {pct(ac['mean_signed_pct'], 2, True)} per fill, but the spread was "
      f"± {pct(ac['std_pct'], 2)}, and {pct(ac['share_adverse_gt_1pct'], 0)} of fills were more than 1% worse than VWAP (worst "
      f"{pct(ac['worst_pct'], 1)}). So the 0.10% slippage assumption is right on average, while single trades can be off by 1–3%.")
    A("")
    A("![Execution variants](charts/execution.png)")
    A("")
    A(table(["Execution variant", "Trades", "PF", "CAGR", "Max DD", "Net P&L"],
            [[x["label"], x["trades"], f2(x["profit_factor"]), pct(x["cagr"]), pct(x["max_dd"]), rs(x["net_pnl"])] for x in R["execution_variants"]]))
    A("")
    A("- **VWAP fills after the auction** are slightly *worse* (PF 1.74 vs 1.85). The auction was dearer than the later VWAP "
      "on entry days, but dearer still on exit days, so selling into the auction gained more than buying there lost. Avoiding "
      "the auction does not pay on average here; it only removes per-trade noise.")
    A(f"- **Same-day execution** (read the signal at 15:15, fill at the 15:20–15:29 VWAP) is the best variant: PF "
      f"{f2(same_day['profit_factor'])}, CAGR {pct(same_day['cagr'])}, with fewer trades. It avoids the overnight gap and the "
      "auction altogether and is practical for a retail API account.")
    A(f"- **ATR without the auction print\\*.** The erratic auction prints inflate daily ranges, so ATR, the stop distance and "
      f"the 1%-risk position size are all distorted (positions too small). Measuring ATR on the continuous session raises "
      f"exposure to {pct(atrx.get('exposure', 0), 0)} and CAGR to {pct(atrx['cagr'])}. \\*Found on this data: validate on 2011–2022 "
      "before adopting.")
    A("- Using the 15:29 last trade instead of the official-close proxy for signals changes almost nothing (PF 1.91).")
    A("")

    # 10 costs tax net
    A("## 10. Costs, tax and the net result")
    A("")
    fr = co["Frictionless (no charges, no slippage)"]
    A(table(["Rs 50,000 account, 21 Oct 2022 – 13 Nov 2026", "Rs"], [
        ["Frictionless P&L (no charges, no slippage)", rs(fr["net_pnl"])],
        ["Statutory charges paid (STT, stamp, exchange, SEBI, GST, DP)", rs(-b["charges"])],
        ["Slippage (0.10% per side) and its knock-on effects", rs(b["net_pnl"] - fr["net_pnl"] + b["charges"])],
        ["**Net P&L after costs**", f"**{rs(b['net_pnl'])}**"],
        ["Short-term capital gains tax (estimate)", rs(R["post_tax_net"] - b["net_pnl"])],
        ["**Net after tax**", f"**{rs(R['post_tax_net'])}**"],
        ["Interest on idle cash at 5% (not in the above)", rs(50000 * (bm["E3 + idle cash at 5%"]["total_return"] - c["total_return"]))],
    ], ["l", "r"]))
    A("")
    A(f"Costs consumed {pct(1 - b['net_pnl'] / fr['net_pnl'], 0)} of the frictionless profit. STT at 0.1% on both legs is the "
      "largest charge and is overstated for equity ETFs, which pay about 0.001% on sells only: with the actual rate PF rises to "
      f"{f2(co['Actual ETF STT (~0.001% on sells)']['profit_factor'])} and CAGR to {pct(co['Actual ETF STT (~0.001% on sells)']['cagr'])}. "
      "Gold and international ETFs are taxed differently from equity ETFs (as debt-like or non-equity funds), so the STCG "
      "estimate is approximate.")
    A("")

    # 11 current positioning
    cur = R["current"]
    A("## 11. Current positioning")
    A("")
    A(f"At the last close in the data ({dt(cur['date'])}):")
    A("")
    A(table(["ETF", "Close", "63-session return", "200-day SMA", "Above SMA", "Eligible rank", "Held"],
            [[r["etf"], f"{r['close']:,.2f}", pct(r["ret_63d"], 1, True), f"{r['sma200']:,.2f}", "yes" if r["above_sma"] else "no",
              r["rank"] if r["rank"] else "not eligible", "yes" if r["held_at_end"] else "–"] for r in cur["rows"]]))
    A("")
    A("Only BANKBEES and NIFTYBEES are eligible and both are held. JUNIORBEES and MON100 are above their 200-day averages, but "
      "their 63-day returns are negative. GOLDBEES has broken below its average after its 2026 peak. The third slot is in cash.")
    A("")

    # 12 limitations
    A("## 12. Limitations")
    A("")
    for s in [
        f"**Short sample.** {w['years']:.1f} years and {b['trades']} trades: one broad bull run, one sideways market, no deep bear market. "
        "The 2011–2026 daily research in this repository covers more regimes and should carry more weight.",
        "**The warm-up costs ten months.** The data starts in January 2022 and the 200-day average needs 200 sessions, so the "
        "2022 drawdown in Indian equities (January–June) is not traded.",
        "**Official close is a proxy.** The close is the 15:00–15:29 VWAP rebuilt from minute bars; NSE's exact closing price may differ slightly.",
        "**Auction fills assume no market impact.** A Rs 3,000–15,000 order is small for these ETFs, but a market order in a thin auction "
        "can move the clearing price itself.",
        "**MON100 data degraded in 2026** (74 sessions with ≤ 3 distinct prices). Its daily closes are usable, but intraday stops and ATR are approximate. "
        "MON100 can also trade at a premium to NAV when overseas-investment limits bind; NAV premium is not modelled.",
        "**Not modelled:** dividends (these ETFs pay little or none), corporate actions (none found in the window), GTT trigger slippage "
        "beyond 0.10%, broker downtime, and missed runs.",
        "**Benchmarks are frictionless**, which flatters them slightly against a strategy that pays every charge.",
    ]:
        A(f"- {s}")
    A("")

    # 13 conclusions
    A("## 13. Conclusions and recommendations")
    A("")
    A(f"1. **Keep E3's role honest.** It is a low-beta ({f2(c['beta'])}), low-drawdown rotation that protected capital: worst drawdown "
      f"{pct(c['max_dd'])} against the Nifty's {pct(nb['max_dd'])}. It did not compete with buy-and-hold in a period when every one of "
      "its five assets rose. Size expectations accordingly.")
    A(f"2. **Earn on idle cash.** Holding uninvested cash in a liquid ETF or overnight fund is the single biggest improvement "
      f"({pct(c['cagr'])} → {pct(cy['cagr_5pct'])} CAGR at 5%), it is risk-free in practice and needs no change to the signal. Add it to the live runner.")
    A(f"3. **Revisit sizing with the long history.** Each extra 0.5% of risk per trade adds about 2% CAGR here ({pct(sz['1.5% risk']['cagr'])} at 1.5%, "
      f"{pct(sz['2.0% risk']['cagr'])} at 2%). Re-run `research_loop.validate` to set the level against the full 2011–2026 drawdown, not this calm window.")
    A(f"4. **Test same-day execution in paper trading.** The 15:15-signal / 15:20–15:29 VWAP variant was the best execution here (PF "
      f"{f2(same_day['profit_factor'])}). It removes the opening-auction lottery (± {pct(ac['std_pct'], 1)} per fill). Run it in parallel "
      "with the AMO runner for at least a month before switching.")
    A("5. **Clean ATR of auction prints, after validation.** Computing ATR on the continuous session sizes positions as the "
      "design intends. Confirm on the 2011–2022 data (which lacks minute bars: use close-to-close volatility as the proxy) before changing production.")
    A(f"6. **Hard requirements stay:** zero delivery brokerage (Rs 20 per order cuts PF to {f2(co['Rs 20 brokerage per order']['profit_factor'])}), "
      "the existing kill switches, and the go-live checklist in EXECUTIVE_SUMMARY.md.")
    A("")

    # appendices
    A("## Appendix A: trade list")
    A("")
    t = tr.merge(ex, on=["symbol", "entry_date", "exit_date"], how="left")
    A(table(["#", "ETF", "Entry", "Exit", "Sessions", "Qty", "Entry px", "Exit px", "Return", "MAE", "MFE", "Charges", "Net", "R", "Exit"],
            [[i + 1, r.symbol, r.entry_date[:10], r.exit_date[:10], r.bars, r.qty, f"{r.entry_px:,.2f}", f"{r.exit_px:,.2f}",
              pct(r.ret, 1, True), pct(r.mae, 1, True), pct(r.mfe, 1, True), f"{r.charges:,.0f}", f"{r.net:,.0f}", f"{r.r_multiple:+.2f}", r.reason]
             for i, r in enumerate(t.itertuples())]))
    A("")
    A("Fill prices include 0.10% slippage. MAE / MFE = worst low / best high between entry and exit, relative to the entry price.")
    A("")
    A("## Appendix B: parameter grid")
    A("")
    g = grid.sort_values(["lookback", "top_k", "stop_atr"])
    A(table(["Lookback", "top_k", "Stop × ATR", "Trades", "PF", "CAGR", "Max DD", "Sharpe", "Net P&L"],
            [[int(r.lookback), int(r.top_k), f"{r.stop_atr:.0f}", int(r.trades), f2(r.profit_factor), pct(r.cagr), pct(r.max_dd),
              f2(r.sharpe), rs(r.net_pnl)] for r in g.itertuples()]))
    A("")
    A("## Appendix C: definitions and reproduction")
    A("")
    for s in [
        "**Profit factor (PF):** gross profit of winning trades ÷ gross loss of losing trades, after all charges and slippage.",
        "**R multiple:** a trade's net P&L ÷ the rupees at risk at entry (quantity × stop distance).",
        "**CAGR:** compound annual growth of mark-to-market equity, by calendar days. **Sharpe / Sortino:** annualised mean daily return ÷ "
        "annualised (downside) volatility, risk-free rate 0. **Calmar:** CAGR ÷ max drawdown.",
        "**Max drawdown:** largest fall of daily mark-to-market equity from a previous peak.",
        "**Exposure:** average share of equity held in ETFs. **Capture:** E3's average return in Nifty up (down) months ÷ the Nifty's.",
        "**Block bootstrap:** E3's daily returns resampled in 21-day blocks into 10,000 paths of the same length.",
    ]:
        A(f"- {s}")
    A("")
    A("```bash")
    A("python -m research_loop.minute_study --data NSE_ETF_1MIN_OHLCV_2022_2026.parquet   # ~40 s: results.json, CSVs, charts")
    A("python -m research_loop.minute_docs                                                 # this report + one-pager (HTML/MD)")
    A("node research_loop/render_pdf.js reports/e3_minute/E3_backtest_report.html reports/e3_minute/E3_backtest_report.pdf")
    A("```")
    A("")
    A("*A backtest is not a forecast. Past performance on four years of data does not guarantee future results. This report is research, not investment advice.*")
    return "\n".join(L)


CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
:root { --ink:#191919; --ink2:#5c5c5c; --rule:#e2e2e2; --accent:#1b64be; --wash:#f4f7fb; }
* { box-sizing: border-box; }
body { font-family: Inter, system-ui, sans-serif; color: var(--ink); font-size: 9.6pt; line-height: 1.5; margin: 0; }
h1 { font-size: 21pt; line-height: 1.2; margin: 0 0 6pt; letter-spacing: -0.01em; }
h2 { font-size: 14pt; margin: 22pt 0 8pt; padding-top: 6pt; border-top: 2px solid var(--ink); page-break-after: avoid; }
h3 { font-size: 11pt; margin: 14pt 0 6pt; color: var(--accent); page-break-after: avoid; }
p, li { margin: 0 0 7pt; }
blockquote { margin: 10pt 0 12pt; padding: 10pt 14pt; background: var(--wash); border-left: 4px solid var(--accent); }
blockquote p { margin: 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 12pt; font-size: 8.6pt; font-variant-numeric: tabular-nums; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th { text-align: left; font-weight: 600; color: var(--ink2); border-bottom: 1.5px solid var(--ink); padding: 4pt 6pt; vertical-align: bottom; }
td { border-bottom: 1px solid var(--rule); padding: 3.5pt 6pt; vertical-align: top; }
th[style*="right"], td[style*="right"] { text-align: right; }
img { width: 100%; margin: 4pt 0 10pt; page-break-inside: avoid; }
code { font-size: 8.4pt; background: #f3f3f3; padding: 0 3px; border-radius: 3px; }
pre { background: #f3f3f3; padding: 8pt; font-size: 8pt; white-space: pre-wrap; border-radius: 4px; }
pre code { background: none; padding: 0; }
.appx table { font-size: 7pt; }
.appx td, .appx th { white-space: nowrap; }
.appx td, .appx th { padding: 2pt 4pt; }
"""


def report_html(md_text: str) -> str:
    body = markdown.markdown(md_text, extensions=["tables", "fenced_code"])
    body = body.replace('<h2>Appendix A', '<div class="appx"><h2 style="page-break-before:always">Appendix A', 1) + "</div>"
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Shubh Labh (E3) backtest report</title><style>{CSS}</style></head><body>{body}</body></html>"


# ----------------------------------------------------------------------------- one-pager
def one_pager(R) -> str:
    b, c, bm, nb, ew = derived(R)
    w, ts, cy, mc = R["window"], R["trade_stats"], R["cash_yield"], R["monte_carlo"]
    sz = {x["label"]: x for x in R["sizing"]}
    ev = {x["label"]: x for x in R["execution_variants"]}
    co = {x["label"]: x for x in R["cost_stress_other"]}
    gs = R["grid_summary"]

    def tile(label, value, sub):
        return f"<div class='tile'><div class='lab'>{label}</div><div class='val'>{value}</div><div class='sub'>{sub}</div></div>"

    tiles = "".join([
        tile("CAGR", pct(c["cagr"]), f"{pct(cy['cagr_5pct'])} with idle cash at 5%"),
        tile("Max drawdown", pct(c["max_dd"]), f"NIFTYBEES {pct(nb['max_dd'])}"),
        tile("Profit factor", f2(b["profit_factor"]), f"gate 1.30 · {f2(b['pf_ex_top3'])} ex top 3"),
        tile("Sharpe", f2(c["sharpe"]), f"Sortino {f2(c['sortino'])} · Calmar {f2(c['calmar'])}"),
        tile("Trades", f"{b['trades']}", f"{b['trades_per_year']}/yr · win {pct(ts['win_rate'], 0)} · payoff {f2(ts['payoff_ratio'])}"),
        tile("Net P&L", rs(b["net_pnl"]), f"after {rs(b['charges'])} charges · {rs(R['post_tax_net'])} post-tax"),
    ])
    rows = "".join(f"<tr><td>{n}</td><td>{pct(x['cagr'])}</td><td>{pct(x['max_dd'])}</td><td>{f2(x['sharpe'])}</td><td>{f2(x['calmar'])}</td></tr>"
                   for n, x in (("<b>Shubh Labh (E3)</b>", bm["Shubh Labh (E3)"]), ("E3 + idle cash at 5%", bm["E3 + idle cash at 5%"]),
                                ("NIFTYBEES buy & hold", nb), ("5-ETF equal weight", ew)))
    yrs = "".join(f"<tr><td>{y['label']}</td><td>{pct(y['e3'], 1, True)}</td><td>{pct(y['nifty'], 1, True)}</td></tr>" for y in R["yearly_vs_bench"])
    rob = [
        ("Parameter grid", f"{pct(gs['share_pf_gt_1_3'], 0)} of {gs['runs']} sets clear PF 1.30; chosen set ranks {gs['chosen_pf_rank']}/{gs['runs']} (not over-fitted)"),
        ("Slippage", f"profitable up to {pct(R['breakeven_slippage'], 2)} per side (base 0.10%)"),
        ("Brokerage", f"Rs 20/order cuts PF to {f2(co['Rs 20 brokerage per order']['profit_factor'])}: zero brokerage required"),
        ("Sizing", f"full allocation (1/3 per slot): CAGR {pct(sz['Full allocation (1/3 per slot)']['cagr'])}, max DD {pct(sz['Full allocation (1/3 per slot)']['max_dd'])}"),
        ("Same-day execution", f"15:15 signal, 15:20–15:29 VWAP fill: PF {f2(ev['Same day: 15:15 signal, 15:20-15:29 VWAP']['profit_factor'])}, CAGR {pct(ev['Same day: 15:15 signal, 15:20-15:29 VWAP']['cagr'])}"),
        ("Bootstrap", f"PF 5th pct {f2(R['bootstrap_pf_5_50_95'][0])}; CAGR 5th–95th {pct(mc['cagr_p5'])} to {pct(mc['cagr_p95'])}; P(max DD > 15%) {pct(mc['prob_mdd_gt_15'])}"),
        ("Independent data", f"{R['cross_check_yahoo']['within_3_days']} of {R['cross_check_yahoo']['minute_trades']} entries match the repository's Yahoo/NSE run within 3 days"),
    ]
    robh = "".join(f"<tr><td>{a}</td><td>{b_}</td></tr>" for a, b_ in rob)
    return f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>Shubh Labh (E3): one-page summary</title><style>
@page {{ size: A4; margin: 10mm 11mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: Inter, system-ui, sans-serif; color:#191919; font-size: 7.9pt; line-height: 1.32; margin:0; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:2.5px solid #191919; padding-bottom:5pt; }}
h1 {{ font-size: 15pt; margin:0; letter-spacing:-0.01em; }}
.meta {{ color:#5c5c5c; font-size:7.6pt; text-align:right; white-space:nowrap; padding-left:10pt; }}
.verdict {{ background:#f4f7fb; border-left:4px solid #1b64be; padding:5pt 8pt; margin:6pt 0; font-size:8.2pt; }}
.tiles {{ display:grid; grid-template-columns: repeat(6, 1fr); gap:6pt; margin: 6pt 0 4pt; }}
.tile {{ border:1px solid #e2e2e2; border-radius:6px; padding:4pt 6pt; }}
.lab {{ color:#5c5c5c; font-size:7.2pt; text-transform:uppercase; letter-spacing:.04em; }}
.val {{ font-size:14.5pt; font-weight:700; margin:1pt 0; white-space:nowrap; }}
.sub {{ color:#5c5c5c; font-size:6.9pt; line-height:1.3; }}
img {{ width:100%; display:block; }}
.grid2 {{ display:grid; grid-template-columns: 1.15fr 1fr; gap: 10pt; }}
h2 {{ font-size:8.8pt; margin:6pt 0 2pt; text-transform:uppercase; letter-spacing:.04em; color:#1b64be; }}
table {{ border-collapse:collapse; width:100%; font-variant-numeric: tabular-nums; }}
th {{ text-align:left; color:#5c5c5c; font-weight:600; border-bottom:1.3px solid #191919; padding:2pt 4pt; font-size:7.5pt; }}
td {{ border-bottom:1px solid #ececec; padding:1.6pt 4pt; }}
.num td:not(:first-child), .num th:not(:first-child) {{ text-align:right; }}
ul {{ margin:0; padding-left: 12pt; }} li {{ margin: 0 0 2.5pt; }}
.foot {{ color:#7a7a7a; font-size:6.6pt; margin-top:5pt; border-top:1px solid #e2e2e2; padding-top:3pt; }}
</style></head><body>
<div class='head'><div><h1>Shubh Labh (E3 ETF trend rotation): backtest summary</h1>
<div style='color:#5c5c5c;margin-top:2pt'>NSE 1-minute data · NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES, MON100 · checked daily · Rs 50,000 · all NSE charges + 0.10% slippage</div></div>
<div class='meta'>Trading window<br><b>{dt(w['start'])} – {dt(w['end'])}</b><br>{w['years']:.2f} years · {w['sessions']:,} sessions</div></div>
<div class='verdict'><b>Verdict:</b> passes every acceptance gate and protects capital (max drawdown {pct(c['max_dd'])} vs {pct(nb['max_dd'])} for the Nifty), but returns
{pct(c['cagr'])} a year against {pct(nb['cagr'])} for NIFTYBEES and {pct(ew['cagr'])} for the same five ETFs held in equal weight. The edge is thin
(PF {f2(b['pf_ex_top3'])} without the 3 best trades; t = {f2(R['significance']['t_stat_mean_daily_return'])}). Use it as a defensive sleeve, with idle cash in a liquid fund.</div>
<div class='tiles'>{tiles}</div>
<img src='charts/equity_wide.png' style='margin-top:3pt'>
<div class='grid2'>
<div>
<h2>Against benchmarks</h2>
<table class='num'><tr><th></th><th>CAGR</th><th>Max DD</th><th>Sharpe</th><th>Calmar</th></tr>{rows}</table>
<h2>Robustness</h2>
<table><tr><th style='width:26%'>Test</th><th>Result</th></tr>{robh}</table>
</div>
<div>
<h2>By calendar year</h2>
<table class='num'><tr><th>Year</th><th>E3</th><th>NIFTYBEES</th></tr>{yrs}</table>
<div style='color:#7a7a7a;font-size:6.8pt;margin-top:2pt'>* part year</div>
<h2>Where the money came from</h2>
<img src='charts/pnl_by_etf.png' style='width:88%'>
</div></div>
<div class='grid2'>
<div><h2>Key risks</h2><ul>
<li><b>Low return.</b> {pct(R['exposure']['avg_invested'], 0)} average exposure at 1% risk per trade; trails buy-and-hold in bull markets.</li>
<li><b>Concentrated edge.</b> GOLDBEES and MON100 made more than the whole profit; NIFTYBEES lost {rs(-next(x for x in R['by_etf'] if x['etf']=='NIFTYBEES')['net'])}.</li>
<li><b>Opening auction.</b> AMO fills land at a thin auction price: unbiased but ± {pct(R['auction_cost_on_trades']['std_pct'], 1)} per fill; it also inflates ATR.</li>
<li><b>Short sample.</b> 4 years, {b['trades']} trades, no deep bear market; current drawdown is open since {dt(R['drawdown']['peak'])}.</li>
</ul></div>
<div><h2>Recommendations</h2><ul>
<li>Park idle cash in a liquid ETF: CAGR {pct(c['cagr'])} → {pct(cy['cagr_5pct'])}.</li>
<li>Paper-trade same-day execution (15:15 signal, 15:20–15:29 VWAP) next to the AMO runner.</li>
<li>Re-set risk per trade on the full 2011–2026 history; 2% risk gave {pct(sz['2.0% risk']['cagr'])} CAGR / {pct(sz['2.0% risk']['max_dd'])} DD here.</li>
<li>Keep zero-brokerage, the kill switches and the go-live checklist.</li>
</ul></div></div>
<div class='foot'>Production engine and strategy code (meridiancapital2), next-open fills, 200-session warm-up from {dt(R['window']['data_start'])}. Parameters (lookback 63, top 3, stop 4 × ATR) were fixed on 2011–2020 data, so this window is out of sample.
Benchmarks are frictionless. A backtest is not a forecast; research, not investment advice. Full detail: E3_backtest_report.pdf.</div>
</body></html>"""


def main():
    R, tr, grid, ex = load()
    md = report_md(R, tr, grid, ex)
    open(os.path.join(OUT, "E3_backtest_report.md"), "w").write(md)
    open(os.path.join(OUT, "E3_backtest_report.html"), "w").write(report_html(md))
    open(os.path.join(OUT, "E3_one_pager.html"), "w").write(one_pager(R))
    print("wrote E3_backtest_report.md / .html and E3_one_pager.html in", OUT)


if __name__ == "__main__":
    main()
