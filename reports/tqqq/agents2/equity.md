# Equity sleeve of G3: what the risk budget is spent on (agent: equity, round 2)

Script: `research_loop/agents2/equity.py` (re-runnable: `python -m research_loop.agents2.equity`). Full grid: `reports/tqqq/agents2/equity_grid.csv`. Engine, costs (0.15%/turnover), periods and objective: `research_loop/g3_lab.py`, unchanged. Weekly Friday decisions, 1-day execution delay, INR returns, max 100% invested, rest in UUP (as G3). No metric was computed before 2010-01-01; `deep()` was never called.

**Configurations evaluated on design: 212** = 149 (phase-1 grid, fixed in advance) + 24 (phase-2 grid, written after phase 1 showed no config passing) + 39 (robustness/timing neighbours of the finalists and of G3, not used for selection) + 1 equivalence check (TQQQ-only sleeve reproduces G3 to 1e-15). RECENT (2023-26) was computed only for the 3 finalists and the 2 baselines, after freezing.

**Headline: none of the 173 grid configurations passes the objective's constraints (design CAGR >= 33% and Sharpe >= 1.10).** Every unit of risk budget moved from TQQQ to UPRO or TNA lowered design Sharpe; the design ranking is close to monotone in the TQQQ share. The only non-G3 configuration with a finite objective is a robustness neighbour (breadth tilt with c = 0.125: objective 1.201 vs G3 1.232). G3 stays the design winner. The finalists below are therefore *insurance candidates* for the locked 1990-2009 test, chosen as the cheapest-on-design ways to reduce Nasdaq-100 concentration, not upgrades.

## Sleeve construction (common to all configs)

Risk budget = G3's `0.30 * f`, f = clip(1 + 0.5 z, 0.5, 1.5), z = 63-day z-score of log(IWM/SPY). Budget shares b_i over sleeves (TQQQ = Nasdaq-100 3x, UPRO = S&P 500 3x, TNA = Russell 2000 3x, plus 2x/1x variants). Two sizing methods: **naive** w_i = b_i * 0.30 f / vol20_i (each sleeve vol-targeted on its own; with one sleeve this is exactly G3); **port** inverse-vol mix scaled so the trailing 20d or 63d *portfolio* vol of the sleeve equals 0.30 f (correlation-aware: diversification is spent as extra exposure). Equity total capped at 100%, rest in UUP.

## Families tested

| Family | Configs | Pass constraints | Best design Calmar | Best config (by Calmar) | Its CAGR / Sharpe |
|---|---:|---:|---:|---|---|
| F1 single sleeve | 7 | 0 | 0.98 | F1 QLD | 28.6% / 1.07 |
| F2 static basket | 30 | 0 | 1.10 | F2 NS port20 b0.30 | 31.8% / 1.06 |
| F3 breadth tilt | 32 | 0 | 1.11 | F3 N c0.5 naive b0.30 | 33.6% / 1.08 |
| F4 momentum tilt | 48 | 0 | 1.07 | F4 N2SR L63 t0.5 naive b0.30 | 30.3% / 1.02 |
| F5 TQQQ cap + spill | 12 | 0 | 1.15 | F5 cap0.6 spillUPRO b0.30 | 32.7% / 1.08 |
| F6 breadth+momentum tilt | 16 | 0 | 0.75 | F6 NSR c0.5 L126 t1.0 port63 b0.30 | 26.2% / 0.89 |
| F7 2x funds basket | 4 | 0 | 0.85 | F7 QLD+SSO naive b0.30 | 25.3% / 1.02 |
| P2a TQQQ cap + spill (looser) | 6 | 0 | 1.18 | P2a cap0.8 spillUPRO b0.30 | 33.5% / 1.08 |
| P2b mostly-TQQQ basket | 8 | 0 | 1.19 | P2b N4S1 port20 b0.30 | 33.8% / 1.09 |
| P2c Nasdaq RS guard | 8 | 0 | 1.19 | P2c guard L126 worst->NSR naive b0.30 | 34.1% / 1.08 |
| P2d mild breadth tilt | 2 | 0 | 1.17 | P2d N c0.25 naive b0.30 | 34.4% / 1.10 |

