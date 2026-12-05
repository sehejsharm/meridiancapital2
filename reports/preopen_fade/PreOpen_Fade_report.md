# Pre-open Fade: an intraday NSE ETF strategy for an 80–100% a year target

> **RETRACTED (audit, 5 Dec 2026): not tradable and not realistic. (1) The broker does not accept pre-open entries; entering at 09:16, the first tradable price after the auction, the same signal has profit factor 0.08. (2) The 97% win rate came from booking fills inside the auction at a price that only existed there. (3) The concentrated-margin headline sized trades using the final auction price, which is look-ahead. (4) The volatility band was added after seeing the holdout. See AUDIT.md.**

**Backtest report · NSE 1-minute data 03 Jan 2022 – 13 Nov 2026 · 1,207 sessions · NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES, MON100 · Rs 50,000 · all NSE intraday charges + 0.10% slippage**

## 1. Summary

> **Target:** at least 80–100% a year, profit factor above 1.3, frequent trades. **Result:** the Pre-open Fade meets it in every period tested, without leverage, after all charges: **120% CAGR over 4.9 years, profit factor 17.6, maximum drawdown -3.8%**, 195 trades a year. On the 2024–26 holdout, which played no part in any choice, it made 196% a year; in 2026 so far 75% (91% annualised). The edge is a market-microstructure anomaly, it is **shrinking**, its capacity is small, and its key execution step has to be proven live before real money goes in. Section 12 is the go-live plan.

| Headline case (no leverage) | CAGR | Profit factor | Max drawdown | Sharpe | Trades / yr | Win rate | Final equity |
|:---|---:|---:|---:|---:|---:|---:|---:|
| Full period | 120.3% | 17.6 | -3.8% | 8.17 | 195 | 97% | Rs 2,324,775 |
| Design 2022–23 (parameters chosen here) | 233.6% | 345.0 | -0.3% | 10.54 | 279 | 99% | Rs 546,522 |
| Holdout 2024–26 (untouched) | 195.7% | 18.6 | -3.2% | 9.03 | 137 | 95% | Rs 1,119,004 |
| 2026 to 13 Nov 2026 | 90.9% | 9.4 | -3.2% | 5.35 | 61 | 85% | Rs 87,477 |

CAGR compounds daily on a Rs 50,000 start. 2026 is annualised from a part year. NIFTYBEES returned 50% in total over the same full period.

![](charts/equity.png)

**What the strategy is, in one paragraph.** Every morning NSE runs a 09:00–09:08 call auction that sets each ETF’s opening price. Retail after-market and SIP buy orders arrive there as market orders; ETF market makers mostly don’t quote in it. So thin ETFs often clear 1–3% away from fair value — usually above it — and snap back within a minute of 09:15. The strategy places a sell limit above, and a buy limit below, the previous official close for each ETF. When the auction clears beyond a limit, it is the liquidity the auction was missing. It buys back (or sells) over 09:16–09:30 and is flat by 09:30.

**Why the conventional answer fails.** Five standard intraday families (opening-range breakout, intraday momentum, gap fade at 09:16, VWAP reversion, NIFTYBEES lead-lag) all lose money on these ETFs after costs, even with lenient slippage (Section 10). The E3 trend rotation returned single digits. On these five index ETFs, the only edge large enough for the target is in the opening auction.

## 2. The anomaly

The study measures the gap between the auction print and where the ETF trades over 09:16–09:30, session by session:

| ETF | Median gap, auction vs 09:16–09:30 VWAP | Mean (signed) | > 0.5% off, 2022 | > 0.5% off, 2025 | > 0.5% off, 2026* | Median auction value | Corr(gap, snap-back) |
|:---|---:|---:|---:|---:|---:|---:|---:|
| BANKBEES | 0.34% | +0.29% | 47% | 27% | 38% | Rs 2,975,400 | 0.64 |
| GOLDBEES | 0.45% | +0.58% | 65% | 54% | 24% | Rs 5,573,500 | 0.73 |
| JUNIORBEES | 1.05% | +1.12% | 79% | 82% | 58% | Rs 1,460,642 | 0.98 |
| MON100 | 0.87% | +1.02% | 77% | 63% | 45% | Rs 1,667,595 | 0.84 |
| NIFTYBEES | 0.49% | +0.59% | 75% | 27% | 35% | Rs 11,183,363 | 0.93 |

