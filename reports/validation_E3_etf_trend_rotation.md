# Validation: E3_etf_trend_rotation

**Rules.** At every close rank NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES and MON100 by 63-day return. Eligible = positive return and close above the 200-day SMA. BUY at next open each eligible ETF ranked in the top 3 that is not held. SELL at next open when a holding ranks below 4 or is no longer eligible; otherwise stay in cash. HARD STOP: entry - 4.0 x ATR(20).

Params {'lookback': 63, 'top_k': 3, 'stop_atr': 4.0}; risk per trade 1.0% (largest of 1/1.5/2% with in-sample max DD < 15%).
Split: IS 2011-01-03 - 2020-07-30, OOS 2020-07-31 - 2026-12-04.

## Base case

| Window | Trades | PF | PF ex top-3 | Win % | Max DD | CAGR | CAGR + idle cash @5% | Net P&L | Post-tax net | Sharpe | Exposure |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| IS | 151 | 1.85 | 1.38 | 35% | 10.6% | 3.2% | 6.4% | 17,898 | 15,214 | 0.69 | 34% |
| OOS | 122 | 1.78 | 1.20 | 38% | 5.8% | 2.8% | 6.2% | 9,464 | 7,699 | 0.68 | 28% |
| FULL | 270 | 1.84 | 1.53 | 37% | 10.6% | 3.1% | 6.2% | 31,335 | 26,153 | 0.7 | 31% |

Gates IS {'pf>1.30': True, 'trades>=60': True, 'maxdd<20%': True} | OOS {'pf>1.30': True, 'trades>=60': True, 'maxdd<20%': True}
Bootstrap PF 5/50/95%: IS (1.181, 1.834, 2.759), OOS (1.062, 1.787, 2.879)
NIFTYBEES buy & hold: {'is': {'cagr': 0.0692, 'max_dd': 0.3634}, 'oos': {'cagr': 0.154, 'max_dd': 0.1611}}

## Risk sizing

| Case | IS trades | IS profit_factor | IS max_dd | IS cagr | OOS trades | OOS profit_factor | OOS max_dd | OOS cagr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| risk 1.0% | 151 | 1.85 | 10.6% | 3.2% | 122 | 1.78 | 5.8% | 2.8% |
| risk 1.5% | 151 | 1.83 | 15.3% | 4.6% | 122 | 1.86 | 8.1% | 4.5% |
| risk 2.0% | 151 | 1.74 | 19.1% | 5.2% | 122 | 1.94 | 10.5% | 6.2% |

## Parameter sensitivity (one at a time)

| Case | IS trades | IS profit_factor | IS max_dd | IS cagr | OOS trades | OOS profit_factor | OOS max_dd | OOS cagr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| chosen | 151 | 1.85 | 10.6% | 3.2% | 122 | 1.78 | 5.8% | 2.8% |
| lookback x0.8 | 168 | 1.64 | 11.9% | 2.8% | 140 | 1.66 | 9.1% | 2.7% |
| lookback x0.9 | 152 | 2.00 | 11.1% | 3.7% | 139 | 1.57 | 9.0% | 2.4% |
| lookback x1.1 | 134 | 2.24 | 11.3% | 3.7% | 108 | 2.30 | 6.0% | 4.1% |
| lookback x1.2 | 150 | 1.66 | 12.5% | 2.6% | 117 | 2.03 | 6.6% | 3.6% |
| top_k=2 | 153 | 1.84 | 7.6% | 3.1% | 115 | 1.88 | 7.3% | 2.8% |
| stop_atr x0.8 | 155 | 1.78 | 13.2% | 3.8% | 129 | 1.61 | 9.3% | 2.9% |
| stop_atr x0.9 | 153 | 1.81 | 11.8% | 3.5% | 129 | 1.61 | 8.1% | 2.6% |
| stop_atr x1.1 | 150 | 1.91 | 9.6% | 3.0% | 121 | 1.79 | 5.1% | 2.5% |
| stop_atr x1.2 | 150 | 1.87 | 9.1% | 2.7% | 120 | 1.86 | 4.8% | 2.5% |

Joint +/-20% random perturbation: {'draws': 60, 'is_pf_min_median_max': [1.563, 1.821, 2.303], 'oos_pf_min_median_max': [1.378, 1.674, 2.581], 'share_oos_pass_all_gates': 1.0, 'share_is_and_oos_pf_gt_1_3': 1.0}

## Cost stress

| Case | IS trades | IS profit_factor | IS max_dd | IS cagr | OOS trades | OOS profit_factor | OOS max_dd | OOS cagr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| slippage 0.05%/side | 151 | 1.96 | 10.0% | 3.5% | 122 | 1.88 | 5.5% | 3.0% |
| slippage 0.10%/side | 151 | 1.85 | 10.6% | 3.2% | 122 | 1.78 | 5.8% | 2.8% |
| slippage 0.20%/side | 151 | 1.68 | 11.8% | 2.8% | 122 | 1.59 | 6.3% | 2.3% |
| slippage 0.30%/side | 151 | 1.52 | 13.1% | 2.3% | 122 | 1.45 | 6.9% | 1.8% |
| Rs 20 brokerage per order | 151 | 1.40 | 14.3% | 1.9% | 122 | 1.20 | 9.0% | 0.9% |
| actual ETF STT (~0.001% sell) | 151 | 2.07 | 9.4% | 3.7% | 122 | 1.99 | 5.3% | 3.2% |

