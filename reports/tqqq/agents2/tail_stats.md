# Tail risk, crash protection and overfitting statistics for G3 (agent: tail_stats)

Script: `research_loop/agents2/tail_stats.py` (re-run: `python -m research_loop.agents2.tail_stats`). Every design result: `reports/tqqq/agents2/tail_stats_design.csv`; the 240-variant G3 family used for CSCV: `reports/tqqq/agents2/tail_stats_cscv_family.csv`. Engine, costs (0.15% per unit turnover), INR returns, one-day execution delay and `objective()` are `research_loop/g3_lab.py`, unchanged. Design = 2010-03-12..2022-12-31; RECENT 2023-26 is reported for information only; nothing before 2010 is evaluated.

**Configurations evaluated on design: 91** in the overlay search (incl. G3; 4 vol-of-vol neighbours were added after the first pass and are counted), **plus 240 G3 variants** (k x n x base x weekday) evaluated only to measure overfitting (not used to select), plus the stress re-runs (16 rules x 10 dates x 2 scenarios + 1 all-shocks path each), which select nothing.

Parameter count: G3's k, n and base count as 3 tunables (base may be re-tuned); each overlay parameter that was varied adds one; window lengths fixed in advance (252 days for the slow vol and the jump look-back, 63 days for vol-of-vol) are not counted. Rules with more than 4 are marked *info* and cannot be finalists.

## 1. Why tail protection is hard for G3

- G3 holds **more than 80% TQQQ on 35% of design days** (max held weight 100%). A one-day -20% Nasdaq-100 gap (1987-style) is about -60% for TQQQ, so on such days G3 loses up to **60% of the account in one day**. The 20-day vol estimate is lowest exactly when the weight is highest (calm markets), which is the classic setting for a gap.

- G3's design max drawdown (-28.5%, Aug-Nov 2022) and its two runners-up (-28.1% Apr-Aug 2010, -26.0% Jul 2015-Jun 2016) are multi-week grinds during which the average TQQQ weight was only 43-49% (vol targeting had already cut it), not single-day gaps. Calmar is set by the worst of three near-equal episodes, so trimming one just exposes the next.

- Insurance that only bites when the weight is high (caps) therefore costs CAGR in the good calm years (2013, 2017, 2019-21) and does not move the realised max DD at all.

## 2. Insurance cost vs drawdown cut vs stress loss (all at base 0.30 = no re-tuning)

Stress: a synthetic -20% Nasdaq-100 day (QQQ -20%, QLD -40%, TQQQ -60%) replaces the real return on each of 10 random design dates (numpy seed 7), one scenario at a time; every signal (vol, triggers) sees the shock afterwards. *Worst day* = worst account return on the shock day over the 10 scenarios; *gap limit* = 0.6 x max TQQQ weight ever held on design = the loss from a -20% day on the worst possible date; *10-day* = account loss from the eve of the shock to 9 days later; *cluster* = same, with a second -10% Nasdaq day (-30% TQQQ) two trading days after the first; *all 10* = one path with all ten shocks.

Shock dates: 2010-12-01, 2013-01-31, 2014-01-15, 2017-07-28, 2018-03-01, 2018-11-29, 2020-02-04, 2020-10-29, 2021-08-18, 2022-03-23.

