# Growth-mandate research (higher risk, margin-limited lots, compounding)

In-sample 2010-01-04 -> 2020-02-28; out-of-sample 2020-03-02 -> 2026-12-04. Starting equity INR 50,000, profits compound. Net of all MCX charges and 0.05%/side slippage.

## Protocol table (research risk 10%/trade, 60% margin cap, up to 4 positions)

Each family's parameters were chosen on the in-sample grid only, then run once out of sample. The Gate column still applies the original gates (PF > 1.30, trades >= 60, max DD < 20%).

| Strategy | Params (chosen IS) | Seg | Trades | Win% | PF | Net P&L (INR) | Max DD | CAGR | Gate |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| A_donchian_adx | n_entry=55, adx_min=25, stop_atr=3.0 | IS | 99 | 35.4% | 0.98 | -3,486 | 56.1% | -0.71% |  |
| A_donchian_adx | n_entry=55, adx_min=25, stop_atr=3.0 | OOS | 31 | 32.3% | 0.76 | -14,645 | 57.6% | -5.00% | fail |
| B_squeeze_breakout | length=15, bb_k=2.0, kc_k=1.25, stop_atr=3.0 | IS | 128 | 30.5% | 0.92 | -13,206 | 63.4% | -2.98% |  |
| B_squeeze_breakout | length=15, bb_k=2.0, kc_k=1.25, stop_atr=3.0 | OOS | 74 | 29.7% | 0.66 | -27,643 | 67.2% | -11.23% | fail |
| C_rsi_pullback | rsi_entry=20, stop_atr=3.0, max_hold=15 | IS | 285 | 65.6% | 1.07 | 33,185 | 75.9% | 5.14% |  |
| C_rsi_pullback | rsi_entry=20, stop_atr=3.0, max_hold=15 | OOS | 58 | 56.9% | 0.77 | -14,120 | 43.1% | -4.79% | fail |
| D_rsi_pullback_long | rsi_entry=20, stop_atr=3.0, max_hold=5 | IS | 136 | 55.9% | 1.24 | 35,188 | 35.7% | 5.39% |  |
| D_rsi_pullback_long | rsi_entry=20, stop_atr=3.0, max_hold=5 | OOS | 76 | 59.2% | 1.63 | 38,389 | 18.6% | 8.80% | PASS |
| E_bollinger_dip_long | length=10, bb_k=1.5, stop_atr=3.0, max_hold=10 | IS | 156 | 72.4% | 1.31 | 55,529 | 32.7% | 7.64% |  |
| E_bollinger_dip_long | length=10, bb_k=1.5, stop_atr=3.0, max_hold=10 | OOS | 88 | 68.2% | 1.20 | 15,669 | 29.0% | 4.12% | fail |
| F_bollinger_dip_long_v2 | length=10, bb_k=1.5, stop_atr=3.0, max_hold=20 | IS | 154 | 73.4% | 1.30 | 51,688 | 32.6% | 7.24% |  |
| F_bollinger_dip_long_v2 | length=10, bb_k=1.5, stop_atr=3.0, max_hold=20 | OOS | 89 | 69.7% | 1.27 | 19,806 | 29.4% | 5.06% | fail |
| G_ibs_reversion_long | ibs_entry=0.1, stop_atr=3.0, max_hold=5 | IS | 342 | 62.6% | 1.14 | 117,134 | 53.6% | 12.63% |  |
| G_ibs_reversion_long | ibs_entry=0.1, stop_atr=3.0, max_hold=5 | OOS | 139 | 61.2% | 1.15 | 18,083 | 35.1% | 4.67% | fail |
| H_dip_union_long | length=20, bb_k=2.0, rsi_entry=20, stop_atr=3.0 | IS | 135 | 64.4% | 1.33 | 47,388 | 37.2% | 6.79% |  |
| H_dip_union_long | length=20, bb_k=2.0, rsi_entry=20, stop_atr=3.0 | OOS | 61 | 57.4% | 0.95 | -2,679 | 37.8% | -0.81% | fail |
| J_nday_low_long | n_low=10, stop_atr=3.0, max_hold=5 | IS | 229 | 65.1% | 1.16 | 56,708 | 45.4% | 7.76% |  |
| J_nday_low_long | n_low=10, stop_atr=3.0, max_hold=5 | OOS | 140 | 64.3% | 1.62 | 54,170 | 24.5% | 11.47% | fail |
| K_dip_swing_long | n_low=10, n_exit=3, stop_atr=3.0 | IS | 200 | 69.5% | 1.26 | 63,646 | 37.9% | 8.43% |  |
| K_dip_swing_long | n_low=10, n_exit=3, stop_atr=3.0 | OOS | 132 | 70.5% | 1.51 | 47,762 | 26.4% | 10.43% | fail |
| L_deep_dip_swing_long | n_low=15, bb_k=2.0, n_exit=3, stop_atr=3.0 | IS | 148 | 66.2% | 1.17 | 24,801 | 43.9% | 4.05% |  |
| L_deep_dip_swing_long | n_low=15, bb_k=2.0, n_exit=3, stop_atr=3.0 | OOS | 86 | 68.6% | 1.72 | 41,293 | 19.6% | 9.32% | PASS |
| M_dip_swing_ls | n_low=5, n_exit=3, stop_atr=2.0 | IS | 792 | 64.1% | 1.03 | 58,949 | 88.3% | 7.98% |  |
| M_dip_swing_ls | n_low=5, n_exit=3, stop_atr=2.0 | OOS | 291 | 61.9% | 0.90 | -29,843 | 79.3% | -12.58% | fail |