Family definitions: F1 replace TQQQ by one other fund in G3. F2 static risk budgets (N = TQQQ, S = UPRO, R = TNA; NS, NR, SR, NSR equal, N2SR = 50/25/25) x {naive, port20, port63} x base {0.30, 0.35}. F3 breadth tilt: b_TNA += c z/3, b_TQQQ -= c z/3 (small caps get more budget when breadth is strong). F4 relative momentum tilt (Antonacci as a tilt): rank QQQ/SPY/IWM on L-day return, budget x (1 + t) for the leader, x (1 - t) for the laggard. F5/P2a cap TQQQ's capital weight, re-spend the unused risk on UPRO/TNA. F6 F3+F4 combined. F7 2x funds (QLD, SSO) + TNA. P2b mostly-TQQQ static budgets (80/20, 75/25, 67/17/17, 60/20/20). P2c Nasdaq relative-strength guard: TQQQ-only unless QQQ is the worst (or not the best) of QQQ/SPY/IWM over L days, then a diversified budget. P2d mild breadth tilt (c = 0.25).

## Top 10 on design (2010-03-12 .. 2022-12-31), with baselines

No grid config passes, so the table is ranked by design Calmar; 'Obj' is the objective (-inf = fails CAGR >= 33% or Sharpe >= 1.10).

| # | Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | Obj | 2022 | Trade days/yr |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | P2c guard L126 worst->NSR naive b0.30 | 34.1% | -28.6% | 1.08 | 1.56 | 1.19 | 1.53 | -inf | -12.8% | 33 |
| 2 | P2b N4S1 port20 b0.30 | 33.8% | -28.4% | 1.09 | 1.56 | 1.19 | 1.54 | -inf | -11.2% | 32 |
| 3 | P2b N4S1 naive b0.30 | 33.6% | -28.2% | 1.09 | 1.57 | 1.19 | 1.54 | -inf | -11.1% | 32 |
| 4 | P2a cap0.8 spillUPRO b0.30 | 33.5% | -28.5% | 1.08 | 1.56 | 1.18 | 1.53 | -inf | -11.3% | 33 |
| 5 | P2b N3S1 port20 b0.30 | 33.4% | -28.4% | 1.08 | 1.56 | 1.18 | 1.53 | -inf | -11.1% | 33 |
| 6 | P2b N3S1 naive b0.30 | 33.2% | -28.3% | 1.08 | 1.56 | 1.17 | 1.54 | -inf | -11.0% | 33 |
| 7 | P2a cap0.8 spillUPRO+TNA b0.30 | 33.4% | -28.5% | 1.08 | 1.56 | 1.17 | 1.53 | -inf | -11.3% | 33 |
| 8 | P2d N c0.25 naive b0.30 | 34.4% | -29.4% | 1.10 | 1.58 | 1.17 | 1.54 | -inf | -13.0% | 37 |
| 9 | P2d N c0.25 port20 b0.30 | 34.7% | -29.8% | 1.10 | 1.58 | 1.16 | 1.54 | -inf | -13.2% | 37 |
| 10 | P2c guard L126 worst->SR naive b0.30 | 33.5% | -28.9% | 1.07 | 1.54 | 1.16 | 1.52 | -inf | -13.6% | 33 |
| - | G1 (baseline) | 29.1% | -36.3% | 0.92 | 1.28 | 0.80 | 1.42 | -inf | -29.8% | 29 |
| - | G3 (baseline, incumbent) | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.54 | 1.23 | -11.3% | 32 |

## Finalists (frozen on design; RECENT computed once afterwards)

Selection rule (all grid configs fail the constraints, so the objective cannot rank them): the best design Calmar within each of the two mechanisms that actually move budget away from the Nasdaq-100 *when it is the problem* (relative-strength guard, breadth tilt), plus one plainly diversified static sleeve as required. Capital caps on TQQQ (F5/P2a) and mostly-TQQQ static mixes (P2b) scored similarly on design but were rejected as finalists on a priori grounds: in a crash TQQQ's 20d vol explodes, its vol-targeted weight falls far below any cap, so a cap never binds exactly when concentration hurts; and an 80/20 TQQQ/UPRO mix keeps ~80% of the Nasdaq risk.

### finalist_1 Nasdaq RS guard

`finalist_1()` NASDAQ RELATIVE-STRENGTH GUARD (conditionally diversified). G3 unchanged, but the risk budget is 100% TQQQ only while the Nasdaq-100 is not the laggard. If QQQ has the lowest 126-day return of QQQ / SPY / IWM (checked at the Friday close), the budget is split 1/3 each over TQQQ, UPRO, TNA, each sized w_i = (1/3) * 0.30 f / vol20_i; rest in UUP. Economic idea: concentration is paid for only while leadership persists; when the Nasdaq-100 trails the broad market for six months (2000-02 was exactly that) the sleeve diversifies. Tunable constants: G3's 3 (k 0.5, z-window 63, base 0.30, not re-tuned) + 1 new (126-day lookback; 2 values in the grid). Trigger ('worst') and fallback (equal N/S/R) are structural choices (2 x 2 tried). Guard active 19% of design weeks (2011, 2012, 2013, 2016, 2021, 2022), 18% of RECENT.