## Universe

| Case | IS trades | IS profit_factor | IS max_dd | IS cagr | OOS trades | OOS profit_factor | OOS max_dd | OOS cagr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| without NIFTYBEES | 151 | 1.85 | 8.3% | 2.9% | 125 | 1.98 | 6.0% | 3.4% |
| without JUNIORBEES | 148 | 2.19 | 8.3% | 3.7% | 112 | 2.18 | 6.8% | 3.5% |
| without BANKBEES | 171 | 1.52 | 10.6% | 2.1% | 112 | 2.33 | 5.5% | 3.8% |
| without GOLDBEES | 137 | 1.47 | 11.9% | 1.5% | 112 | 1.75 | 5.4% | 2.1% |
| without MON100 | 135 | 1.70 | 13.7% | 2.5% | 116 | 1.69 | 7.1% | 2.2% |

## Walk-forward (yearly re-selection on prior data only)

Stitched: 186 trades, PF 1.451, CAGR 1.9%, max DD 17.0%

| Year | Params chosen | Trades | PF | Return |
|---|---|---:|---:|---:|
| 2016 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 12 | 1.622 | 0.0188 |
| 2017 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 5 | 28.54 | 0.1524 |
| 2018 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 33 | 0.131 | -0.1326 |
| 2019 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 20 | 1.703 | 0.0359 |
| 2020 | {'lookback': 63, 'top_k': 3, 'stop_atr': 4.0} | 19 | 0.932 | -0.0055 |
| 2021 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 4 | inf | 0.0495 |
| 2022 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 23 | 0.126 | -0.053 |
| 2023 | {'lookback': 63, 'top_k': 3, 'stop_atr': 4.0} | 19 | 3.342 | 0.0465 |
| 2024 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 15 | 1.913 | 0.0385 |
| 2025 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 16 | 3.227 | 0.0769 |
| 2026 | {'lookback': 126, 'top_k': 3, 'stop_atr': 4.0} | 20 | 1.219 | 0.0112 |

## Yearly (full period)

Trades / Net / PF count trades closed in the year; Return is the mark-to-market change in equity.

| Year | Trades | Net (Rs) | PF | Return |
|---|---:|---:|---:|---:|
| 2011 | 10 | 3,297 | 4.17 | 6.6% |
| 2012 | 11 | -856 | 0.11 | 1.5% |
| 2013 | 3 | 2,006 | inf | 4.0% |
| 2014 | 6 | 6,519 | 9.09 | 12.5% |
| 2015 | 31 | -2,612 | 0.52 | -7.3% |
| 2016 | 22 | 1,415 | 1.51 | 2.9% |
| 2017 | 8 | 3,025 | 4.93 | 10.8% |
| 2018 | 22 | -665 | 0.88 | -6.8% |
| 2019 | 23 | 4,921 | 4.1 | 8.4% |
| 2020 | 14 | -1,097 | 0.68 | 2.0% |
| 2021 | 17 | 3,339 | 2.84 | 0.6% |
| 2022 | 25 | -2,649 | 0.16 | -0.5% |
| 2023 | 16 | 5,070 | 17.35 | 5.5% |
| 2024 | 9 | 2,897 | 2.91 | 5.7% |
| 2025 | 22 | 2,793 | 2.07 | 6.3% |
| 2026 | 31 | 3,932 | 1.72 | -0.5% |

## Independent data: NSE bhavcopy vs Yahoo (2018-07-12 - 2026-08-05)

| Source | Trades | PF | Win % | Max DD | CAGR | Net P&L |
|---|---:|---:|---:|---:|---:|---:|
| nse_bhavcopy | 156 | 1.79 | 40% | 8.7% | 2.8% | 12,549 |
| yahoo | 156 | 1.79 | 40% | 8.7% | 2.8% | 12,625 |

Same trade (symbol, entry, exit) in both: 156; only NSE 0; only Yahoo 0.

| ETF | Days | Close within 0.5% | Worst gap |
|---|---:|---:|---:|
| NIFTYBEES.NS | 2238 | 100.00% | 0.10% (2025-05-02) |
| JUNIORBEES.NS | 2240 | 100.00% | 0.14% (2025-05-02) |
| BANKBEES.NS | 2238 | 100.00% | 0.07% (2025-05-02) |
| GOLDBEES.NS | 2239 | 99.96% | 0.67% (2025-05-02) |
| MON100.NS | 2236 | 100.00% | 0.36% (2019-03-18) |
| LIQUIDBEES.NS | 785 | 100.00% | 0.00% (2025-05-02) |

Exit reasons (OOS): {'rule': 113, 'stop': 7, 'end': 2}

![equity](equity_E3_etf_trend_rotation.png)
