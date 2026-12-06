# F&O and index options study: can F&O reach 80–100% a year with PF above 1.3?

NSE F&O daily bhavcopies, Jan 2019 – 30 Nov 2026 · design 2019–2022, holdout 2023–2026 · costs, slippage and margin modelled · capital Rs 50,000

> **Answer: no.** 360 configurations were tested across index options (NIFTY, BANKNIFTY) and stock and index
> futures. On the 2023–2026 holdout **none** of the selected strategies made 80% a year with a profit factor above 1.3.
> The best options result, a BANKNIFTY weekly short strangle, made 29% a year at full margin
> with a -44% drawdown, and most of that edge came from weekly expiries that SEBI removed in November 2024
> (monthly-only since: PF 1.01). The best futures result, long-only stock-futures momentum, made
> 23% a year unlevered and 45% at 3× with a -53% drawdown.
> **Rs 50,000 cannot post margin for one naked option lot** (about Rs 2.0 lakh for NIFTY and
> Rs 2.3 lakh for BANKNIFTY today) or for one stock-futures contract.

## 1. What was tested and how

**Data.** Every NSE F&O daily bhavcopy from 1 Jan 2019 to 30 Nov 2026: index and stock futures,
and all NIFTY and BANKNIFTY option strikes and expiries. The data covers about 245 sessions a year with no missing days,
including across the July 2024 format change. Index closes for NIFTY, BANKNIFTY and India VIX come from the exchange series.
The data is daily only, so intraday option strategies (such as 9:20 straddles) could not be tested honestly and were not.

**Fills you could actually get.** Entries and exits use the NSE official closing price (the last-30-minute average)
in the continuous market. Nothing is filled in the pre-open, and no price is used before it exists.

- Options are entered only at strikes that traded that day.
- Signals for futures use day *t* closes and are traded at the day *t+1* close.

**Costs, all date-aware.**

- Brokerage: Rs 20 per order, plus 18% GST.
- STT on option sales: 0.05% (to Mar 2023), 0.0625% (to Sep 2024), 0.1% (from Oct 2024).
- STT on exercise: 0.125% of intrinsic value, charged on long ITM options at expiry.
- Exchange and SEBI fees, and stamp duty.
- Option slippage: max(Rs 0.25, 1%) of premium per leg per side for NIFTY, and max(Rs 0.50, 1.5%) for BANKNIFTY.
- Futures: STT 0.0125%/0.02% on sells, slippage 0.03% (index) or 0.05% (stocks) per side, and every monthly roll charged.

**Option structures.**

