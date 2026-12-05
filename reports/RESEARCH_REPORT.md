# MCX research report

In-sample 2010-01-04 -> 2020-02-28; out-of-sample 2020-03-02 -> 2026-12-04 (60/40 by bars). Capital INR 50,000. All figures net of brokerage, CTT, exchange, SEBI, stamp duty, GST and 0.05%/side slippage.

Gates (OOS): PF > 1.30, trades >= 60, max drawdown < 20%.

## Strategy comparison

| Strategy | Params (chosen IS) | Seg | Trades | Win% | PF | Net P&L (INR) | Max DD | CAGR | Gate |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| A_donchian_adx | n_entry=20, adx_min=15, stop_atr=2.0 | IS | 103 | 27.2% | 0.48 | -13,152 | 28.9% | -2.96% |  |
| A_donchian_adx | n_entry=20, adx_min=15, stop_atr=2.0 | OOS | 54 | 37.0% | 1.01 | 63 | 15.2% | 0.02% | fail |
| B_squeeze_breakout | length=20, bb_k=2.0, kc_k=2.0, stop_atr=2.0 | IS | 96 | 25.0% | 0.49 | -13,631 | 33.3% | -3.09% |  |
| B_squeeze_breakout | length=20, bb_k=2.0, kc_k=2.0, stop_atr=2.0 | OOS | 59 | 35.6% | 1.19 | 1,940 | 13.4% | 0.56% | fail |
| C_rsi_pullback | rsi_entry=30, stop_atr=2.0, max_hold=15 | IS | 140 | 61.4% | 0.99 | -167 | 20.2% | -0.03% |  |
| C_rsi_pullback | rsi_entry=30, stop_atr=2.0, max_hold=15 | OOS | 77 | 50.6% | 0.82 | -2,393 | 14.0% | -0.72% | fail |
| D_rsi_pullback_long | rsi_entry=30, stop_atr=2.0, max_hold=10 | IS | 92 | 62.0% | 1.61 | 7,953 | 4.8% | 1.46% |  |
| D_rsi_pullback_long | rsi_entry=30, stop_atr=2.0, max_hold=10 | OOS | 63 | 58.7% | 1.05 | 425 | 7.7% | 0.13% | fail |
| E_bollinger_dip_long | length=10, bb_k=2.0, stop_atr=3.0, max_hold=20 | IS | 27 | 85.2% | 5.24 | 2,445 | 1.1% | 0.47% |  |
| E_bollinger_dip_long | length=10, bb_k=2.0, stop_atr=3.0, max_hold=20 | OOS | 15 | 53.3% | 1.40 | 747 | 3.3% | 0.22% | fail |
| F_bollinger_dip_long_v2 | length=10, bb_k=1.0, stop_atr=2.0, max_hold=20 | IS | 96 | 71.9% | 1.95 | 9,372 | 6.0% | 1.71% |  |
| F_bollinger_dip_long_v2 | length=10, bb_k=1.0, stop_atr=2.0, max_hold=20 | OOS | 68 | 64.7% | 1.13 | 802 | 4.9% | 0.24% | fail |
| G_ibs_reversion_long | ibs_entry=0.2, stop_atr=2.0, max_hold=5 | IS | 211 | 52.6% | 1.00 | 73 | 15.5% | 0.01% |  |
| G_ibs_reversion_long | ibs_entry=0.2, stop_atr=2.0, max_hold=5 | OOS | 100 | 55.0% | 0.73 | -3,420 | 7.6% | -1.04% | fail |
| H_dip_union_long | length=10, bb_k=1.5, rsi_entry=30, stop_atr=2.0 | IS | 108 | 72.2% | 2.10 | 10,681 | 4.9% | 1.93% |  |
| H_dip_union_long | length=10, bb_k=1.5, rsi_entry=30, stop_atr=2.0 | OOS | 72 | 68.1% | 1.03 | 226 | 6.1% | 0.07% | fail |
| J_nday_low_long | n_low=7, stop_atr=2.0, max_hold=10 | IS | 123 | 62.6% | 1.64 | 7,180 | 4.8% | 1.33% |  |
| J_nday_low_long | n_low=7, stop_atr=2.0, max_hold=10 | OOS | 79 | 60.8% | 0.97 | -246 | 9.2% | -0.07% | fail |
| K_dip_swing_long | n_low=7, n_exit=3, stop_atr=2.0 | IS | 117 | 64.1% | 1.61 | 7,240 | 5.1% | 1.34% |  |
| K_dip_swing_long | n_low=7, n_exit=3, stop_atr=2.0 | OOS | 82 | 62.2% | 1.19 | 1,507 | 7.0% | 0.44% | fail |
| L_deep_dip_swing_long | n_low=7, bb_k=1.5, n_exit=3, stop_atr=2.0 | IS | 117 | 64.1% | 1.61 | 7,240 | 5.1% | 1.34% |  |
| L_deep_dip_swing_long | n_low=7, bb_k=1.5, n_exit=3, stop_atr=2.0 | OOS | 82 | 62.2% | 1.19 | 1,507 | 7.0% | 0.44% | fail |
| M_dip_swing_ls | n_low=5, n_exit=3, stop_atr=2.0 | IS | 244 | 58.6% | 1.04 | 1,306 | 19.3% | 0.25% |  |
| M_dip_swing_ls | n_low=5, n_exit=3, stop_atr=2.0 | OOS | 145 | 58.6% | 0.79 | -3,626 | 11.1% | -1.11% | fail |

