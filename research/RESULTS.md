# Second algorithm: strategy research (Nov 2026)

> **Update, round 8: a strategy that clears PF 1.3 robustly, in a different
> asset class.** Monthly cross-sectional momentum on NSE cash equities
> (delivery), Rs 50,000, survivorship-free universe: 49 of 64 settings have PF
> > 1.3 in both the in-sample (Jul 2017 - Dec 2022) and held-back (Jan 2023 -
> Aug 2026) periods, whole shares and full charges included. Details in
> "Round 8" below. Everything on index and stock options (rounds 1-7) failed,
> and so did intraday VWAP and moving-average trading on 55 stocks/ETFs
> (round 10).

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

## Round 10: the owner's VWAP and moving-average ideas, per security (`minute_bars.py`, `vwap_ma.py`, `study_vwap_ma.py`, `fetch_equity_minute.py`)

**Result: both fail.**
* Of 93,280 security x setting cells, none has PF > 1.3 in both periods.
* The 19 that pass the in-sample rule (all moving-average) have a held-back
  median PF of 0.59, and none of them is above 1.0.
* Before any costs the signals are close to coin flips: median gross PF is
  1.03-1.11, and median gross profit is 0.7-2.4 bps per trade. Charges plus
  slippage are about 20 bps per round trip.
* Even at zero cost, no pooled setting reaches PF 1.3 held back (best gross PF
  1.10 VWAP, 1.19 MA).

**Data.** Upstox 1-minute candles with volume, from the Hugging Face dump
`xxparthparekhxx/indian-stock-market-minute-data` (MIT): Jan 2022 - Nov 2026,
1,188-1,200 sessions per symbol.
* Checks against the dump's own daily candles:
  * Daily high rebuilt from the minutes matches within 0.2% on 98-100% of days
    for 49 of the 55 names.
  * Minute volume sums to 99-100% of daily volume.
  * Six names (TATASTEEL, VEDL, TECHM, MPHASIS, BANKBARODA, CANBK) differ by a
    constant 2-6% scale in older history, a dividend-style adjustment. It is the
    same all day, so it does not affect intraday returns.
  * NMDC's 2024 bonus is caught by the overnight-break guard.
* Universe (55 symbols), chosen on 2021 daily data only: the 30 most-traded
  stocks, the 30 most volatile of the 100 most-traded, plus NIFTYBEES and
  BANKBEES.
* In-sample Jan 2022 - Dec 2024; held back Jan 2025 - Nov 2026.

**The rules tested.**
* **VWAP trend.** 5-minute bars (or 30-minute bars). The last close is compared
  with the rolling VWAP of the last 30/60/120 minutes, read every 5, 15 or 30
  minutes, with an optional dead band of 0/0.1/0.2%. Above the average: buy.
  Below: short, or stay flat (long-only is run too). Entry is on a fresh cross
  only, or whenever flat and the state agrees.
* **Moving-average crossover.** EMA/SMA pairs 5/20, 9/21, 10/50, 20/50 and
  20/100 on 5-minute bars, with an optional filter: signal-bar volume at least
  1.5x its 20-day norm for that time of day.
* **Exits.** The opposite signal; a first-loss stop of 0.5%, 1% or 0.5 x the
  14-day average range; a trailing stop (off, 0.5% or 1%); close at 15:15; no
  entries after 14:45.
* **Target.** One of none, 0.5/1/1.5/2/3%, chosen per security on in-sample
  trades only.
* **Fill and costs.** Next-bar-open fills; intraday (MIS) charges; 0.05%
  slippage per side; whole shares; Rs 50,000 per trade.
* **Grid.** 1,056 VWAP and 640 MA settings x 6 targets x 55 securities.

