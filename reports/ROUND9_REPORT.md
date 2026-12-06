# Round 9: trend following, seasonality, drawdown-capped leverage, combinations

Target: out-of-sample CAGR >= 75%, PF > 1.30, max drawdown <= 40%. In-sample 2010-01-04 -> 2020-02-28; out-of-sample 2020-03-02 -> 2026-12-04. INR 50,000 start, compounding, all MCX charges and 0.05%/side slippage.

## Step 1: parameters (in-sample grid, research sizing 10% risk / 60% margin)

| Strategy | Params (chosen IS) | Seg | Trades | Win% | PF | Net P&L (INR) | Max DD | CAGR | Gate |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| N1_ts_momentum | lookback=252, stop_atr=3.0, long_only=1 | IS | 200 | 31.5% | 0.85 | -34,770 | 91.8% | -11.05% |  |
| N1_ts_momentum | lookback=252, stop_atr=3.0, long_only=1 | OOS | 215 | 41.4% | 1.27 | 250,003 | 58.1% | 30.37% | fail |
| N2_ma_cross | fast=50, slow=200, stop_atr=3.0, long_only=1 | IS | 173 | 37.0% | 0.93 | -16,191 | 85.0% | -3.78% |  |
| N2_ma_cross | fast=50, slow=200, stop_atr=3.0, long_only=1 | OOS | 170 | 41.2% | 1.32 | 251,268 | 52.2% | 30.45% | fail |
| N3_channel_breakout | n_entry=20, stop_atr=5.0, long_only=1 | IS | 94 | 33.0% | 0.71 | -23,843 | 70.6% | -6.18% |  |
| N3_channel_breakout | n_entry=20, stop_atr=5.0, long_only=1 | OOS | 43 | 27.9% | 0.55 | -17,341 | 46.4% | -6.11% | fail |
| N4_seasonal_long | stop_atr=3.0, trend_filter=0 | IS | 167 | 40.7% | 1.03 | 8,463 | 65.6% | 1.55% |  |
| N4_seasonal_long | stop_atr=3.0, trend_filter=0 | OOS | 39 | 41.0% | 0.85 | -6,652 | 54.6% | -2.09% | fail |

## Step 2: leverage chosen in-sample (highest IS CAGR with IS max DD <= 40%), one OOS run

| Strategy | Risk / margin | IS CAGR | IS DD | IS PF | OOS CAGR | OOS DD | OOS PF | OOS trades | Target |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| N1_ts_momentum | none keeps DD <= 40% | | | | | | | | |
| N2_ma_cross | none keeps DD <= 40% | | | | | | | | |
| N3_channel_breakout | 5% / 60% | -1.8% | 36% | 0.72 | -3.0% | 26% | 0.55 | 42 | no |
| N4_seasonal_long | 5% / 60% | 5.9% | 29% | 1.33 | 0.0% | 32% | 1.00 | 37 | no |
| K_dip_swing_long (round 7) | 10% / 60% | 8.4% | 38% | 1.26 | 10.4% | 26% | 1.51 | 132 | no |

Pre-registered pick: **none**.

## Step 3: 50/50 combination, K(10,3,3) + N4_seasonal_long

Risk per trade chosen in-sample: 5% (margin cap 90%).

| Segment | CAGR | Max DD | PF (all trades) | Sharpe |
|---|---:|---:|---:|---:|
| IS | 5.9% | 18% | 1.41 | 0.57 |
| OOS | 1.8% | 21% | 1.31 | 0.37 |

## Full risk frontier: N4_seasonal_long {'stop_atr': 3.0, 'trend_filter': 0} (information only)

Cells are CAGR / max drawdown. Leverage in step 2 was chosen on in-sample rows only.

| Margin cap | Seg | risk 5% | risk 10% | risk 15% | risk 20% | risk 30% | risk 50% |
|---|---|---:|---:|---:|---:|---:|---:|
| 60% | IS | 5.9% / 29% | 1.6% / 66% | 12.7% / 62% | 11.0% / 70% | 19.3% / 75% | 24.7% / 66% |
| 60% | OOS | 0.0% / 32% | -2.1% / 55% | -6.8% / 82% | -11.3% / 89% | -13.7% / 93% | -19.3% / 95% |
| 90% | IS | 5.9% / 29% | 0.4% / 65% | -2.8% / 78% | -2.7% / 87% | 8.6% / 84% | 7.3% / 92% |
| 90% | OOS | 0.0% / 32% | -2.1% / 55% | -7.1% / 83% | -23.7% / 94% | -29.0% / 97% | -48.1% / 99% |
| 100% | IS | 5.9% / 29% | 1.2% / 62% | -4.5% / 79% | -2.8% / 82% | -3.7% / 89% | 12.4% / 94% |
| 100% | OOS | 0.0% / 32% | -2.1% / 55% | -7.1% / 83% | -23.7% / 94% | -44.6% / 99% | -49.1% / 99% |

## Result

* Target met out of sample by: none.
* Best OOS result: K_dip_swing_long (round 7): CAGR 10.4%, max DD 26%, PF 1.51.
