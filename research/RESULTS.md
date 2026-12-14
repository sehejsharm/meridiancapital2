# Second algorithm: strategy research (Nov 2026)

> **Update, round 12:** volatility-adjusted monthly momentum with a breadth
> regime switch into gold: held-back (Jan 2023 - Aug 2026) PF 2.60, Sharpe
> 1.51, CAGR 30.1%, max drawdown -17.2% on Rs 50,000. Meets PF, Sharpe and
> drawdown targets; CAGR 50% is not reached without breaking the drawdown limit.

> **Update, round 8: a strategy that clears PF 1.3 robustly, in a different
> asset class.** Monthly cross-sectional momentum on NSE cash equities
> (delivery), Rs 50,000, survivorship-free universe: 49 of 64 settings have PF
> > 1.3 in both the in-sample (Jul 2017 - Dec 2022) and held-back (Jan 2023 -
> Aug 2026) periods, whole shares and full charges included. Details in
> "Round 8" below. Everything on index and stock options (rounds 1-7) failed.

Brief: a new algorithm on a different broker, a strategy different from Ganesh
Kavach (GK), preferably a different index, Rs 50,000 starting capital, and a
profit factor above 1.3 that holds up. Real market prices only, nothing modelled.

**Outcome after six rounds (latest: BANKNIFTY on every day of the month and all
NIFTY 50 stock options, also failing)**. Earlier summary: **after four rounds (intraday; multi-day on monthly options; Ganesh
Kavach's own rules ported to SENSEX; a 60-million-variant optimisation of
entry, contract and exits on SENSEX, NIFTY and BANKNIFTY): no setting clears
PF 1.3 on SENSEX or BANKNIFTY out of sample. Settings that pass in-sample fail
held-back (median held-back PF 0.72-0.96).** Ganesh Kavach v19.1 on NIFTY
itself makes PF 1.31-1.33 (realistic fills) / 1.23 (minute-close fills).
The closest, family E on SENSEX (round 1), is described below with its
weaknesses. Nothing here is ready for real money.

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

## Round 2: multi-day trades on monthly options (BANKNIFTY, NIFTY)

Data. TradeMarkk's monthly files only have tradable near-the-money strikes in
the last ~5 sessions before expiry; Upstox has full-life monthly coverage only
from 2025. So round 2 prices options from the **official NSE F&O bhavcopy**
(daily, every contract; `rissin/nse-options-intraday` `historical_daily`).
Checked against the one-minute data: daily high/low within 1% on 96% of
BANKNIFTY and 85-88% of NIFTY contract-days; the bhavcopy close is NSE's
last-half-hour closing price (median 0.4-0.5% from the 15:00-15:29 average), not
the last trade. A long-history daily index file found on Hugging Face was
rejected: its dates drift and its prices do not match the real index.

Fill model (`positional_daily.py`). Decide at 15:00 from the one-minute index,
fill at the official close (computed from 15:00-15:30, after the decision).
Later sessions: premium stop hit if the day's low reaches it (gap opens fill at
the open); exit rules read at 15:00, filled at the close; out by the close of the
last session before expiry. One lot per trade. In-sample Aug 2021 - Mar 2025,
held back Apr 2025 - Jun 2026.

| Family | Idea | Median PF in-sample (BANKNIFTY / NIFTY) | Median PF held back | Verdict |
|---|---|---|---|---|
| P1 daily trend | 15:00 price beyond the prior 10/20 sessions' closes; exit on a 5/10-session opposite break, time or stop (64 settings) | 1.17 / 0.99 | 0.96 / 0.51 | fails |
| P1, index exits only / in-the-money (32) | same, no premium stop or 2 strikes in the money | 1.22 / 0.92 | 0.72 / 0.44 | fails |
| P2 pullback in trend | above the 20/50-session average, RSI(2) washed out; exit on rebound (32) | 0.31 / 0.78 | 0.43 / 0.46 | fails |
| P3 strong-day momentum | a > 0.8-1.6 ATR day closing near its high; hold 1-5 sessions (18) | 1.20 / 0.74 | 0.83 / 1.40 | fails |
| P4 overnight drift | buy a call at the close, sell at the next open (always, or above the 20-day average) | 0.69-0.80 / 0.87-1.07 | 0.42-0.51 / 0.49-0.61 | fails |

On Rs 50k a monthly at-the-money lot also costs about Rs 21,000 (NIFTY) to
Rs 25,000 (BANKNIFTY), half the account, so even a working signal would risk
far more per trade than Ganesh Kavach does.

## Round 3: Ganesh Kavach v19.1 ported to SENSEX (`gk_port.py`)

The rules are restated from the desk's `exit_rules.py`, the program-config
tests and the changelog (90-minute Donchian breakout reaching into the previous
session, entries 10:15-14:00, one trade a day, weekly contract 2-6 days out,
2 strikes in the money, stop -30%, break-even +20%, trail 27.5% narrowing to
20% by 180 min, runner +90%/10%, late take-profit +40% after 180 min, v19
failed-breakout exit at 1 x IV-sigma, flat 15:10, sizing 1 lot per Rs 50k,
50% cap, Rs 9,000 risk cap).

