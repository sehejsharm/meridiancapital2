# Round 8: intraday research (5-minute bars, flat by the session end)

In-sample 2010-01-04 -> 2020-02-28; out-of-sample 2020-03-02 -> 2026-12-04. Starting equity INR 50,000, compounding. Net of all MCX charges and 0.05%/side slippage (at least one tick). Data: OANDA 5-minute mid prices x USD/INR (x import duty for bullion), restricted to MCX hours.

## Protocol table (research risk 10%/trade, 60% margin cap, up to 4 positions)

Each family's parameters were chosen on the in-sample grid only (neighbourhood-median PF), then run once out of sample. The Gate column applies the original gates (PF > 1.30, trades >= 60, max DD < 20%).

| Strategy | Params (chosen IS) | Seg | Trades | Win% | PF | Net P&L (INR) | Max DD | CAGR | Gate |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| I1_orb_mcx_open | or_min=60, stop_frac=0.5, target_r=inf | IS | 373 | 5.6% | 0.43 | -49,516 | 99.1% | -37.38% |  |
| I1_orb_mcx_open | or_min=60, stop_frac=0.5, target_r=inf | OOS | 466 | 7.3% | 0.52 | -49,285 | 98.5% | -46.49% | fail |
| I2_orb_us_open | or_min=30, stop_frac=1.0, target_r=inf | IS | 453 | 25.2% | 0.59 | -49,516 | 99.0% | -36.59% |  |
| I2_orb_us_open | or_min=30, stop_frac=1.0, target_r=inf | OOS | 259 | 21.2% | 0.34 | -49,327 | 98.7% | -46.86% | fail |
| I3_prior_day_breakout | buf=0.1, stop_atr=1.0 | IS | 477 | 37.3% | 0.68 | -49,339 | 98.7% | -34.93% |  |
| I3_prior_day_breakout | buf=0.1, stop_atr=1.0 | OOS | 640 | 38.4% | 0.88 | -49,113 | 99.4% | -45.18% | fail |
| I4_intraday_momentum | t_dec_h=10.0, thr_atr=0.25, stop_atr=0.5 | IS | 356 | 33.4% | 0.67 | -49,446 | 99.3% | -35.80% |  |
| I4_intraday_momentum | t_dec_h=10.0, thr_atr=0.25, stop_atr=0.5 | OOS | 371 | 35.0% | 0.67 | -49,169 | 98.3% | -45.27% | fail |
| I5_vwap_fade | k_dev=1.0, stop_atr=0.25, start_h=1.0 | IS | 258 | 27.1% | 0.61 | -42,443 | 86.6% | -16.99% |  |
| I5_vwap_fade | k_dev=1.0, stop_atr=0.25, start_h=1.0 | OOS | 159 | 20.8% | 0.26 | -45,411 | 90.8% | -29.77% | fail |
| I6_session_drift | window=2, side=-1, stop_atr=0.5 | IS | 271 | 26.2% | 0.54 | -49,419 | 98.9% | -35.45% |  |
| I6_session_drift | window=2, side=-1, stop_atr=0.5 | OOS | 266 | 26.7% | 0.58 | -49,247 | 98.9% | -46.25% | fail |

| Family | IS Sharpe | OOS Sharpe | OOS CAGR | OOS by commodity (PF / trades) |
|---|---:|---:|---:|---|
| I1_orb_mcx_open | -3.13 | -2.14 | -46.5% | CRUDE 0.85 / 71; GOLD 0.40 / 303; NATGAS 0.42 / 25; SILVER 0.53 / 67 |
| I2_orb_us_open | -2.16 | -3.00 | -46.9% | CRUDE 0.34 / 29; GOLD 0.35 / 186; NATGAS 0.80 / 12; SILVER 0.24 / 32 |
| I3_prior_day_breakout | -1.50 | -1.30 | -45.2% | CRUDE 0.96 / 94; GOLD 0.80 / 372; NATGAS 0.98 / 75; SILVER 0.89 / 99 |
| I4_intraday_momentum | -1.65 | -1.91 | -45.3% | CRUDE 1.70 / 32; GOLD 0.57 / 283; NATGAS 0.84 / 7; SILVER 0.64 / 49 |
| I5_vwap_fade | -0.92 | -1.91 | -29.8% | CRUDE 0.08 / 8; GOLD 0.30 / 109; NATGAS 0.90 / 5; SILVER 0.20 / 37 |
| I6_session_drift | -1.83 | -2.08 | -46.2% | GOLD 0.59 / 265; SILVER 0.00 / 1 |

## Rules of the chosen settings