\* 2026 to 13 Nov. Auction value = 09:15 bar volume × auction price (the vendor folds the auction volume into the first bar).

- **It is large.** JUNIORBEES and MON100 open 0.9–1.0% away from fair value on a typical day.
- **It is directional.** The mean is positive for every ETF: the auction clears *rich* far more often than cheap. That is the retail buy-side imbalance. The strategy sells into a rich auction 6 times for every time it buys a cheap one.
- **It is predictable from information you have before 09:08.** The auction’s gap from the previous close and its distance from the 09:16–09:30 price are strongly correlated (+0.64 for BANKBEES up to +0.98). When the auction clears far from yesterday’s close, much of that gap is auction noise that reverses within minutes.
- **It is real.** In the E3 study the auction opens in this data matched Yahoo/NSE official opens in 28 of 29 checked cases, and auction volume is large (median Rs 1,460,642 to Rs 11,183,363 per ETF). These are executed trades, not bad ticks.
- **It is shrinking.** NIFTYBEES was more than 0.5% off on 75% of sessions in 2022 and on about 30% since 2025. The other ETFs are drifting down too. Someone else is starting to supply this liquidity.

![](charts/auction.png)

![](charts/example.png)

## 3. Strategy rules

Each trading day, for each of the five ETFs:

1. **Reference price R** = the previous session’s official close (VWAP 15:00–15:29), known the evening before.
2. **Band** = max(k, 3 × σ), where k is the ETF’s fixed band and σ is the standard deviation of the ETF’s real overnight gap (previous close → 09:16 continuous open) over the last 20 sessions, measured up to yesterday. The volatility term widens the band when the underlying genuinely gaps overnight (gold, the Nasdaq), so the strategy does not fade real moves.
3. **Pre-open (09:00–09:07):** read the indicative equilibrium price. For each ETF whose indicative price is beyond R × (1 + band), place a **SELL limit at R × (1 + band)**; for each beyond R × (1 − band), a **BUY limit at R × (1 − band)**. Product: intraday (MIS).
4. **Size:** split the account equity equally across the orders placed today (gross exposure ≤ 1× equity, no leverage). Cap each order at 5% of that ETF’s typical auction volume.
5. **Exit:** close every filled position with market or marketable-limit slices over **09:16–09:30**. Flat by 09:30; no overnight risk.
6. **No trade** when no indicative price is beyond its band: 48% of sessions over the full period, more in 2026.

| ETF | Fixed band k | Chosen on |
|:---|---:|---:|
| BANKBEES | 1.25% | 2022–23 design data |
| GOLDBEES | 2.00% | 2022–23 design data |
| JUNIORBEES | 2.00% | 2022–23 design data |
| MON100 | 2.00% | 2022–23 design data |
| NIFTYBEES | 1.50% | 2022–23 design data |

The fixed bands were chosen per ETF on 2022–23 only: the k with the largest total net edge, subject to profit factor ≥ 1.5 and at least 40 trades. All five ETFs qualified.

## 4. Method and assumptions

| Item | Assumption |
|:---|:---|
| Data | 2,252,366 cleaned 1-minute bars, 1,207 sessions; loader shared with the E3 study (data/minute.py) |
| Entry fill | booked at **our limit price**: the worst price a call auction can give a filled limit order. The printed auction price is always better; using it instead is shown as an optimistic stress |
| Exit fill | VWAP of 09:16–09:30, minus 0.10% slippage. Measured effective spreads are 0.01–0.08% round trip (Roll estimator), so 0.10% per leg is several times the real cost |
| Charges | full NSE intraday schedule per leg (backtest/costs.py): brokerage min(Rs 20, 0.03%), STT 0.025% on the sell leg, exchange 0.00297%, SEBI Rs 10/cr, stamp 0.003% on the buy leg, 18% GST |
| Capacity | each order ≤ 5% of the 09:15 bar’s volume |
| Margin | headline: the day’s equity split across the orders the indicative prices show will fill (gross ≤ 1× equity). Variants spread the margin over all 10 possible orders, and use up to 5× intraday leverage |
| Compounding | daily; the no-compounding view (fixed Rs 50,000) is in Section 8 |
| Protocol | every choice made on 2022–23; 2024 → Nov 2026 run once as a holdout |