| | VWAP | MA crossover |
|---|---|---|
| Median PF in-sample / held back (net) | 0.42 / 0.40 | 0.51 / 0.45 |
| Same before any cost (gross) | 1.04 / 1.03 | 1.11 / 1.05 |
| Median gross / net profit per trade | 0.7 / -19.9 bps | 2.4 / -18.2 bps |
| Median trades per security, 3 in-sample years | 2,183 | 294 |
| Cells PF > 1.3 both periods | 0 of 58,080 | 0 of 35,200 |
| Pass in-sample rule -> held-back PF | none pass | 19 pass -> median 0.59, max 0.87 |
| Pooled across securities, best setting in-sample (net) | 0.63 | 0.82 |
| Best security, median net PF in-sample | RBLBANK 0.57 | EMBDL 0.74 |
| Long-only vs long-short (median net held back) | 0.41 / 0.42 | 0.49 / 0.49 |

* **The owner's exact setting** (5-minute bars, 60-minute VWAP, read every
  30 minutes): about 1,840 trades per security in three years (2.5 a day).
  Gross profit 1.1 bps a trade; PF 0.43 in-sample and 0.41 held back (gross
  1.06 / 1.04).
* **Patterns across the grid.**
  * Reading less often, using a longer window or adding a band raises gross
    profit per trade, but never above about 1.7 bps.
  * Volatile names do slightly better than the large caps and ETFs, before and
    after costs.
  * The chosen target was "none" in 32-39% of cells.
* **The 19 in-sample passes.** All are 20/50 or 20/100 crossovers with the
  volume filter, on volatile names, with 40-190 trades each. That is the
  pattern of a few lucky trends in one period.
* **Why this fails.** Round 9's lesson applies again: intraday trend signals
  have a small real edge before costs, but per trade it is a tenth of what
  retail intraday costs take.

## Balanced portfolio rerun in this session (`report_balanced.py`, `forward_upstox.py`)

The "balanced" portfolio (65% momentum, 35% gold) comes from another session, branch
`claude/vigilant-lovelace-jr15n4`, rounds 11-17. Its code is copied here unchanged:
`mom2.py`, `mom2_study.py`, `mom3.py`, `mom4.py`, `mom5.py`, `sleeves.py`,
`report_balanced.py` and `report_balanced.html`. The other session's results
file explains the rules.

* **Momentum sleeve (65%).** Volatility-adjusted 12-month momentum on the top
  200 liquid NSE stocks. Three tranches rebalance on trading days 1, 8 and 14
  of each month. A breadth regime filter moves money into GOLDBEES (while gold
  trends) or LIQUIDBEES when the market is risk-off.
* **Gold-trend sleeve (35%).** GOLDBEES while it is above its 200-day average;
  otherwise cash at 4.5% a year.
* **Mixing.** The two sleeves are rebalanced monthly. The account starts at
  Rs 50,000 on July 2018.

**Data.**
* July 2018 to 5 Aug 2026: the same NSE bhavcopy master the other session
  used (Hugging Face `Abhishek9045/nse-bhavcopy-data`).
* After 5 Aug 2026: Yahoo, which the other session used, is not reachable from
  here. The prices come from the Upstox daily candles in
  `xxparthparekhxx/indian-stock-market-minute-data`, which end 13 Nov 2026.
  They are rescaled to bhavcopy units by the median close ratio over June to
  5 August, the same method as `forward.py`.
* 318 of 320 symbols were found; HEG and ICICIPRULI have no Upstox series.
* The code expects `/home/user/meridian_data` (bhavcopy only) and
  `/home/user/meridian_fwd` (extended). Both are symlinks to the downloaded
  files.

**Reproduction.**
* The daily equity curve matches the other session's report within 0.07% on
  all 2,070 common days, through 13 Nov 2026. Upstox and Yahoo give the same
  forward curve to within Rs 2.
* 359 of the closed trades are identical. The rest differ by one share
  (whole-share rounding) or fall after 13 Nov.
* Round 17's figures on the bhavcopy alone reproduce: CAGR 33.0% (round 17
  said 32.9%), max drawdown -12.8%, Sharpe 1.90, worst 12 months -5.5%.
* A spot-check of 8 trades against raw bhavcopy opens: the buy cost is the
  next open + 0.22% (0.1% slippage plus charges). BSE shows 1/3 of the raw
  price because of its 2:1 bonus adjustment.

