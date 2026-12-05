# Executive Summary: MCX Micro/Mini Algo (INR 50,000)

**Verdict: no strategy passed every gate.** Thirteen rule families were tested over six rounds. The best, K "dip swing", clears profit factor and drawdown out-of-sample but logged 54 trades against the 60 required. It ships as a **paper-trading candidate only**.

## Strategy Overview & Edge

K buys gold dips inside an uptrend: long only, daily bars, GOLDPETAL × 1–2 lots (GOLDGUINEA if it fits), three parameters.

- **Entry:** the close is the lowest of the last 10 closes and above the 200-day EMA. Buy at the next open.
- **Exit:** after a close above the prior 5-day closing high, after 15 days, or at a fixed exchange stop at 2 × ATR(20).
- **Edge:** mean reversion in a trending asset; K beat all 300 random-entry runs with identical exits, in both periods.

## Capital, Margin & Risk Rules

- Risk per trade is at most 2% of INR 50k, measured at the stop including slippage and charges.
- Margin is capped at 60% (INR 30k) with at least INR 20k MTM buffer. At most 2 lots and 2 positions.
- Positions exit or roll 2 business days before expiry.
- Kill switches: a 3% daily loss flattens for the day; a 15% drawdown or a manual KILL file flattens until reset. Orders stay below 10 per second.
- Silver, crude and natural gas lots risk 7–17% of capital at a 2 × ATR stop, so the sizer skips them.

## Validation Scorecard

Net of INR 20 per order brokerage, 0.01% CTT, 0.0021% exchange charge, the SEBI fee, 0.002% stamp duty, 18% GST and 0.05% slippage per side.

| Metric | IS 2010–2020 | OOS 2020–2026 | Gate |
|---|---:|---:|---|
| Profit factor | 1.96 | 1.92 | > 1.30 PASS |
| Trades | 70 | 54 | ≥ 60 **FAIL** |
| Max drawdown | 4.8% | 4.4% | < 20% PASS |
| Win rate | 72.9% | 66.7% | |
| Net P&L (INR) | 7,817 | 4,463 | |
| CAGR | 1.44% | 1.27% | |

Stress: OOS PF 1.74 at 0.10% slippage; 1.45 adding INR 30 brokerage.

## Key Risks & Failure Modes

- **Selection bias.** About 40 out-of-sample evaluations were made. The final selection rule picks a variant with OOS PF 1.19, so treat 1.92 as optimistic.
- **Small payoff.** About INR 660 a year; charges took 39% of gross profit.
- **Concentration.** 2025 produced 84% of the OOS profit; 3 of 7 years lost money.
- **Proxy data.** COMEX/NYMEX × USDINR prices; real MCX fills and spreads will differ.
- **Single asset.** If gold's uptrend breaks, the edge goes with it.

## Go-Live Checklist

1. **Paper.** Run `python main.py paper` for at least 3 months and check signals against real MCX prices. Continue until out-of-sample plus paper trades reach 60 with PF above 1.3.
2. **Static IP and 2FA.** Register a static IP with your broker and set `execution.expected_static_ip`. Complete the daily OAuth/TOTP login (tokens expire around 06:00 IST), and confirm order tagging and the broker kill switch.
3. **Live.** Use real MCX bars, test the broker adapter with 1 lot, then run `python main.py live --broker zerodha --confirm-live --config my_live.json`.