**Disclosure: v1 and v2.** The first version (v1, fixed bands) was frozen on 2022–23 and run on the holdout. The holdout made 82% a year at 3× but exposed a flaw: in 2026 gold moved 5–8% overnight several times, and fading those genuine gaps in GOLDBEES lost -8.4% peak to trough. The volatility-scaled band (v2) was added after seeing that. Its z = 3 is also the best of z = 2, 3 and 4 on the design data alone (Section 8), but the decision to add it used holdout information. Treat v2’s holdout figures as less clean than v1’s; both are reported.

## 5. Results

### By calendar year

![](charts/yearly.png)

| Year | Pre-open Fade | NIFTYBEES |
|:---|---:|---:|
| 2022 | +451.2% | +3.8% |
| 2023 | +98.3% | +21.0% |
| 2024 | +87.2% | +10.3% |
| 2025 | +83.5% | +11.7% |
| 2026* | +23.9% | -2.9% |

### Monthly

95% of 59 months were positive; the worst month was -0.44%, the median 5.3%, the best 39%.

![](charts/monthly.png)

### Gross, charges and net (full period)

| Gross P&L | Charges | Net P&L | Charges as % of gross |
|:---|---:|---:|---:|
| Rs 2,360,919 | Rs 86,144 | Rs 2,274,775 | 3.6% |

Slippage is inside the gross figure, because it is applied to the exit price. Intraday profit is speculative business income, taxed at your slab rate.

## 6. Margin and leverage variants

The headline concentrates the day’s margin on the orders the 09:07 indicative prices point to. If you cannot read the indicative price (for example, orders sent the evening before), the margin has to cover all 10 resting orders, and returns fall sharply at the same gross exposure: on the holdout at 1×, from 196% to 22%:

| Variant | Gross cap | Full CAGR | Holdout CAGR | Holdout PF | Holdout max DD | 2026 CAGR (ann.) | 2026 max DD |
|:---|---:|---:|---:|---:|---:|---:|---:|
| v2, concentrated (headline) | 1× | 120% | 196% | 18.6 | -3.2% | 91% | -3.2% |
|  | 2× | 133% | 254% | 10.8 | -7.9% | 255% | -6.3% |
|  | 3× | 137% | 273% | 7.7 | -12.3% | 432% | -9.4% |
|  | 5× | 137% | 282% | 5.6 | -18.1% | 743% | -15.6% |
| v2, spread over 10 orders | 1× | 36% | 22% | 29.2 | -0.3% | 7% | -0.3% |
|  | 2× | 71% | 50% | 25.7 | -0.7% | 14% | -0.7% |
|  | 3× | 93% | 82% | 22.9 | -1.0% | 22% | -1.0% |
|  | 5× | 114% | 148% | 18.2 | -1.7% | 40% | -1.7% |
| v1 fixed bands, spread | 1× | 34% | 22% | 5.4 | -2.9% | 1% | -2.9% |
|  | 2× | 68% | 50% | 4.7 | -5.7% | 3% | -5.6% |
|  | 3× | 90% | 82% | 4.2 | -8.4% | 5% | -8.4% |
|  | 5× | 105% | 146% | 3.4 | -13.6% | 8% | -13.7% |

Leverage is the intraday (MIS) margin multiple of equity. The headline needs none. At 2× the concentrated case reached 255% annualised in 2026, with a -6.3% drawdown. Leverage scales single-trade losses too (Section 7, worst trades); stay at 1× until the live record exists.

## 7. Trades

947 trades on 52% of sessions. The average net return per trade was 1.67% (median 1.61%), at an average notional of Rs 165,625. 75% of trades were limited by the 5% capacity cap rather than by equity: the strategy is capacity-bound (Section 9).

| ETF | Side | Trades | Win rate | Avg net / trade | Profit factor | Net P&L |
|:---|---:|---:|---:|---:|---:|---:|
| BANKBEES | Long | 5 | 60% | -0.05% | 0.3 | −Rs 18,936 |
| BANKBEES | Short | 40 | 90% | 1.01% | 3.7 | Rs 55,083 |
| GOLDBEES | Long | 10 | 100% | 2.01% | ∞ | Rs 91,786 |
| GOLDBEES | Short | 121 | 95% | 1.50% | 7.9 | Rs 467,251 |
| JUNIORBEES | Long | 76 | 97% | 1.98% | 710.4 | Rs 148,420 |
| JUNIORBEES | Short | 342 | 99% | 1.71% | 124.4 | Rs 655,989 |
| MON100 | Long | 17 | 100% | 1.96% | ∞ | Rs 25,836 |
| MON100 | Short | 179 | 97% | 2.08% | 85.8 | Rs 268,952 |
| NIFTYBEES | Long | 22 | 100% | 1.32% | ∞ | Rs 83,684 |
| NIFTYBEES | Short | 135 | 96% | 1.24% | 42.4 | Rs 496,712 |