| Period (real 65/35 sizing) | CAGR | Max DD | Sharpe | Trade PF | Win | Total |
|---|---|---|---|---|---|---|
| Train Jul 2018 - Dec 2022 | 24.1% | -11.4% | 1.59 | 2.79 | 44% | +163.5% |
| Test Jan 2023 - 5 Aug 2026 (seen while designing) | 43.2% | -12.7% | 2.19 | 2.45 | 47% | +261.4% |
| Forward 6 Aug - 13 Nov 2026 (unseen) | - | -5.2% | 0.74 | 14 trades | 86% | +2.4% |
| Full Jul 2018 - 13 Nov 2026 | 31.4% | -12.7% | 1.85 | 3.54 | 47% | Rs 50,000 -> Rs 4.90 lakh |

(The other session's report runs to 11 Dec: forward +6.7%, full 31.8%,
Rs 5.11 lakh. Its curve rises from Rs 4.91 lakh to Rs 5.11 lakh after
13 Nov, beyond this data.)

**What the forward window shows.** Most of the Aug - Nov 2026 window was
spent in cash.
* On 28-29 Sep the regime turned risk-off. Every stock was sold into
  LIQUIDBEES, and the gold sleeve went to cash.
* October and November 2026 are flat (0.0%). This is behaviour, not missing
  data: LIQUIDBEES's bhavcopy price is flat because it pays its yield in extra
  units, so the engine counts it as earning nothing.
* The forward PF (90) only says that the few positions closed at the
  risk-off sale were winners.

**Concentration.**
* The 20 best of 374 closed trades made 71% of the closed profit; the 10 best
  made 48%.
* By exit year: 2026 (to 13 Nov) made Rs 1.99 lakh of the Rs 4.32 lakh total,
  and 2023 Rs 0.92 lakh. 2018 and 2022 lost.
* CUPID alone made Rs 0.97 lakh, LAURUSLABS Rs 0.68 lakh, GOLDBEES Rs 0.62 lakh.

**Reading it.**
* This rerun confirms that the code computes what the report says on real
  prices. It does not show that the strategy will hold up.
* The rules were picked over rounds 11-17 with 2023-26 visible, so the "test"
  figures are partly in-sample.
* The only unseen data is Aug - Nov 2026: +2.4%, mostly in cash.
* Returns depend on a handful of big momentum winners and on gold's
  unusually strong 2018-26 run.

## Unseen history: the frozen balanced portfolio on 2006-2018 (`backtest_2006.py`)

**Result: the strategy holds up as an index beater, but much less well than
2018-26 suggested.**
* On 2006-2018, which nothing was ever designed on, the balanced mix made
  **14.9% a year with a -25.4% max drawdown** (Calmar 0.59, Sharpe 0.96).
  NIFTYBEES made 11.2% with -59.7% over the same years.
* For comparison, 2018-26 gave 33% with -13 to -14% (Calmar about 2.4).
* The drawdown roughly doubles and the return halves. The design-period figures
  were the strategy's best era, not its normal one.

**Data.**
* Before 3 Jul 2017: NSE daily bhavcopy from Hugging Face
  `lavish5555/nse-intraday-parquet` (2005 - Jul 2024). It is survivorship-free:
  Satyam, Kingfisher, Jet Airways, DHFL, Unitech and HDIL are present.
* On the 2.8 million rows that overlap the round-8 master (Jul 2017 -
  Jul 2024), the two sources agree exactly on open, close and volume.
* After 3 Jul 2017: the master, extended to 13 Nov 2026 (`forward_upstox.py`).
* Symbol renames start a new series (INFOSYSTCH -> INFY in 2011), so a renamed
  stock cannot be picked for about a year.
* GOLDBEES listed in Mar 2007. Until its 200-day trend exists (late 2007), the
  gold sleeve sits in cash and the risk-off money goes to LIQUIDBEES.

**Rules.** Frozen exactly as in rounds 16-17: three tranches, the gold-trend
sleeve, a monthly 65/35 mix. Nothing was re-tuned.