## Chosen rules

* **A_donchian_adx** {'n_entry': 20, 'adx_min': 15, 'stop_atr': 2.0} - LONG when close > highest high of prior 20 days AND ADX(14) > 15; SHORT mirror. Initial stop and chandelier trail 2.0 x ATR(20). Exit long on close < lowest low of prior 10 days (short mirror). (IS grid of 27, median IS PF across grid 0.33)
* **B_squeeze_breakout** {'length': 20, 'bb_k': 2.0, 'kc_k': 2.0, 'stop_atr': 2.0} - Squeeze = BB(20,2.0) inside Keltner(20,2.0 ATR) on any of the last 5 bars. LONG on close above upper BB after a squeeze; SHORT mirror. Stop and chandelier trail 2.0 x ATR(20); exit on close back through the 20-day mid-band. (IS grid of 18, median IS PF across grid 0.44)
* **C_rsi_pullback** {'rsi_entry': 30, 'stop_atr': 2.0, 'max_hold': 15} - Uptrend = close > EMA200 and EMA50 > EMA200. LONG when RSI(3) < 30 in an uptrend; SHORT mirror (RSI > 70 in a downtrend). Exit when RSI(3) > 70 (short: < 30), after 15 days, or at the fixed 2.0 x ATR(20) stop. (IS grid of 18, median IS PF across grid 0.70)
* **D_rsi_pullback_long** {'rsi_entry': 30, 'stop_atr': 2.0, 'max_hold': 10} - LONG ONLY. Uptrend = close > EMA200 and EMA50 > EMA200. Buy when RSI(3) < 30 in an uptrend. Exit when RSI(3) > 70, after 10 days, or at the fixed 2.0 x ATR(20) stop. (IS grid of 18, median IS PF across grid 1.52)
* **E_bollinger_dip_long** {'length': 10, 'bb_k': 2.0, 'stop_atr': 3.0, 'max_hold': 20} - LONG ONLY. Uptrend = close > EMA200 and EMA50 > EMA200. Buy when the close is below the lower Bollinger band (10, 2.0 sd) in an uptrend. Exit on a close above the 10-day mid-band, after 20 days, or at the fixed 3.0 x ATR(20) stop. (IS grid of 24, median IS PF across grid 1.65)
* **F_bollinger_dip_long_v2** {'length': 10, 'bb_k': 1.0, 'stop_atr': 2.0, 'max_hold': 20} - LONG ONLY. Buy at the next open when the close is below the lower Bollinger band (10, 1.0 sd) and above the 200-day EMA. Exit at the next open after a close above the 10-day mid-band, after 20 trading days, or intraday at the fixed stop 2.0 x ATR(20) below entry. (IS grid of 36, median IS PF across grid 1.41)
* **G_ibs_reversion_long** {'ibs_entry': 0.2, 'stop_atr': 2.0, 'max_hold': 5} - LONG ONLY. Buy when IBS < 0.2 (close in the bottom of the day's range) and close > EMA200. Exit on a close above the previous day's high, after 5 days, or at the fixed 2.0 x ATR(20) stop. (IS grid of 18, median IS PF across grid 0.78)
* **H_dip_union_long** {'length': 10, 'bb_k': 1.5, 'rsi_entry': 30, 'stop_atr': 2.0} - LONG ONLY. Uptrend = close > EMA200 and EMA50 > EMA200. Buy when the close is below the lower Bollinger band (10, 1.5 sd) OR RSI(3) < 30. Exit on a close above the 10-day mid-band, after 10 days, or at the fixed 2.0 x ATR(20) stop. (IS grid of 24, median IS PF across grid 1.52)
* **J_nday_low_long** {'n_low': 7, 'stop_atr': 2.0, 'max_hold': 10} - LONG ONLY. Buy when the close is the lowest close of the last 7 days and above the 200-day EMA. Exit on a close above the previous day's high, after 10 days, or at the fixed 2.0 x ATR(20) stop. (IS grid of 16, median IS PF across grid 1.35)
* **K_dip_swing_long** {'n_low': 7, 'n_exit': 3, 'stop_atr': 2.0} - LONG ONLY. Buy at the next open when the close is the lowest close of the last 7 days and above the 200-day EMA. Exit at the next open after a close above the highest close of the prior 3 days, after 15 trading days, or intraday at the fixed stop 2.0 x ATR(20) below entry. (IS grid of 18, median IS PF across grid 1.48)
* **L_deep_dip_swing_long** {'n_low': 7, 'bb_k': 1.5, 'n_exit': 3, 'stop_atr': 2.0} - LONG ONLY. Buy at the next open when the close is above the 200-day EMA AND either the lowest close of the last 7 days or below the lower Bollinger band (10, 1.5 sd). Exit at the next open after a close above the highest close of the prior 3 days, after 15 trading days, or intraday at the fixed stop 2.0 x ATR(20). (IS grid of 36, median IS PF across grid 1.62)
* **M_dip_swing_ls** {'n_low': 5, 'n_exit': 3, 'stop_atr': 2.0} - LONG/SHORT. Buy at the next open when the close is the lowest close of the last 5 days and above the 200-day EMA; short when it is the highest close of the last 5 days and below the 200-day EMA. Exit a long after a close above the highest close of the prior 3 days (short: below the lowest), after 15 trading days, or intraday at the fixed stop 2.0 x ATR(20) from entry. (IS grid of 18, median IS PF across grid 0.82)

## Skipped signals (risk / margin / lot caps), OOS

* A_donchian_adx: {'GOLD': {'risk': 3}, 'SILVER': {'risk': 141, 'max_lots': 84}, 'CRUDE': {'max_lots': 48, 'risk': 126}, 'NATGAS': {'risk': 144, 'max_lots': 62}}
* B_squeeze_breakout: {'GOLD': {'risk': 5}, 'SILVER': {'risk': 62, 'max_lots': 32}, 'CRUDE': {'risk': 108, 'max_lots': 56}, 'NATGAS': {'risk': 108, 'max_lots': 36}}
* C_rsi_pullback: {'GOLD': {'risk': 15}, 'SILVER': {'risk': 141, 'max_lots': 86}, 'CRUDE': {'risk': 201, 'max_lots': 72}, 'NATGAS': {'risk': 224, 'max_lots': 89}}
* D_rsi_pullback_long: {'GOLD': {'risk': 14}, 'SILVER': {'max_lots': 67, 'risk': 86}, 'CRUDE': {'risk': 119, 'max_lots': 27}, 'NATGAS': {'risk': 79, 'max_lots': 16}}
* E_bollinger_dip_long: {'GOLD': {'risk': 4}, 'SILVER': {'max_lots': 10, 'risk': 18}, 'CRUDE': {'risk': 26}, 'NATGAS': {'risk': 4, 'max_lots': 2}}
* F_bollinger_dip_long_v2: {'GOLD': {'risk': 15}, 'SILVER': {'max_lots': 74, 'risk': 90}, 'CRUDE': {'risk': 137, 'max_lots': 14}, 'NATGAS': {'risk': 93, 'max_lots': 8}}
* G_ibs_reversion_long: {'GOLD': {'risk': 7}, 'SILVER': {'max_lots': 81, 'risk': 207}, 'CRUDE': {'risk': 103, 'max_lots': 20}, 'NATGAS': {'max_lots': 11, 'risk': 89}}
* H_dip_union_long: {'GOLD': {'risk': 14}, 'SILVER': {'max_lots': 64, 'risk': 89}, 'CRUDE': {'risk': 127, 'max_lots': 19}, 'NATGAS': {'risk': 86, 'max_lots': 10}}
* J_nday_low_long: {'GOLD': {'risk': 17}, 'SILVER': {'max_lots': 59, 'risk': 77}, 'CRUDE': {'risk': 108, 'max_lots': 24}, 'NATGAS': {'max_lots': 14, 'risk': 66}}
* K_dip_swing_long: {'GOLD': {'risk': 17}, 'SILVER': {'max_lots': 56, 'risk': 80}, 'CRUDE': {'risk': 114, 'max_lots': 18}, 'NATGAS': {'risk': 73, 'max_lots': 7}}
* L_deep_dip_swing_long: {'GOLD': {'risk': 17}, 'SILVER': {'max_lots': 60, 'risk': 83}, 'CRUDE': {'risk': 119, 'max_lots': 18}, 'NATGAS': {'risk': 77, 'max_lots': 8}}
* M_dip_swing_ls: {'GOLD': {'risk': 23}, 'SILVER': {'risk': 179, 'max_lots': 129}, 'CRUDE': {'risk': 253, 'max_lots': 87}, 'NATGAS': {'risk': 266, 'max_lots': 105}}

## Recommended candidate for paper trading (did NOT pass every gate): K_dip_swing_long {'n_low': 10, 'n_exit': 5, 'stop_atr': 2.0}

LONG ONLY. Buy at the next open when the close is the lowest close of the last 10 days and above the 200-day EMA. Exit at the next open after a close above the highest close of the prior 5 days, after 15 trading days, or intraday at the fixed stop 2.0 x ATR(20) below entry.

OOS gates: PF > 1.30 **PASS** (1.92); trades >= 60 **FAIL** (54); max DD < 20% **PASS** (4.4%).

| Segment | Trades | Win% | PF | PF ex top-3 | Net P&L (INR) | Max DD | CAGR |
|---|---:|---:|---:|---:|---:|---:|---:|
| IS | 70 | 72.9% | 1.96 | 1.53 | 7,817 | 4.8% | 1.44% |
| OOS | 54 | 66.7% | 1.92 | 1.46 | 4,463 | 4.4% | 1.27% |

### Out-of-sample yearly net P&L (INR)

| Year | Net P&L |
|---|---:|
| 2020 | 1,117 |
| 2021 | -356 |
| 2022 | 197 |
| 2023 | -858 |
| 2024 | 824 |
| 2025 | 3,744 |
| 2026 | -205 |

### Parameter sensitivity (one parameter at a time)

| Param | Change | Value | IS PF | IS n | OOS PF | OOS n | OOS MaxDD |
|---|---|---:|---:|---:|---:|---:|---:|
| n_low | -20% | 8 | 1.66 | 93 | 1.57 | 65 | 4.5% |
| n_low | -10% | 9 | 1.96 | 77 | 1.88 | 57 | 4.3% |
| n_low | +10% | 11 | 1.94 | 68 | 2.04 | 48 | 4.1% |
| n_low | +20% | 12 | 2.13 | 66 | 2.19 | 44 | 3.4% |
| n_exit | -20% | 4 | 1.84 | 74 | 1.87 | 58 | 4.2% |
| n_exit | +10% | 6 | 2.26 | 69 | 1.79 | 51 | 5.1% |
| stop_atr | -20% | 1.6 | 1.67 | 79 | 1.32 | 58 | 5.6% |
| stop_atr | -10% | 1.8 | 2.02 | 74 | 2.24 | 55 | 4.1% |
| stop_atr | +10% | 2.2 | 1.65 | 67 | 2.19 | 52 | 4.5% |
| stop_atr | +20% | 2.4 | 1.54 | 67 | 2.01 | 50 | 4.7% |

### Cost stress

| Slippage/side | Brokerage/order | IS PF | OOS PF | OOS net INR | OOS MaxDD |
|---:|---:|---:|---:|---:|---:|
| 0.05% | 20 | 1.96 | 1.92 | 4,463 | 4.4% |
| 0.10% | 20 | 1.46 | 1.74 | 3,782 | 4.8% |
| 0.15% | 20 | 1.31 | 1.60 | 3,197 | 5.2% |
| 0.10% | 30 | 1.21 | 1.45 | 2,509 | 5.8% |

### Random-entry and buy-and-hold benchmarks

* Random long entries with the same exits and entry count (300 runs): IS median PF 0.68 (strategy 1.96, beats 100%); OOS median PF 0.76 (strategy 1.92, beats 100%).
* Buy-and-hold rolled gold futures (GOLDPETAL x2): OOS net INR 2,390, max DD 20.5%.

## Data quality

```
{'USDINR': {'bars': 4909, 'spikes_removed': 4}, 'GOLD': {'dropped_nonpositive': 0, 'close_only_bars': 156, 'roll_gaps_removed': 52, 'roll_gap_sum_log': 0.3429, 'bars': 4762}, 'SILVER': {'dropped_nonpositive': 0, 'close_only_bars': 828, 'roll_gaps_removed': 45, 'roll_gap_sum_log': 0.1223, 'bars': 4761}, 'CRUDE': {'dropped_nonpositive': 2, 'close_only_bars': 0, 'roll_gaps_removed': 144, 'roll_gap_sum_log': 0.0299, 'bars': 4760}, 'NATGAS': {'dropped_nonpositive': 0, 'close_only_bars': 0, 'roll_gaps_removed': 190, 'roll_gap_sum_log': 3.9878, 'bars': 4763}}
```