![](charts/pnl_by_etf.png)

![](charts/trade_dist.png)

### Where the profit comes from: size of the auction gap

| Auction gap from previous close | Trades | Avg net / trade | Share of net P&L |
|:---|---:|---:|---:|
| under 2% | 53 | 0.89% | 6% |
| 2–3% | 476 | 1.60% | 65% |
| 3–5% | 273 | 1.65% | 24% |
| 5–10% | 85 | 2.28% | 3% |
| over 10% | 60 | 2.12% | 2% |

Freak auction prints (more than 5% off, mostly 2022) add little: the fill is booked at our limit, not at the freak price, so they earn about the same as an ordinary trade. Most of the profit comes from routine 2–5% dislocations.

### The ten worst trades

| Date | ETF | Side | Auction gap | Limit | Exit | Notional | Net | Return |
|:---|---:|---:|---:|---:|---:|---:|---:|---:|
| 13 May 2026 | GOLDBEES | Short | +5.20% | 127.18 | 131.09 | Rs 1,987,659 | −Rs 61,886 | -3.11% |
| 09 Mar 2026 | BANKBEES | Long | -1.38% | 589.05 | 573.76 | Rs 1,000,200 | −Rs 26,351 | -2.63% |
| 03 Feb 2026 | BANKBEES | Short | +3.77% | 612.06 | 620.92 | Rs 477,408 | −Rs 7,124 | -1.49% |
| 03 Jun 2024 | BANKBEES | Short | +3.01% | 508.77 | 516.03 | Rs 172,981 | −Rs 2,579 | -1.49% |
| 03 Feb 2026 | NIFTYBEES | Short | +3.77% | 288.21 | 291.86 | Rs 477,856 | −Rs 6,270 | -1.31% |
| 03 Jun 2024 | NIFTYBEES | Short | +2.99% | 254.95 | 257.46 | Rs 173,365 | −Rs 1,817 | -1.05% |
| 03 Jun 2024 | JUNIORBEES | Short | +3.00% | 734.29 | 740.18 | Rs 173,292 | −Rs 1,500 | -0.87% |
| 01 Apr 2024 | GOLDBEES | Short | +2.99% | 57.74 | 58.13 | Rs 152,374 | −Rs 1,144 | -0.75% |
| 17 Jan 2024 | BANKBEES | Long | -1.98% | 483.58 | 480.45 | Rs 276,610 | −Rs 1,936 | -0.70% |
| 03 Feb 2026 | JUNIORBEES | Short | +2.56% | 735.66 | 740.33 | Rs 477,444 | −Rs 3,247 | -0.68% |

Every large loss is a day when the market genuinely gapped, so the price stayed away from the previous close after 09:15 (for example the 3 June 2024 exit-poll gap, and several 2026 sessions in gold and banks). The volatility band removed most such days, but not all. A real gap beyond the band is this strategy’s main risk.

## 8. Robustness

### Stress tests (headline case)