Pre-registered pick (highest IS CAGR with IS PF >= 1.30 and enough IS trades): **E_bollinger_dip_long**.

## Risk frontier: E_bollinger_dip_long {'length': 10, 'bb_k': 1.5, 'stop_atr': 3.0, 'max_hold': 10} (pre-registered pick)

Cells are CAGR / max drawdown. 'ruin' = equity went to zero.

| Margin cap | Seg | risk 5% | risk 10% | risk 15% | risk 20% | risk 30% | risk 50% | risk 100% |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 60% | IS | 6.2% / 12% | 7.6% / 33% | 12.2% / 50% | 15.3% / 61% | 9.5% / 70% | 8.1% / 77% | -1.0% / 89% |
| 60% | OOS | 1.5% / 11% | 4.1% / 29% | 8.8% / 39% | 13.1% / 50% | 12.3% / 70% | 1.8% / 89% | -3.8% / 94% |
| 90% | IS | 6.2% / 12% | 7.1% / 38% | 13.0% / 46% | 15.0% / 62% | 14.2% / 80% | 9.5% / 82% | -8.9% / 99% |
| 90% | OOS | 1.5% / 11% | 4.1% / 29% | 9.0% / 39% | 12.4% / 49% | 11.1% / 77% | -1.8% / 95% | -40.3% / 100% |
| 100% | IS | 6.2% / 12% | 6.3% / 41% | 12.7% / 48% | 13.5% / 59% | 17.0% / 83% | 11.1% / 85% | ruin / 100% |
| 100% | OOS | 1.5% / 11% | 4.1% / 29% | 9.0% / 39% | 13.9% / 52% | 11.3% / 70% | -6.1% / 97% | ruin / 100% |

## Risk frontier: K_dip_swing_long {'n_low': 10, 'n_exit': 3, 'stop_atr': 3.0} (chosen after seeing OOS results - optimistic)

Cells are CAGR / max drawdown. 'ruin' = equity went to zero.