| Rule | Tunables | Design CAGR | CAGR given up | Max DD | Sharpe | Calmar | Objective | Gap limit | Worst day (10 shocks) | Worst 10-day | Worst cluster | All 10: CAGR / max DD | Trades/yr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 (baseline) | 3 | 35.1% | -0.0% | -28.5% | 1.10 | 1.23 | 1.23 | -60% | -60.0% | -60.5% | -71.8% | -6.4% / -79.4% | 32 |
| cap 60% base 0.30 | 4 | 28.5% | 6.7% | -28.5% | 1.11 | 1.00 | -inf | -36% | -36.6% | -37.2% | -48.2% | -0.8% / -58.6% | 21 |
| cap 70% base 0.30 | 4 | 30.2% | 4.9% | -28.5% | 1.10 | 1.06 | -inf | -42% | -42.5% | -43.2% | -54.5% | -2.7% / -61.2% | 24 |
| cap 80% base 0.30 | 4 | 31.9% | 3.2% | -28.5% | 1.10 | 1.12 | -inf | -48% | -48.5% | -48.6% | -60.6% | -3.8% / -64.9% | 27 |
| cap 90% base 0.30 | 4 | 33.7% | 1.5% | -28.5% | 1.10 | 1.18 | 1.18 | -54% | -54.4% | -54.5% | -66.3% | -5.4% / -74.1% | 29 |
| emerg k=2.5 ->0 base 0.30 | 4 | 31.4% | 3.8% | -28.3% | 1.06 | 1.11 | -inf | -60% | -57.6% | -57.0% | -57.0% | -2.4% / -72.7% | 38 |
| emerg k=3.0 ->0 base 0.30 | 4 | 31.1% | 4.1% | -27.9% | 1.04 | 1.11 | -inf | -60% | -60.0% | -60.6% | -60.6% | -9.2% / -82.5% | 35 |
| emerg k=2.0 ->50% base 0.30 | 5 | 33.8% | 1.4% | -27.0% | 1.15 | 1.25 | 1.25 | -60% | -57.6% | -56.7% | -63.2% | -3.6% / -70.8% | 42 |
| floor 0.6 x vol252 base 0.30 | 4 | 35.2% | -0.1% | -28.5% | 1.12 | 1.24 | 1.24 | -60% | -60.0% | -60.5% | -71.8% | -4.3% / -77.6% | 31 |
| floor 1.0 x vol252 base 0.30 | 4 | 31.9% | 3.2% | -27.6% | 1.14 | 1.15 | -inf | -60% | -60.0% | -60.5% | -71.8% | -2.8% / -68.0% | 29 |
| jump budget 10% base 0.30 | 4 | 28.9% | 6.3% | -28.5% | 1.04 | 1.01 | -inf | -60% | -60.0% | -60.3% | -71.7% | -1.5% / -65.6% | 26 |
| jump budget 15% base 0.30 | 4 | 33.8% | 1.4% | -28.5% | 1.10 | 1.18 | 1.18 | -60% | -60.0% | -60.5% | -71.8% | -2.8% / -72.0% | 29 |
| volvol lam=0.25 base 0.30 | 4 | 34.5% | 0.6% | -27.2% | 1.12 | 1.27 | 1.27 | -60% | -60.0% | -60.4% | -71.7% | -5.2% / -77.7% | 33 |
| volvol lam=0.5 base 0.30 | 4 | 33.7% | 1.4% | -26.9% | 1.13 | 1.25 | 1.25 | -60% | -60.0% | -60.3% | -71.7% | -4.3% / -76.3% | 33 |
| volvol lam=1.0 base 0.30 | 4 | 32.3% | 2.9% | -26.5% | 1.15 | 1.22 | -inf | -60% | -60.0% | -60.2% | -71.6% | -2.9% / -72.8% | 33 |
| volvol 0.5 + cap 90% base 0.30 | 5 | 32.5% | 2.6% | -26.0% | 1.13 | 1.25 | -inf | -54% | -54.2% | -54.3% | -66.1% | -4.0% / -73.7% | 31 |

Shock-day account loss by date (TQQQ weight held that day x -60%, plus UUP/INR):