**Data bug found on the way (split adjustment).**
* The round-8 adjustment (`equity.py`), and the second pass in `mom2.py`,
  detect a split from the open alone. That also fires on crash-day gap-down
  opens that recover by the close (13 Mar 2020, 7 Apr 2025) and on bad
  opening prints.
* Each false event scales all earlier prices down. For example, NIFTYBEES
  showed +69% for 2006 instead of +35%.
* Detected splits that the close does not confirm: about 2,300 in 2005-17 (half
  of all detected) and 440 in 2017-26.
* `MERIDIAN_SPLIT_CONFIRM=1` requires the close to confirm the factor (within
  15%). It is off by default so that earlier rounds reproduce. All figures
  below have it on.
* Effect on the design period (fresh start Jul 2018, real data, to
  13 Nov 2026):
  * Train CAGR 25.1% (was 25.0%).
  * Test 42.1% / -13.3% (was 43.5% / -12.8%).
  * Full 31.6% / -13.3%.
  * Small, but the original figures were slightly flattered.

| Period | Balanced 65/35 | Steady 30/35/35 | Momentum alone | NIFTYBEES |
|---|---|---|---|---|
| Feb 2006 - Dec 2007 (no gold ETF yet) | 16.5% / -12.6% | 9.3% / -5.7% | 20.0% / -19.6% | 46.1% / -29.9% |
| 2008 (crash year), total | -17.5% (DD -24.3%) | -7.2% (-15.4%) | -28.7% (-32.3%) | -52.1% (-59.7%) |
| Jan 2008 - Jun 2018 | 14.7% / -25.4% | 8.7% / -15.4% | 16.8% / -33.9% | 5.8% / -59.7% |
| **Feb 2006 - Jun 2018 (all unseen)** | **14.9% / -25.4%, Sharpe 0.96** | 8.7% / -15.4% | 17.3% / -35.9% | 11.2% / -59.7% |
| Jul 2018 - Aug 2026 (design period) | 33.4% / -13.9%, Sharpe 1.88 | 18.6% / -11.2% | 39.8% / -19.4% | 12.1% / -36.3% |
| Feb 2006 - Nov 2026 (everything) | 21.7% / -25.4%, Sharpe 1.32 | 12.4% / -15.4% | 25.6% / -35.9% | 11.5% / -59.7% |

Figures are CAGR / max drawdown.

**Balanced mix, year by year.**
* 2006 +16.9%, 2007 +14.7%, 2008 -17.8%, 2009 +47.1%, 2010 +8.4%,
  2011 +24.2%, 2012 +19.9%, 2013 -5.5%, 2014 +69.3%, 2015 -22.0%,
  2016 +6.2%, 2017 +59.8%.
* 4 losing years out of 12 in 2006-17, against 1 out of 8 in 2018-26.
* 82% of rolling 12-month windows ended positive (2018-26: 96%).

**Deepest drawdowns (balanced).**
* -25.4%: Jan 2015 - Jan 2016, 578 days to recover. Momentum names reversed
  while gold was in a downtrend, so the gold sleeve sat in cash.
* -24.3%: 2008.
* -17.7%: Nov 2010 - Feb 2011.
* -15.8%: Jan - Mar 2018, recovered only in Aug 2019.

**Full report** (`report_2006.py`, `reports/balanced_2006/index.html`): one continuous run at the real
65/35 sizing, Feb 2006 - 13 Nov 2026.
* Rs 50,000 became Rs 29.0 lakh: 21.7% a year, max drawdown -25.6%
  (Jan 2015 - Jan 2016), Sharpe 1.32.
* Momentum trades: 924, PF 3.07, 46% winners.
* NIFTYBEES over the same span: 11.5%, -59.7%, Rs 4.78 lakh.

**Momentum trades closed 2006-17.** 507 trades, PF 2.29, 46% winners. The 10
best trades made 68% of the net; VAKRANGEE alone made Rs 0.90 lakh.