### finalist_2 breadth tilt to TNA

`finalist_2()` BREADTH TILT TO SMALL CAPS (mildly diversified). G3, but when breadth is strong (z > 0) a share c z / 3 of the risk budget (c = 0.25: at most 25% at z = +3) moves from TQQQ to TNA, each sized on its own 20d vol; z <= 0 gives G3 exactly. Economic idea: G3's own signal says small caps are leading, so spend part of the budget on them instead of only scaling TQQQ up. Tunable constants: G3's 3 + c (1 new). `finalist_2(c=0.125)` is the only non-G3 config that passes the constraints (found in the robustness sweep; not substituted, see below).

### finalist_3 diversified 50/25/25 [DIVERSIFIED]

`finalist_3()` DIVERSIFIED SLEEVE, labelled as such: scores clearly lower on design. G3's risk budget split 50% Nasdaq-100 / 25% S&P 500 / 25% Russell 2000: w_i = b_i * 0.30 f / vol20_i for TQQQ, UPRO, TNA; total capped at 100%; rest in UUP. Pre-specified round-number budget (half on the index with the best long-run risk-adjusted record in the design era, half spread), naive sizing. Tunable constants: G3's 3 + the mix (1 new). Average design weights: TQQQ 30%, UPRO 19%, TNA 13%, UUP 37%.

### Design and RECENT, finalists vs baselines

| Strategy | Period | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | Obj |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| G1 (baseline) | design 2010-22 | 29.1% | -36.3% | 0.92 | 1.28 | 0.80 | 1.42 | -inf |
| G3 (baseline, incumbent) | design 2010-22 | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.54 | 1.23 |
| finalist_1 Nasdaq RS guard | design 2010-22 | 34.1% | -28.6% | 1.08 | 1.56 | 1.19 | 1.53 | -inf |
| finalist_2 breadth tilt to TNA | design 2010-22 | 34.4% | -29.4% | 1.10 | 1.58 | 1.17 | 1.54 | -inf |
| finalist_3 diversified 50/25/25 [DIVERSIFIED] | design 2010-22 | 29.7% | -28.4% | 1.02 | 1.46 | 1.05 | 1.50 | -inf |
| G1 (baseline) | RECENT 2023-26 | 41.8% | -30.8% | 1.22 | 1.74 | 1.36 | 1.56 | - |
| G3 (baseline, incumbent) | RECENT 2023-26 | 36.0% | -28.2% | 1.14 | 1.64 | 1.28 | 1.55 | - |
| finalist_1 Nasdaq RS guard | RECENT 2023-26 | 23.9% | -30.1% | 0.85 | 1.18 | 0.80 | 1.38 | - |
| finalist_2 breadth tilt to TNA | RECENT 2023-26 | 33.4% | -27.9% | 1.10 | 1.56 | 1.20 | 1.52 | - |
| finalist_3 diversified 50/25/25 [DIVERSIFIED] | RECENT 2023-26 | 24.9% | -25.2% | 0.91 | 1.29 | 0.99 | 1.43 | - |

### Trading load (trade days = days on which any sleeve's target moves > 3 points; orders = sleeve moves > 3 points) and a real Rs 50,000 IBKR account (USD 0.35 minimum per order, 3-point band, 2010-03 .. 2026-12)

| Strategy | Trade days/yr design | Orders/yr design | Trade days/yr RECENT | Orders/yr RECENT | IBKR orders/yr | Commissions USD | Rs 50k becomes | IBKR CAGR | IBKR max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| G1 (baseline) | 29 | 29 | 34 | 34 | 31 | 184 | Rs 5,343,640 | 32.3% | -37.4% |
| G3 (baseline, incumbent) | 32 | 63 | 35 | 70 | 65 | 382 | Rs 8,657,876 | 36.2% | -28.9% |
| finalist_1 Nasdaq RS guard | 33 | 72 | 36 | 82 | 75 | 442 | Rs 5,606,893 | 32.7% | -31.2% |
| finalist_2 breadth tilt to TNA | 37 | 80 | 38 | 83 | 81 | 477 | Rs 7,422,519 | 34.9% | -28.4% |
| finalist_3 diversified 50/25/25 [DIVERSIFIED] | 34 | 90 | 36 | 97 | 94 | 548 | Rs 3,825,279 | 29.7% | -28.8% |

### Calendar years (INR), 2010-2026 only

