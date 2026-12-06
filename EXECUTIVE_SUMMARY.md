# Executive Summary: MCX Micro/Mini Algo (INR 50,000)

**Verdict: nothing tested here reaches 75–100% a year.** The best realistic setting, the daily growth profile, made 21.6% a year out-of-sample with a 35% drawdown (13.3% in-sample, 59% drawdown). More risk does not help: growth peaks at 15–30% risk per trade. Intraday, trend-following and seasonal strategies were also tested; none reached 75% a year within a 40% drawdown, even with hindsight leverage.

## Strategy Overview & Edge

K "dip swing" buys short-term dips in uptrending commodities. Long only, daily bars.

- **Entry:** the close is the lowest of the last 10 closes and above the 200-day EMA. Buy at the next open.
- **Exit:** after a close above the prior 3-day closing high, after 15 days, or at an exchange stop 3 × ATR(20) away.
- **Edge:** mean reversion inside trends. Its Sharpe of 0.5–0.6 caps compounded growth near 15–25% a year at any leverage.

## Capital, Margin & Risk Rules

| | Conservative (original brief) | Growth (`--profile growth`) |
|---|---|---|
| Risk per trade | 2% of INR 50k | 15% of current equity |
| Margin cap | 60% | 90% |
| Lots / positions | 2 / 2 | margin-limited / 4 |
| Commodities | gold only | gold, silver, crude, gas |
| Kill switch | −3% day, −15% drawdown | −25% day, −60% drawdown |

Both profiles exit or roll 2 business days before expiry and keep orders below 10 per second.

## Validation Scorecard

Net of brokerage, CTT, exchange charge, SEBI fee, stamp duty, GST and 0.05% slippage per side. IS = 2010–2020, OOS = 2020–2026.

| | Conservative IS | Conservative OOS | Growth IS | Growth OOS |
|---|---:|---:|---:|---:|
| CAGR | 1.4% | 1.3% | 13.3% | 21.6% |
| Max drawdown | 4.8% | 4.4% | 59% | 35% |
| Profit factor | 1.96 | 1.92 | 1.16 | 1.58 |
| Trades | 70 | 54 | 208 | 171 |

Over 2010–2026 the growth profile compounds at 19.9% a year (INR 50k → about INR 10.8 lakh), with a 59% drawdown.

Intraday (round 8, 5-minute data 2010–2026, same split): six families had OOS PF of 0.26–0.88. Before costs they made a few basis points per trade; a round trip costs 10 bp of slippage plus 6–20 bp of brokerage at this account size.

## Key Risks & Failure Modes

- **Hindsight.** The growth candidate was picked after seeing out-of-sample results; the pre-registered pick made 4.1%. Expect less than 21.6%.
- **Drawdowns.** At 15% risk, one stop-out costs 15% of equity, and four losers in a row halve the account.
- **Concentration.** 2025 produced half the growth profile's OOS profit.
- **Thin buffer.** At 90% margin, a gap can trigger broker margin calls before stops fill.
- **Proxy data.** Prices are COMEX/NYMEX (daily) or OANDA (intraday) × USDINR; real MCX fills and spreads will differ.

## Go-Live Checklist

1. **Paper.** Run `python main.py --profile growth paper` for 3+ months; check every signal and fill against real MCX prices.
2. **Static IP and 2FA.** Register a static IP with your broker and set `execution.expected_static_ip`. Complete the daily OAuth/TOTP login, and confirm order tagging and the broker kill switch.
3. **Live.** Switch to real MCX bars and start at lower risk (5–10%). Then run `python main.py --profile growth live --broker zerodha --confirm-live --config my_live.json`.
