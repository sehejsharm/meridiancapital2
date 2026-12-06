# TQQQ 30% volatility target: trading rules

These are the exact rules that were backtested:

- 2010–2022: 28% a year, worst drawdown −36%.
- 2023–2025: 52% a year.
- Jan–Nov 2026, never seen when the rules were chosen: +13.6%.

All figures are in INR, after 0.15% trading costs per side, and before Indian tax and remittance costs.

## What you hold

- **TQQQ:** ProShares UltraPro QQQ, 3× the Nasdaq-100 daily return.
- **BIL:** SPDR 1–3 Month T-Bill ETF. It holds the rest of the money and earns the US T-bill rate.
- If your broker charges a fee per order, keep the rest in cash instead of BIL. That saves one order each time you trade.

## The rule: once a week

1. **When:** after the US close on **Friday** (Saturday morning IST). If Friday is a US market holiday, use the last trading day of that week.
2. **Volatility:** take TQQQ's last **20 daily returns** (close to close, Friday's return included).
   - Compute their standard deviation (sample, STDEV.S).
   - Multiply by √252 ≈ 15.87.
   - This is the annualised volatility, `vol`.
3. **Target weight:** `w = min(1, 0.30 / vol)`.
   - Example: vol 60% gives w = 50%.
   - Example: vol 25% gives w = 100%; the cap is 100%.
   - There is no leverage beyond TQQQ itself, and the strategy never goes short.
4. **Compare** `w` with your current TQQQ share of the account: TQQQ value divided by (TQQQ + BIL + cash).
   - **Gap of 5 percentage points or less:** do nothing this week.
   - **Gap of more than 5 points:** trade back to exactly `w`.
5. **Execute at the US close on Monday**, the next trading day. That is about 2:30 am IST from November to March, and 1:30 am IST from March to November.
   - Use a market-on-close order if your platform has one. Otherwise place a market order in the last 15–30 minutes.
   - Buy or sell TQQQ, and do the opposite trade in BIL.
6. **Nothing else:** no stop-loss, no profit target, no overrides. The volatility scaling is the risk control: when TQQQ swings hard, the rule cuts the position automatically.

Rough trade frequency: about 24 rebalances a year with the 5-point band. Without the band it is about 46. The band was checked on all three periods and cost nothing in return:

| Period | No band | 5-point band |
|---|---|---|
| 2010–22 | 28.7% | 28.8% |
| 2023–25 | 52.7% | 55.2% |
| 2026 | 13.1% | 13.7% |

## This week (signal from Friday 4 Dec 2026)

- TQQQ's 20-day volatility is **122.5%**. The last month had −18.9%, −15.9% and +19.2% days.
- Target weight is **24.5% TQQQ, 75.5% BIL**.
- Starting from Rs 50,000 (about $540 at 92.96 INR/USD), buy about **$132 of TQQQ (≈2.7 shares)** and **about $405 of BIL** at Monday's close.

To get each week's signal, run:

```bash
PYTHONPATH=. python -m research_loop.tqqq_signal --equity-usd <account $> --tqqq-pct <current TQQQ share, e.g. 0.245>
```

## Year by year (INR, as backtested)

| Year | Return | Year | Return |
|---|---|---|---|
| 2010 (from Mar) | 18% | 2019 | 55% |
| 2011 | 19% | 2020 | 44% |
| 2012 | 41% | 2021 | 40% |
| 2013 | 113% | 2022 | **−30%** |
| 2014 | 30% | 2023 | 90% |
| 2015 | 4% | 2024 | 45% |
| 2016 | −2% | 2025 | 26% |
| 2017 | 89% | 2026 (to 30 Nov) | 14% |
| 2018 | 2% | | |

The worst peak-to-trough fall was **−36%**, with the low in December 2022. The worst single week was **−18%**. Expect flat years and one bad year in every five to ten.

## Practical requirements and costs the backtest leaves out

- **Platform:**
  - An LRS-funded US brokerage account.
  - It must allow **leveraged ETFs** (some ask for a risk acknowledgement) and **fractional shares**.
  - At about $50 a share, one whole TQQQ share is about 9% of a $540 account. Whole shares are too coarse.
- **Fees:**
  - A per-order fee hurts badly at this account size. At $1 per order with BIL, 2010–22 return drops from 29% to 24% a year.
  - Use a zero-commission platform, or keep the remainder in cash.
- **Getting money in and out:**
  - Remittance fees and the forex markup on Rs 50k can cost 1–2% for the round trip.
  - TCS does not apply below Rs 10 lakh a year under LRS.
- **Tax:**
  - Gains on US ETFs held under 24 months are taxed at your slab rate. Weekly rebalancing realises gains often.
  - Report the holdings in Schedule FA of your income-tax return.
  - The US withholds 25% on dividends (TQQQ pays very little).
  - Ask a CA for your case.
- **Leveraged-ETF risk:**
  - TQQQ resets its 3× exposure daily. A one-day Nasdaq-100 fall of 33% or more would wipe it out.
  - The volatility rule lowers your share in TQQQ but cannot prevent that.

## What this will not do

It does not make 50% a year reliably. The long-run backtest is about 28% a year, and 2026 made 14%. Treat 25–30% a year with 30–35% drawdowns as the realistic expectation, and only fund it with money you can leave alone through a year like 2022.