| Date | G3 (baseline) | volvol lam=0.25 base 0.30 | floor 0.6 x vol252 base 0.30 | cap 90% base 0.30 | cap 70% base 0.30 | emerg k=3.0 ->0 base 0.30 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2010-12-01 | -57.1% | -54.5% | -57.1% | -54.1% | -42.3% | -57.1% |
| 2013-01-31 | -57.6% | -55.8% | -57.6% | -54.4% | -42.5% | -57.6% |
| 2014-01-15 | -60.0% | -60.0% | -60.0% | -54.0% | -41.9% | -60.0% |
| 2017-07-28 | -42.4% | -39.4% | -42.4% | -42.4% | -42.3% | -42.4% |
| 2018-03-01 | -11.0% | -10.0% | -11.0% | -11.0% | -11.0% | -11.0% |
| 2018-11-29 | -15.9% | -14.1% | -15.9% | -15.9% | -15.9% | -15.9% |
| 2020-02-04 | -21.0% | -20.1% | -21.0% | -21.0% | -21.0% | -21.0% |
| 2020-10-29 | -38.3% | -36.0% | -38.3% | -38.3% | -38.3% | -38.3% |
| 2021-08-18 | -31.4% | -29.3% | -23.3% | -31.4% | -31.4% | -31.4% |
| 2022-03-23 | -21.8% | -20.8% | -21.8% | -21.8% | -21.8% | -21.8% |

### Reading the table

- **Hard caps** are the only rule that bounds the gap loss. Cost: each 10 points of cap costs about 1.7 CAGR points (cap 80%: 31.9%, cap 70%: 30.2%, cap 60%: 28.5%) for **no reduction in the realised design max DD** (-28.5% stays). Only cap 90% stays above the 33% CAGR floor. Raising base to buy the CAGR back raises the max DD (base 0.35 + cap 80%: -33.5%), see section 3.

- **Emergency intraweek exits** (sell everything after a k-sigma down day, back in on Friday) fail: k = 3 fires 44 times on design (3.4 a year); over the 5 trading days after the exit is executed TQQQ rose on 61% of occasions, +1.9% on average (k = 2.5: 75 triggers, 60% up, +0.7%). Big down days in 2010-22 were mostly followed by rebounds, so the exit sold lows and missed the bounce: CAGR -3 to -4 points and Sharpe below 1.10 at every k. The engine executes at the next close, so it does not reduce the shock-day loss itself; it only helps in the cluster scenario. Cutting to 50% instead of 0 (k = 2) is roughly neutral-to-positive on design but is a 5-parameter rule.

- **Slow vol floor** max(vol20, phi x vol252) and **vol-of-vol damping** reduce the weight after calm spells and in unstable-vol regimes. They raise Sharpe slightly at the same CAGR, but G3 still reaches 100% TQQQ in long calm trends, so the gap limit stays at -60%.

- **Jump budget** (weight <= B / largest daily move in the past year) behaves like a cap set by history: tight budgets cost a lot of CAGR, loose ones never bind.

## 3. Search results by family (design)

| Family | Configs | Pass constraints | Best eligible config | CAGR | Max DD | Sharpe | Calmar | Objective |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| F0 baseline | 1 | 1 | G3 (baseline) | 35.1% | -28.5% | 1.10 | 1.23 | 1.23 |
| F1 cap | 15 | 1 | cap 90% base 0.30 | 33.7% | -28.5% | 1.10 | 1.18 | 1.18 |
| F2 emerg | 10 | 0 | emerg k=3.0 ->0 base 0.30 (best Calmar, fails) | 31.1% | -27.9% | 1.04 | 1.11 | fails |
| F2b emerg half (info) | 5 | 2 | emerg k=2.0 ->50% base 0.30 | 33.8% | -27.0% | 1.15 | 1.25 | 1.25 |
| F3 floor | 18 | 12 | floor 0.6 x vol252 base 0.30 | 35.2% | -28.5% | 1.12 | 1.24 | 1.24 |
| F3b floor 126d (info) | 2 | 0 | floor 0.6 x vol126 base 0.35 (best Calmar, fails) | 36.7% | -33.5% | 1.09 | 1.10 | fails |
| F4 jump | 10 | 1 | jump budget 15% base 0.30 | 33.8% | -28.5% | 1.10 | 1.18 | 1.18 |
| F4b jump 63d (info) | 5 | 1 | jump budget 15% N=63 base 0.30 | 34.8% | -28.5% | 1.10 | 1.22 | 1.22 |
| F5 volvol | 13 | 7 | volvol lam=0.25 base 0.30 | 34.5% | -27.2% | 1.12 | 1.27 | 1.27 |
| F6 combo (info) | 12 | 2 | floor 0.6 + cap 90% base 0.30 | 33.9% | -28.5% | 1.12 | 1.19 | 1.19 |