**Reading it.**
* The edge over the index is real out of sample: about +3.7 points a year,
  with less than half the index's drawdown.
* The 2018-26 numbers (33%, -13%) came from an unusually good stretch for both
  momentum and gold.
* Planning figures for this strategy should be roughly 15-22% CAGR with
  drawdowns of 25%. Losing years of -18% to -22% happen (2008, 2015).
* Before tax: short-term gains at 20% take several more points (about 6
  points at 2018-26 returns).
* The gold sleeve did most of its work in 2008-12, when gold trended; in
  2013-15 it sat in cash.

## Trishul as a Meridian program (`programs/trishul.py`, `replay_trishul.py`, `smoke_trishul.py`)

The balanced portfolio as a single-file program in the dashboard's format (spec v1). Deployment notes, the spec
checklist and every difference from it are in `programs/TRISHUL.md`. By the owner's decision it keeps
holdings overnight: SIGINT cancels unfilled orders and exits without selling. Paper starts with Rs 50,000.

Replay of the program's own functions on the 2006-2026 bhavcopy (decisions at each close, fills at the next open):
* momentum tranches vs `mom2.sim`: **identical on every one of 5,136 sessions** (Rs 56,06,733 both), when the
  replay uses the backtest's rule for names that stop trading. The backtest sells them at once because it peeks
  ahead; the program retries for 6 sessions (25.26% vs 25.50% CAGR). This showed that a rename (ANGELBRKG to
  ANGELONE, Dec 2021) would strand a live holding, so the program now follows renames by ISIN;