* **I1_orb_mcx_open** {'or_min': 60, 'stop_frac': 0.5, 'target_r': inf}: Range = high/low of the first 60 min after 09:00 IST (MCX open). Buy-stop at the range high, sell-stop at the range low (first touch wins, one trade a day). Stop 0.5 x range from the trigger; target none; flat 15 min before the MCX close.
* **I2_orb_us_open** {'or_min': 30, 'stop_frac': 1.0, 'target_r': inf}: Range = high/low of the first 30 min after 08:30 New York (18:00/19:00 IST). Buy-stop at the range high, sell-stop at the range low (first touch wins, one trade a day). Stop 1.0 x range from the trigger; target none; flat 15 min before the MCX close.
* **I3_prior_day_breakout** {'buf': 0.1, 'stop_atr': 1.0}: Buy-stop at the previous session high + 0.1 x ATR, sell-stop at the previous low - 0.1 x ATR (gap opens fill at the open). Stop 1.0 x ATR from the trigger; flat 15 min before the MCX close.
* **I4_intraday_momentum** {'t_dec_h': 10.0, 'thr_atr': 0.25, 'stop_atr': 0.5}: At 19:00 IST, if price has moved >= 0.25 x ATR from the 09:00 open, enter in that direction at the next bar's open. Stop 0.5 x ATR; flat 15 min before the MCX close.
* **I5_vwap_fade** {'k_dev': 1.0, 'stop_atr': 0.25, 'start_h': 1.0}: From 10:00 IST, the first bar closing >= 1.0 x ATR from the session VWAP is faded at the next open; target = that VWAP, stop 0.25 x ATR; flat 15 min before the MCX close.
* **I6_session_drift** {'window': 2, 'side': -1, 'stop_atr': 0.5}: Short over 08:30 New York to the square-off, market in and out, stop 0.5 x ATR.

## Pre-registered pick: none

## Why every family fails: gross edge per trade vs costs

Post-hoc diagnostic on the chosen settings, not used for selection. 'Gross edge' is the mean mid-price move per trade in the trade's direction, before any cost. At the brief's costs a round trip pays 10 bp of slippage plus about 1.7 bp of charges plus INR 40 brokerage (+GST). 'Tick' re-runs the same trades with slippage cut to one tick per side, at 2% risk per trade.

| Family | Candidate trades IS / OOS | IS gross bp/trade (sd) | OOS gross bp/trade (sd) | Break-even slippage (IS) | Tick: median charges+brokerage IS (bp) | Tick: IS PF / Sharpe | Tick: OOS PF / Sharpe / CAGR |
|---|---:|---:|---:|---:|---:|---:|---:|
| I1_orb_mcx_open | 9,062 / 6,859 | -0.2 (54) | +1.9 (89) | -0.009%/side | 8 | 0.45 / -2.79 | 0.64 / -1.59 / -35.5% |
| I2_orb_us_open | 10,073 / 6,773 | +3.5 (90) | +4.5 (127) | 0.009%/side | 14 | 0.59 / -1.91 | 0.62 / -2.62 / -35.1% |
| I3_prior_day_breakout | 8,161 / 5,559 | +4.5 (146) | +5.7 (213) | 0.014%/side | 21 | 0.46 / -3.19 | 0.59 / -3.13 / -28.5% |
| I4_intraday_momentum | 5,299 / 3,666 | +3.8 (108) | +7.9 (155) | 0.010%/side | 14 | 0.64 / -2.13 | 0.66 / -2.31 / -30.2% |
| I5_vwap_fade | 394 / 336 | +2.4 (90) | -11.0 (97) | 0.004%/side | 7 | 0.68 / -0.80 | 0.40 / -1.69 / -16.5% |
| I6_session_drift | 10,425 / 6,978 | +3.8 (116) | +2.3 (161) | 0.010%/side | 15 | 0.53 / -2.02 | 0.62 / -2.48 / -32.8% |

The protocol table counts only trades actually taken. At 10% risk per trade every family lost most of the account within its first few hundred trades; after that, one lot risked more than 10% of what was left, so the sizer skipped most candidate trades. Break-even slippage ignores brokerage and the one-tick minimum, so it flatters the strategies. Even the 'tick' runs lose money: on INR 50k each trade's notional is only about INR 20-80k, so the flat INR 20/order brokerage alone (INR 47 a round trip with GST) costs 6-20 bp, and more once losses shrink the account.

## Sharpe and the growth ceiling

* IS: Sharpe by family {'I1_orb_mcx_open': -3.13, 'I2_orb_us_open': -2.16, 'I3_prior_day_breakout': -1.5, 'I4_intraday_momentum': -1.65, 'I5_vwap_fade': -0.92, 'I6_session_drift': -1.83}; equal-weight blend -3.71 (average correlation 0.07). Kelly ceiling on growth ~0%/yr.
* OOS: Sharpe by family {'I1_orb_mcx_open': -2.14, 'I2_orb_us_open': -3.0, 'I3_prior_day_breakout': -1.3, 'I4_intraday_momentum': -1.91, 'I5_vwap_fade': -1.91, 'I6_session_drift': -2.08}; equal-weight blend -4.14 (average correlation 0.04). Kelly ceiling on growth ~0%/yr.

Best OOS CAGR of any family: I5_vwap_fade -29.8% with a 91% max drawdown. 75-100% a year needs a sustained Sharpe of roughly 1.1-1.3 or more at full-Kelly leverage.