| Test | Holdout CAGR | Holdout PF | Holdout DD | 2026 CAGR | 2026 PF | Full CAGR | Trades/yr (full) |
|:---|---:|---:|---:|---:|---:|---:|---:|
| Base (limit fill, 0.10% slip) | 196% | 18.6 | -3.2% | 91% | 9.4 | 120% | 195 |
| Fill at printed auction price (optimistic) | 277% | 71.5 | -1.1% | 147% | 39.6 | 161% | 195 |
| Auction must clear 0.10% beyond limit | 190% | 21.4 | -3.1% | 66% | 8.7 | 117% | 185 |
| Auction must clear 0.25% beyond limit | 178% | 21.2 | -3.1% | 50% | 7.3 | 113% | 173 |
| Slippage 0.20% per exit | 184% | 16.9 | -3.4% | 82% | 8.2 | 116% | 195 |
| Slippage 0.30% per exit | 172% | 15.0 | -3.6% | 73% | 7.0 | 111% | 195 |
| All charges x2 | 188% | 17.7 | -3.3% | 81% | 8.2 | 118% | 195 |
| 30% of fills randomly missed | 139% | 30.2 | -1.3% | 56% | 7.4 | 98% | 135 |
| 50% of fills randomly missed | 102% | 19.7 | -2.6% | 34% | 5.4 | 82% | 97 |
| Capacity 1% of 09:15 volume | 97% | 15.7 | -3.6% | 73% | 8.2 | 66% | 193 |
| Exit at 09:16 open | 195% | 18.2 | -4.1% | 91% | 9.9 | 119% | 195 |
| Exit at 10:00 close | 195% | 18.2 | -3.0% | 89% | 10.2 | 120% | 194 |
| Exit at 15:15 close | 182% | 11.0 | -4.2% | 85% | 6.5 | 115% | 194 |
| Short side only | 171% | 21.5 | -3.1% | 67% | 9.1 | 112% | 168 |
| Long side only | 31% | 34.8 | -1.1% | 18% | 12.0 | 31% | 27 |
| Bands k x 0.75 | 177% | 15.0 | -3.1% | 92% | 9.3 | 114% | 219 |
| Bands k x 1.25 | 199% | 28.5 | -2.7% | 46% | 8.2 | 123% | 168 |
| No compounding (fixed Rs 50k) | 78% | 46.7 | -0.6% | 68% | 9.5 | 59% | 195 |
| Domestic equity ETFs only | 143% | 22.2 | -2.6% | 48% | 7.8 | 96% | 128 |
| Margin spread over all 10 orders (no indicative) | 22% | 29.2 | -0.3% | 7% | 6.2 | 36% | 195 |
| Combined: 0.10% beyond, 0.20% slip, 30% missed, charges x2 | 125% | 66.8 | -0.8% | 35% | 6.5 | 89% | 129 |

![](charts/stress.png)

Reading the table:

- **Execution costs matter little.** Tripling exit slippage or doubling all charges costs 8–23 points of CAGR, because the average trade earns 1.7%.
- **Fill rate matters most.** Missing half the fills halves the trade count; 2026 then drops to 34% annualised. The combined stress (fills need 0.10% beyond the limit, 0.20% slippage, 30% missed, charges ×2) still gives 125% on the holdout but only 35% in 2026.
- **Capacity is binding.** At 1% of auction volume instead of 5%, the full-period CAGR falls to 66%.
- **The exit time is irrelevant.** The snap-back is complete by 09:16.
- **The short side is the strategy.** Long-only makes 31% a year.
- **Domestic ETFs only** (dropping gold and the Nasdaq): 143% holdout, 48% in 2026.

### Band choice

![](charts/kgrid.png)

Wider bands give fewer, better trades. Profit factor rises steadily with k in both periods, with no isolated sweet spot. On the holdout JUNIORBEES is profitable at every band from 0.4%, NIFTYBEES from 0.5%, MON100 from 1% and BANKBEES from 1.25%. GOLDBEES needs 1.5% or more, because its fair value moves overnight with world gold. With one common band for all five ETFs, the holdout gives 170% (k = 0.75%), 171% (k = 1.00%), 182% (k = 1.50%).

| Volatility multiple z | Design CAGR | Design PF | Holdout CAGR | Holdout PF | Holdout DD | 2026 CAGR | 2026 PF |
|:---|---:|---:|---:|---:|---:|---:|---:|
| 0 (v1) | 206% | 28 | 177% | 3.1 | -20.7% | 25% | 1.4 |
| 2 | 218% | 77 | 192% | 5.8 | -7.9% | 60% | 2.9 |
| 3 (chosen) | 234% | 345 | 196% | 18.6 | -3.2% | 91% | 9.4 |
| 4 | 226% | 612 | 171% | 27.3 | -2.4% | 49% | 10.3 |

Very high design-period profit factors (in the hundreds) mean almost no losing trades in 2022–23, when gold and the Nasdaq were calm. The holdout and 2026 figures are the realistic ones.

## 9. Capacity

| ETF | Median auction value | 5% of it per order |
|:---|---:|---:|
| BANKBEES | Rs 2,975,400 | Rs 148,770 |
| GOLDBEES | Rs 5,573,500 | Rs 278,675 |
| JUNIORBEES | Rs 1,460,642 | Rs 73,032 |
| MON100 | Rs 1,667,595 | Rs 83,380 |
| NIFTYBEES | Rs 11,183,363 | Rs 559,168 |