- One trade per expiry, entered *n* sessions before expiry.
- Strikes are set from the at-the-money straddle price on entry day (EM, the market's own expected move), so nothing is fitted after the fact.
- Positions are held to cash settlement, with an optional stop that is checked only at daily closes.
- Margin is 12% of spot notional for naked short legs, the wing width for condors and flies, and the premium paid for long options.
- Return on margin = P&L ÷ margin.

**Futures.**

- Continuous near-month contracts, rolled more than 4 days before expiry.
- The stock universe is every stock in F&O on each day, including later-delisted names (no survivorship bias).
- 56 stock-day "returns" below −38% were splits, bonuses or demergers (e.g. a 1:10 split shows as −90%). They were set to zero because NSE adjusts the contract and no holder lost that money.
- Futures returns are excess returns, because futures prices include carry. The collateral earns about 5.5% a year in liquid funds, and that is added to CAGR. Profit factor is on trading P&L only.

**Protocol.**

- Every configuration was scored on 2019–2022 only.
- Per family, the best design return with PF above 1.3 was picked (the best design return if none passed).
- Each pick was then run once on 2023–2026, with no re-tuning afterwards.

Grid sizes:

- Options: 306 configurations, of which 125 had design PF above 1.3 and 70 also showed 80%+ a year in design.
- Futures: 54 configurations, of which 3 passed the PF gate in design and 0 reached 80%.

## 2. Results: design looks great, holdout does not

![](charts/design_vs_holdout.png)

### Index options (return on margin, full margin use, not compounded)

| Strategy | Design PF>1.3 | Design ret/yr | Design PF | Holdout ret/yr | Holdout PF | PF, 2× slippage | Trades/yr | Worst trade |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| NIFTY iron condor | yes | 91% | 1.45 | 16% | 1.05 | 1.01 | 51 | -94% |
| NIFTY iron fly | no | 42% | 1.22 | -177% | 0.70 | 0.67 | 26 | -59% |
| NIFTY long straddle/strangle | no | -219% | 0.75 | 232% | 1.12 | 1.08 | 26 | -100% |
| NIFTY short straddle | no | 30% | 1.17 | 28% | 1.27 | 1.22 | 52 | -19% |
| NIFTY short strangle | yes | 41% | 1.62 | -1% | 1.01 | 1.00 | 26 | -20% |
| BANKNIFTY iron condor | yes | 252% | 1.82 | -45% | 0.94 | 0.90 | 31 | -85% |
| BANKNIFTY iron fly | yes | 113% | 1.31 | 25% | 1.06 | 0.99 | 31 | -60% |
| BANKNIFTY long straddle/strangle | no | 62% | 1.13 | 185% | 1.19 | 1.14 | 19 | -96% |
| BANKNIFTY short straddle | yes | 96% | 1.49 | 4% | 1.01 | 0.97 | 31 | -47% |
| BANKNIFTY short strangle | yes | 126% | 1.78 | 33% | 1.42 | 1.39 | 30 | -22% |

Selected parameters:

- **NIFTY | iron condor**: n=3 sessions before expiry, strikes ±1.5×EM, wings 1.0×EM, stop 2.0
- **NIFTY | iron fly**: n=5 sessions before expiry, strikes ±0.0×EM, wings 2.0×EM, stop 2.0
- **NIFTY | long straddle/strangle**: n=5 sessions before expiry, strikes ±0.0×EM, wings 0.0×EM, stop None
- **NIFTY | short straddle**: n=2 sessions before expiry, strikes ±0.0×EM, wings 0.0×EM, stop None
- **NIFTY | short strangle**: n=5 sessions before expiry, strikes ±1.0×EM, wings 0.0×EM, stop None
- **BANKNIFTY | iron condor**: n=2 sessions before expiry, strikes ±1.0×EM, wings 1.0×EM, stop None
- **BANKNIFTY | iron fly**: n=2 sessions before expiry, strikes ±0.0×EM, wings 2.0×EM, stop 1.0
- **BANKNIFTY | long straddle/strangle**: n=5 sessions before expiry, strikes ±0.0×EM, wings 0.0×EM, stop None
- **BANKNIFTY | short straddle**: n=2 sessions before expiry, strikes ±0.0×EM, wings 0.0×EM, stop 1.0
- **BANKNIFTY | short strangle**: n=3 sessions before expiry, strikes ±0.5×EM, wings 0.0×EM, stop 1.0

Things to note in this table:

- **Iron condors and iron flies looked best in design and failed worst on holdout.**
    - The BANKNIFTY condor showed 252% a year on margin in 2019–22.
    - On holdout it lost 45% a year (PF 0.94).
    - Narrow wings make a high "return on margin" when it works, but one bad week wipes out months, and four legs of slippage eat the edge.
- **Buying options loses.** The long-straddle holdout "returns" are on premium and come from a few large weeks. Compounded, both long picks go to near zero in every holdout year.
- **Short premium works only on BANKNIFTY weekly.**
    - The BANKNIFTY short strangle is the one pick that passed design and held PF above 1.3 on holdout (1.42, and 1.39 with double slippage).
    - The NIFTY short straddle held PF 1.27, but it did not pass the design gate.

### Stock and index futures (CAGR including 5.5% on collateral)

| Strategy | Design PF>1.3 | Design CAGR | Design PF (wk) | Holdout CAGR 1× | Holdout PF (wk) | Holdout max DD 1× | Holdout CAGR 3× | Max DD 3× |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| BANKNIFTY futures buy-and-hold | no | 13.7% | 1.17 | 7.8% | 1.08 | -18% | 5% | -48% |
| BANKNIFTY futures trend long-only | yes | 14.1% | 1.30 | 0.9% | 0.80 | -16% | -11% | -55% |
| BANKNIFTY futures trend long-short | no | 9.5% | 1.12 | -7.8% | 0.73 | -35% | -35% | -85% |
| NIFTY futures buy-and-hold | no | 15.6% | 1.24 | 7.7% | 1.08 | -18% | 7% | -60% |
| NIFTY futures trend long-only | yes | 17.1% | 1.51 | 9.3% | 1.25 | -12% | 14% | -35% |
| NIFTY futures trend long-short | no | 16.0% | 1.26 | 8.8% | 1.11 | -15% | 10% | -43% |
| stock momentum long-only | no | 16.1% | 1.23 | 23.2% | 1.37 | -20% | 45% | -53% |
| stock momentum long-short | no | -1.4% | 0.82 | 2.8% | 0.90 | -13% | -5% | -46% |
| stock reversal | no | 15.7% | 1.25 | 5.2% | 1.02 | -19% | -1% | -56% |

**Index-futures trend following** (NIFTY, BANKNIFTY): PF 0.7–1.25 on holdout. It is no better than buy-and-hold, and the
BANKNIFTY versions lost money. **Stock-futures long-short momentum and short-term reversal** both failed on holdout.
**Long-only stock-futures momentum** (top 20 by 120-day return, rebalanced weekly) did well on holdout. It returned
23.2% a year at 1× with weekly PF 1.37. It did *not* pass the design gate
(design PF 1.23), and 2023–24 was a strong period for Indian mid-caps, so treat it as a leveraged momentum bet on
the market, not a separate edge. Holdout by year: 2023 45%, 2024 35%, 2025 6%, 2026 8%.

![](charts/pf_design_holdout.png)

## 3. The one survivor, examined: BANKNIFTY weekly short strangle

**Rules.** Three sessions before expiry, at the close:

- Sell one BANKNIFTY call and one put about 0.5× the ATM straddle price away from spot.
- Exit at a daily close if the loss reaches 1× the credit received; otherwise hold to expiry.

![](charts/banknifty_strangle.png)

| Period | Trades | Profit factor | Return on margin / yr |
|:---|---:|---:|---:|
| Holdout with weekly expiries (Jan 2023 – Nov 2024) | 93 | 1.64 | 68% |
| Holdout monthly-only (Dec 2024 – Nov 2026) | 25 | 1.01 | 0% |

The edge was the weekly expiry. Since SEBI cut each exchange to one weekly index expiry in November 2024, BANKNIFTY trades
monthly only. That gives about 12 trades a year instead of 50, and those trades have PF 1.01: effectively no edge after costs.

**Sizing.** How much of equity is posted as margin, holdout 2023–2026, compounded:

| Equity used as margin | CAGR | Max drawdown |
|:---|---:|---:|
| 25% | 8% | -13% |
| 50% | 16% | -24% |
| 75% | 23% | -35% |
| 100% | 29% | -44% |

Even using 100% of equity as margin, the compounded holdout return is 29% a year with a -44% drawdown.
Reaching 80% would need more lots than the margin allows, and the broker will not permit that.

**Worst holdout trades:**

| Entry | Expiry | Exit | Return on margin | Index move |
|:---|---:|---:|---:|---:|
| 2026-11-18 | 2026-11-23 | stop | -21.8% | 0.9% |
| 2023-12-01 | 2023-12-06 | stop | -19.6% | 4.5% |
| 2024-01-12 | 2024-01-17 | expiry | -18.2% | -3.4% |
| 2026-05-21 | 2026-05-26 | stop | -15.0% | 3.1% |
| 2024-06-13 | 2024-06-19 | expiry | -13.8% | 3.1% |

**Stress events** (sum of return on margin over the window, all option picks):

| Strategy | COVID crash (Mar 2020) | Election result (4 Jun 2024) | Tariff shock (Apr 2025) |
|:---|---:|---:|---:|
| NIFTY | iron condor | 14% | 5% | -82% |
| NIFTY | iron fly | -15% | 26% | -57% |
| NIFTY | long straddle/strangle | 99% | -63% | 170% |
| NIFTY | short straddle | -24% | -20% | 17% |
| NIFTY | short strangle | 43% | 9% | -16% |
| BANKNIFTY | iron condor | 63% | -2% | 0% |
| BANKNIFTY | iron fly | 43% | -52% | 0% |
| BANKNIFTY | long straddle/strangle | 202% | -74% | 0% |
| BANKNIFTY | short straddle | -51% | -47% | 0% |
| BANKNIFTY | short strangle | -56% | 28% | 0% |

These figures understate tail risk. Stops are checked only at daily closes, and a short strangle can be hurt far more intraday
(4 June 2024, election results) than at the close. The March 2020 COVID weeks show the scale of loss naked short options
take in a crash: -56% of margin for this strategy, even with the stop.

## 4. Leverage cannot close the gap

![](charts/leverage_frontier.png)

**Stock futures momentum, holdout 2023–2026**, at different gross leverage:

| Gross leverage | CAGR | Max drawdown | Weekly PF |
|:---|---:|---:|---:|
| 1× | 23% | -20% | 1.37 |
| 2× | 37% | -38% | 1.36 |
| 3× | 45% | -53% | 1.34 |
| 4× | 46% | -66% | 1.33 |
| 5× | 37% | -80% | 1.31 |

More leverage raises drawdown faster than return. At 5× the return *falls* because of volatility drag, and stock-futures margins
(about 20–25%) cap leverage near 4–5× anyway. None of the families reaches 80% a year at any leverage without a drawdown that
would wipe out most of the account.

## 5. What Rs 50,000 can actually trade

Contract sizes on 30 Nov 2026:

- **NIFTY:** lot 65 × 26,151 ≈ Rs 17.0 lakh notional. A naked short margin is about Rs 2.0 lakh per lot.
- **BANKNIFTY:** lot 30 × 64,787 ≈ Rs 19.4 lakh notional. A naked short margin is about Rs 2.3 lakh.
- **Stock futures:** median contract Rs 6.5 lakh (smallest Rs 2.8 lakh, across 218 stocks). A 20-stock momentum book at 1× needs about Rs 1.3 crore.

**Integer-lot simulation**, Rs 50,000 start, 80% of equity as margin, 2019–2026:

| Strategy | Margin per lot (latest) | Trades taken | Trades skipped (unaffordable) | Ending equity |
|:---|---:|---:|---:|---:|
| NIFTY | iron condor | Rs 22,750 | 308 | 90 | Rs 23,395 |
| NIFTY | iron fly | Rs 65,000 | 20 | 183 | Rs 16,161 |
| NIFTY | short straddle | Rs 199,012 | 0 | 407 | Rs 50,000 |
| NIFTY | short strangle | Rs 195,348 | 0 | 204 | Rs 50,000 |
| BANKNIFTY | iron condor | Rs 24,000 | 257 | 69 | Rs 6,178 |
| BANKNIFTY | iron fly | Rs 48,000 | 37 | 289 | Rs 11,494 |
| BANKNIFTY | short straddle | Rs 227,027 | 0 | 331 | Rs 50,000 |
| BANKNIFTY | short strangle | Rs 223,339 | 0 | 322 | Rs 50,000 |

With Rs 50,000 the short strangle and straddle can never be traded, because one lot needs more margin than the account holds.
The structures that are affordable (narrow condors and flies, at about Rs 6,000–25,000 per lot) are the ones that lost money.

## 6. Conclusions

1. **The target is not reachable on this evidence.** No index-option or futures strategy tested makes 80–100% a year with PF
   above 1.3 out of sample, at any leverage a broker would allow. Results that looked like that in 2019–2022 (condors at 90–250%
   a year on margin) failed on 2023–2026. Those results came from tuning, not from an edge.
2. **The one real edge has mostly been removed.** BANKNIFTY weekly premium selling had PF 1.64 in 2023–24 on holdout. SEBI's
   November 2024 rules ended BANKNIFTY weekly expiries, and the monthly version has no edge left.
3. **Realistic expectation.** Disciplined option selling or momentum in F&O has made roughly 15–30% a year here. That came with 25–45%
   drawdowns and needs Rs 2.5–5 lakh or more. 80–100% a year with PF above 1.3 is not what the data shows.
4. **If you want to continue:**
   - Get intraday option data (1-minute NIFTY options) to test intraday premium selling with real stops. Daily data cannot test that.
   - Or paper-trade the NIFTY weekly short straddle / strangle at 1 lot with a hard daily-loss rule before committing capital.

*Method files: `research_loop/fo_options.py`, `fo_futures.py`, `fo_study.py`. Full grids: `options_design_grid.csv`, `futures_design_grid.csv`.
Trade lists per pick: `trades_*.csv`. Backtests are not forecasts. Research only, not investment advice.*
