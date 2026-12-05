# Shubh Labh (E3 ETF trend rotation): backtest on NSE 1-minute data, 2022–2026

**Meridian research · Rs 50,000 account · data 03 Jan 2022 – 13 Nov 2026 · trading window 21 Oct 2022 – 13 Nov 2026 (4.06 years, 1,008 sessions)**

> **Verdict.** On this out-of-sample tape, E3 did what it was built to do: it stayed positive, passed every acceptance gate (profit factor 1.85, 80 trades, max drawdown 5.4%) and held its drawdown to about a third of the Nifty's. But it made **3.6% a year** (6.7% with idle cash earning 5%), against 10.4% for NIFTYBEES and 16.8% for simply holding the same five ETFs in equal weight. The edge is thin and concentrated: without its three best trades the profit factor is 1.09, and its return is not statistically distinguishable from zero (t = 1.58). Treat it as a low-volatility defensive sleeve, not a growth engine.

## Contents

1. Executive summary
2. Strategy definition
3. Data and method
4. Performance
5. Risk
6. Trades
7. Sub-periods and market regimes
8. Robustness
9. Execution on the minute tape
10. Costs, tax and the net result
11. Current positioning
12. Limitations
13. Conclusions and recommendations
14. Appendix A: trade list
15. Appendix B: parameter grid
16. Appendix C: definitions and reproduction

## 1. Executive summary

| Metric | Shubh Labh (E3) | E3 + idle cash at 5% | NIFTYBEES buy & hold | 5-ETF equal weight |
|:---|---:|---:|---:|---:|
| CAGR | 3.6% | 6.7% | 10.4% | 16.8% |
| Total return | 15.4% | 30.3% | 49.6% | 87.7% |
| Annual volatility | 4.7% | 4.4% | 11.5% | 11.1% |
| Max drawdown | 5.4% | 4.0% | 15.2% | 12.1% |
| Sharpe (rf = 0) | 0.79 | 1.53 | 0.93 | 1.47 |
| Sortino | 1.01 | 1.95 | 1.40 | 1.91 |
| Calmar (CAGR / max DD) | 0.66 | 1.67 | 0.69 | 1.38 |
| Final value of Rs 50,000 | Rs 57,690 | Rs 65,127 | Rs 74,823 | Rs 93,832 |

| Trade metric | Value | Trade metric | Value |
|:---|---:|:---|---:|
| Trades (per year) | 80 (19.7) | Profit factor | 1.85 |
| Win rate | 36.2% | Profit factor without top 3 trades | 1.09 |
| Average win / loss | Rs 576 / −Rs 177 | Payoff ratio | 3.26 |
| Expectancy per trade | Rs 96 (0.19 R) | Bootstrap PF 5th / 95th pct | 0.96 / 3.27 |
| Net P&L after charges | Rs 7,690 | Charges paid | Rs 2,698 |
| Post-tax net (STCG) | Rs 6,219 | Average capital deployed | 38% |

**Key findings**

1. **It passes the gates, with room on two of three.** PF 1.85 (gate 1.30), 80 trades (gate 60), max drawdown 5.4% (gate 20%). The parameters were chosen in 2011–2020 research, so this whole window is out of sample for them.
2. **It trails buy-and-hold by a wide margin.** NIFTYBEES returned 10.4% a year and the equal-weight basket 16.8%, with a higher Sharpe ratio (1.47 vs 0.79). The shortfall against the basket is statistically significant (t = -3.06). Gold (+27% a year) and US tech (+35%) had exceptional runs that a 1%-risk, one-third-capped strategy could only sample.
3. **The low return is mostly a sizing choice.** At 1% risk per trade and a 4 × ATR stop, the strategy has on average only 38% of its capital in the market. Fully allocating one third per slot lifts CAGR to 12.5% with a 12.2% drawdown. That beats the Nifty on both return and drawdown, but still trails the equal-weight basket.
4. **Idle cash matters as much as the signal.** Parking uninvested cash in a liquid fund at 5% almost doubles CAGR to 6.7% and cuts the drawdown to 4.0% (Sharpe 1.53).
5. **The edge is concentrated in gold and US tech.** GOLDBEES (Rs 4,798) and MON100 (Rs 3,787) produced more than the whole net profit; NIFTYBEES lost Rs 1,945. Without GOLDBEES the PF falls to 1.46.
6. **The minute tape exposes the opening auction.** The official open of these thin ETFs is set by a pre-open call auction that often clears far from where the ETF trades a minute later: the median gap to the 09:16–09:30 VWAP ranges from 0.32% (BANKBEES) to 0.94% (JUNIORBEES). For this strategy's 153 fills it was unbiased (mean -0.03%) but noisy (± 1.07% per fill), and it inflates ATR, which shrinks every position.
7. **It is robust to parameter choice but not significant.** 88% of 84 parameter sets clear PF 1.30, and the chosen set sits *below* the grid median (PF 2.35), so it is not over-fitted to this tape. But a 4-year sample with 80 trades cannot prove the edge: in 10,000 bootstrap paths the 5th-percentile CAGR is -0.3% and the strategy trails the Nifty in 99.9% of them.

## 2. Strategy definition

**Rules (as coded in `strategies/etf_trend_rotation.py`, parameters from `reports/winner.json`).** At every close rank NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES and MON100 by 63-day return. Eligible = positive return and close above the 200-day SMA. BUY at next open each eligible ETF ranked in the top 3 that is not held. SELL at next open when a holding ranks below 4 or is no longer eligible; otherwise stay in cash. HARD STOP: entry - 4.0 x ATR(20).

| Element | Specification |
|:---|---:|
| Universe | NIFTYBEES (Nifty 50), JUNIORBEES (Nifty Next 50), BANKBEES (Bank Nifty), GOLDBEES (gold), MON100 (Nasdaq-100) |
| Check frequency | Every trading day, after the close |
| Relative momentum | 63-session return, ranked across the five ETFs |
| Absolute momentum (eligibility) | 63-session return > 0 **and** close above the 200-session simple moving average |
| Entry | Eligible ETF ranked in the top 3, not already held; buy at the next session's open |
| Exit | Rank falls below 4 or the ETF is no longer eligible; sell at the next open |
| Hard stop | Entry price − 4 × ATR(20), checked against every session's low; a gap through the stop fills at the open |
| Position size | min(1% of equity ÷ stop distance, one third of equity, available cash), whole units; at most 3 positions |
| Cash | Uninvested cash earns nothing in the base case (5% and 6.5% liquid-fund yields shown separately) |
| Capital | Rs 50,000, no additions or withdrawals |

The one-rank buffer (enter in the top 3, exit only below rank 4) limits churn. Because the eligibility test needs a positive return and a close above the 200-day average, the account moves to cash in broad declines. With five ETFs and three slots, the strategy is usually holding two or three of them.

## 3. Data and method

### 3.1 The data set