**Port check.** With the v10-era settings behind the owner's backtest markers
(one strike in the money, 2-8 days, -45% stop, fixed trail, no v19 exit),
replayed on the owner's own NIFTY data with GK's minute-close convention: all
519 marker days reproduced, 100% same entry minute, contract and side, 99.8%
same exit minute and reason (`validate_gk_port.py`; with the Rs 9,000 cap at
today's 65-lot size, 28 of those days are skipped for size). v19.1 on NIFTY,
May 2021 - May 2026: 736 trades against the changelog's 737.

| Run | Period | Trades | PF realistic fill | PF minute-close |
|---|---|---|---|---|
| NIFTY, GK v19.1 (baseline) | May 2021 - May 2026 | 736 | 1.33 (1.31 with Rs 50k sizing) | 1.23 |
| SENSEX, v19.1, 3 strikes ITM (moneyness of NIFTY's 2) | Aug 2023 - Jul 2026 | 395 | 0.88 | 0.91 |
| SENSEX, v19.1, 2 strikes ITM (literal) | same | 399 | 0.94 | 0.96 |
| SENSEX, v18 (no failed-breakout exit), 3 ITM | same | 395 | 0.87 | — |
| SENSEX, v19.1 3 ITM, Upstox prices instead of TradeMarkk | Nov 2024 - Jun 2026 | 222 | 0.82 (TradeMarkk: 0.77) | — |

Same half-years, realistic fill, NIFTY vs SENSEX (3 ITM): 2023H2 1.06 / 0.91,
2024H1 1.62 / 1.24, 2024H2 1.96 / 0.76, 2025H1 1.26 / 0.62, 2025H2 0.70 /
0.92, 2026H1 1.88 / 0.96. SENSEX's worst drawdown exceeds the Rs 50k account.

Data check: the SENSEX index and its options are minute-aligned (synthetic
forward from real option prices vs index, change correlation 0.79 at lag 0,
-0.01 at lag +1; NIFTY 0.91), so the gap is not a timestamp problem.

## Round 4: optimising entry, contract and exits (`opt_*.py`)

A compiled exit engine (`opt_kernel.py`, numba) evaluates every exit setting on
every stored trade path; it reproduces the validated GK port exactly (SENSEX
v19.1, 3 ITM: 400 trades, PF 0.94, net to the rupee). Paths (`opt_paths.py`)
cover entry settings (lookback 30-180 min, breakout clearance 0-0.2%, entry
window, direction filter: none / session average / day direction / gap
direction / 20-day trend) and contracts (1-4 strikes in the money; expiry
windows 0-6, 1-6, 2-6 days). The exit grid (10,368 settings) varies stop
20-50%, break-even 15/25%/off, four trail shapes, late take-profit, fixed
take-profit 40/80/150%/off, failed-breakout exit off/1/2 sigma, maximum hold
60/120 min/off, exit time 14:40/15:10.

Selection rule fixed before the runs: in-sample n >= 100, PF >= 1.3, PF without
the 3 best trades >= 1.15, at least 3 of 4 half-years with PF > 1; held-back
periods never used to choose.

| Run | Variants | Pass in-sample | Held-back PF of those (median) | Share > 1.3 held-back |
|---|---|---|---|---|
| SENSEX joint search (stage 2) | 20,155,392 | 24,546 | 0.81 (top 200: 0.72) | 7% (top 200: 6%) |
| Best SENSEX setting by in-sample robustness | 1 | in-sample PF 1.86 | 1.22 (without top 3: 0.88) | — |
| SENSEX and NIFTY together (stage 3) | 15,116,544 pairs | 0 pass on both | — | — |
| ... relaxed: in-sample PF >= 1.3 on both | 53 | — | SENSEX 0.59-0.94, NIFTY 0.64-0.86 | 0% |
| BANKNIFTY (monthly, expiry week) | 15,116,544 | 19,541 | 0.96 (top 200: 0.96) | 9% (top 200: 4%) |
| BANKNIFTY and NIFTY together | — | 0 pass on both | — | — |
| GK v19.1 entry signal from NIFTY, SENSEX options | 1 | in-sample PF 1.13 | 0.95 | — |
| Plain GK v19.1 on NIFTY, for reference | 1 | in-sample PF 1.33 | 1.32 (minute-close 1.21) | — |

The pattern is the textbook sign of fitting noise: the more a setting is tuned
to SENSEX's or BANKNIFTY's past, the worse it does on the months it was not
tuned on, and nothing that works on one index works on the other. The plain,
un-optimised GK rules on NIFTY hold up better than any optimised variant (note
that GK's own v17-v19 settings were chosen by the owner on data that includes
2025-26, so its held-back figure is less independent than the others).

## Round 5: hypotheses from the research literature (`families_lit.py`, `study_lit.py`)

Four research agents surveyed Indian and global academic work, long-premium
option research and practitioner material (their page fetches were blocked by
this environment's network rules, so their citations rest on search-result
extracts and were not opened in full). Every testable idea was run on SENSEX,
with NIFTY as the second market, one lot per trade, same costs and periods.

| Hypothesis (source) | Median PF SENSEX in-sample / held back | NIFTY in-sample / held back | Verdict |
|---|---|---|---|
| Market intraday momentum, first half-hour -> last half-hour (Gao, Han, Li & Zhou 2018) | 0.83 / 0.87 | 0.73 / 0.92 | fails |
| Same, filtered: abs(return to 15:00) > z x 20-day sd, top-tercile realised vol (Baltussen et al. 2021; later studies) | 0.91 / 0.92 | 0.67 / 0.80 | fails |
| Noise-area intraday momentum (Zarattini, Barbon & Aziz 2024) | 1.05 / 1.00 | 0.99 / 0.82 | fails (also decayed in 2024-26 replications per the agent) |
| Unconditional open-to-close ATM straddle (Bhat, Pandey & Rao 2024; Muravyev & Ni 2020) | 0.55-0.96 / 0.25-1.00 | 0.46-0.81 / 0.16-0.80 | fails |
| Intraday straddle when yesterday's realised vol > implied | too few trades; PF < 1 | — | fails |
| Expiry-day final-hour straddle (India expiry-effects preprints) | 0.35-0.76 / 0.54-0.88 | 0.37-0.57 / 0.58-0.80 | fails |
| Expiry-day last-half-hour reversal (preprint; SEBI's 2025 Jane Street order) | positive only in SENSEX's Thursday-expiry regime (PF 1.6-2.3 on 11-17 trades); 0.03-1.07 in the other regimes | 0.54-0.96 | not robust |

A first run of the momentum test showed PF 4-5; the cause was a 30-minute
look-ahead in its confirmation window, fixed before any result was used.

The survey's own cost arithmetic matches the tests: a SENSEX option buyer
needs a gross edge of roughly 1.5-3% of premium per trade to cover charges and
spread, several times the intraday effects the papers report. SEBI's FY26 study
(per the agents): 87.7% of individual F&O traders lost money; 90% of mainly
option buyers lost.

## Round 6: BANKNIFTY on every day of the month, and NIFTY 50 stock options

**BANKNIFTY, all days of the month** (`opt_bnf_full.py`). Upstox 1-minute
option data, Oct 2024 - Jun 2026 (BANKNIFTY weeklies until Nov 2024, then
monthlies only); in-sample Oct 2024 - Jul 2025, held back Aug 2025 - Jun 2026.
Expiry windows permuted: 0-1, 2-6, 7-13, 14-21, 22-35 days; 108 entry settings;
0-3 strikes in the money; the 10,368-exit grid: 22,394,880 variants. In-sample
rule as before with n >= 60 (shorter history): 882 pass, all in the 7-13 day
window; held-back PF of those: median 0.84, none above 1.3.

**NIFTY 50 stock options** (`stocks.py`, `study_stocks.py`, `analyze_stocks.py`).
TradeMarkk 1-minute option bars for all 50 constituents (1,483 monthly
contracts, ~30 sessions each; Jul 2021 - Mar 2024 and Sep 2025 - Jul 2026, with
no data in between). No stock price series exists, so each stock's minute
price is rebuilt by put-call parity from its own options. Trades pooled across
stocks, Rs 20,000 of premium each; 54 entry settings x 3 expiry windows x 3
strikes x 384 exits = 186,624 variants. Median PF 0.71 in-sample and 0.71
held back; no variant reaches PF 1.3 even in-sample.

## Round 7: option-chain information and machine learning (`features.py`, `study_features.py`, `ml_*.py`)

A new information set: at each 15-minute decision bar (10:00-14:30), price
features plus open interest (put-call ratio and its change, call/put OI
build-up, distance to the largest-OI strikes) and implied volatility (ATM IV,
its change, put-call skew), with the real net P&L of buying the ATM call or put
at the next minute and selling at +30, +60 minutes or 15:15. SENSEX 12,825 and
NIFTY 23,332 decision points. Unconditional PF of buying at any decision bar:
0.68-0.84.

* **Single-feature screen** (480 cells): no feature fifth gives PF > 1.1
  in-sample on both indices. A first run showed a strong "60-minute reversal"
  (PF 1.25-1.65 everywhere, 16-25 for one trade a day): the 60-minute return at
  10:00/10:15 indexed past the start of the day array and read that day's
  close. Fixed (the window now reaches into the previous session); the effect
  vanished.
* **Walk-forward gradient boosting** (two classifiers per horizon, retrained
  monthly on all earlier rows of both indices; one trade per day per index at
  the first bar whose best probability exceeds a threshold chosen in-sample).
  Six settings/seeds: with the in-sample threshold rule, held-back PF SENSEX
  1.36-2.06 and NIFTY 1.16-1.51 (50-130 trades each, wide intervals); the
  averaged ensemble, same rule: SENSEX 1.12 (126 trades), NIFTY 1.15 (141),
  without the 3 best trades 0.86 / 0.94. Higher-confidence trades do better
  held-back (SENSEX threshold 0.55: PF 2.23 on 48 trades, 90% interval
  1.19-4.43) but NIFTY's in-sample PF there is ~1.0 and choosing that threshold
  now would be after the fact. Most informative features: opening gap, ATM
  implied vol, days to expiry, skew, put-call ratio. Not proven.

## Round 8: NSE cash equities, daily frameworks (`equity.py`, `study_equity.py`, `momentum.py`, `momentum_checks.py`)

Asset class changed to cash equities on delivery: costs ~0.5% per round trip
instead of option spreads, no margin, and decades of evidence for some
frameworks. Data: NSE equity bhavcopy master (all EQ symbols, Jul 2017 - Aug
2026, raw prices; checked against an independently adjusted NIFTY 500 set,
which differs only on corporate-action dates). Splits and bonuses adjusted at
standard ratios; universe each day = top 100/200 by 60-day median traded value
known that day (no survivorship bias); NIFTYBEES as the market. Orders at the
next open, 0.1% slippage per fill, Rs 20/order, STT 0.1% each side, stamp, fees,
GST, DP charge.

Six frameworks (small grids, in-sample Jul 2017 - Dec 2022, held back Jan 2023
- Aug 2026): short-term mean reversion RSI(2) in uptrends (PF 0.46-0.89, fails),
weekly 5-day reversal (0.64-0.98, fails), gap-down open-to-close reversal
(0.49-0.94, fails), 52-week-high (inconsistent), Donchian breakout (fails
in-sample), **monthly 12-1 / 6-1 momentum (passes)**.

**Monthly momentum.** First session of each month: rank the top-N liquid
stocks by return from t-L to t-21; hold the top k equally (Rs 50,000/k), keep a
holding while it ranks within k x buffer; optional stock > 200-day average and
market (NIFTYBEES) > 200-day average filters (cash otherwise).

| Check | Result |
|---|---|
| Grid (k 3/5, N 100/200, L 6/12 months, filters on/off, buffer 1/2) | 50 of 64 settings PF > 1.3 in both periods; median PF 1.60 in-sample, 1.86 held back |
| Whole shares only (price <= position size) | 49 of 64; median 1.63 / 1.82 |
| Pre-set conservative choice: k=5, N=200, L=6 months, both filters, buffer 2 | Jul 2017 - Aug 2026: 176 trades, PF 1.82, win 49%, net Rs 85,725 on Rs 50,000 (~19%/yr simple), worst drawdown Rs 19,806 (~40% of capital), PF without 3 best trades 1.20 |
| Same with 0.25% slippage per fill | PF 1.65 in-sample, 1.90 held back |
| By year (PF) | 2018 0.51, 2019 0.37, 2020 1.56, 2021 4.73, 2022 0.86, 2023 3.17, 2024 3.79, 2025 0.72, 2026 (to Aug) 0.28 |
| Biggest winners (real runs) | ADANIENT 2020-21 +273%, ADANIGREEN 2020-21 +243%, IRFC 2023-24 +152%, BSE 2023-24 +108% |
| Benchmark NIFTYBEES buy & hold | 13.6%/yr (2017-22), 9.9%/yr (2023-26) |

Caveats: profits come in trending years and losing years happen (4 of 9);
drawdowns near 40% of a Rs 50k account; dividends are not added (conservative);
demergers are not adjusted.

## Round 9: intraday on cheaper instruments (`etf_intraday.py`, `study_etf.py`, `stock_intraday.py`, `gapfade_*.py`)

**Index ETFs intraday (NIFTYBEES / BANKBEES, MIS).** Eight intraday frameworks on
the validated one-minute index series (ETFs track with daily-return
correlation 0.97-0.98; SENSEX ETFs trade ~Rs 1 crore a day, too thin). Before
costs the trend-day pullback has a real edge on all three indices in both
periods (gross PF NIFTY 1.43 / 1.52, BANKNIFTY 1.24 / 1.47, SENSEX 1.56 / 1.32),
but it earns only 3-5 bps per trade against ~6.7 bps of intraday charges (STT,
brokerage, fees), so net PF is 0.72-0.89 even with zero slippage. All other
frameworks are weaker. Not viable at retail costs.

**Stocks intraday, open to close (daily bars, survivorship-free universe).**
Gap fade (short gap-ups / buy gap-downs of >= 3%, 2% stop, exit at close, top-200
liquid, up to 3 x Rs 50,000): PF 1.58 in-sample (2,269 trades), 1.36 held back
(1,494 trades); 72 of 108 neighbouring settings pass both periods (median 1.66 /
1.42); both sides work; gap-and-go (the mirror) loses; 1-day reversal, 1-day
continuation and intraday "tug of war" momentum fail. PF by year 1.20-2.44 for
2018-2025, **0.68 for 2026 (Jan-Aug)**; 72 of 101 months positive; held-back PF
1.25 at 0.10% slippage per side, 1.15 at 0.15%.

**Execution check with real minute paths (NIFTY 50 names, prices rebuilt from
their options):** entering at the official open PF 1.42; at 09:16 0.97, 09:20
0.92, 09:30 1.01. The edge is the reversal of the opening auction print in the
first minute or two: it is only capturable by trading inside NSE's 09:00-09:08
pre-open call auction (fills at the equilibrium price, decided on the
indicative price), which is a fragile, unverified execution dependency.

## Round 10: hourly VWAP and moving-average crossover on liquid, volatile stocks (`hourly.py`, `hourly_algo.py`)

Brief: equities; (1) VWAP on an hourly basis; (2) moving-average crossover on
high-volume, volatile stocks/ETFs, with decisions slow enough to execute by hand.

**Data.** Yahoo Finance hourly bars with real volume, Dec 2023 - Dec 2026, for
the 150 most-traded NSE symbols by median turnover in Oct-Dec 2023 (chosen
before the test period; NSE bhavcopy, `lavish5555/nse-intraday-parquet`) plus
NIFTYBEES and BANKBEES: 148 stocks and 2 ETFs, ~708 sessions each. Tata Motors
DVR (delisted 2024) has no Yahoo data; Eternal (Zomato), LTIMindtree, Tata
Motors (TMPV) and Swan only have hourly history from their renames or demerger.
Data repairs:
* Yahoo reports zero volume on the 09:15 bar. It is rebuilt as the daily total
  minus the other six bars. Yahoo's daily volume is split-adjusted and its
  hourly volume is not, and its split list misses some bonuses (Bajaj Finance
  2025), so the unit factor is measured at each event and snapped to Yahoo's
  ratio when within 30% of it.
* Hourly prices are put on the adjusted daily scale.
* Check against an independent 1-minute source with volume
  (`AI-king/NSE_stock_data_1min_frame`: RELIANCE, TCS, BHARTIARTL, Aug 2023 -
  Mar 2026): hourly closes within 0.05% on 92-96% of bars (98-99.7% within
  0.2%); volume on bars 2-7 identical; rebuilt 09:15 volume median 1.03-1.05x
  the real one (p10-p90 1.02-1.12; the daily total includes the closing
  session). The opening hour carries ~24% of the day's volume.

**Method.** Every decision is taken on an hourly close and filled at the next
bar's open with 0.05% slippage, so no fast execution is needed. Intraday trades
(MIS, long and short) are flat at the 15:15 open, with at most 3 positions of
Rs 80,000 (4.8x on Rs 50,000). Swing trades (delivery, long only) hold at most 3
positions of Rs 16,666. Charges are as in rounds 8 and 9. Universe each day,
from the previous evening: top 40 or 150 by 20-day turnover; optionally the more
volatile half by ATR%; optionally "in play" (cumulative volume >= 1.5x its
20-day norm for the same bars; it also ranks signals when the book is full).
In-sample Mar 2024 - Jun 2025, held back Jul 2025 - Dec 2026. Pass rule fixed
before the run: in-sample n >= 150, PF >= 1.3, PF without the 5 best trades
>= 1.2, and at least 2 of 3 half-years with PF > 1.

| Family (settings) | Rule | Median PF in-sample (gross) | Median gross bps/trade | Median PF held back | Pass in-sample |
|---|---|---|---|---|---|
| VWAP trend (64) | hourly close crosses session VWAP (optional 0.25 ATR margin, 2-bar confirm, 0.5 ATR stop); exit on close back through VWAP | 0.84 (0.99) | -0.4 | 0.79 | 0 |
| VWAP pullback (32) | trend day (drift > 0.3/0.6 ATR, mostly above VWAP); bar dips to VWAP and closes above | 0.89 (1.05) | 2.9 | 0.75 | 0 |
| VWAP fade (48) | close > 0.5-1 ATR from VWAP, optional reversal bar; target VWAP, stop 0.5 ATR | 0.34 (0.39) | -49.8 | 0.44 | 0 |
| VWAP extension, follow-up (48) | the fade's mirror: buy a fresh stretch above VWAP + z ATR (added after seeing the fade) | 0.88 (1.04) | 2.1 | 0.74 | 0 |
| Hourly MA crossover, intraday (256) | EMA or volume-weighted MA, 3/8, 5/13, 8/21, 13/34; optional VWAP-side filter, 1 ATR stop | 0.86 (1.01) | 0.5 | 0.80 | 0 |
| Hourly MA crossover, swing (192) | same crosses, long only, hold to the opposite cross or 5/20 days; optional VWAP or 50-day trend filter | 0.78 (1.15) | 20.4 | 0.69 | 0 |

Nothing passes, and no setting has PF > 1.3 in both periods. The closest is the
brief's own combination: a 5/13 volume-weighted MA cross on the hourly chart,
taken only on the VWAP side, in the volatile half of the 40 most-traded stocks,
on in-play days. In-sample it has PF 1.51 (209 trades, 39 bps gross a trade,
3 of 3 half-years positive); held back, PF 1.00 (244 trades, 9 bps gross, PF
without the 5 best 0.79). Its neighbours fall to 0.80-0.95 held back. Swing
crossovers keep ~20 bps gross a trade, but delivery charges on Rs 16,666
positions (Rs 20 a order, DP, 0.2% STT) take ~50 bps. As in round 9, the
intraday gross edges are a few bps against ~14 bps of round-trip costs (charges
plus slippage). The long-history (2015-2022, Tiru8055) check planned for any
crossover passer was not run, since none passed.

## Round 11: the round-10 candidate rebuilt as in-play first-hour momentum (`inplay.py`)

**Why this rule.** The round-10 candidate's trades were almost all entered at
10:15 after a first-hour signal, on high relative volume, and held to the 15:15
time exit (IS 64 bps gross at the 10:15 entry; later entries added nothing).
That is the structure of opening-range momentum on "stocks in play" (Zarattini,
Barbon & Aziz 2024), so the rule was rebuilt on that template with the paper's
settings, rather than tuned on the held-back months already seen.

**Rule.** At 10:15, take stocks whose first-hour volume is >= rvmin x its 14-day
average for that hour, rank them by that ratio, and keep the top k. Trade in the
direction of the first-hour candle at the 10:15 open (market), with a stop s x
ATR and an exit at the 15:15 open. Optional: VWAP-side confirmation and a VWAP
exit. Rs 2.4 lakh of exposure split over k positions; 0.05% slippage on market
fills, 0.10% on stops; full MIS charges.

**Clean test.** A holdout universe never looked at before: ranks 151-300 by the
same Oct-Dec 2023 turnover ranking (140 of 150 have Yahoo data; IDFC, GMR
Infra, Piramal Enterprises and 7 others were renamed or delisted). Verdict
criteria fixed before the run: the paper settings L reach PF >= 1.3 on the
holdout (>= 200 trades, >= 4 of 6 half-years positive), and a monthly
walk-forward (the best trailing-12-month setting, traded the next month)
reaches PF > 1.2 on both universes.

| Test, Mar 2024 - Dec 2026 | Main universe A (149 stocks) | Holdout B (139 stocks) |
|---|---|---|
| L: paper settings (k=3, stop 0.1 ATR, rv >= 1) | PF 0.68, 2,032 trades, stop hit 82% | PF 0.67, 2,032 trades, 0 of 6 half-years positive |
| 192-setting neighbourhood | median PF 0.86; 11% > 1; 0% > 1.3 | median PF 0.74; **0% > 1** |
| Best single setting | PF 1.09 (k=1, no stop, VWAP confirm) | PF 0.91 |
| Walk-forward, Mar 2025 - Dec 2026 | PF 0.94 (452 trades) | PF 0.80 (793 trades) |

Fails on every criterion. On hourly bars the paper's 0.1 ATR stop is noise
(hit on ~82% of trades). Wider stops or none do best but never reach PF 1.1,
and on the untouched stocks no setting is profitable. The round-10 candidate's
in-sample PF of 1.51 was a selection effect. Together with rounds 9 and 10,
intraday first-hour, VWAP and moving-average rules on NSE stocks and ETFs at
hourly resolution show no edge net of retail costs.

## Round 12: momentum rebuilt for PF, Sharpe, CAGR and drawdown together (`mom2.py`, `mom2_study.py`)

Targets set by the owner: trade PF > 1.2, Sharpe > 1, CAGR > 50%, max drawdown < 20%, Rs 50,000.

**Engine.** A daily mark-to-market portfolio simulation of round 8's family:
compounding, whole shares, delivery charges per order, 0.1% slippage per fill,
decisions on the close and orders at the next open. Its books balance to the
rupee (final equity = capital + realised + open P&L). Building blocks:
* entry score: momentum (63/126/252 days), volatility-adjusted momentum,
  regression trend strength, 52-week-high proximity, a blend; universe top
  100/200/300; stock-above-SMA and absolute-momentum filters
* hold: 3-10 names, monthly / bi-weekly / weekly rebalance, rank buffer
* risk management: index or breadth regime (at rebalance or daily),
  volatility targeting, inverse-volatility sizing, GOLDBEES / LIQUIDBEES / cash
  when risk-off, optional margin (MTF) at 15%/yr
* exit: rank, trailing stop (%, ATR), close below SMA 50/100, daily regime exit

**Data fix found on the way.** The round-8 split adjustment missed bonuses and
splits whose first print moved more than 3% from the factor (BSE 2:1 bonus
2022, ADANIPOWER 1:5 2025, NYKAA 5:1 2022, ...) and GOLDBEES' 1:100 unit split
(Dec 2019); they appeared as overnight crashes. A second pass adjusts falls below
0.6x that are within 8% of a standard factor (65 such drops remained in the
universe before, 7 after: demergers and a special dividend, left as real). The
whole study was re-run on the corrected data; the figures below are from that run.

**Method.** Stage A: one block changed at a time from the round-8 baseline,
scored against each target separately. Stage B: 6,000 random combinations.
Selection on in-sample (Jul 2018 - Dec 2022) only: among combinations meeting
PF > 1.2, Sharpe > 1 and DD > -20%, the highest CAGR / drawdown; then its
one-step neighbourhood. The held-back period (Jan 2023 - Aug 2026) was used
once, to evaluate.

* Stage A: volatility-adjusted momentum is the strongest single block. Stops,
  faster rebalancing and volatility targeting hurt or do nothing; 3 names alone
  look best in-sample and lose held-back.
* Stage B: in-sample, 23 of 6,000 meet PF + Sharpe + DD; **none meets all four
  targets (no combination reaches CAGR 50% with DD < 20%)**; best Calmar 2.57.
* The in-sample winner's family is a plateau. Among one-step neighbours, 20 of
  30 (3-name core) and 23 of 29 (5-name core) meet PF + Sharpe + DD held-back.
  Removing the volatility adjustment (DD to -33 / -37%), the gold leg (CAGR -10
  points) or the 100-day exit breaks it.

**Chosen rules** (4 names, between the 3- and 5-name cores, for diversification):
* Month start, universe: top 200 by 60-day median traded value, above its
  200-day SMA, positive 6-month momentum.
* Rank by 12-1 month return / 63-day volatility. Hold the top 4 (keep a holding
  while it ranks in the top 12), weighted by inverse volatility.
* Daily: sell a holding that closes below its 100-day SMA or 25% under its
  highest close since entry.
* Daily: if fewer than half of the top 200 are above their 200-day SMA, sell
  every stock and hold GOLDBEES; re-enter at the next month start.

| Final rules | PF | Sharpe | CAGR | Max DD | Trades |
|---|---|---|---|---|---|
| In-sample Jul 2018 - Dec 2022 | 2.63 | 1.55 | 30.7% | -14.2% | ~75 |
| **Held back Jan 2023 - Aug 2026** | **2.60** | **1.51** | **30.1%** | **-17.2%** | 73 |
| Continuous Jul 2018 - Aug 2026 | 2.68 | 1.55 | 31.1% | -17.7% | 170 |
| Held back, slippage 0.25% | 2.40 | 1.43 | 28.4% | -18.2% | 72 |
| Held back, zero brokerage | 2.76 | 1.57 | 31.6% | -16.5% | 73 |
| Held back, MTF 1.25x / 1.5x / 2x | 2.43 / 2.43 / 2.13 | 1.41 / 1.37 / 1.14 | 34.2 / 39.3 / 40.5% | -20.3 / -23.7 / -32.4% | |
| NIFTYBEES buy & hold, Jul 2018 - Aug 2026 | | 0.82 | 12.1% | -36.3% | |

Starting in any quarter from Jul 2018 to Jan 2021 gives CAGR 27-40% and
drawdown -17.7 to -18.3%. Year by year (unlevered): 2018 -3%, 2019 +2%, 2020
+94%, 2021 +78%, 2022 -4%, 2023 +67%, 2024 +9%, 2025 +30%, 2026 to Aug +13%.

**Against the targets:** PF, Sharpe and drawdown are met in both periods.
CAGR 50% is not met. Leverage buys CAGR only by giving up the drawdown limit
(1.75-2x reaches 45-50% in-sample but only ~41% held back, with drawdowns of
27-32%). No configuration of the 6,000 reaches all four even in-sample.

**Caveats.**
* Profits are lumpy: three flat or negative years out of nine, and most of the
  gain is in 2020, 2021 and 2023.
* ~9 trades a year, so PF has wide error bars (PF without the 5 best trades is
  1.6 at 1.5x).
* About a third of CAGR comes from the gold leg (the strategy holds GOLDBEES
  ~30% of the time), in a period when gold returned ~20%/yr; with cash instead,
  held-back CAGR is ~21%.
* The rules were picked from 6,000 configurations; the held-back period had been
  seen in round 8 (year-by-year), though not used for this selection.
* Data ends Aug 2026. Dividends are not credited (conservative).
* MTF needs broker-approved stocks and margin maintenance.

## Round 13: raising CAGR / max drawdown toward 3 (`mom2.py` blocks, `sleeves.py`)

Owner's target: CAGR at least 3x the max drawdown (round 12: 30.1% / 17.2% =
1.75 held back, 2.16 in-sample).

**Diagnosis.** Of nine drawdowns deeper than 8% (Jul 2018 - Aug 2026), only
Feb-Mar 2020 was a market crash. The others (2019, 2022, Feb-Jun 2024, Aug 2024 -
Jan 2025) came while NIFTY was flat or rising: momentum names reversing in a
4-stock book. Market filters cannot see these.

**New drawdown blocks** (engine switches; defaults reproduce round 12 exactly).
Each was tested from the round-12 rules, CAGR / max DD in-sample -> held back:

| Block | In-sample | Held back |
|---|---|---|
| Round-12 rules | 2.16 | 1.75 |
| Immediate move to gold / re-entry on a regime flip | 1.12 | 1.86 |
| Refill slots freed by exits mid-month | 1.03 | 1.16 |
| Drawdown brake (half exposure below -8% from peak) | 1.50 | 1.40 |
| Strategy-volatility targeting (20%) | 1.80 | 1.86 |
| Breadth hysteresis 0.55 / 0.45 | 1.76 | 1.68 |
| Breadth on the 100-day SMA | 2.64 | 1.73 |
| Gold only in its own uptrend, else liquid fund | 1.56 | 1.75 |
| **20% of capital held in gold permanently** | **2.20** | **2.33** |

**Sleeves** (separate sub-accounts within the Rs 50,000, whole shares each, no
transfers):
* Momentum variants correlate 0.76-0.94 with each other, so mixing them adds
  little.
* Gold correlates 0.29-0.41 with them.
* A cross-asset ETF rotation (broad Indian indices, Nasdaq-100 (N100 stitched to
  MON100), S&P 500, Hang Seng, gold, silver, sector ETFs; best of 96 in-sample
  settings) correlates 0.48 but is weak alone (in-sample CAGR / DD 1.27, held
  back 0.81; it held silver into the Jan-Feb 2026 crash) and never improved a
  combination.
* 174 combinations, chosen by in-sample CAGR / DD with PF > 1.2 and Sharpe > 1:
  **none reaches 3 in-sample.** The best is 80% stock momentum + 20% GOLDBEES
  held permanently; its neighbours (70/30, 60/40) are close.

| Account | Period | PF | Sharpe | CAGR | Max DD | CAGR / DD |
|---|---|---|---|---|---|---|
| Round-12 rules alone | held back 2023-26 | 2.60 | 1.51 | 30.1% | -17.2% | 1.75 |
| **80% momentum + 20% gold** | in-sample 2018-22 | 2.66 | 1.59 | 28.4% | -12.1% | 2.35 |
| **80% momentum + 20% gold** | **held back 2023-26** | **2.59** | **1.64** | **29.3%** | **-14.4%** | **2.03** |
| 70% + 30% gold | held back | 2.55 | 1.72 | 29.5% | -13.3% | 2.23 |
| 60% + 40% gold | held back | 2.38 | 1.68 | 28.3% | -12.6% | 2.25 |
| 80/20, continuous | Jul 2018 - Aug 2026 | 2.69 | 1.61 | 29.7% | -16.0% | 1.86 |
| 60/40, continuous | Jul 2018 - Aug 2026 | 2.64 | 1.63 | 27.3% | -13.9% | 1.96 |

Rolling 3-year windows of the 80/20 account (starts every six months from Jul
2018 to Jul 2023): CAGR / DD 3.2-4.0 for windows starting 2018-2020, 1.4-2.9
afterwards.

**Verdict.** A ratio of 3 is reached only in some 3-year windows (those
containing 2020-21). Over the held-back period and over the full eight years the
ratio is about 2. The gold sleeve lifts the ratio by cutting drawdown more than
CAGR. Every other drawdown device tried costs more return than it saves. The
gold weight is a trade-off along a flat ridge (more gold: lower drawdown and
slightly lower CAGR). Caveat: gold rose ~20%/yr over 2018-26, so the gold
sleeve's contribution is flattered by its period.

## Round 14: the 30-minute VWAP rule, alone and inside the momentum portfolio (`vwap30.py`, `mom2.py`)

**Rule tested (as specified by the account owner).** 5-minute bars; rolling VWAP of the last 60 minutes
(12 bars). At each 30-minute candle close (09:45 ... 15:15): close above the VWAP -> long, below -> sell
(exit a long, or go short intraday). Exit on the opposite signal, an initial stop or a trailing stop.
Target chosen per stock on a training split. Fill at the next 5-minute open plus 0.03% slippage; stops and
targets watched on 5-minute bars (stop assumed first when both are in one bar); intraday square-off 15:20.

**Data.** The only free minute data with volume found: AI-king 1-minute bars for RELIANCE, TCS and
BHARTIARTL, 2023-08-10 to 2026-03-09 (its NIFTY and BANKNIFTY files have no volume; Yahoo keeps 5- and
30-minute bars for 60 days only). Train 2023-08-10..2024-12-31, test 2025-01-01..2026-03-09.

**Grid.** 2,048 settings per stock (6,144 runs): mode {intraday long+short, intraday long only, long only
held overnight on delivery} x band around the VWAP {0, 0.1, 0.2, 0.4%} x stop {none, 0.5, 1, 2%} x
trailing stop {none, 0.5, 1, 2%} x target {none, 1, 2, 4%} x re-entry {any time, only after the signal
flips} x VWAP window {reset daily, continuous}.

| | Result |
|---|---|
| Settings with PF > 1 | 1.2% in training, 0.9% in test |
| Median PF by stock and mode | 0.46-0.63 training, 0.39-0.50 test |
| Best per stock/mode on training Calmar -> test | 8 of 9 lose in test; the one winner (RELIANCE, delivery, PF 0.75 in training) is luck |
| Raw edge of the bare rule (no stops, no slippage) | -0.7 to +2.7 bps per trade unbanded; +1 to +16 bps with a 0.4% band in training, -8 to +7 in test |
| Cost per round trip | 8.2 bps charges + ~6 bps slippage |

The signal flips 2-3 times a day per stock, and its edge before costs is about zero, so the costs decide
the result. This matches rounds 9-11.

**As an intraday buy-timing tool** (wait for the first 30-minute close above the VWAP instead of buying at
the open): +1.9 to +4.2 bps better than the open, -2.9 to +4.1 bps vs the close. With about 20 momentum
buys a year this is worth under 0.1% CAGR, which is noise.

**Moved to daily bars inside the momentum + 20% gold portfolio** (rolling n-day VWAP from bhavcopy
volume; sell a holding that closes below it, optionally re-buy when it closes back above; or buy only names
above it). 41 variants, n in {3, 5, 10, 20, 50} days:

| Variant | Train 2018-22 Calmar | Test 2023-26 PF | CAGR | Max DD | Calmar |
|---|---|---|---|---|---|
| None (round 13 reference) | 2.20 | 3.27 | 30.7% | -13.2% | **2.33** |
| Best on training: buy only above 3-day VWAP + sell 5% below 50-day VWAP | 2.35 | 2.55 | 28.6% | -17.4% | 1.65 |
| Second: sell 5% below 50-day VWAP, re-buy above | 2.27 | 2.77 | 28.8% | -13.9% | 2.07 |
| Sell below 20-day VWAP | 1.09 | 1.77 | 16.1% | -23.0% | 0.70 |
| Sell below 5-day VWAP, re-buy above | -0.20 | 0.77 | -12.9% | -43.4% | -0.30 |

Short VWAP exits whipsaw a momentum book (hundreds of extra delivery round trips); slow ones act like the
100-day SMA exit already in the strategy. None improves the held-back Calmar.

**Conclusion.** The rule does not reach 1:3 and does not help the momentum portfolio get there. It loses
on its own after costs, and every way of adding it to the momentum strategy lowers held-back Calmar from
2.33. Limits: only three mega-cap stocks have the minute data with volume, over 2.6 years.

## Round 15: optimising momentum + gold without rebalance-day luck (`mom3.py`, `forward.py`, `mom2.py`)

**1. Rebalance-day luck.** Rounds 12-13 rebalanced on the first trading day of each month, which turned out
to be one of the best days. The round-13 strategy over all 19 possible monthly rebalance days:

| | Train 2018-22 Calmar | Test 2023-26 Calmar | 2018-26 Calmar | 2018-26 CAGR |
|---|---|---|---|---|
| 1st trading day (as reported) | 2.20 | 2.33 | 2.11 | 28.4% |
| Mean of 19 days | 1.73 | 1.88 | 1.56 | 26.6% |
| Worst day | 1.01 | 1.08 | 1.06 | 21.2% |

From here every setting is scored by its mean over 5-10 rebalance days. Weekly rebalancing has the same
problem by weekday (Mondays were best: Calmar 2.65 vs a 1.89 mean over weekdays).

**2. Data fix.** About 29 ETFs (liquid funds, gold, silver, index ETFs) rank in the 300 most traded symbols
and were eligible as stocks. Return / volatility makes a liquid fund look like the best momentum stock:
LIQUIDCASE was bought three times after 2023, at up to half the account. `stocks_only=True` removes them
(by name, by tracking an ETF with return correlation > 0.95, or near-zero volatility). Training years are
unaffected (these ETFs listed later); 2023-26 results improve slightly, as the liquid fund had been taking
stock slots. Rounds 12-14 conclusions stand; their 2023-26 figures included this.

**3. New blocks** (one at a time, mean over 5 rebalance days, on the round-13 strategy):

| Block | Train Calmar | Test Calmar | Kept? |
|---|---|---|---|
| Reference | 1.58 | 1.82 | |
| 3 stocks (buffer 3) instead of 4 | 2.05 | 1.76 | yes (plateau, below) |
| Gold core 30% / 40% instead of 20% | 1.67 / 1.73 | 2.10 / 1.83 | yes |
| No absolute-momentum filter | 1.53 | 2.27 | yes in combination |
| Residual momentum (net of NIFTY beta) | 1.72 | 1.38 | no |
| Average of 126/189/252-day ranks | 1.89 | 1.41 | no |
| Smoothness filter (information discreteness <= 0) | 1.65 | 1.94 | neutral |
| Correlation cap between holdings 0.5-0.7 | 1.53-1.58 | 1.64-1.81 | no |
| Volatility cap 35-60% | 0.53-1.56 | 1.43-1.59 | no |
| Exposure scaled with breadth (25% steps) | 0.68 (1st-day only) | 0.90 | no |
| Weekly / fortnightly rebalance | 1.50 / 1.44 | 1.65 / 1.36 | no |
| 100-day breadth, 200-day SMA exit, top 300 | 1.80-2.01 | 1.34-1.61 | no (test falls) |

The combination grid (96 settings) and a plateau grid (48 settings, 10 rebalance days each) found a broad
plateau: 3 stocks, buffer 2.5-4, gold core 30-40%, no absolute-momentum filter. The pick is its centre:
**k=3, buffer 3, gold core 35%, no absolute momentum, stocks only** (otherwise the round-12 rules:
ramom 252/21, top 200, breadth regime with GOLDBEES risk-off, inverse-volatility weights, 25% trailing
stop, 100-day SMA exit, monthly).

**4. Results** (mean over 10 rebalance days; stocks only for both):

| | Train Calmar | Test Calmar | 2018-26 CAGR | Max DD | Calmar | Sharpe | PF |
|---|---|---|---|---|---|---|---|
| Round-13 rules | 1.70 | 2.08 | 29.0% | -18.4% | 1.65 | 1.60 | 2.52 |
| **Round 15** | **2.10** | **2.71** | **33.8%** | **-16.4%** | **2.15** | **1.84** | **3.39** |
| Round 15, slippage 0.25% | 1.95 | 2.64 | 32.6% | -16.7% | 2.03 | 1.79 | 3.22 |
| Round 15, risk-off to a liquid fund | 1.21 | 1.50 | 18.5% | -15.9% | 1.20 | 1.35 | 2.35 |

Deployable form, capital split into staggered tranches (2018-26, one continuous run):

| Round 15 | Brokerage | CAGR | Max DD | Calmar | Sharpe | PF |
|---|---|---|---|---|---|---|
| 1 book, 1st trading day (lucky day) | Rs 20 | 37.4% | -12.7% | 2.95 | 1.98 | 3.88 |
| 3 tranches (days 1, 8, 14) | Rs 0 | 33.8% | -13.0% | 2.60 | 1.95 | 3.38 |
| 3 tranches | Rs 20 | 31.4% | -13.0% | 2.41 | 1.83 | 3.11 |
| 4 tranches | Rs 0 | 34.2% | -14.2% | 2.40 | 1.99 | 3.64 |

With 3 tranches every calendar year 2018-26 was positive (+1% in 2018 and +3% in 2022 the weakest; +69%
in 2020 and +62% in 2023 the best); the worst drawdown inside any year was 11-13%.

**5. Forward check on unseen data** (6 Aug - 11 Dec 2026, Yahoo daily bars spliced after the bhavcopy;
rules frozen before running it). NIFTYBEES +5.7%, GOLDBEES -12.6%.

| Strategy | Return | Max DD |
|---|---|---|
| Round 15, 3 tranches, running since 2018 | -4.9% | -18.9% |
| Round 15, 1 book, running since 2018 | -8.7% | -20.3% |
| Round 15, fresh start 6 Aug (mean of 5 rebalance days) | -11.3% | -19.9% |
| Round-13 rules, 3 tranches | -4.4% | -17.0% |

The breadth signal went risk-off on 5 Oct and put most of the account into gold, which then fell ~17%; it
went back to stocks on 2 Dec. Four months is too short to judge the strategy, but the drawdown is already
deeper than any in the 2018-26 backtest, and it came from the known weak point: the gold leg, which earned
about 20% a year in the backtest. Nothing was tuned on this window.

**Conclusion.** Removing rebalance-day luck and the ETF contamination, round 15 improves the strategy's
honest Calmar from about 1.65 to 2.15 (2.4-2.6 with tranches) in the backtest. The first months of truly
unseen data were a loss with a ~19% drawdown, so the backtest figures should be treated as optimistic.

## Round 16: fixing the gold risk-off leg and pushing CAGR (`mom4.py`, `mom2.py`)

**Problem.** In the Aug-Dec 2026 forward window the strategy went risk-off into gold on 5 Oct, just before
gold fell ~17%: round 15 lost 4.9-15% with a drawdown of ~19-21%. Brief: drawdown under 20%, CAGR above 40%.

**Method.** Scored as the deployable product: 3 tranches (rebalancing on trading days 1, 8, 14), zero
brokerage unless stated, stocks only. Periods: train 2018-07..2022-12, test 2023-01..2026-08 (seen before),
and the forward window 2026-08-06..2026-12-11. The forward window motivated this round, so it is reported
but is no longer a clean test, and nothing was chosen on it.

**Safe-asset rules** (`safe` in mom2.py; 61 settings): gold only while above its 50/100/200-day SMA, or
while its 63/126-day return beats the liquid fund's, else LIQUIDBEES; or the best of gold / 10-year gilt ETF
(SETF10GILT) / liquid fund; checked monthly or daily; the permanent gold core following the rule or not.
A gold trend filter costs little in the backtest and would have avoided most of the forward loss:

| 3 tranches | 2018-26 CAGR | Max DD | Calmar | Forward return | Forward DD |
|---|---|---|---|---|---|
| Round 15 (35% gold core, gold always) | 33.8% | -13.0% | 2.60 | -15.2% | -21.0% |
| 20% core, gold always | 37.0% | -13.9% | 2.65 | -14.1% | -20.2% |
| 20% core, gold only above its 200-day SMA | 35.4% | -13.8% | 2.57 | -2.9% | -9.0% |
| No core, gold always | 40.7% | -16.5% | 2.46 | -13.2% | -20.6% |
| **No core, gold only above its 200-day SMA** | **39.2%** | **-16.8%** | **2.34** | **-2.2%** | **-10.1%** |

Daily re-checks, momentum rules and the gilt ETF did no better than the 100/200-day SMA rule (the two SMA
lengths are interchangeable). Forward returns here are from a fresh start on 6 Aug.

**CAGR push** (72 settings: margin 1.0-1.5x at 15%/yr, 2 or 3 stocks, gold core 0-20%):
- 2 stocks reach 45-58% CAGR, but a single book on an unlucky rebalance day draws down 45-77%; rejected.
- 3 stocks with 1.3x margin and a 20% gold core: 43.0% CAGR, -16.9% DD at zero brokerage, but margin
  orders carry brokerage; at Rs 20 per order it is 39.6% CAGR, -18.6% DD, i.e. no better than no margin.
- The pick uses no margin.

**Round 16 pick:** round 15 rules (3 stocks, ramom 252/21, top 200, stocks only, breadth regime, monthly,
3 tranches) with **no permanent gold core** and risk-off money in **GOLDBEES only while gold is above its
200-day SMA, else LIQUIDBEES**. Variant: a 10% gold core under the same rule, for a lower drawdown.

| 3 tranches, 2018-07..2026-08 | CAGR | Max DD | Calmar | Sharpe | PF | Train CAGR | Test CAGR |
|---|---|---|---|---|---|---|---|
| Round 16, Rs 0 brokerage | 39.2% | -16.8% | 2.34 | 1.74 | 2.52 | 31.3% | 50.8% |
| Round 16, Rs 20 brokerage | 36.4% | -17.6% | 2.07 | 1.64 | 2.39 | 27.8% | 47.0% |
| Round 16, slippage 0.25% | 36.7% | -17.3% | 2.13 | 1.65 | 2.37 | 28.7% | 48.4% |
| Round 16 + 10% gold core | 37.0% | -15.3% | 2.42 | 1.78 | 2.69 | 28.8% | 49.1% |

Over 7 different sets of tranche days: CAGR 37.5-42.3% (mean 39.7%), max DD -16.0 to -20.3% (mean -17.2%);
with the 10% core, CAGR 37.6% mean / 34.9% worst and max DD -15.6% mean / -17.8% worst. Yearly (round 16): 2018 -3.0%, 2019 +9.1%,
2020 +96.7%, 2021 +63.9%, 2022 -0.3%, 2023 +90.0%, 2024 +6.7%, 2025 +42.2%, 2026 to Aug +48.6%; worst
drawdown inside any year -16.8%. Forward window (fresh start 6 Aug): -2.2%, max DD -10.1%, against NIFTYBEES
+5.7% and GOLDBEES -12.6%.

**Conclusion.** The gold trend filter fixes the specific failure seen after August at little backtest cost.
CAGR averages about 40% with drawdowns of 16-20% in the backtest, but it is lumpy: three flat-or-down years
(2018, 2022, 2024 at +7%) and most of the gain in 2020, 2021, 2023 and 2025. The 2018-22 training years
alone give about 31%; the 2023-26 years, seen in earlier rounds, give about 50%.

## Round 17: consistency and low drawdown (`mom5.py`)

**Brief.** Steadier results and a much lower drawdown than round 16 (39% CAGR, -17% DD, flat 2018/2022).
New metrics: worst rolling 12-month return, share of 12-month windows ending positive, share of positive
months, worst calendar year, longest time under water, Ulcer index.

**Stage A: making the momentum sleeve itself smoother** (round 16, 3 tranches, 23 variants). Its drawdown
floor is about -15 to -17% whatever is changed. More stocks makes it worse (k=6: -22.5%, k=8: -23.4%).
Volatility targeting on its own returns (svt 0.15-0.25) improves the worst 12 months (-11.6% -> -6.7 to
-10.0%) and positive 12-month windows (91% -> 93-96%) for 2-7 points of CAGR; stricter regime, tighter or
ATR stops and faster SMA exits all do worse.

**Stage B: mixing sleeves**, rebalanced monthly (0.15% cost on the traded amount): momentum (round 16),
gold-trend (GOLDBEES while above its 200-day SMA, else cash), an ETF trend basket (index / gold / silver /
US / Hong Kong ETFs each held while above its 200-day SMA, inverse-volatility weights) and cash at 4.5% a
year. Daily-return correlations: momentum vs gold-trend 0.18, vs ETF basket 0.38, vs cash 0. Weights in 5%
steps (1,771 mixes), chosen on 2018-22 only as the highest CAGR under a drawdown cap. The ETF basket never
earned a weight. Picks:

| 2018-07..2026-08 | CAGR | Max DD | Calmar | Sharpe | Worst 12m | 12m windows > 0 | Months > 0 | Longest under water |
|---|---|---|---|---|---|---|---|---|
| Steady: 30% momentum / 35% gold-trend / 35% cash | 20.1% | -10.8% | 1.86 | 1.97 | -1.7% | 99% | 72% | 171 days |
| Balanced: 65% momentum / 35% gold-trend | 32.9% | -12.8% | 2.57 | 1.90 | -5.5% | 96% | 69% | 217 days |
| Round 16 alone | 39.4% | -16.8% | 2.34 | 1.74 | -11.6% | 91% | 62% | 196 days |

Train 2018-22 / test 2023-26: steady 15.4% (-5.9%) / 26.2% (-10.8%); balanced 25.0% (-11.6%) / 43.8%
(-12.6%). The test drawdown is larger than the train drawdown the weights were chosen for. Forward window
(6 Aug - 11 Dec 2026): steady -0.3% (DD -5.3%), balanced -1.6% (DD -9.1%), round 16 -2.2% (DD -10.1%).

Yearly (2018 is July-December):

| | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 to Aug |
|---|---|---|---|---|---|---|---|---|---|
| Steady | -1.5% | +10.9% | +39.3% | +22.0% | +2.6% | +29.8% | +10.8% | +36.9% | +17.2% |
| Balanced | -3.3% | +12.4% | +73.9% | +42.9% | +1.1% | +60.2% | +11.7% | +52.4% | +33.9% |
| Round 16 | -3.0% | +9.1% | +96.7% | +63.9% | -0.3% | +90.0% | +6.7% | +42.2% | +48.6% |

**Gold stress.** Gold-trend earned 18.6% a year in 2018-26. With 10% a year taken off gold's return while
held: steady 16.6% CAGR, -11.2% DD, worst 12 months -4.7%; balanced 29.1%, -13.2%, -8.4%.

**Conclusion.** Mixing the momentum strategy with trend-filtered gold and cash is what lowers the
drawdown: halving the momentum share roughly halves the drawdown and the worst 12 months, and raises the
share of positive 12-month windows to 96-99%. The cost is CAGR, about 6-7 points per 3 points of drawdown.
Weak years (2018, 2022) stay weak in every mix, just smaller.

## Reproduce

```bash
export MERIDIAN_DATA=/path/to/data      # hf/thetrademarkk/..., hf/rissin/...
python -m research.study_families SENSEX ABCE   # stage 1 screen
python -m research.study_e_grid SENSEX          # stage 2, family E grid
python -m research.study_oos SENSEX             # stage 3, held-back period
python -m research.study_e0                     # stage 4, expiry-day only, both indices
python -m research.study_e_itm                  # stage 5, moneyness x DTE, one lot
python -m research.study_positional             # round 2, multi-day on monthly options
python -m research.validate_gk_port             # round 3, port vs the owner's GK markers
python -m research.study_gk_sensex              # round 3, GK v19.1 on NIFTY and SENSEX
python -m research.opt_stage1                   # round 4, entry search (GK exits)
python -m research.opt_stage2 SENSEX            # round 4, joint entry x contract x exit search
python -m research.opt_stage3                   # round 4, SENSEX and NIFTY together
python -m research.opt_stage3_bnf               # round 4, BANKNIFTY (+ NIFTY pairing)
python -m research.opt_bnf_full                 # round 6, BANKNIFTY every day of the month (Upstox)
python -m research.study_stocks && python -m research.analyze_stocks   # round 6, NIFTY 50 stock options
python -m research.features SENSEX NIFTY && python -m research.study_features   # round 7, option-chain screen
python -m research.ml_walkforward eod && python -m research.ml_robust && python -m research.ml_ensemble   # round 7, ML
python -m research.study_equity && python -m research.momentum && python -m research.momentum_checks   # round 8, equities
python -m research.study_etf                    # round 9, index ETFs intraday
python -m research.stock_intraday && python -m research.gapfade_checks && python -m research.gapfade_minute   # round 9, stock gap fade
python -m research.hourly fetch && python -m research.hourly splits && python -m research.hourly check   # round 10 data
python -m research.hourly_algo study && python -m research.hourly_algo ext   # round 10, hourly VWAP / MA crossover
python -m research.hourly fetch_b && python -m research.inplay   # round 11, in-play first-hour momentum, holdout universe
python -m research.mom2_study a && python -m research.mom2_study b && python -m research.mom2_study c && python -m research.mom2_study d   # round 12
python -m research.sleeves && python -m research.sleeves 3   # round 13, sleeves (momentum variants, gold, ETF rotation)
python -m research.vwap30 study && python -m research.vwap30 edge && python -m research.vwap30 timing && python -m research.vwap30 overlay   # round 14
python -m research.mom3 a && python -m research.mom3 b && python -m research.mom3 d   # round 15
python -m research.forward build && MERIDIAN_DATA=/home/user/meridian_fwd python -m research.forward eval   # round 15 forward check
MERIDIAN_DATA=/home/user/meridian_fwd python -m research.mom4 a && MERIDIAN_DATA=/home/user/meridian_fwd python -m research.mom4 b && MERIDIAN_DATA=/home/user/meridian_fwd python -m research.mom4 c   # round 16
MERIDIAN_DATA=/home/user/meridian_fwd python -m research.mom5 a && MERIDIAN_DATA=/home/user/meridian_fwd python -m research.mom5 b && MERIDIAN_DATA=/home/user/meridian_fwd python -m research.mom5 c   # round 17
```