All configurations passing the constraints, by design objective:

| Config | Tunables | CAGR | Max DD | Sharpe | Sortino | Calmar | Max TQQQ | Trades/yr | Objective |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| volvol lam=0.25 base 0.30 | 4 | 34.5% | -27.2% | 1.12 | 1.63 | 1.27 | 100% | 33 | 1.27 |
| volvol lam=0.5 base 0.30 | 4 | 33.7% | -26.9% | 1.13 | 1.65 | 1.25 | 100% | 33 | 1.25 |
| emerg k=2.0 ->50% base 0.30 *(info)* | 5 | 33.8% | -27.0% | 1.15 | 1.66 | 1.25 | 100% | 42 | 1.25 |
| floor 0.6 x vol252 base 0.30 | 4 | 35.2% | -28.5% | 1.12 | 1.63 | 1.24 | 100% | 31 | 1.24 |
| volvol lam=0.75 base 0.30 | 4 | 33.0% | -26.7% | 1.14 | 1.67 | 1.23 | 100% | 33 | 1.23 |
| G3 (baseline) | 3 | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 100% | 32 | 1.23 |
| floor 0.7 x vol252 base 0.30 | 4 | 35.1% | -28.5% | 1.13 | 1.65 | 1.23 | 100% | 30 | 1.23 |
| floor 0.5 x vol252 base 0.30 | 4 | 35.0% | -28.5% | 1.10 | 1.60 | 1.23 | 100% | 31 | 1.23 |
| volvol lam=1.0 base 0.35 | 4 | 34.5% | -28.2% | 1.13 | 1.64 | 1.23 | 100% | 33 | 1.23 |
| volvol lam=2.0 base 0.40 | 4 | 34.1% | -27.9% | 1.14 | 1.67 | 1.22 | 100% | 33 | 1.22 |
| jump budget 15% N=63 base 0.30 *(info)* | 5 | 34.8% | -28.5% | 1.10 | 1.60 | 1.22 | 100% | 31 | 1.22 |
| emerg k=2.5 ->50% base 0.30 *(info)* | 5 | 33.7% | -27.6% | 1.11 | 1.60 | 1.22 | 100% | 37 | 1.22 |
| floor 0.8 x vol252 base 0.30 | 4 | 34.4% | -28.5% | 1.14 | 1.66 | 1.21 | 100% | 30 | 1.21 |
| volvol lam=0.75 base 0.35 | 4 | 35.1% | -29.3% | 1.12 | 1.62 | 1.20 | 100% | 32 | 1.20 |
| floor 0.6 + cap 90% base 0.30 *(info)* | 5 | 33.9% | -28.5% | 1.12 | 1.62 | 1.19 | 90% | 29 | 1.19 |
| jump budget 15% base 0.30 | 4 | 33.8% | -28.5% | 1.10 | 1.60 | 1.18 | 100% | 29 | 1.18 |
| cap 90% base 0.30 | 4 | 33.7% | -28.5% | 1.10 | 1.59 | 1.18 | 90% | 29 | 1.18 |
| floor 0.9 x vol252 base 0.30 | 4 | 33.3% | -28.6% | 1.14 | 1.67 | 1.16 | 100% | 29 | 1.16 |
| volvol lam=0.5 base 0.35 | 4 | 35.6% | -30.6% | 1.10 | 1.59 | 1.16 | 100% | 31 | 1.16 |
| floor 0.7 x vol252 base 0.35 | 4 | 37.4% | -33.5% | 1.12 | 1.62 | 1.12 | 100% | 28 | 1.12 |
| floor 0.8 x vol252 base 0.35 | 4 | 37.0% | -33.5% | 1.13 | 1.64 | 1.11 | 100% | 28 | 1.11 |
| floor 0.9 x vol252 base 0.35 | 4 | 36.1% | -33.6% | 1.12 | 1.64 | 1.08 | 100% | 28 | 1.08 |
| floor 1.0 x vol252 base 0.35 | 4 | 34.8% | -32.5% | 1.12 | 1.64 | 1.07 | 100% | 28 | 1.07 |
| floor 0.8 x vol252 base 0.40 | 4 | 38.6% | -38.2% | 1.10 | 1.59 | 1.01 | 100% | 26 | 1.01 |
| cap 80% + floor 0.7 base 0.35 *(info)* | 5 | 33.7% | -33.5% | 1.10 | 1.59 | 1.01 | 80% | 24 | 1.01 |
| floor 1.0 x vol252 base 0.40 | 4 | 37.1% | -37.1% | 1.11 | 1.61 | 1.00 | 100% | 27 | 1.00 |
| floor 0.9 x vol252 base 0.40 | 4 | 37.9% | -38.3% | 1.10 | 1.60 | 0.99 | 100% | 27 | 0.99 |