| Margin cap | Seg | risk 5% | risk 10% | risk 15% | risk 20% | risk 30% | risk 50% | risk 100% |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 60% | IS | 5.0% / 16% | 8.4% / 38% | 11.3% / 52% | 12.0% / 69% | 13.6% / 76% | 11.5% / 76% | 9.6% / 78% |
| 60% | OOS | 3.4% / 12% | 10.4% / 26% | 19.4% / 37% | 21.0% / 46% | 19.1% / 66% | 16.7% / 76% | 17.4% / 79% |
| 90% | IS | 5.0% / 16% | 8.3% / 39% | 13.3% / 59% | 15.8% / 69% | 18.1% / 82% | 16.9% / 88% | -9.5% / 99% |
| 90% | OOS | 3.4% / 12% | 11.9% / 27% | 21.6% / 35% | 25.3% / 49% | 29.7% / 69% | 5.0% / 93% | -20.7% / 99% |
| 100% | IS | 5.0% / 16% | 8.3% / 41% | 13.4% / 59% | 14.6% / 71% | 14.7% / 86% | 11.9% / 94% | ruin / 100% |
| 100% | OOS | 3.4% / 12% | 11.9% / 27% | 21.6% / 35% | 31.3% / 46% | 28.8% / 68% | 5.8% / 93% | ruin / 100% |

## Risk frontier: J_nday_low_long {'n_low': 10, 'stop_atr': 3.0, 'max_hold': 5} (chosen after seeing OOS results - optimistic)

Cells are CAGR / max drawdown. 'ruin' = equity went to zero.

| Margin cap | Seg | risk 5% | risk 10% | risk 15% | risk 20% | risk 30% | risk 50% | risk 100% |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 60% | IS | 3.6% / 22% | 7.8% / 45% | 12.5% / 53% | 16.3% / 58% | 19.9% / 67% | 14.5% / 69% | 10.4% / 81% |
| 60% | OOS | 2.8% / 10% | 11.5% / 25% | 16.5% / 26% | 20.7% / 39% | 7.0% / 64% | 10.2% / 74% | 8.1% / 73% |
| 90% | IS | 3.6% / 22% | 6.5% / 52% | 8.5% / 66% | 12.5% / 73% | 20.1% / 78% | 22.6% / 84% | -10.1% / 100% |
| 90% | OOS | 2.8% / 10% | 11.0% / 24% | 15.0% / 27% | 20.7% / 37% | 20.5% / 62% | -8.7% / 91% | -15.7% / 99% |
| 100% | IS | 3.6% / 22% | 6.9% / 50% | 7.9% / 69% | 10.9% / 75% | 17.6% / 81% | 19.9% / 87% | ruin / 100% |
| 100% | OOS | 2.8% / 10% | 11.0% / 24% | 15.0% / 27% | 21.1% / 43% | 22.4% / 64% | -8.0% / 90% | -57.6% / 100% |

## What leverage cannot do

* Highest OOS CAGR in any frontier cell: **31.3% with a 46% max drawdown** (K_dip_swing_long, risk 20%, margin 100%). This is the best of many cells picked with hindsight, so it overstates what to expect.
* IS Sharpe: single strategies {'D_rsi_pullback_long': 0.39, 'E_bollinger_dip_long': 0.46, 'G_ibs_reversion_long': 0.58, 'J_nday_low_long': 0.47, 'K_dip_swing_long': 0.48, 'L_deep_dip_swing_long': 0.31}; equal-weight blend 0.56 (average correlation 0.63). Kelly ceiling on growth ~16%/yr.
* OOS Sharpe: single strategies {'D_rsi_pullback_long': 0.59, 'E_bollinger_dip_long': 0.31, 'G_ibs_reversion_long': 0.35, 'J_nday_low_long': 0.67, 'K_dip_swing_long': 0.6, 'L_deep_dip_swing_long': 0.62}; equal-weight blend 0.65 (average correlation 0.58). Kelly ceiling on growth ~21%/yr.
* Growth rises with risk only up to roughly 15-30% risk per trade; beyond that drawdowns of 60-100% compound into lower growth or ruin.
* A 75-100% annual return needs a Sharpe of roughly 1.1-1.3 or more sustained, about twice what any daily-bar family here shows. More risk or margin cannot substitute for that edge.