* gold book vs `sleeves.gold_sleeve`: identical on every session;
* as deployed: **18.9% CAGR, −28.5% max drawdown** (report 21.7% / −25.5%). The gap comes from brokerage of
  min(Rs 20, 0.1%) per order (about 1 point; the report assumed Rs 0), the 45% per-stock cap (0.2 point), and
  0% on the gold sleeve's LIQUIDBEES (about 1 point; the report credited 4.5%, and the fund's real yield comes as
  units the bhavcopy does not show). The month-end 65/35 reset by cash transfers costs about 0.3 point; rescaling
  every holding instead was no closer (21.2% vs 21.4% under the backtest's costs).
* guards over 20 years: day loss ≥ 6% on 3 days, week ≥ 10% never, the 30% drawdown halt never, losing-session
  streak ≥ 6 eleven times (blocking the next session's buys cost nothing measurable).

Not tested against the real services: NSE (not reachable from this sandbox), Angel login, scrip master, orders.
The smoke test runs the whole program offline (fake NSE, fake Angel; paper, paper with quotes, and live paths).

## Round 18: more return at the same risk? (`study_boost.py`, `study_boost2.py`)

The frozen portfolio (R16 tranches + gold sleeve, 65/35) against one change at a time, 2006-2026. Test: CAGR after
rescaling each variant to the base's volatility (cash 4.5%, borrowing 15%) must beat the base by more than 0.1 point
in **both** halves (A 2006-02..2018-06, B 2018-07..2026-11), with max drawdown no more than 2 points worse.
Base: A 14.87% / −25.45%, B 32.49% / −13.93%, all 21.66% / −25.45%, Sharpe 1.04.

Round 18a (about 70 variants): **none passed.** Vol-matched CAGR gain vs base, A / B:
* other scores (plain 12-1, 6-1, ensemble, residual, Clenow), k 4-5, universe 100/300, equal weights, other exits:
  worse in B, mostly in A too. k=2 −0.28 / +0.42, frog-in-pan −0.55 / +0.56, correlation cap 0.7 −0.35 / +0.33;
* no 25% trailing stop +0.77 / −0.12; max stock vol 60% +1.39 / −1.63; stock vol target 25% +0.06 / −2.34;
* trading the account's own equity curve (owner's question): every form lowered vol-matched return in both
  halves. Below its 50/100/200-day average → 0% or 50% invested: −1.2 to −4.3 / −1.7 to −6.8; 8% drawdown → 50%:
  −3.30 / −1.31; 3-month return < 0 → 50%: −1.93 / −3.76; vol target 16%: −0.92 / −0.42; vol target with up to
  1.5x borrowing: −0.54 / −3.02 and a −37.7% drawdown. The strategy already steps aside through its own trend,
  breadth and gold switches, so a filter on its equity sells after the loss and misses the rebound;
* sleeve weights: 75/25 −0.04 / −0.00 (22.8% / −27.9%); 100% momentum 25.5% / −36.0%, worse after vol matching.

Round 18b, robustness of the near-misses on three other sets of rebalance days (2/9/15, 3/10/16, 4/11/17):
* **breadth regime checked only at the tranche's rebalance** (no daily breadth sell): A +2.67, +3.17, +2.57, +2.96;
  B −0.24, −0.81, +1.14, +0.85. Whole-period CAGR +1.9 to +2.6 points, Sharpe 1.04-1.07 → 1.12-1.21, whole-period
  drawdown equal or better, but the B half's drawdown about 1 point worse. Passes the rule on 1 of 4 day sets:
  the most consistent candidate, **not proven**: the gain sits in 2006-2018;
* breadth threshold 45% (daily): A +0.8 to +2.0 on all four; B +0.27, −0.02, −0.68, +0.05. Passes on 1 of 4;
* the threshold grid (35-55%, with bands) has no plateau that helps B: 40% and below cost 1-3 points in B, 55% costs
  3.5-7.5 points;
* LIQUIDBEES credited 4.5% inside the tranches: +0.32 / +0.22. Not a strategy change: the fund pays its yield in
  units the bhavcopy price does not show, so live returns should beat the replays by this much (and by about 1
  point more on the gold sleeve's parked cash);
* a third sleeve (round 17's ETF trend basket) at 15-25%: −0.8 to −3.6 in both halves.

Fundamentals were not tested. The only free source found (`HarshitKZ/india-quarterly-results-2019-2026` on
Hugging Face) is a 25% sample of companies from Dec 2018, BSE codes only, without share counts or balance sheets.
A valid test needs point-in-time data back to 2006 (results with their announcement dates, shares, book value),
e.g. CMIE Prowess, Capitaline or a paid API; screener-style current snapshots would leak the future.

## Round 19: operating levers on the program's own code (`study_levers.py`)

Trishul as deployed (replay of `programs/trishul.py`, Feb 2006 to Nov 2026), parked gold cash earning 4.5%:
20.01% CAGR, −26.5% max drawdown at Rs 50,000, about 1,080 sells. One lever at a time:
* account size: Rs 2 lakh 21.15%, Rs 10 lakh 21.63%, Rs 50 lakh 21.73% (whole-share rounding, fixed DP charge);
* brokerage Rs 0: +0.92 point at Rs 50,000, +0.09 at Rs 10 lakh;
* slippage at the open (0.1% assumed): 0.05% 20.72%, 0.25% 18.49%, 0.5% 15.82%, about 1.4 points a year per 0.1%;
* tax at today's rates (short-term 20%, long-term 12.5% above Rs 1.25 lakh), paid from the account each July:
  16.95% at Rs 50,000, 17.81% at Rs 10 lakh. Median holding 32 days; 2-3% of sells are long-term.

## Round 19b: drawdown halt, order timing, Trishul RB as deployed (`study_ops.py`)

Same base as round 19 (Rs 50,000, parked gold cash at 4.5%): 20.01% / −26.53%.
* drawdown halt (no new buys below peak × (1 − x)): 30% and 35% never fire (identical to no halt); 25% fires
  Dec 2008, 16.74%; 20% May 2008, 14.43%; 15% Jan 2008, 7.03%. A halt near the bottom costs the recovery;
* fill timing: at the deciding close 20.03%, at the next close 19.67%, against 20.01% at the next open. Daily data
  cannot show the spread or auction effects that separate them, so the open stays;
* RB, breadth regime only at each tranche's rebalance (3 tranches): 21.88% / −25.15%,
  2006-2018 16.16% vs 13.24%, 2018-2026 30.89% vs 30.83%, 1,039 sells vs 1,083. Its tranches match
  `mom2.sim(R16, regime_daily=False)` on every session.

Program changes: live slippage against the official open (Journal and status), a DDPI/eDIS hint when a sell is
refused, `REGIME_DAILY` with the generated RB variant, and `research/tax_report.py` for a yearly gains summary.

## Round 20: untuned parts and combinations (`study_round20.py`)

Backtest engine, the study_boost test (CAGR at the base's volatility in both halves, drawdown within 2 points).
Base A 14.87 / B 32.49, all 21.66% / −25.45%. Gains at the same risk, A / B:
* tranches: 1 (day 1) +1.10 / +1.45 but drawdown −28.6%; 2 −0.04 / +1.09; 4 (days 1/6/11/16) +0.64 / +0.78 but −28.6%;
* regime from the index (NIFTYBEES above its 200-day average) +1.13 / −8.32; breadth and index −0.22 / −6.70;
* risk-off to the best of gold / gilt / liquid +0.33 / −2.88; gold only while beating liquid +0.33 / −0.42;
* gold sleeve average 100 days −1.12 / −0.77, 150 +0.24 / −2.18, 250 −0.10 / −0.50, always in gold +0.10 / +0.26;
* 65/35 reset quarterly +0.02 / −0.07, on a 5-point drift +0.09 / +0.03;
* RB (breadth at rebalance only) +2.67 / −0.24; with no trail stop +3.39 / −0.70, breadth 45% +3.04 / −0.43,
  max volatility 60% +3.68 / −1.13, k=2 +2.01 / −0.71;
* **RB + 4 tranches: +3.95 / +1.15, 24.49% / −24.67%, Sharpe 1.19.** On three shifted sets of days: A +3.40,
  +4.48, +3.20; B +0.07, +0.99, +1.94; drawdown better each time. The only variant ahead in both halves on all
  four day sets.

Program replay as deployed (Rs 50,000 / 2 lakh / 10 lakh): Trishul 20.01 / 21.15 / 21.63%, RB (3 tranches) 21.88 /
22.89 / 23.22%, RB + 4 tranches 23.19 / 24.04 / 24.50%, 4 tranches alone 20.63 / 21.79 / 22.30% with a −28 to −29.5%
drawdown. `programs/trishul_rb.py` is now RB + 4 tranches; its tranches match `mom2.sim` on every session.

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
python -m research.test_vwap_ma                 # round 10, code checks (no data needed)
python -m research.fetch_equity_minute          # round 10 data: 55 symbols from the Upstox minute dump
python -m research.study_vwap_ma --split 2025-01-01   # round 10, VWAP and MA crossover
MERIDIAN_DATA=<root with joined 2005-2026 bhavcopy> MERIDIAN_SPLIT_CONFIRM=1 python -m research.backtest_2006   # unseen 2006-2018 test
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.report_2006            # full report 2006-2026 -> reports/balanced_2006/
python -m research.forward_upstox && MERIDIAN_DATA=/home/user/meridian_fwd python -m research.report_balanced   # balanced portfolio (set END in report_balanced.py to the data's last day)
python programs/trishul.py --selftest     # the Meridian program's own checks (no data, no network)
MERIDIAN_DATA=<root with joined 2005-2026 bhavcopy> MERIDIAN_SPLIT_CONFIRM=1 python -m research.replay_trishul   # program vs backtest
MERIDIAN_DATA=<same root> python -m research.smoke_trishul paper     # also: paper-quotes, live-fake (offline)
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_boost    # round 18a, one change at a time
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_boost2   # round 18b, robustness
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_levers   # round 19, account size, brokerage, slippage, tax
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_ops      # round 19b, halt, fill timing, Trishul RB
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.study_round20  # round 20
MERIDIAN_DATA=<same root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.compare_rb      # Trishul vs Trishul RB as deployed, growth curves
python -m research.make_trishul_rb     # regenerate programs/trishul_rb.py after editing trishul.py
```