Vol-of-vol is smooth in lambda at base 0.30 (lambda 0 = G3 1.23, 0.25: 1.27, 0.5: 1.26, 0.75: 1.23, 1.0: Calmar 1.22 but CAGR 32.3% fails the floor); the vol floor is flat for phi 0.5-0.8 (1.21-1.24). The differences to G3 (1.23) are far inside the noise measured in section 5.

## 4. Finalists (frozen on design before RECENT was computed)

Selection rule, stated before looking at RECENT: the best eligible configuration of each of the two families with the highest design objective (F5 vol-of-vol, F3 vol floor), plus the best eligible configuration that hard-limits the single-day gap loss (max TQQQ weight < 100%), because limiting the gap is the purpose of this area. Trades/yr = days on which any sleeve target weight (TQQQ, UUP, BIL) moves by more than 3 points.

| Name | Rule | Design CAGR | Max DD | Sharpe | Sortino | Calmar | Objective | Trades/yr | Avg TQQQ | Max TQQQ |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 | every Friday TQQQ = min(1, 0.30 f / vol20), f = clip(1 + 0.5 z63, 0.5, 1.5), rest UUP | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.23 | 32 | 61% | 100% |
| `finalist_1()` | G3 with sigma = vol20 x (1 + 0.25 x vv), vv = 63-day std of log(vol20) | 34.5% | -27.2% | 1.12 | 1.63 | 1.27 | 1.27 | 33 | 58% | 100% |
| `finalist_2()` | G3 with sigma = max(vol20, 0.6 x vol252) | 35.2% | -28.5% | 1.12 | 1.63 | 1.24 | 1.24 | 31 | 60% | 100% |
| `finalist_3()` | G3 with TQQQ weight capped at 90% (gap loss <= 54%) | 33.7% | -28.5% | 1.10 | 1.59 | 1.18 | 1.18 | 29 | 58% | 90% |

RECENT 2023-01..2026-12 (already seen; information only, nothing was changed after this):

| Name | CAGR | Max DD | Sharpe | Sortino | Calmar | Trades/yr |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 (baseline) | 36.0% | -28.2% | 1.14 | 1.64 | 1.28 | 35 |
| volvol lam=0.25 base 0.30 | 35.0% | -26.9% | 1.15 | 1.65 | 1.30 | 35 |
| floor 0.6 x vol252 base 0.30 | 35.7% | -28.2% | 1.15 | 1.64 | 1.27 | 35 |
| cap 90% base 0.30 | 35.0% | -28.2% | 1.14 | 1.63 | 1.24 | 34 |

