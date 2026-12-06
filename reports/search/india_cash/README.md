# Agent C: Indian cash equities (CNC delivery), Rs 50,000, whole shares

**Target:** CAGR above 50%, max drawdown better than −40%, profit factor above 1.2.
**Verdict:** not met. No configuration reached 50% CAGR, even in design.

## Data
- NSE CM bhavcopies, 2018 to 2025 (EQ + BE series), 1,975 sessions, 3,364 symbols.
- Survivorship-free: every listed stock on every day.
- Nothing from 2026 onward was loaded (lockbox).
- Returns = CLOSE / PREVCLOSE − 1. PREVCLOSE is adjusted by the exchange, so splits and bonuses don't distort returns.
- 656 single-day moves beyond ±60% were dropped, almost all listings and relistings.

## Rules
- Signals are taken at close *t*; orders fill at close *t+1*.
- Slippage: 0.1% to 0.3% per side, depending on liquidity.
- Upper and lower circuits are honoured: a stock locked at its upper limit can't be bought, and one locked at its lower limit can't be sold that day.
- Full CNC charges, including the Rs 15.93 DP charge per scrip sold.
- Whole-share sizing from Rs 50,000.
- Universe: median 20-day traded value of Rs 2 crore or more, and a price of Rs 20 or more.

## Search
**1,080 configurations**, built from:
- Signal families:
  - Momentum: 3, 6 or 12 months; with or without skipping the last month; raw or volatility-adjusted.
  - Closeness to the 52-week high.
  - Breakouts: 50, 100 or 252-day highs, with a volume filter.
  - Low-volatility momentum.
- Number of stocks held (k): 5, 10 or 15.
- Rebalance: weekly or monthly.
- Market filter: none, NIFTY above its 200-day average, or at least 50% of stocks above their 200-day average.
- Trailing stop: none, 15% or 25%.

Selection protocol:
- Design period: 2019–2022. 2018 is warm-up for the 12-month lookbacks.
- The top 3 design picks were run once on validation (2023–2025), with no re-tuning afterwards.

Design CAGR across all 1,080 configurations:

| Statistic | Value |
|---|---|
| Median | 7.5% |
| 90th percentile | 19% |
| 99th percentile | 29% |
| Maximum | 37% |
| Configurations reaching 50% | 0 |

## Top 3 design picks
All three use 3-month volatility-adjusted momentum, hold 5 stocks, and rebalance monthly.

| # | Market filter | Trailing stop | Design CAGR / DD / PF | Validation CAGR / DD / PF | Validation by year |
|---|---|---|---|---|---|
| 1 | none | 15% | 37.2% / −22.8% / 1.65 | −0.5% / −27.9% / 0.97 | 2023 +21%, 2024 −1%, 2025 −18% |
| 2 | breadth ≥ 50% | none | 31.9% / −23.7% / 1.98 | 15.9% / −22.2% / 1.56 | 2023 +40%, 2024 +11%, 2025 +0.5% |
| 3 | breadth ≥ 50% | 15% | 31.2% / −19.2% / 2.00 | 8.8% / −20.8% / 1.30 | 2023 +33%, 2024 +1%, 2025 −4% |

Pick 2 is the most robust. It meets the drawdown and profit-factor targets in both periods, but its CAGR is 32% in design and 16% in validation, against the 50% target. Rs 50k grew to about Rs 77,800 over 2023–2025.

## Caveats
- **Too few stocks.** Holding 5 stocks on Rs 50k means about Rs 10k per position. Results depend on a handful of names, such as the 2020–21 small-cap rally.
- **Gains came in strong years.** Most of the design gains came in 2020 and 2021, and validation gains came in 2023. 2024–25 was flat to negative.
- **Capacity.** Capacity at Rs 50k is not a problem; liquid stocks only.
- **Bad fills not modelled.** Circuit handling and slippage are approximate.
- **Lockbox untouched.** 2026 was not looked at.

## Files
- `research_loop/search_india_cash.py`: the search engine.
- `data/cm_bhavcopy.py`: the data downloader.
- `design_grid.csv`: all 1,080 configurations.
- `results.json`, plus `equity_*.csv` and `trades_*.csv` for each pick.