| Year | G1 (baseline) | G3 (baseline, incumbent) | finalist_1 Nasdaq RS guard | finalist_2 breadth tilt to TNA | finalist_3 diversified 50/25/25 |
|---|---:|---:|---:|---:|---:|
| 2010 | 31.2% | 21.6% | 21.6% | 22.7% | 23.0% |
| 2011 | 18.6% | 22.1% | 14.1% | 20.2% | 16.7% |
| 2012 | 41.3% | 42.6% | 50.7% | 41.7% | 39.7% |
| 2013 | 113.1% | 114.4% | 130.3% | 114.9% | 111.0% |
| 2014 | 29.7% | 24.1% | 24.1% | 23.4% | 16.3% |
| 2015 | 4.3% | 20.1% | 20.1% | 19.2% | 7.9% |
| 2016 | -1.6% | 14.3% | 7.1% | 15.7% | 22.2% |
| 2017 | 89.2% | 79.9% | 72.8% | 75.2% | 59.4% |
| 2018 | 1.5% | 9.1% | 9.1% | 9.2% | 4.3% |
| 2019 | 55.1% | 47.3% | 47.3% | 44.8% | 40.4% |
| 2020 | 43.7% | 74.4% | 74.4% | 75.0% | 52.7% |
| 2021 | 40.1% | 36.3% | 31.1% | 37.0% | 36.4% |
| 2022 | -29.8% | -11.3% | -12.8% | -13.0% | -11.5% |
| 2023 | 89.8% | 48.9% | 26.6% | 44.9% | 22.7% |
| 2024 | 45.4% | 32.2% | 13.7% | 28.1% | 22.8% |
| 2025 | 26.4% | 29.3% | 30.0% | 28.0% | 22.2% |
| 2026 | 12.1% | 30.6% | 23.6% | 29.9% | 29.4% |

## Robustness: nearby settings and decision weekday (design only)

G3's own neighbours are included: the Sharpe >= 1.10 constraint is knife-edge (G3 itself fails it at k = 0.25, at n = 42 and with Thursday decisions), so 'fails the constraint' at Sharpe 1.08-1.09 is within G3's own neighbourhood noise. The fair comparison is matched settings.

| Setting | G3 Calmar (CAGR/Sh) | finalist_1 | finalist_2 | finalist_3 |
|---|---|---|---|---|
| chosen (k0.5 n63 Fri) | 1.23 (35.1%/1.10) | 1.19 (34.1%/1.08)* | 1.17 (34.4%/1.10)* | 1.05 (29.7%/1.02)* |
| k0.25 n63 | 1.25 (34.1%/1.07)* | 1.17 (33.4%/1.06)* | 1.22 (33.5%/1.07)* | 1.06 (28.6%/0.98)* |
| k0.75 n63 | 1.16 (35.1%/1.10) | 1.12 (33.9%/1.08)* | 1.11 (34.4%/1.10)* | 0.98 (29.4%/1.01)* |
| k0.5 n42 | 1.24 (34.7%/1.09)* | 1.20 (33.6%/1.07)* | 1.20 (33.8%/1.08)* | 1.05 (29.1%/0.99)* |
| k0.5 n126 | 1.12 (33.4%/1.08)* | 1.10 (32.9%/1.07)* | 1.10 (33.2%/1.08)* | 0.98 (28.9%/1.00)* |
| decide Mon | 1.30 (37.5%/1.17) | 1.22 (36.1%/1.14) | 1.25 (36.6%/1.16) | 1.06 (31.1%/1.06)* |
| decide Tue | 1.25 (35.7%/1.12) | 1.15 (34.7%/1.11) | 1.22 (34.8%/1.11) | 1.03 (29.5%/1.02)* |
| decide Wed | 1.17 (34.9%/1.10) | 1.23 (35.3%/1.12) | 1.13 (34.1%/1.09)* | 1.00 (28.9%/1.00)* |
| decide Thu | 1.12 (34.5%/1.10)* | 1.14 (34.9%/1.11) | 1.07 (33.5%/1.08)* | 0.91 (28.6%/0.99)* |
| mean Calmar over 5 weekdays | 1.21 | 1.19 | 1.17 | 1.01 |

`*` = fails the constraints. Own-parameter neighbours: f1 lb63: Calmar 1.21, CAGR 33.9%, Sharpe 1.09; f1 lb189: Calmar 1.15, CAGR 32.4%, Sharpe 1.04; f1 fallback N2SR: Calmar 1.21, CAGR 34.4%, Sharpe 1.09; f2 c0.125: Calmar 1.20, CAGR 34.8%, Sharpe 1.10; f2 c0.375: Calmar 1.14, CAGR 34.0%, Sharpe 1.09; f3 mix 3:1:1: Calmar 1.09, CAGR 30.8%, Sharpe 1.04; f3 base0.325: Calmar 0.97, CAGR 30.3%, Sharpe 1.00.