## 5. Overfitting statistics (design returns only)

### 5a. Deflated Sharpe ratio (Bailey & Lopez de Prado 2014)

N = 1,500 trials (round 1 ~1,170 + ~150 earlier + this round, rounded up). The DSR is the probability that the true Sharpe is above the Sharpe that the *best of N worthless strategies* would show by luck, after correcting for skew and fat tails (daily returns, T = 3225 days). The luck hurdle depends on how much Sharpe varies between trials:

- *empirical*: variance of design Sharpe across 1,269 recorded trials (938 from the round-1 CSVs + this agent's 91 + 240 G3 variants): std 0.17 (annualised) -> expected best-of-1,500 Sharpe by luck = **0.56**.

- *null*: trials independent with true Sharpe 0 (estimator variance 1/T) -> hurdle **0.94**. This is the textbook version and the harsher one here.

- *null, effective N*: the trials are far from independent (average pairwise correlation of this round's 331 daily return series = 0.96), so 1,500 trials behave like about N_eff = rho + (1 - rho) N = **68** independent ones -> hurdle **0.67**. Round-1 trials (other baskets, trend exits) are less correlated with G3 than this, so the truth lies between the two null columns.

| Strategy | Design Sharpe | Skew | Kurtosis | PSR (Sharpe > 0) | DSR empirical | DSR null N=1,500 | DSR null N_eff=68 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 (baseline) | 1.10 | -0.25 | 6.8 | 1.0000 | 0.973 | 0.716 | 0.938 |
| volvol lam=0.25 base 0.30 | 1.12 | -0.22 | 6.6 | 1.0000 | 0.976 | 0.736 | 0.945 |
| floor 0.6 x vol252 base 0.30 | 1.12 | -0.22 | 6.7 | 1.0000 | 0.976 | 0.737 | 0.945 |
| cap 90% base 0.30 | 1.10 | -0.28 | 6.5 | 0.9999 | 0.972 | 0.714 | 0.937 |
| G1 (reference) | 0.92 | -0.51 | 5.4 | 0.9994 | 0.896 | 0.467 | 0.810 |

Does G3's extra machinery (breadth scaler + UUP) beat plain G1 by more than chance? Daily difference series G3 - G1 (G1 recomputed on the g3_lab panel: design CAGR 29.1%, Sharpe 0.92), no multiple-testing deflation. (Not shown for the overlays: they lower exposure, so their mean difference to G3 is negative by construction; the paired bootstrap in 5c compares Sharpe and Calmar instead.)

| Strategy | vs | Info ratio | P(IR > 0) |
| --- | --- | ---: | ---: |
| G3 (baseline) | G1 | 0.29 | 0.849 |

### 5b. Probability of backtest overfitting (CSCV, 16 blocks)

Design returns are cut into 16 consecutive blocks (~10 months each). For each of the 12,870 ways to pick 8 blocks as 'in-sample', the best variant in-sample is found and its rank among all variants on the other 8 blocks is recorded. PBO = share of splits in which the in-sample winner lands in the bottom half out-of-sample. 50% = selection is worthless (pure luck); near 0 = what wins in-sample keeps winning.

| Family | PBO | Median logit | IS-best median | Its OOS median | OOS median of all variants | OOS-vs-IS slope | P(OOS <= 0) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 family (240), Sharpe | 55.7% | -0.19 | 1.28 | 1.09 | 1.11 | -0.99 | 0.0% |
| G3 family (240), Calmar | 36.4% | 0.34 | 1.72 | 1.27 | 1.24 | -0.70 | 0.0% |
| overlay grid (91), Sharpe | 56.6% | -0.31 | 1.22 | 1.05 | 1.09 | -0.99 | 0.0% |
| overlay grid (91), Calmar | 59.2% | -0.49 | 1.56 | 1.08 | 1.17 | -0.62 | 0.0% |

G3 family spread on design: Sharpe 1.03..1.21, Calmar 0.89..1.50, CAGR 25.2%..42.8%; 51 of 240 pass the constraints. G3 (k 0.5, n 63, base 0.30, Fri) ranks 76 of 240 by Calmar. By weekday (median Calmar over k, n, base): Mon 1.33, Tue 1.21, Wed 1.08, Thu 1.04, Fri 1.22.

### 5c. Block bootstrap (circular blocks, 5,000 resamples, seed 11)

Design daily returns are resampled in blocks of 63 days (one quarter, keeps losing streaks together) and, as a check, 21 days. All strategies share the same resampled dates, so the comparison columns are paired.

| Strategy | Block | Sharpe | Sharpe 90% CI | Max DD | Max DD 90% CI (median) | CAGR 90% CI | P(meets CAGR>=33% & Sh>=1.10) | P(Sharpe > G3) | P(Calmar > G3) | P(Sharpe > G1) | P(Calmar > G1) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| G3 (baseline) | 63 | 1.10 | 0.74..1.48 | -28.5% | -48.9%..-26.8% (-35.4%) | 20.4%..51.7% | 51% |  |  | 95% | 90% |
| G3 (baseline) | 21 | 1.10 | 0.71..1.52 | -28.5% | -53.8%..-28.0% (-38.2%) | 19.5%..53.2% | 52% |  |  | 94% | 91% |
| volvol lam=0.25 base 0.30 | 63 | 1.12 | 0.76..1.49 | -27.2% | -46.4%..-25.4% (-33.4%) | 20.4%..50.3% | 53% | 90% | 87% | 96% | 93% |
| volvol lam=0.25 base 0.30 | 21 | 1.12 | 0.73..1.53 | -27.2% | -51.3%..-26.6% (-36.3%) | 19.4%..51.5% | 54% | 91% | 86% | 96% | 93% |
| floor 0.6 x vol252 base 0.30 | 63 | 1.12 | 0.76..1.50 | -28.5% | -48.2%..-26.4% (-34.7%) | 20.9%..51.6% | 54% | 84% | 62% | 96% | 92% |
| floor 0.6 x vol252 base 0.30 | 21 | 1.12 | 0.72..1.54 | -28.5% | -52.5%..-27.4% (-37.3%) | 19.8%..52.8% | 55% | 82% | 67% | 95% | 92% |
| cap 90% base 0.30 | 63 | 1.10 | 0.74..1.47 | -28.5% | -47.6%..-26.0% (-34.2%) | 19.9%..49.1% | 50% | 44% | 35% | 95% | 90% |
| cap 90% base 0.30 | 21 | 1.10 | 0.71..1.52 | -28.5% | -52.2%..-27.0% (-36.9%) | 18.7%..50.6% | 51% | 45% | 40% | 94% | 91% |
| G1 (reference) | 63 | 0.92 | 0.56..1.30 | -36.3% | -58.9%..-31.7% (-42.5%) | 14.3%..46.0% | 21% | 5% | 10% |  |  |
| G1 (reference) | 21 | 0.92 | 0.52..1.34 | -36.3% | -64.7%..-33.2% (-45.8%) | 12.8%..47.8% | 24% | 6% | 9% |  |  |

## 6. Verdict

1. **The gap risk is real and cannot be bought off cheaply with weights alone.** G3 can lose 60% of the account on one 1987-style day; on 3 of the 10 random shock dates it would have lost 57-60%, and a crash followed by a -10% aftershock costs -72%. Only a hard cap bounds this, and the cap is pure insurance: about 1.7 CAGR points per 10 points of cap (cap 90%: 33.7%, gap loss -54%; cap 80%: 31.9%, -48%; cap 70%: 30.2%, -42%) with **zero** improvement in the realised design drawdown, because G3's real drawdowns were slow grinds at ~45% weight. The objective cannot see a risk that did not happen in 2010-22, so it rejects every cap below 90%. Whether to pay the premium is an owner's risk-tolerance decision, not an optimisation result: if a one-day loss above ~50% of the account is unacceptable, use a cap of 80% and expect roughly 3 CAGR points less.

2. **Intraweek emergency exits do not work** at end-of-day granularity: the next-close execution cannot avoid the gap day, and the post-shock days in history were mostly rebounds. They only help if the crash continues (cluster loss -57% vs -72% for G3 at k = 2.5) at a cost of ~4 CAGR points and a Sharpe below the floor. Vol targeting already does the post-crash de-risking a week later.

3. **Vol floor and vol-of-vol damping are nearly free but nearly useless.** `finalist_1` (volvol lam=0.25 base 0.30) improves design Sharpe 1.10 -> 1.12 and max DD -28.5% -> -27.2% for 0.6 CAGR points, and the same small edge shows on RECENT (DD -26.9% vs -28.2%); the paired bootstrap has its Sharpe above G3's in 90% of resamples (not deflated for the 91 configs tried). `finalist_2` (floor 0.6 x vol252 base 0.30) costs nothing, helps exactly in the calm-spell case it was built for (2021-08-18 shock: -23% instead of -31%), and otherwise changes little. Neither lowers the -60% gap limit. Their objective gains (+0.04 and +0.003 Calmar) are far smaller than the noise below and come from a search of 91 configurations.

4. **Overfitting statistics.** (a) Deflated Sharpe: G3's 1.10 beats the best-of-1,500-by-luck hurdle with probability 0.97 (empirical trial dispersion) / 0.94 (independent trials, N_eff 68) / only 0.72 against the harshest reading (1,500 independent trials). So the strategy class very probably has a real positive Sharpe, but its size is uncertain. (b) PBO: choosing the best of 240 G3 variants (k, n, base, weekday) on half the design and checking the other half gives PBO 56% by Sharpe and 36% by Calmar; for this agent's overlay grid 57% / 59%. In plain words: fine-tuning these parameters is a coin flip; the in-sample winner does no better out-of-sample than a random member, and the OOS-vs-IS slope is negative. The good news in the same numbers: no split produced a losing out-of-sample winner and the median variant keeps an OOS Sharpe of ~1.1, i.e. the *family* is robust and the *specific setting* is not. The decision weekday alone moves median design Calmar from 1.04 (Thu) to 1.33 (Mon), more than any overlay. (c) Bootstrap: G3's design Sharpe 90% interval is 0.74..1.48 and its max DD interval -49%..-27% (median -35%): with the same edge and a different ordering of the same quarters, a -35% drawdown is the typical outcome and -50% is plausible, before any gap event. G3 itself meets the objective's CAGR/Sharpe floors in only 51% of resamples, because the 1.10 Sharpe floor sits on G3's own estimate (1.104): many overlays here 'fail' by a hair (Sharpe 1.08-1.099 or CAGR 32-33%), which is noise, not evidence. G3 does beat G1 in Sharpe in 95% and in Calmar in 90% of paired resamples, the one comparison here that is reasonably solid.

5. **Recommendation.** Keep G3 as the core. If one overlay is adopted, `finalist_1` (vol-of-vol, lambda 0.25) is the only one with a consistent, if small, design and RECENT benefit, but it should be treated as a tie with G3. `finalist_3` (cap 90% base 0.30) is the cheapest hard gap limit that passes the objective (-54% worst day instead of -60%, -1.5 CAGR points). For real crash protection the honest options are a lower cap chosen by risk tolerance (cost ~1.7 CAGR points per 10 points) or simply sizing the account so that a 60% one-day loss is survivable. Note that the design window contains no -20% Nasdaq-100 day (QQQ's worst design day is -12.0%, 16 Mar 2020, and 1987 predates the panel), so the gap risk is a scenario, not a backtest result; only a cap bounds it.

Configurations counted this round by this agent: 91 selection configs + 240 overfitting-family variants (not used to select).
