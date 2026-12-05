# Strategy comparison (after Indian delivery charges and 0.10% slippage per side)

Rs 50,000 start in each window, max 3 positions, 1% risk per trade, hard stop on every trade.

| Strategy | Params (IS-selected) | Period | Trades | PF | Win % | Max DD | CAGR | Net P&L (Rs) | Verdict |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| A_trend_breakout | breakout=100, stop_atr=2, trail_atr=4, regime_ma=100 | IS | 173 | 1.02 | 32% | 19.0% | 0.2% | 1,202 |  |
| A_trend_breakout | breakout=100, stop_atr=2, trail_atr=4, regime_ma=100 | OOS | 137 | 1.12 | 26% | 26.7% | 2.0% | 6,584 | FAIL |
| B_rsi2_pullback | none met IS rule (median IS PF 0.595) | IS | - | - | - | - | - | - | FAIL |
| C_momentum_rotation | lookback=126, rebal_days=10, keep_rank=10, stop_atr=3 | IS | 113 | 1.55 | 43% | 10.9% | 2.9% | 16,046 |  |
| C_momentum_rotation | lookback=126, rebal_days=10, keep_rank=10, stop_atr=3 | OOS | 92 | 1.68 | 42% | 11.0% | 4.2% | 15,022 | PASS |
| C2_riskadj_momentum | lookback=63, rebal_days=10, keep_rank=10, stop_atr=3 | IS | 172 | 1.33 | 47% | 18.6% | 2.7% | 14,661 |  |
| C2_riskadj_momentum | lookback=63, rebal_days=10, keep_rank=10, stop_atr=3 | OOS | 140 | 1.42 | 46% | 18.4% | 4.2% | 14,859 | PASS |
| D_momentum_pullback | leader_rank=5, rsi_entry=20, stop_atr=2, max_hold=15 | IS | 296 | 0.98 | 61% | 10.6% | -0.2% | -976 |  |
| D_momentum_pullback | leader_rank=5, rsi_entry=20, stop_atr=2, max_hold=15 | OOS | 223 | 0.95 | 60% | 15.3% | -0.5% | -1,625 | FAIL |
| E_etf_dual_momentum | lookback=63, rebal_days=10, top_k=2, stop_atr=2 | IS | 109 | 1.48 | 39% | 11.1% | 3.2% | 17,450 |  |
| E_etf_dual_momentum | lookback=63, rebal_days=10, top_k=2, stop_atr=2 | OOS | 85 | 1.51 | 38% | 17.7% | 3.1% | 10,719 | PASS |
| C3_daily_momentum | lookback=252, keep_rank=15, stop_atr=4 | IS | 217 | 1.14 | 34% | 12.2% | 0.7% | 3,538 |  |
| C3_daily_momentum | lookback=252, keep_rank=15, stop_atr=4 | OOS | 94 | 1.68 | 39% | 17.0% | 2.8% | 9,435 | FAIL |
| E3_etf_trend_rotation | lookback=63, top_k=3, stop_atr=4 | IS | 151 | 1.85 | 35% | 10.6% | 3.2% | 17,898 |  |
| E3_etf_trend_rotation | lookback=63, top_k=3, stop_atr=4 | OOS | 122 | 1.78 | 38% | 5.8% | 2.8% | 9,464 | PASS |

## Grid robustness

| Strategy | Combos | Median IS PF | Median OOS PF | Share passing IS | Median OOS PF of IS-passers | IS nbhd PF |
|---|---:|---:|---:|---:|---:|---:|
| A_trend_breakout | 54 | 0.822 | 0.993 | 0% | nan | 0.984 |
| B_rsi2_pullback | 54 | 0.595 | 0.673 | 0% | nan | - |
| C_momentum_rotation | 54 | 1.016 | 1.514 | 13% | 1.523 | 1.311 |
| C2_riskadj_momentum | 54 | 0.987 | 1.313 | 4% | 1.434 | 1.149 |
| D_momentum_pullback | 54 | 0.748 | 0.915 | 0% | nan | 0.935 |
| E_etf_dual_momentum | 36 | 1.583 | 1.683 | 3% | 1.507 | 1.642 |
| C3_daily_momentum | 27 | 0.971 | 1.392 | 0% | nan | 1.16 |
| E3_etf_trend_rotation | 36 | 1.484 | 1.635 | 64% | 1.781 | 1.79 |