On a typical day the strategy can deploy Rs 73,032 (JUNIORBEES) to Rs 559,168 (NIFTYBEES) per order. Starting from Rs 50,000 that is ample. As the account compounds past a few lakh, the cap binds (75% of all trades) and the percentage return falls. The compounded CAGR above already includes that effect. Without compounding, a fixed Rs 50,000 made 59% of the starting capital a year (simple) over the full period, and 68% in 2026. This is a small-account strategy; it will not scale to crores.

## 10. Conventional intraday strategies tested

Each family was run per ETF on a small grid, its best setting chosen on 2022–23, then run on 2024–26. These are unlevered returns after charges, at a lenient 0.03% slippage per side, which is close to the measured spread:

| Family | Best on design | Design PF | Design return/yr | Holdout PF | Holdout return/yr | Trades/yr |
|:---|---:|---:|---:|---:|---:|---:|
| Gap fade (09:16 entry) | JUNIORBEES, gap>1.0%, exit 1515 | 1.18 | +1.3% | 0.70 | -3.6% | 21 |
| Intraday momentum | MON100, signal to 945 | 0.56 | -32.5% | 0.48 | -48.6% | 237 |
| Lead-lag from NIFTYBEES | JUNIORBEES, move>0.3% in 5 min | 0.17 | -7.2% | 0.36 | -6.5% | 51 |
| Opening-range breakout | JUNIORBEES, range 60 min | 0.56 | -26.2% | 0.61 | -23.0% | 215 |
| VWAP reversion | MON100, band 0.8% | 0.85 | -1.7% | 0.77 | -6.6% | 68 |

![](charts/conventional.png)

None has a profit factor above 1.3 on the design data, so leverage cannot help: leverage multiplies a negative edge. The gap fade at 09:16 is the instructive failure. It enters one minute after the auction, when the snap-back is already over.

## 11. Risks

- **Fill realism (the main unknown).** The backtest assumes your limit order is filled whenever the auction clears beyond it, at your limit. In a call auction your order adds supply, which pulls the clearing price toward your limit; that is why fills are booked at the limit. But this data cannot show the order book, and in a thin book your order may move the price past your limit, leaving you unfilled. Unfilled orders lose nothing; they just cut the trade count (stress tests: 30% missed → 56% in 2026).
- **Reading the indicative price.** The headline depends on placing orders only where the 09:07 indicative price is dislocated. The NSE closes order entry at a random moment between 09:07 and 09:08, so the final price can differ from the last indicative one.
- **Decay.** The anomaly roughly halved between 2022 and 2026 and could disappear if a market maker starts quoting the pre-open. Watch the monthly count of qualifying auctions.
- **Genuine gaps.** A real overnight move beyond the band (an election result, a gold crash) is a full-size loss of 1.5–3% on that order.
- **Broker support.** You need MIS orders accepted in the pre-open session, intraday short selling of ETFs, and enough MIS margin on each ETF. Confirm all three with the broker before anything else.
- **Data.** One vendor’s minute bars. The opens were spot-checked against Yahoo/NSE, but the order book behind them is not observable.

## 12. Go-live plan

1. **Broker check (week 0).** Confirm MIS pre-open orders, ETF short selling and MIS margins for all five ETFs. Set up API order entry for 09:00–09:07.
2. **Shadow phase (2–4 weeks).** Each morning, log the 09:07 indicative prices and the bands, and record whether a 1-unit order at the limit would have filled. This measures the real fill rate, the one number the backtest cannot.
3. **Pilot (1 month).** Trade with Rs 50,000 at 1×. Compare per-trade results with the backtest: 1.7% net average, and in 2026 about 5 trades a month.
4. **Scale only on evidence.** Raise toward 2× or more capital only if the live fill rate is above 60% and the live average trade is above 0.8%. Keep the repo’s kill switches: a 3% daily loss limit and a 15% drawdown halt.

## 13. Verdict

The Pre-open Fade is the only strategy found on this data that meets the brief. In backtest it delivers 196% a year on untouched 2024–26 data and 91% annualised in 2026, with profit factors of 19 and 9, without leverage. Treat those numbers as an upper bound. They rest on one execution step the data cannot verify: getting filled in the pre-open at your limit. The edge is also shrinking and capacity-bound. Run the shadow phase before committing capital.

*A backtest is not a forecast. This report is research, not investment advice.*