## Findings and verdict

1. **On design, TQQQ-only is the best equity sleeve; nothing here beats G3.** Across all families every
   diversified or tilted variant lowered design Sharpe below 1.10. Static equal-risk N/S/R: Calmar 0.97, CAGR
   27.7%; 50/25/25: 1.05 / 29.7%; Russell alone (TNA in G3): 0.47. The 2010-22 Nasdaq-100 simply had a much better
   risk-adjusted return than the S&P 500 and especially the Russell 2000, and with equity-index correlations of
   0.85-0.9 the diversification benefit cannot make up for it.
2. **Correlation-aware (portfolio-vol) sizing hurt** relative to naive per-sleeve sizing: spending the
   diversification benefit as extra exposure added drawdown (port63 consistently worst; port20 roughly neutral).
   Correlations rise in sell-offs, so the trailing estimate overstates the benefit exactly when it matters.
3. **Relative-momentum tilts (63/126/252 days, t = 0.5/1.0) and breadth tilts toward small caps did not help on
   design**, alone or combined (F6 worst family). Weekly rank flips cost more than they caught.
4. **Cheapest insurance: the Nasdaq relative-strength guard (finalist_1)**: design Calmar 1.19, CAGR 34.1%, Sharpe 1.08
   (G3 1.23 / 35.1% / 1.10); matched over 5 decision weekdays its mean Calmar is 1.19 vs G3 1.21, i.e. within G3's own
   weekday spread (1.12-1.30). It is TQQQ-only 81% of the time and only diversifies after the Nasdaq-100 has
   trailed both the S&P 500 and the Russell 2000 for six months, the pattern of 2000-02. It costs ~1 CAGR point on
   design and a few extra small orders.
5. **finalist_2 (breadth tilt)** is nearly G3 (mean weekday Calmar 1.17); its half-strength version is the
   only non-G3 configuration with a finite objective, but the tilt is small (TNA ~3% average weight), so it buys
   little concentration protection. Kept as the closest-to-G3 alternative.
6. **finalist_3 (diversified 50/25/25) is the honest concentration hedge and the honest cost of it**: mean weekday
   Calmar 1.01 vs 1.21, about 5 CAGR points less on design. Only worth it if the lead's locked
   1990-2009 test shows TQQQ-only G3 breaking down in 2000-02 materially more than this sleeve.

7. **RECENT 2023-26 (seen, not used to choose) goes against the insurance candidates**: G3 CAGR 36.0% /
   Calmar 1.28; finalist_1 23.9% / 0.80; finalist_2 33.4% / 1.20; finalist_3
   24.9% / 0.99. The guard whipsawed in 2023-24: it was on for 19% and 25% of
   those weeks, moving two thirds of the budget into S&P and Russell just before the Nasdaq-100 led again
   (2023: 26.6% vs 48.9%; 2024: 13.7% vs 32.2%). This is the guard's structural cost: it reacts to
   Nasdaq-specific weakness with a six-month lag and pays whenever that weakness reverses (it gained in 2012-13,
   lost in 2011, 2016, 2021 and 2023-24).

**Verdict.** Keep G3's TQQQ-only sleeve as the incumbent. The design period cannot reward diversification across
equity indices, and RECENT does not either, so any case for it has to come from the locked test. Finalist_1
(Nasdaq RS guard) costs the least on design for a mechanism aimed at the 2000-02 failure mode, but it lost badly in
2023-24; finalist_2 is the closest to G3 (its c = 0.125 version even passes, objective 1.20 vs 1.23) and changes
little; finalist_3 is the clean diversified benchmark (about -5 CAGR points on design and RECENT, same drawdown,
~50% more orders). My expectation: none of the three replaces G3 unless the locked test shows G3 losing far more in
2000-02 than finalist_3. Do not adopt any of them on design or RECENT evidence.

Caveats. (a) Pre-2010 TNA/UPRO/TQQQ are synthetic 3x series; Russell 2000 also fell ~45% in 2000-02 and every index
fell together in 2008, so diversification protects against a Nasdaq-specific crash, not a global one. (b) Phase 2
was written after seeing phase 1 (counted). (c) The Sharpe >= 1.10 constraint sits on G3's own edge, so pass/fail
at the second decimal is not meaningful; I report matched comparisons instead.

