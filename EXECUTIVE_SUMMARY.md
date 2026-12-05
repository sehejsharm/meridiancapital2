# Executive Summary: Shubh Labh, E3 ETF Trend Rotation (NSE, Rs 50,000)

## 1. Strategy Overview & Edge
At each close, the strategy ranks NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES and
MON100 by 63-day return.
- **Buy:** at the next open, any ETF in the top 3 with a positive return and a
  close above its 200-day average.
- **Sell:** when it drops below rank 4 or loses eligibility.
- **Otherwise:** hold cash.

The edge is trend persistence across weakly correlated assets: large caps,
mid-large caps, banks, gold and US tech. The trend filter moves the account to
cash in sustained declines. It has three tunable parameters. It was chosen from
eight candidates using in-sample data only; the stock breakout, pullback and
momentum strategies failed or depended on luck.

## 2. Capital Allocation & Risk Rules
- **Risk per trade:** 1% of equity; size = min(risk ÷ stop distance, ⅓ of
  equity, cash). At most 3 positions.
- **Hard stop:** entry − 4 × ATR(20), held as a broker GTT.
- **Kill switches:** a 3% daily loss blocks the next day's entries; a 15%
  drawdown halts everything until a manual reset.
- **Order limits:** under 10 orders/s (set to 5) and 20 per day.
- **Controls:** after-market orders, a hash-chained audit log, daily 2FA token,
  static-IP check.

## 3. Validation Scorecard
Results include Rs 0 delivery brokerage, 0.1% STT on each side, exchange, SEBI,
stamp, GST and DP charges, plus 0.10% slippage per side.

| Metric | IS 2011–2020 | OOS 2020–2026 | Gate |
|---|---:|---:|---|
| Profit factor | 1.85 | **1.78** | > 1.30 ✔ |
| Trades | 151 | **122** | ≥ 60 ✔ |
| Max drawdown | 10.6% | **5.8%** | < 20% ✔ |
| Win rate | 35% | 38% | |
| CAGR (idle cash at 5%) | 3.2% (6.4%) | 2.8% (6.2%) | |
| NIFTYBEES buy & hold CAGR / DD | 6.9% / 36% | 15.4% / 16% | |

It passes ±20% parameter changes, 0.30% slippage per side, removal of any one
ETF, and a re-run on NSE bhavcopy prices (identical trades). Yearly walk-forward
gives PF 1.45 and DD 17%.

## 4. Key Risks & Failure Modes
- **Low return:** the edge is a high profit factor with low drawdown, not
  growth. It badly trails buy-and-hold in bull markets.
- **Concentrated edge:** OOS PF is 1.20 without the 3 best trades, and the
  bootstrap 5th percentile is 1.06. Sideways years (2015, 2018, 2022) lose
  money.
- **Costs:** Rs 20 per order brokerage cuts OOS PF to 1.20, so a
  zero-delivery-brokerage account is required.
- **Instruments:** MON100 can trade at a premium to NAV. Gold and international
  ETFs are taxed differently.
- **Operations:** late or partial Yahoo bars; broker adapters untested live;
  missed runs or an expired token mean missed trades.

## 5. Go-Live Checklist
- [ ] Tests pass and `research_loop.validate` reproduces this scorecard
- [ ] At least 1 month of paper trading matches the backtest's decisions
- [ ] Zero-brokerage account, API app, static IP registered, `verify_static_ip: true`
- [ ] Secrets in environment variables only; daily 2FA login scheduled
- [ ] Cron jobs: morning stops at 09:20 and the end-of-day run at 18:45 IST, with failure alerts
- [ ] First month at 0.5% risk; check every GTT stop daily
- [ ] Stop if live drawdown exceeds 15% or PF falls below 1.1 after 40 trades
