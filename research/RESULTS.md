# Second algorithm: strategy research (Nov 2026)

Brief: a new algorithm on a different broker, a strategy different from Ganesh
Kavach (GK), preferably a different index, Rs 50,000 starting capital, and a
profit factor above 1.3 that holds up. Real market prices only, nothing modelled.

**Outcome: no strategy tested clears PF 1.3 out of sample with enough
robustness to trade.** The closest, family E on SENSEX, is described below with
its weaknesses. Nothing here is ready for real money.

## Data (all real traded prices)

| Source | What | Check against an independent source |
|---|---|---|
| TradeMarkk `india-index-options-1m` (Hugging Face) | 1-min spot + option chains: SENSEX (Aug 2023 – Jul 2026, 148 weekly expiries), NIFTY (May 2021 – Jul 2026, 267), BANKNIFTY (monthly) | NIFTY spot = the owner's NIFTY file on all 220,775 overlapping minutes (OHLC identical). NIFTY option closes vs the owner's `chain_long.parquet`, all 108 expiries: within Rs 0.50 on 82–99.7% of minutes, 97–98% tick-exact from May 2025 |
| Upstox expired-contract candles (`rissin/nse-options-intraday`) | 1-min SENSEX / NIFTY / BANKNIFTY options, Oct 2024 on | SENSEX closes vs TradeMarkk on 53 expiries: 93–97% tick-exact, 97.5–99.2% within Rs 1 |

The data files (~3 GB, non-commercial licence) are not in the repository; set
`MERIDIAN_DATA` to the folder holding them.

## Constraint that shapes everything: Rs 50,000 means buying premium only

A short SENSEX or NIFTY option, even hedged, carries exposure margin of about 2%
of notional (~Rs 32,000 for one SENSEX lot of 20, before SPAN), plus another 2%
on expiry day. That leaves no room for selling on Rs 50k, so every family below
buys options: the most a trade can lose is the premium paid.

## Method

* Fill model (`sim.py`): signal on an index minute's close, buy at the option's
  next traded open (no trade within 3 minutes means no fill). Stops are checked
  on the minute's low, with the gap open as the fill when the option opens
  through the stop. Slippage is 0.5% of the price (minimum 0.5 point) on every
  fill. Charges are Rs 20 per order, STT 0.15% on sells, exchange fee, SEBI fee,
  stamp duty and GST.
* Split: SENSEX in-sample Aug 2023 – Mar 2025, held back Apr 2025 – Jul 2026.
  NIFTY was used as a second market (in-sample May 2021 – Mar 2025).
* Small grids (tens of settings per family), with settings chosen on in-sample
  results only. Robustness is read three ways: PF without the 3 best trades,
  share of positive half-years, and the result on the other index.

## Results

| Family | Idea | In-sample | Verdict |
|---|---|---|---|
| A VWAP fade | index stretched from its session average turns back: buy the reversal | median PF 0.78 (24 settings) | fails |
| B Gap fade | big opening gap fails in the first minutes: buy toward the previous close | median PF 0.71 (36) | fails |
| C Expiry-day momentum | expiry afternoon, strong drift making new highs: buy with it | median PF 0.52 (48) | fails |
| D Squeeze straddle | quiet first hour: buy the ATM straddle | median PF 0.24 SENSEX / 0.44 NIFTY | fails |
| F Expiry pin | buy toward the max-open-interest strike | — | dropped: open interest on far strikes is stale/noisy in the data |
| G Opening-range breakout | first close beyond the 15/30-min range | median PF 0.86 SENSEX / 0.90 NIFTY; 0 of 64 settings above 1.3 on both | fails |
| **E Trend-day pullback** | morning trends one way (85% of minutes on one side of the session average, drift > 0.3 x average daily range); buy the first pullback to the average in the trend's direction, ATM, 0–2 trading days to expiry; exit if the index closes back through the average (band 0.05 x range), stop −30%, else hold to 15:15 | 50 of 54 settings above PF 1.3; chosen setting PF 3.28 (77 trades), PF without top 3 trades 1.76, 4 of 4 half-years positive | **closest, not robust** |
| S Iron fly (reference) | sell ATM straddle with wings, intraday | median PF 0.36 SENSEX / 0.52 NIFTY | fails, and needs 2–3x the capital anyway |

### Family E, held-back period (Apr 2025 – Jul 2026, SENSEX)

* Chosen setting: **PF 1.50**, 54 trades, 17% winners, worst drawdown 43% of
  capital. Without its 3 best trades, PF 0.24. 2025 H1 PF 1.95, 2025 H2 1.96,
  2026 H1 0.29.
* All 54 neighbouring settings: median PF 1.24; 22 above 1.3, 45 above 1.0.
* At one lot per trade (no sizing effects), median held-back PF is about 1.2.
* Same rules on NIFTY, May 2021 – Jul 2026: PF 1.38 over 246 trades, 7 of 12
  half-years positive. At Rs 5,000 risk per trade the drawdown exceeded the
  whole Rs 50k. Held-back median PF about 0.9.
* Almost all of E's profit comes on expiry day (0 DTE), where an ATM option
  bought on a trend day can rise 5–8x. Days 2+ before expiry are about flat.

E is a fat-tailed, low-win-rate bet on a few expiry-day trend days a year. Its
held-back PF passes 1.3 on SENSEX, but it is carried by a handful of trades and
is not confirmed on NIFTY in 2025–26. It does not meet "PF over 1.3 for sure".

## Reproduce

```bash
export MERIDIAN_DATA=/path/to/data      # hf/thetrademarkk/..., hf/rissin/...
python -m research.study_families SENSEX ABCE   # stage 1 screen
python -m research.study_e_grid SENSEX          # stage 2, family E grid
python -m research.study_oos SENSEX             # stage 3, held-back period
python -m research.study_e0                     # stage 4, expiry-day only, both indices
python -m research.study_e_itm                  # stage 5, moneyness x DTE, one lot
```