| Item | Value |
|:---|---:|
| File | NSE_ETF_1MIN_OHLCV_2022_2026 (parquet; the CSV copy is identical: same rows, prices and volumes) |
| Rows | 2,252,366 one-minute bars, 5 ETFs, 1,207 sessions |
| Span | 03 Jan 2022 – 13 Nov 2026; 375 bars a normal session (09:15–15:29 IST) |
| Special sessions | Muhurat (Diwali) evening sessions and Saturday/Sunday budget and DR-drill sessions are included as trading days, as NSE held them |
| Duplicates / bad OHLC / non-positive prices | 0 / 0 / 0 |
| Zero-volume placeholder bars | 7,983 (vendor forward-fill; ignored for prices and VWAP) |
| Opening-auction bars > 1% from the next 10 minutes | 1,812 (kept: they are NSE's official opens, see 3.2) |
| Later bars repaired (bad open / high / low ticks) | 154 / 192 / 228 |
| Degraded sessions (≤ 3 distinct prices all day) | MON100: 74 (May–Sep 2026; daily close usable, intraday range lost) |

### 3.2 The opening-auction finding

The first minute of each session is the result of NSE's pre-open call auction (09:00–09:08). In these ETFs the auction is thin and often clears well away from fair value: on 29 April 2022 GOLDBEES opened at 52.45 and traded at 44.50 a minute later. These prints look like bad ticks, but they are real. Checked against the independent Yahoo/NSE daily history the repository already uses, the official open equals the raw 09:15 print in 28 of 29 disputed cases. An after-market (AMO) market order, which is how the live system trades, is filled at exactly this price. The base case therefore keeps the auction price as the open. Section 9 measures what it costs and tests other ways to execute.

### 3.3 From minutes to daily bars

| Field | Definition |
|:---|---:|
| Open | First minute's open: the auction price an AMO order receives |
| High / Low | Extremes of the session's minute bars (after the tick repairs in 3.1) |
| Close | VWAP of the last 30 minutes (15:00–15:29), the way NSE computes the official closing price; the 15:29 last trade is tested as a variant |
| Volume | Sum of minute volumes |
| Execution variants | 09:16–09:30 and 09:16–10:15 VWAP (auction minute excluded); same-day 15:15 signal filled at the 15:20–15:29 VWAP |

### 3.4 Backtest engine and assumptions

The production engine (`backtest/engine.py`) and production strategy class were used unchanged; only the data loader (`data/minute.py`) is new. Signals are read at the close and filled at the next open, so there is no look-ahead. The 200-day average needs 200 sessions of history, so 03 Jan 2022 – 21 Oct 2022 is warm-up only and trading starts on 21 Oct 2022.

| Cost item (delivery, per order leg) | Rate used |
|:---|---:|
| Brokerage | Rs 0 (discount broker); Rs 20 per order tested |
| Securities transaction tax | 0.10% on buys and sells (conservative: equity ETFs actually pay about 0.001% on sells; tested) |
| Exchange transaction charge | 0.00297% |
| SEBI fee | Rs 10 per crore |
| Stamp duty | 0.015% on buys |
| GST | 18% on brokerage, exchange and SEBI charges |
| DP charge | Rs 15.93 per ETF per sell day |
| Slippage | 0.10% per side against us, on top of the fill price (tested from 0 to 0.50%) |
| Tax | Short-term capital gains at 15% (20% from FY25) on each financial year's net realised gain, losses carried forward |

## 4. Performance

![Equity](charts/equity.png)

| Strategy / benchmark | Total return | CAGR | Volatility | Sharpe | Sortino | Max DD | Calmar |
|:---|---:|---:|---:|---:|---:|---:|---:|
| Shubh Labh (E3) | 15.4% | 3.6% | 4.7% | 0.79 | 1.01 | 5.4% | 0.66 |
| E3 + idle cash at 5% | 30.3% | 6.7% | 4.4% | 1.53 | 1.95 | 4.0% | 1.67 |
| NIFTYBEES buy & hold | 49.6% | 10.4% | 11.5% | 0.93 | 1.40 | 15.2% | 0.69 |
| 5-ETF equal weight (monthly) | 87.7% | 16.8% | 11.1% | 1.47 | 1.91 | 12.1% | 1.38 |
| JUNIORBEES buy & hold | 78.4% | 15.3% | 15.8% | 0.99 | 1.27 | 25.9% | 0.59 |
| BANKBEES buy & hold | 53.1% | 11.0% | 14.1% | 0.83 | 1.18 | 18.1% | 0.61 |
| GOLDBEES buy & hold | 161.9% | 26.7% | 19.5% | 1.33 | 1.62 | 24.4% | 1.09 |
| MON100 buy & hold | 236.8% | 34.8% | 20.8% | 1.56 | 2.35 | 26.0% | 1.34 |

Buy-and-hold rows are frictionless (one purchase, no charges) and measured on the same official-close proxy from the same start date. They flatter the benchmarks slightly relative to E3, which pays every charge.

![Yearly](charts/yearly.png)

| Year | Trades closed | Net P&L | PF | E3 return | NIFTYBEES | E3 max DD in year |
|:---|---:|---:|---:|---:|---:|---:|
| 2022* | 2 | −Rs 1,135 | 0.00 | -1.7% | +3.4% | 3.3% |
| 2023 | 16 | Rs 2,479 | 3.79 | +6.2% | +21.0% | 2.4% |
| 2024 | 9 | Rs 2,098 | 2.72 | +5.5% | +10.3% | 3.6% |
| 2025 | 22 | Rs 1,986 | 2.07 | +6.3% | +11.7% | 2.5% |
| 2026* | 31 | Rs 2,262 | 1.58 | -1.4% | -2.9% | 5.4% |

\* part year: 2022 from 21 October, 2026 to 13 November. Trades, net P&L and PF count trades closed in the year; returns are mark-to-market.

![Monthly](charts/monthly.png)

57% of months were positive. The best month gained +2.4%, the worst lost -3.0%; the best and worst days were +1.38% and -1.82%.

## 5. Risk

![Drawdown](charts/drawdown.png)

| Risk metric | E3 | Risk metric | E3 |
|:---|---:|:---|---:|
| Max drawdown | 5.4% | Annual volatility | 4.7% |
| Peak → trough | 29 Jan 2026 → 09 Oct 2026 | Recovered | not recovered |
| Longest time under water | 196 sessions | Daily VaR / CVaR (95%) | 0.44% / 0.71% |
| Beta to NIFTYBEES | 0.22 | Correlation to NIFTYBEES | 0.54 |
| Up-month capture | 24% | Down-month capture | 15% |
| Skew / excess kurtosis (daily) | -0.62 / 4.35 | Days fully in cash | 2.5% |

**Five deepest drawdowns**

| Start (peak) | Trough | Recovered | Depth | Length (sessions) |
|:---|---:|---:|---:|---:|
| 29 Jan 2026 | 09 Oct 2026 | still open | 5.4% | 197 |
| 15 Nov 2022 | 09 Mar 2023 | 22 May 2023 | 4.2% | 127 |
| 26 Sep 2024 | 18 Nov 2024 | 22 Jan 2025 | 3.6% | 80 |
| 15 Jul 2024 | 06 Aug 2024 | 20 Sep 2024 | 3.2% | 47 |
| 10 Feb 2025 | 07 Apr 2025 | 21 Apr 2025 | 2.5% | 44 |

The current drawdown, open since 29 Jan 2026, is the deepest of the window. Gold and US tech both broke their trends in 2026 while Indian equities moved sideways, so the strategy kept rotating into and out of short-lived leaders (31 trades closed in 2026, against 9 in 2024). E3 captured 24% of the Nifty's up months and only 15% of its down months: low beta (0.22), as intended.

## 6. Trades

| Trade metric | Value | Trade metric | Value |
|:---|---:|:---|---:|
| Trades / wins / losses | 80 / 29 / 51 | Exit reasons | rule 73, stop 5, end 2 |
| Average trade return | +2.35% | Median R | -0.08 |
| Average win / loss (price %) | +9.9% / -2.0% | Largest win / loss | Rs 2,740 / −Rs 650 |
| Holding period: mean / median | 33 / 8 sessions | Holding: winners / losers | 67 / 13 sessions |
| Max consecutive wins / losses | 5 / 12 | Average position size | Rs 7,949 |
| Average adverse excursion (MAE) | -3.0% | Worst MAE | -13.2% |
| Average favourable excursion (MFE) | +6.9% | Turnover | 2.9× equity a year |

This is a classic trend-following profile: a 36% win rate, with winners held five times longer than losers and averaging 3.3 times the size of the average loss. Most losers are small whipsaws closed by the ranking rule within two to three weeks. The hard stop fired only 5 times.

![R distribution](charts/r_distribution.png)

| ETF | Trades | Net P&L | Win rate | PF | Avg hold | Best | Worst | Avg share of equity |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| NIFTYBEES | 15 | −Rs 1,945 | 33% | 0.19 | 23 | Rs 335 | −Rs 650 | 4.9% |
| JUNIORBEES | 18 | Rs 244 | 28% | 1.13 | 28 | Rs 1,672 | −Rs 551 | 5.2% |
| BANKBEES | 21 | Rs 806 | 29% | 1.43 | 26 | Rs 948 | −Rs 338 | 10.2% |
| GOLDBEES | 13 | Rs 4,798 | 46% | 4.10 | 47 | Rs 2,740 | −Rs 501 | 10.0% |
| MON100 | 13 | Rs 3,787 | 54% | 4.12 | 47 | Rs 1,656 | −Rs 570 | 7.8% |

![P&L by ETF](charts/pnl_by_etf.png)

![Holdings](charts/holdings.png)

![Allocation](charts/allocation.png)

## 7. Sub-periods and market regimes

| Half | Window | Trades | PF | Win rate | Max DD | E3 CAGR | NIFTYBEES CAGR |
|:---|---:|---:|---:|---:|---:|---:|---:|
| First half | 21 Oct 2022 – 01 Nov 2024 | 28 | 2.24 | 50% | 4.2% | 3.8% | 18.9% |
| Second half | 01 Nov 2024 – 13 Nov 2026 | 56 | 1.46 | 29% | 5.3% | 2.8% | 2.5% |

The first half was a strong, broad trend (Nifty 19% a year) in which E3 won half its trades. The second half was choppy (Nifty 2.5% a year): E3 traded twice as often, won 29% of trades and still made a profit (PF 1.46). Its CAGR beat the Nifty's in that half.

| Market month (NIFTYBEES) | Months | NIFTYBEES average | E3 average |
|:---|---:|---:|---:|
| Up | 30 | +3.19% | +0.75% |
| Down | 19 | -2.84% | -0.42% |

In the Nifty's down months E3 lost on average 0.42%, about a seventh of the index's loss, and it was positive in 32% of them.

## 8. Robustness

### 8.1 Parameters

![Grid](charts/grid.png)

All 84 combinations of lookback (21–252), top_k (1–3) and stop (2–6 × ATR) were run on the same window. 98% make money, 88% clear PF 1.30, and the median PF is 2.35. The chosen set ranks 60 of 84 by PF. It was fixed in advance on 2011–2020 data, not picked here, so its mid-table rank is evidence against over-fitting. Its neighbourhood (lookback 42–84, top_k 2–3, stop 3–6 × ATR; 18 sets) gives PF 1.64–3.07 and CAGR 2.4%–6.5%. Only the 21-session lookback breaks down (PF ≈ 1.0): it is too fast for this universe. The very high PFs at top_k = 1 come from 12–16 trades and should not be trusted.

### 8.2 Position sizing

| Sizing | Trades | PF | CAGR | Max DD | Sharpe | Calmar | Exposure | Net P&L |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.0% risk (live default) | 80 | 1.85 | 3.6% | 5.4% | 0.79 | 0.66 | 35% | Rs 7,690 |
| 1.5% risk | 80 | 1.91 | 5.7% | 7.4% | 0.85 | 0.77 | 52% | Rs 12,622 |
| 2.0% risk | 80 | 1.98 | 7.7% | 9.2% | 0.90 | 0.84 | 66% | Rs 17,684 |
| Full allocation (1/3 per slot) | 80 | 2.26 | 12.5% | 12.2% | 1.07 | 1.02 | 78% | Rs 30,775 |

Return scales almost linearly with risk per trade while PF holds steady, so the signal is not sensitive to sizing. The 1% default was chosen in 2011–2020 research to keep the in-sample drawdown under 15%. On this window even full allocation drew down only 12.2%. The 2011–2020 period included a 36% Nifty drawdown, though, and that history is the better guide to sizing.

### 8.3 Costs

![Cost stress](charts/cost_stress.png)

| Cost case | PF | CAGR | Max DD | Net P&L |
|:---|---:|---:|---:|---:|
| Slippage 0.00% per side | 2.12 | 4.2% | 4.8% | Rs 9,191 |
| Slippage 0.05% per side | 1.96 | 3.8% | 5.1% | Rs 8,283 |
| Slippage 0.10% per side | 1.85 | 3.6% | 5.4% | Rs 7,690 |
| Slippage 0.20% per side | 1.66 | 3.0% | 6.0% | Rs 6,441 |
| Slippage 0.30% per side | 1.50 | 2.5% | 6.7% | Rs 5,194 |
| Slippage 0.50% per side | 1.18 | 1.1% | 8.9% | Rs 2,284 |
| Rs 20 brokerage per order | 1.33 | 1.8% | 7.6% | Rs 3,741 |
| Actual ETF STT (~0.001% on sells) | 2.09 | 4.2% | 4.7% | Rs 9,064 |
| Frictionless (no charges, no slippage) | 2.75 | 5.4% | 4.5% | Rs 11,984 |

Net profit stays positive up to about **0.70% slippage per side**, seven times the base assumption. Brokerage is the real threat: Rs 20 per order cuts PF to 1.33 and CAGR to 1.8%, because the average position is only Rs 7,949. A zero-delivery-brokerage account is required.

### 8.4 Universe dropout

| Universe | Trades | PF | CAGR | Max DD | Net P&L |
|:---|---:|---:|---:|---:|---:|
| All five (base) | 80 | 1.85 | 3.6% | 5.4% | Rs 7,690 |
| without NIFTYBEES | 77 | 2.39 | 5.1% | 5.3% | Rs 11,099 |
| without JUNIORBEES | 64 | 2.71 | 5.5% | 5.7% | Rs 12,023 |
| without BANKBEES | 75 | 2.26 | 4.6% | 4.9% | Rs 9,940 |
| without GOLDBEES | 79 | 1.46 | 1.7% | 6.4% | Rs 3,523 |
| without MON100 | 71 | 1.90 | 3.1% | 6.9% | Rs 6,581 |

Removing any one equity ETF *helps* in this window, which shows how much the result leans on gold. Removing GOLDBEES is the only change that hurts badly, and even then PF stays above the 1.30 gate. Removing MON100 changes little, so the degraded MON100 minute data in 2026 does not drive the result.

### 8.5 Statistical confidence

![Monte Carlo](charts/monte_carlo.png)

| Test | Result |
|:---|---:|
| Trade bootstrap (5,000 resamples): PF 5th / 50th / 95th percentile | 0.96 / 1.84 / 3.27 |
| PF without the 3 best trades | 1.09 |
| t-statistic of mean daily return | 1.58 |
| t-statistic of daily return minus equal-weight basket | -3.06 |
| Block bootstrap of daily returns (10,000 paths, 21-day blocks): CAGR 5th / 50th / 95th | -0.3% / 3.5% / 7.4% |
| Same: max drawdown median / 95th percentile | 6.6% / 11.8% |
| Probability of a loss over a 4-year path | 6.5% |
| Probability of max drawdown above 15% | 1.0% |
| Probability of beating NIFTYBEES' 4-year CAGR | 0.13% |

The drawdown control is robust: fewer than 1% of resampled paths draw down more than 15%. The *return* is not established: the 5th-percentile bootstrap PF is just under 1, and the mean daily return is 1.6 standard errors from zero. Four years and 80 trades are too few to separate a modest edge from luck.

### 8.6 Cross-check against the repository's independent data

The repository's own E3 run on Yahoo/NSE daily data (`reports/trades_E3_etf_trend_rotation.csv`) has 76 trades in this window against 80 here. **64 enter on the same day and 75 within three days.** The remainder come from the different start (the Yahoo run was already invested in October 2022) and from the special sessions (Muhurat, Saturday budget days) that this tape includes and Yahoo omits, which shift a signal by one session. Rupee P&L differs because the Yahoo account had grown since 2011 and traded larger positions. The trades themselves agree.

## 9. Execution on the minute tape

![Auction](charts/auction.png)

| ETF | Median daily value traded | Median gap | Mean gap | 95th pct gap | Days > 0.5% | Days > 1% | Largest |
|:---|---:|---:|---:|---:|---:|---:|---:|
| NIFTYBEES | Rs 105 cr | 0.42% | 0.66% | 2.52% | 42% | 17% | 13.0% |
| JUNIORBEES | Rs 17 cr | 0.94% | 1.44% | 3.41% | 69% | 48% | 13.1% |
| BANKBEES | Rs 34 cr | 0.32% | 0.43% | 1.15% | 29% | 7% | 6.0% |
| GOLDBEES | Rs 68 cr | 0.41% | 0.78% | 3.00% | 41% | 21% | 13.4% |
| MON100 | Rs 11 cr | 0.77% | 1.13% | 3.28% | 63% | 40% | 13.8% |

Gap = |auction open ÷ 09:16–09:30 VWAP − 1| over the trading window.

On the strategy's own 153 open fills, the auction was worse than the 09:16–09:30 VWAP 45% of the time and better the rest; it cost Rs 1,997 on entries and *saved* Rs 2,545 on exits (net −Rs 548). The average was -0.03% per fill, but the spread was ± 1.07%, and 10% of fills were more than 1% worse than VWAP (worst 3.6%). So the 0.10% slippage assumption is right on average, while single trades can be off by 1–3%.

![Execution variants](charts/execution.png)

| Execution variant | Trades | PF | CAGR | Max DD | Net P&L |
|:---|---:|---:|---:|---:|---:|
| Official open / auction (base) | 80 | 1.85 | 3.6% | 5.4% | Rs 7,690 |
| 09:16-09:30 VWAP fill | 81 | 1.74 | 3.2% | 6.3% | Rs 6,898 |
| 09:16-10:15 VWAP fill | 81 | 1.71 | 3.2% | 6.5% | Rs 6,729 |
| Signal on 15:29 last trade | 81 | 1.91 | 3.8% | 5.7% | Rs 8,117 |
| ATR & stops without auction print* | 80 | 1.99 | 4.6% | 6.5% | Rs 10,024 |
| Same day: 15:15 signal, 15:20-15:29 VWAP | 76 | 2.42 | 4.6% | 5.4% | Rs 9,947 |

- **VWAP fills after the auction** are slightly *worse* (PF 1.74 vs 1.85). The auction was dearer than the later VWAP on entry days, but dearer still on exit days, so selling into the auction gained more than buying there lost. Avoiding the auction does not pay on average here; it only removes per-trade noise.
- **Same-day execution** (read the signal at 15:15, fill at the 15:20–15:29 VWAP) is the best variant: PF 2.42, CAGR 4.6%, with fewer trades. It avoids the overnight gap and the auction altogether and is practical for a retail API account.
- **ATR without the auction print\*.** The erratic auction prints inflate daily ranges, so ATR, the stop distance and the 1%-risk position size are all distorted (positions too small). Measuring ATR on the continuous session raises exposure to 40% and CAGR to 4.6%. \*Found on this data: validate on 2011–2022 before adopting.
- Using the 15:29 last trade instead of the official-close proxy for signals changes almost nothing (PF 1.91).

## 10. Costs, tax and the net result

| Rs 50,000 account, 21 Oct 2022 – 13 Nov 2026 | Rs |
|:---|---:|
| Frictionless P&L (no charges, no slippage) | Rs 11,984 |
| Statutory charges paid (STT, stamp, exchange, SEBI, GST, DP) | −Rs 2,698 |
| Slippage (0.10% per side) and its knock-on effects | −Rs 1,596 |
| **Net P&L after costs** | **Rs 7,690** |
| Short-term capital gains tax (estimate) | −Rs 1,471 |
| **Net after tax** | **Rs 6,219** |
| Interest on idle cash at 5% (not in the above) | Rs 7,437 |

Costs consumed 36% of the frictionless profit. STT at 0.1% on both legs is the largest charge and is overstated for equity ETFs, which pay about 0.001% on sells only: with the actual rate PF rises to 2.09 and CAGR to 4.2%. Gold and international ETFs are taxed differently from equity ETFs (as debt-like or non-equity funds), so the STCG estimate is approximate.

## 11. Current positioning

At the last close in the data (13 Nov 2026):

| ETF | Close | 63-session return | 200-day SMA | Above SMA | Eligible rank | Held |
|:---|---:|---:|---:|---:|---:|---:|
| NIFTYBEES | 286.64 | +3.1% | 272.56 | yes | 2 | yes |
| JUNIORBEES | 789.26 | -2.3% | 757.09 | yes | not eligible | – |
| BANKBEES | 630.76 | +5.5% | 585.76 | yes | 1 | yes |
| GOLDBEES | 111.92 | -10.8% | 123.63 | no | not eligible | – |
| MON100 | 302.42 | -8.5% | 296.34 | yes | not eligible | – |

Only BANKBEES and NIFTYBEES are eligible and both are held. JUNIORBEES and MON100 are above their 200-day averages, but their 63-day returns are negative. GOLDBEES has broken below its average after its 2026 peak. The third slot is in cash.

## 12. Limitations

- **Short sample.** 4.1 years and 80 trades: one broad bull run, one sideways market, no deep bear market. The 2011–2026 daily research in this repository covers more regimes and should carry more weight.
- **The warm-up costs ten months.** The data starts in January 2022 and the 200-day average needs 200 sessions, so the 2022 drawdown in Indian equities (January–June) is not traded.
- **Official close is a proxy.** The close is the 15:00–15:29 VWAP rebuilt from minute bars; NSE's exact closing price may differ slightly.
- **Auction fills assume no market impact.** A Rs 3,000–15,000 order is small for these ETFs, but a market order in a thin auction can move the clearing price itself.
- **MON100 data degraded in 2026** (74 sessions with ≤ 3 distinct prices). Its daily closes are usable, but intraday stops and ATR are approximate. MON100 can also trade at a premium to NAV when overseas-investment limits bind; NAV premium is not modelled.
- **Not modelled:** dividends (these ETFs pay little or none), corporate actions (none found in the window), GTT trigger slippage beyond 0.10%, broker downtime, and missed runs.
- **Benchmarks are frictionless**, which flatters them slightly against a strategy that pays every charge.

## 13. Conclusions and recommendations

1. **Keep E3's role honest.** It is a low-beta (0.22), low-drawdown rotation that protected capital: worst drawdown 5.4% against the Nifty's 15.2%. It did not compete with buy-and-hold in a period when every one of its five assets rose. Size expectations accordingly.
2. **Earn on idle cash.** Holding uninvested cash in a liquid ETF or overnight fund is the single biggest improvement (3.6% → 6.7% CAGR at 5%), it is risk-free in practice and needs no change to the signal. Add it to the live runner.
3. **Revisit sizing with the long history.** Each extra 0.5% of risk per trade adds about 2% CAGR here (5.7% at 1.5%, 7.7% at 2%). Re-run `research_loop.validate` to set the level against the full 2011–2026 drawdown, not this calm window.
4. **Test same-day execution in paper trading.** The 15:15-signal / 15:20–15:29 VWAP variant was the best execution here (PF 2.42). It removes the opening-auction lottery (± 1.1% per fill). Run it in parallel with the AMO runner for at least a month before switching.
5. **Clean ATR of auction prints, after validation.** Computing ATR on the continuous session sizes positions as the design intends. Confirm on the 2011–2022 data (which lacks minute bars: use close-to-close volatility as the proxy) before changing production.
6. **Hard requirements stay:** zero delivery brokerage (Rs 20 per order cuts PF to 1.33), the existing kill switches, and the go-live checklist in EXECUTIVE_SUMMARY.md.

## Appendix A: trade list

| # | ETF | Entry | Exit | Sessions | Qty | Entry px | Exit px | Return | MAE | MFE | Charges | Net | R | Exit |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | JUNIORBEES | 2022-10-24 | 2022-11-17 | 16 | 10 | 449.89 | 397.30 | -11.7% | -11.6% | +3.4% | 25 | -551 | -1.14 | stop |
| 2 | NIFTYBEES | 2022-10-24 | 2022-12-08 | 31 | 31 | 194.21 | 176.32 | -9.2% | -9.1% | +6.8% | 29 | -583 | -1.20 | stop |
| 3 | NIFTYBEES | 2022-12-09 | 2023-01-27 | 34 | 31 | 207.70 | 191.59 | -7.8% | -7.7% | -0.1% | 30 | -529 | -1.07 | stop |
| 4 | BANKBEES | 2022-10-24 | 2023-01-30 | 67 | 16 | 416.42 | 411.12 | -1.3% | -3.9% | +7.1% | 31 | -115 | -0.24 | rule |
| 5 | BANKBEES | 2023-02-06 | 2023-02-07 | 1 | 15 | 419.57 | 419.57 | +0.0% | -0.9% | +0.5% | 30 | -30 | -0.06 | rule |
| 6 | BANKBEES | 2023-04-18 | 2023-04-19 | 1 | 20 | 423.42 | 427.96 | +1.1% | -0.1% | +1.4% | 35 | 56 | +0.12 | rule |
| 7 | GOLDBEES | 2022-11-18 | 2023-06-06 | 135 | 202 | 45.32 | 50.76 | +12.0% | -1.4% | +18.3% | 37 | 1,062 | +2.14 | rule |
| 8 | BANKBEES | 2023-04-25 | 2023-10-03 | 110 | 21 | 431.67 | 455.02 | +5.4% | -0.6% | +9.2% | 37 | 454 | +0.93 | rule |
| 9 | MON100 | 2023-02-03 | 2023-10-04 | 163 | 64 | 100.10 | 119.82 | +19.7% | -4.9% | +27.9% | 31 | 1,231 | +2.51 | rule |
| 10 | MON100 | 2023-10-11 | 2023-10-16 | 3 | 42 | 122.05 | 125.47 | +2.8% | -3.1% | +3.1% | 27 | 116 | +0.23 | rule |
| 11 | NIFTYBEES | 2023-10-03 | 2023-10-20 | 13 | 25 | 223.47 | 219.48 | -1.8% | -5.9% | +0.8% | 28 | -128 | -0.26 | rule |
| 12 | GOLDBEES | 2023-10-19 | 2023-10-20 | 1 | 153 | 50.99 | 51.41 | +0.8% | -0.6% | +1.3% | 33 | 31 | +0.06 | rule |
| 13 | JUNIORBEES | 2023-06-06 | 2023-10-25 | 96 | 18 | 463.01 | 478.02 | +3.2% | -3.2% | +9.0% | 35 | 235 | +0.48 | rule |
| 14 | NIFTYBEES | 2023-11-07 | 2023-11-08 | 1 | 22 | 215.46 | 214.78 | -0.3% | -1.2% | -0.1% | 26 | -41 | -0.08 | rule |
| 15 | MON100 | 2023-11-09 | 2023-11-12 | 2 | 34 | 124.12 | 123.88 | -0.2% | -2.7% | +0.9% | 25 | -34 | -0.07 | rule |
| 16 | MON100 | 2023-11-13 | 2023-12-05 | 14 | 36 | 124.10 | 129.57 | +4.4% | -0.3% | +7.2% | 26 | 171 | +0.34 | rule |
| 17 | GOLDBEES | 2023-10-23 | 2023-12-12 | 34 | 159 | 51.64 | 51.93 | +0.6% | -1.8% | +6.0% | 34 | 11 | +0.02 | rule |
| 18 | BANKBEES | 2023-12-12 | 2023-12-15 | 3 | 21 | 485.21 | 486.53 | +0.3% | -1.5% | +1.2% | 39 | -11 | -0.02 | rule |
| 19 | NIFTYBEES | 2023-12-05 | 2024-04-19 | 92 | 25 | 228.68 | 243.24 | +6.4% | -1.1% | +11.4% | 29 | 335 | +0.66 | rule |
| 20 | MON100 | 2023-12-15 | 2024-04-24 | 87 | 46 | 134.94 | 143.46 | +6.3% | -2.0% | +14.6% | 30 | 361 | +0.70 | rule |
| 21 | GOLDBEES | 2024-04-19 | 2024-06-26 | 46 | 121 | 62.41 | 60.68 | -2.8% | -4.2% | +3.8% | 32 | -242 | -0.46 | rule |
| 22 | MON100 | 2024-06-26 | 2024-08-05 | 27 | 30 | 163.96 | 145.84 | -11.1% | -13.2% | +6.7% | 26 | -570 | -1.06 | stop |
| 23 | BANKBEES | 2024-04-24 | 2024-10-04 | 112 | 22 | 489.51 | 534.45 | +9.2% | -2.4% | +14.2% | 41 | 948 | +1.81 | rule |
| 24 | JUNIORBEES | 2023-11-06 | 2024-10-23 | 240 | 6 | 481.08 | 763.79 | +58.8% | -3.3% | +72.5% | 24 | 1,672 | +3.44 | rule |
| 25 | NIFTYBEES | 2024-08-06 | 2024-10-28 | 57 | 33 | 272.15 | 272.72 | +0.2% | -1.8% | +8.0% | 36 | -17 | -0.03 | rule |
| 26 | BANKBEES | 2024-10-30 | 2024-11-18 | 12 | 17 | 537.13 | 519.35 | -3.3% | -4.5% | +0.5% | 36 | -338 | -0.66 | rule |
| 27 | BANKBEES | 2024-11-25 | 2024-12-20 | 19 | 16 | 530.53 | 529.53 | -0.2% | -2.0% | +4.1% | 35 | -51 | -0.09 | rule |
| 28 | MON100 | 2024-10-23 | 2025-03-11 | 96 | 35 | 168.97 | 180.44 | +6.8% | -4.8% | +31.2% | 29 | 372 | +0.70 | rule |
| 29 | BANKBEES | 2025-03-25 | 2025-03-27 | 2 | 20 | 530.25 | 524.68 | -1.0% | -1.4% | +0.6% | 39 | -151 | -0.28 | rule |
| 30 | BANKBEES | 2025-03-28 | 2025-04-02 | 2 | 20 | 530.42 | 524.35 | -1.1% | -2.0% | +0.3% | 39 | -161 | -0.29 | rule |
| 31 | BANKBEES | 2025-04-03 | 2025-04-08 | 3 | 19 | 529.53 | 519.46 | -1.9% | -4.6% | +0.5% | 38 | -229 | -0.43 | rule |
| 32 | NIFTYBEES | 2025-04-22 | 2025-04-28 | 4 | 27 | 270.38 | 269.62 | -0.3% | -1.4% | +0.9% | 32 | -53 | -0.10 | rule |
| 33 | NIFTYBEES | 2025-04-29 | 2025-05-12 | 8 | 29 | 274.16 | 272.22 | -0.7% | -2.9% | +1.9% | 34 | -90 | -0.17 | rule |
| 34 | GOLDBEES | 2024-10-04 | 2025-07-04 | 186 | 143 | 63.64 | 81.37 | +27.9% | -3.1% | +33.6% | 39 | 2,496 | +4.58 | rule |
| 35 | BANKBEES | 2025-04-16 | 2025-07-28 | 71 | 16 | 536.83 | 581.43 | +8.3% | -0.1% | +11.0% | 36 | 678 | +1.30 | rule |
| 36 | NIFTYBEES | 2025-05-13 | 2025-08-01 | 58 | 29 | 279.03 | 280.71 | +0.6% | -2.8% | +3.7% | 34 | 15 | +0.03 | rule |
| 37 | GOLDBEES | 2025-08-01 | 2025-08-04 | 1 | 70 | 84.75 | 83.91 | -1.0% | -4.4% | -0.1% | 29 | -88 | -0.16 | rule |
| 38 | BANKBEES | 2025-08-04 | 2025-08-06 | 2 | 23 | 576.57 | 572.41 | -0.7% | -1.2% | -0.1% | 45 | -141 | -0.25 | rule |
| 39 | GOLDBEES | 2025-08-06 | 2025-08-07 | 1 | 67 | 84.28 | 84.52 | +0.3% | -4.5% | +0.4% | 28 | -13 | -0.02 | rule |
| 40 | JUNIORBEES | 2025-07-04 | 2025-08-11 | 26 | 6 | 715.27 | 717.28 | +0.3% | -2.5% | +6.0% | 25 | -13 | -0.03 | rule |
| 41 | BANKBEES | 2025-08-07 | 2025-08-21 | 9 | 24 | 573.56 | 579.41 | +1.0% | -1.4% | +1.1% | 47 | 94 | +0.17 | rule |
| 42 | JUNIORBEES | 2025-08-21 | 2025-08-29 | 5 | 6 | 754.91 | 708.24 | -6.2% | -7.0% | -0.1% | 26 | -306 | -0.61 | rule |
| 43 | NIFTYBEES | 2025-09-02 | 2025-09-08 | 4 | 43 | 277.90 | 280.92 | +1.1% | -0.3% | +1.6% | 43 | 87 | +0.16 | rule |
| 44 | NIFTYBEES | 2025-09-11 | 2025-09-25 | 10 | 45 | 282.18 | 283.41 | +0.4% | -0.4% | +4.6% | 44 | 11 | +0.02 | rule |
| 45 | JUNIORBEES | 2025-09-25 | 2025-09-29 | 2 | 8 | 744.63 | 715.28 | -3.9% | -3.8% | +0.3% | 29 | -264 | -0.49 | rule |
| 46 | JUNIORBEES | 2025-10-06 | 2025-10-09 | 3 | 8 | 744.13 | 738.26 | -0.8% | -2.7% | +2.1% | 29 | -76 | -0.15 | rule |
| 47 | JUNIORBEES | 2025-10-13 | 2025-10-20 | 5 | 8 | 738.35 | 753.22 | +2.0% | -1.1% | +3.4% | 29 | 90 | +0.16 | rule |
| 48 | NIFTYBEES | 2025-10-20 | 2025-11-07 | 12 | 42 | 292.78 | 287.95 | -1.6% | -2.2% | +0.9% | 43 | -246 | -0.42 | rule |
| 49 | JUNIORBEES | 2025-11-07 | 2025-11-17 | 6 | 8 | 753.73 | 754.25 | +0.1% | -2.4% | +2.7% | 29 | -25 | -0.05 | rule |
| 50 | MON100 | 2025-07-28 | 2026-01-06 | 110 | 40 | 203.64 | 231.88 | +13.9% | -2.9% | +27.1% | 35 | 1,094 | +1.98 | rule |
| 51 | NIFTYBEES | 2026-01-06 | 2026-01-20 | 9 | 50 | 298.09 | 286.05 | -4.0% | -4.2% | -0.1% | 48 | -650 | -1.11 | stop |
| 52 | NIFTYBEES | 2026-02-05 | 2026-02-13 | 6 | 37 | 291.29 | 290.25 | -0.4% | -1.0% | +1.2% | 40 | -78 | -0.13 | rule |
| 53 | JUNIORBEES | 2026-02-18 | 2026-02-20 | 2 | 10 | 758.76 | 744.33 | -1.9% | -2.6% | +0.8% | 33 | -177 | -0.32 | rule |
| 54 | JUNIORBEES | 2026-02-23 | 2026-03-04 | 6 | 10 | 753.75 | 761.39 | +1.0% | -5.0% | +1.2% | 33 | 44 | +0.08 | rule |
| 55 | BANKBEES | 2025-11-17 | 2026-03-05 | 75 | 24 | 605.60 | 605.68 | +0.0% | -1.3% | +5.5% | 48 | -46 | -0.08 | rule |
| 56 | MON100 | 2026-03-27 | 2026-03-30 | 1 | 20 | 235.84 | 235.64 | -0.1% | -4.7% | +0.1% | 26 | -30 | -0.05 | rule |
| 57 | GOLDBEES | 2025-08-11 | 2026-04-27 | 173 | 68 | 83.92 | 124.69 | +48.6% | -4.7% | +76.5% | 31 | 2,740 | +4.92 | rule |
| 58 | GOLDBEES | 2026-05-08 | 2026-05-12 | 2 | 56 | 124.67 | 125.37 | +0.6% | -1.3% | +0.7% | 31 | 8 | +0.01 | rule |
| 59 | JUNIORBEES | 2026-04-17 | 2026-05-13 | 17 | 7 | 750.55 | 741.25 | -1.2% | -2.4% | +3.6% | 28 | -93 | -0.17 | rule |
| 60 | JUNIORBEES | 2026-05-14 | 2026-05-18 | 2 | 8 | 751.05 | 745.99 | -0.7% | -3.0% | +0.6% | 29 | -70 | -0.13 | rule |
| 61 | GOLDBEES | 2026-05-14 | 2026-06-02 | 12 | 52 | 131.78 | 126.78 | -3.8% | -3.8% | +2.5% | 31 | -291 | -0.49 | rule |
| 62 | JUNIORBEES | 2026-05-22 | 2026-06-04 | 8 | 9 | 748.78 | 768.09 | +2.6% | -0.3% | +4.3% | 31 | 143 | +0.25 | rule |
| 63 | BANKBEES | 2026-06-16 | 2026-07-09 | 16 | 14 | 591.59 | 589.35 | -0.4% | -1.6% | +6.1% | 34 | -66 | -0.12 | rule |
| 64 | BANKBEES | 2026-07-10 | 2026-07-23 | 9 | 14 | 594.87 | 589.99 | -0.8% | -1.7% | +1.9% | 34 | -103 | -0.18 | rule |
| 65 | BANKBEES | 2026-08-04 | 2026-08-20 | 12 | 18 | 597.95 | 593.41 | -0.8% | -1.0% | +0.6% | 40 | -122 | -0.20 | rule |
| 66 | MON100 | 2026-04-02 | 2026-08-24 | 97 | 19 | 239.03 | 327.65 | +37.1% | -1.6% | +43.3% | 28 | 1,656 | +2.96 | rule |
| 67 | GOLDBEES | 2026-08-24 | 2026-09-01 | 6 | 78 | 132.99 | 127.06 | -4.5% | -6.0% | +0.5% | 39 | -501 | -0.84 | rule |
| 68 | BANKBEES | 2026-08-21 | 2026-09-03 | 9 | 21 | 598.44 | 593.47 | -0.8% | -3.1% | +1.6% | 44 | -148 | -0.25 | rule |
| 69 | BANKBEES | 2026-09-04 | 2026-09-08 | 2 | 21 | 599.60 | 593.11 | -1.1% | -1.9% | -0.1% | 44 | -180 | -0.31 | rule |
| 70 | JUNIORBEES | 2026-06-08 | 2026-09-16 | 70 | 9 | 758.52 | 759.24 | +0.1% | -2.8% | +8.6% | 31 | -25 | -0.04 | rule |
| 71 | GOLDBEES | 2026-09-07 | 2026-09-16 | 6 | 67 | 125.83 | 124.48 | -1.1% | -1.9% | +0.9% | 35 | -125 | -0.21 | rule |
| 72 | MON100 | 2026-09-08 | 2026-09-17 | 6 | 36 | 340.05 | 331.67 | -2.5% | -6.5% | +4.4% | 43 | -345 | -0.59 | rule |
| 73 | MON100 | 2026-09-21 | 2026-09-22 | 1 | 19 | 338.92 | 338.15 | -0.2% | -4.7% | +0.6% | 30 | -45 | -0.08 | rule |
| 74 | JUNIORBEES | 2026-09-21 | 2026-09-22 | 1 | 9 | 788.09 | 785.27 | -0.4% | -1.4% | -0.1% | 32 | -57 | -0.11 | rule |
| 75 | JUNIORBEES | 2026-09-23 | 2026-09-25 | 2 | 10 | 783.22 | 776.52 | -0.9% | -1.5% | +0.2% | 33 | -100 | -0.17 | rule |
| 76 | GOLDBEES | 2026-09-17 | 2026-09-29 | 8 | 71 | 124.38 | 120.81 | -2.9% | -3.7% | +2.1% | 35 | -289 | -0.50 | rule |
| 77 | JUNIORBEES | 2026-09-28 | 2026-09-29 | 1 | 10 | 779.20 | 764.24 | -1.9% | -3.3% | -0.1% | 33 | -183 | -0.34 | rule |
| 78 | MON100 | 2026-10-07 | 2026-10-12 | 3 | 17 | 339.03 | 329.46 | -2.8% | -5.5% | -0.1% | 29 | -191 | -0.34 | rule |
| 79 | BANKBEES | 2026-11-06 | 2026-11-13 | 5 | 16 | 598.49 | 630.13 | +5.3% | -0.9% | +6.5% | 38 | 469 | +0.83 | end |
| 80 | NIFTYBEES | 2026-11-08 | 2026-11-13 | 4 | 32 | 284.50 | 286.36 | +0.7% | -0.5% | +1.8% | 36 | 23 | +0.04 | end |

Fill prices include 0.10% slippage. MAE / MFE = worst low / best high between entry and exit, relative to the entry price.

## Appendix B: parameter grid

| Lookback | top_k | Stop × ATR | Trades | PF | CAGR | Max DD | Sharpe | Net P&L |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| 21 | 1 | 2 | 106 | 1.14 | 1.6% | 10.2% | 0.28 | Rs 3,240 |
| 21 | 1 | 3 | 93 | 1.47 | 2.7% | 7.0% | 0.64 | Rs 5,756 |
| 21 | 1 | 4 | 91 | 1.50 | 2.1% | 5.5% | 0.64 | Rs 4,379 |
| 21 | 1 | 6 | 90 | 1.50 | 1.4% | 4.0% | 0.63 | Rs 2,836 |
| 21 | 2 | 2 | 176 | 0.96 | -0.8% | 13.4% | -0.06 | −Rs 1,549 |
| 21 | 2 | 3 | 154 | 1.19 | 1.9% | 7.6% | 0.38 | Rs 4,061 |
| 21 | 2 | 4 | 151 | 1.22 | 1.6% | 5.9% | 0.42 | Rs 3,381 |
| 21 | 2 | 6 | 150 | 1.24 | 1.2% | 4.4% | 0.44 | Rs 2,399 |
| 21 | 3 | 2 | 186 | 0.97 | -0.5% | 15.3% | -0.02 | −Rs 1,047 |
| 21 | 3 | 3 | 166 | 1.02 | 0.2% | 10.5% | 0.07 | Rs 440 |
| 21 | 3 | 4 | 162 | 1.06 | 0.5% | 7.6% | 0.13 | Rs 995 |
| 21 | 3 | 6 | 157 | 1.18 | 1.0% | 5.7% | 0.35 | Rs 1,984 |
| 42 | 1 | 2 | 58 | 2.25 | 6.5% | 6.4% | 1.04 | Rs 14,619 |
| 42 | 1 | 3 | 49 | 3.27 | 5.6% | 4.5% | 1.26 | Rs 12,345 |
| 42 | 1 | 4 | 46 | 5.00 | 4.8% | 3.5% | 1.45 | Rs 10,385 |
| 42 | 1 | 6 | 46 | 4.68 | 3.0% | 2.4% | 1.39 | Rs 6,448 |
| 42 | 2 | 2 | 100 | 1.72 | 7.2% | 9.8% | 0.99 | Rs 16,431 |
| 42 | 2 | 3 | 90 | 1.90 | 5.2% | 5.5% | 1.03 | Rs 11,565 |
| 42 | 2 | 4 | 89 | 1.97 | 4.0% | 4.4% | 1.05 | Rs 8,740 |
| 42 | 2 | 6 | 86 | 2.26 | 3.0% | 3.2% | 1.21 | Rs 6,401 |
| 42 | 3 | 2 | 118 | 1.63 | 7.6% | 11.8% | 0.96 | Rs 17,280 |
| 42 | 3 | 3 | 108 | 1.83 | 5.9% | 6.1% | 1.07 | Rs 13,180 |
| 42 | 3 | 4 | 104 | 1.95 | 4.6% | 5.4% | 1.11 | Rs 10,009 |
| 42 | 3 | 6 | 102 | 2.15 | 3.3% | 4.0% | 1.20 | Rs 6,952 |
| 63 | 1 | 2 | 50 | 1.65 | 4.4% | 11.1% | 0.69 | Rs 9,576 |
| 63 | 1 | 3 | 39 | 2.22 | 4.0% | 6.8% | 0.89 | Rs 8,733 |
| 63 | 1 | 4 | 34 | 4.15 | 4.9% | 4.8% | 1.37 | Rs 10,654 |
| 63 | 1 | 6 | 34 | 4.04 | 3.2% | 3.3% | 1.33 | Rs 6,730 |
| 63 | 2 | 2 | 69 | 1.96 | 7.9% | 10.2% | 1.03 | Rs 18,000 |
| 63 | 2 | 3 | 57 | 2.57 | 6.5% | 5.9% | 1.22 | Rs 14,615 |
| 63 | 2 | 4 | 55 | 2.93 | 5.2% | 4.4% | 1.28 | Rs 11,402 |
| 63 | 2 | 6 | 54 | 3.07 | 3.5% | 3.0% | 1.28 | Rs 7,457 |
| 63 | 3 | 2 | 101 | 1.28 | 3.3% | 12.6% | 0.42 | Rs 7,023 |
| 63 | 3 | 3 | 84 | 1.72 | 4.5% | 7.5% | 0.75 | Rs 9,682 |
| 63 | 3 | 4 | 80 | 1.85 | 3.6% | 5.4% | 0.79 | Rs 7,690 |
| 63 | 3 | 6 | 79 | 2.04 | 2.6% | 3.9% | 0.87 | Rs 5,503 |
| 84 | 1 | 2 | 35 | 2.49 | 5.3% | 8.3% | 0.88 | Rs 11,803 |
| 84 | 1 | 3 | 29 | 2.73 | 4.0% | 5.4% | 0.94 | Rs 8,633 |
| 84 | 1 | 4 | 25 | 4.63 | 3.7% | 4.2% | 1.14 | Rs 7,936 |
| 84 | 1 | 6 | 25 | 4.38 | 2.4% | 2.9% | 1.10 | Rs 5,032 |
| 84 | 2 | 2 | 68 | 1.33 | 3.0% | 9.9% | 0.42 | Rs 6,456 |
| 84 | 2 | 3 | 55 | 2.20 | 5.9% | 8.5% | 0.98 | Rs 13,101 |
| 84 | 2 | 4 | 53 | 2.42 | 4.7% | 5.5% | 1.02 | Rs 10,192 |
| 84 | 2 | 6 | 53 | 2.57 | 3.2% | 3.8% | 1.06 | Rs 6,894 |
| 84 | 3 | 2 | 83 | 1.40 | 4.0% | 11.4% | 0.51 | Rs 8,760 |
| 84 | 3 | 3 | 72 | 1.64 | 3.9% | 8.1% | 0.64 | Rs 8,362 |
| 84 | 3 | 4 | 70 | 1.67 | 2.9% | 6.1% | 0.62 | Rs 6,064 |
| 84 | 3 | 6 | 66 | 2.12 | 2.4% | 4.2% | 0.81 | Rs 5,073 |
| 126 | 1 | 2 | 20 | 2.39 | 4.1% | 9.7% | 0.63 | Rs 8,836 |
| 126 | 1 | 3 | 14 | 7.45 | 5.2% | 8.6% | 0.91 | Rs 11,352 |
| 126 | 1 | 4 | 12 | 18.70 | 4.2% | 6.7% | 0.96 | Rs 9,136 |
| 126 | 1 | 6 | 12 | 16.97 | 2.7% | 4.7% | 0.91 | Rs 5,739 |
| 126 | 2 | 2 | 54 | 1.79 | 5.7% | 14.3% | 0.64 | Rs 12,686 |
| 126 | 2 | 3 | 47 | 1.88 | 4.1% | 11.1% | 0.63 | Rs 8,936 |
| 126 | 2 | 4 | 44 | 2.35 | 4.2% | 8.9% | 0.81 | Rs 9,088 |
| 126 | 2 | 6 | 41 | 2.97 | 3.1% | 6.0% | 0.89 | Rs 6,664 |
| 126 | 3 | 2 | 58 | 2.30 | 10.2% | 14.8% | 0.98 | Rs 24,118 |
| 126 | 3 | 3 | 54 | 2.42 | 7.5% | 11.2% | 0.99 | Rs 17,156 |
| 126 | 3 | 4 | 54 | 2.35 | 5.6% | 8.9% | 0.94 | Rs 12,351 |
| 126 | 3 | 6 | 49 | 2.95 | 4.2% | 6.1% | 1.06 | Rs 9,056 |
| 189 | 1 | 2 | 22 | 2.67 | 4.8% | 8.4% | 0.73 | Rs 10,368 |
| 189 | 1 | 3 | 18 | 3.07 | 3.7% | 6.3% | 0.77 | Rs 7,902 |
| 189 | 1 | 4 | 16 | 5.08 | 4.1% | 7.1% | 0.89 | Rs 8,949 |
| 189 | 1 | 6 | 15 | 6.58 | 2.9% | 4.9% | 0.92 | Rs 6,168 |
| 189 | 2 | 2 | 67 | 1.76 | 6.9% | 15.6% | 0.71 | Rs 15,544 |
| 189 | 2 | 3 | 58 | 2.10 | 5.9% | 11.7% | 0.83 | Rs 13,238 |
| 189 | 2 | 4 | 51 | 2.88 | 5.6% | 10.2% | 0.95 | Rs 12,440 |
| 189 | 2 | 6 | 49 | 3.13 | 4.0% | 6.9% | 0.97 | Rs 8,537 |
| 189 | 3 | 2 | 59 | 2.31 | 10.6% | 15.5% | 0.98 | Rs 25,242 |
| 189 | 3 | 3 | 48 | 3.14 | 8.7% | 11.2% | 1.13 | Rs 20,197 |
| 189 | 3 | 4 | 46 | 3.13 | 6.6% | 9.1% | 1.10 | Rs 14,760 |
| 189 | 3 | 6 | 42 | 4.99 | 5.2% | 6.6% | 1.20 | Rs 11,544 |
| 252 | 1 | 2 | 23 | 2.03 | 3.0% | 8.5% | 0.49 | Rs 6,398 |
| 252 | 1 | 3 | 19 | 2.42 | 2.5% | 6.4% | 0.54 | Rs 5,174 |
| 252 | 1 | 4 | 18 | 2.96 | 2.5% | 6.6% | 0.60 | Rs 5,379 |
| 252 | 1 | 6 | 16 | 4.15 | 2.1% | 4.8% | 0.72 | Rs 4,479 |
| 252 | 2 | 2 | 47 | 3.67 | 11.3% | 12.9% | 1.22 | Rs 27,252 |
| 252 | 2 | 3 | 44 | 4.45 | 8.4% | 9.5% | 1.25 | Rs 19,400 |
| 252 | 2 | 4 | 44 | 4.75 | 6.4% | 7.5% | 1.24 | Rs 14,298 |
| 252 | 2 | 6 | 43 | 4.68 | 4.2% | 5.3% | 1.19 | Rs 9,110 |
| 252 | 3 | 2 | 52 | 2.65 | 10.0% | 16.5% | 1.00 | Rs 23,580 |
| 252 | 3 | 3 | 49 | 2.78 | 6.9% | 11.6% | 0.97 | Rs 15,563 |
| 252 | 3 | 4 | 48 | 2.87 | 5.3% | 8.9% | 0.96 | Rs 11,621 |
| 252 | 3 | 6 | 46 | 3.51 | 4.3% | 6.3% | 1.01 | Rs 9,290 |

## Appendix C: definitions and reproduction

- **Profit factor (PF):** gross profit of winning trades ÷ gross loss of losing trades, after all charges and slippage.
- **R multiple:** a trade's net P&L ÷ the rupees at risk at entry (quantity × stop distance).
- **CAGR:** compound annual growth of mark-to-market equity, by calendar days. **Sharpe / Sortino:** annualised mean daily return ÷ annualised (downside) volatility, risk-free rate 0. **Calmar:** CAGR ÷ max drawdown.
- **Max drawdown:** largest fall of daily mark-to-market equity from a previous peak.
- **Exposure:** average share of equity held in ETFs. **Capture:** E3's average return in Nifty up (down) months ÷ the Nifty's.
- **Block bootstrap:** E3's daily returns resampled in 21-day blocks into 10,000 paths of the same length.

```bash
python -m research_loop.minute_study --data NSE_ETF_1MIN_OHLCV_2022_2026.parquet   # ~40 s: results.json, CSVs, charts
python -m research_loop.minute_docs                                                 # this report + one-pager (HTML/MD)
node research_loop/render_pdf.js reports/e3_minute/E3_backtest_report.html reports/e3_minute/E3_backtest_report.pdf
```

*A backtest is not a forecast. Past performance on four years of data does not guarantee future results. This report is research, not investment advice.*