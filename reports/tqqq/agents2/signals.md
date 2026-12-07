# Round 2: signals that scale risk (the "f" dial on G3)

Script: `research_loop/agents2/signals.py`. Re-run it with `python -m research_loop.agents2.signals` (about 10 s). Import the finalists with `from research_loop.agents2.signals import finalist_1, finalist_2, finalist_3`. Each returns a weight DataFrame for `g3_lab.run()`, and each takes an optional `dow` argument (0 = Monday .. 4 = Friday, the default).
CSV outputs in this folder:
- `signals_design.csv`: every search configuration.
- `signals_neighbourhood.csv`, `signals_windows.csv`, `signals_weekday.csv`: robustness checks.
- `signals_summary.csv`: finalists and baselines.
- `signals_finalists.json`: frozen parameters.

All selection was done on DESIGN (2010-03-12 to 2022-12-31) with `g3_lab.objective()`. RECENT (2023 to 2026-12-04) is reported but was not used to choose anything. No metric was computed on dates before 2010. Rolling signal windows reach back into 2009 for warm-up only, exactly as G3's own z-score does.

## Rule family (fixed before the search)

Every Friday close:
- S = mean of the chosen component scores, each clipped to ±3.
- f = clip(1 + k·S + s·season, 0.5, 1.5).
- TQQQ weight = min(1, base·f / vol20(TQQQ)). The rest goes to UUP.

This is the same skeleton as `g3_lab.g3()`. Execution, costs and INR conversion come from `g3_lab.run()`. Inputs are limited to 1990-era series: IWM_px/SPY_px; QQQ, SPY, SOXL, UUP, TLT, IEF and BIL returns; and VIX.

Components. Each sign was fixed a priori and never flipped:

| name | definition | economic reason |
|---|---|---|
| brd63 | +z63(log IWM/SPY) | small caps keeping up means broad risk appetite and credit availability (G3's signal) |
| brd_mh | mean of z21/z63/z126 of the same ratio | breadth without picking one window |
| tsm_t | mean over h = 21/63/126/252 of clip(r_h/(σ252·√h), ±3), on QQQ | continuous time-series momentum (t-stat) |
| tsm_s | mean of sign(r_h) over the same horizons | continuous average-sign TSMOM |
| vrp / vrp_d | +z252 of log(VIX/RV20 SPY), or of VIX² − RV² | variance risk premium: a paid fear premium is benign; realised above implied means stress |
| vov | −z252(21d std of Δlog VIX) | high volatility of volatility means an unstable regime |
| vixz | −z252(log VIX) | control (VIX level failed in round 1) |
| semi / semi126 | +z63 / z126 of log(SOX/QQQ), with SOX ≈ (SOXL + 2·BIL)/3 | semis leading means the growth/capex cycle is up |
| sbcorr | clip(−3·corr63(QQQ, TLT), ±3) | positive stock-bond correlation means an inflation regime |
| infl | −√(max(0,−t63 QQQ)·max(0,−t63 TLT)) | QQQ and TLT falling together means an inflation shock (as in 2022) |
| bond | +clip(t-stat of TLT's 126-day return, ±3) | bonds rallying means falling yields, a tailwind for long-duration tech |
| dollar | −t-stat of UUP's 63-day return | a dollar surge means global tightening |
| narrow | −z63(log QQQ/SPY) | mega-caps running far ahead of the index means a narrow, fragile market |
| season | +1 Nov-Apr, −1 May-Oct | small additive tilt only |

## Configurations tested: 271 design evaluations (about 255 unique)

| stage | what | configs |
|---|---|---:|
| A | each component alone (k 0.5/1.0), each paired with brd63 (k 0.5/1.0), season tilt on G3 (s 0.05/0.1/0.2) | 61 |
| A2 | each component as an overlay on unchanged G3, f = 1 + 0.5·brd63 + k2·X with k2 = 0.25/0.5. Added after stage A because averaging halves breadth's weight. | 26 |
| B | **pre-registered** composites (written before any result): B1 brd63+tsm_t, B2 +vrp, B3 brd63+semi+tsm_t, B4 brd63+tsm_t+vrp+vov+semi+infl; k 0.5/0.75/1/1.5 × s 0/0.1 | 32 |
| C | data-driven: brd63 plus the 2 best non-breadth components from stage-A pairs (this picked **bond, vov**); k grid × base 0.30/0.35 | 8 |
| T | selection-bias diagnostic: brd63 plus every pair of 10 distinct-theme components, k = 1 | 45 |
| robustness | neighbourhood (k ±1 step × base ±0.05, plus 4 other weekdays) for G3 and the 5 best component sets | 78 |
| windows | one-window-at-a-time perturbations of the 3 finalists | 21 |

## Top 10 on design (2010-03 to 2022-12), with baselines

| config | CAGR | max DD | Sharpe | Sortino | Calmar | PF wk | objective |
|---|---:|---:|---:|---:|---:|---:|---:|
| **G1** (30% vol target, TQQQ/BIL) | 29.1% | -36.3% | 0.92 | 1.28 | 0.80 | 1.42 | fails |
| **G3** (breadth k0.5 + UUP) | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.54 | 1.232 |
| C brd63+bond+vov k1.0 b0.35 | 44.1% | -28.8% | 1.20 | 1.73 | 1.53 | 1.59 | 1.534 |
| C brd63+bond+vov k1.5 b0.35 | 44.9% | -29.3% | 1.22 | 1.76 | 1.53 | 1.60 | 1.534 |
| **C brd63+bond+vov k1.0 b0.30 (finalist_1)** | 40.9% | -26.7% | 1.21 | 1.74 | 1.53 | 1.60 | 1.531 |
| C brd63+bond+vov k1.5 b0.30 | 41.6% | -27.3% | 1.22 | 1.76 | 1.52 | 1.61 | 1.524 |
| C brd63+bond+vov k0.75 b0.30 | 39.0% | -26.5% | 1.16 | 1.67 | 1.47 | 1.57 | 1.472 |
| C brd63+bond+vov k0.75 b0.35 | 42.0% | -28.5% | 1.16 | 1.66 | 1.47 | 1.55 | 1.471 |
| C brd63+bond+vov k0.5 b0.30 | 36.3% | -26.2% | 1.10 | 1.57 | 1.39 | 1.52 | 1.388 |
| **brd63+bond k0.5 b0.30 (finalist_2)** | 38.4% | -29.2% | 1.14 | 1.64 | 1.31 | 1.55 | 1.315 |
| **T brd63+bond+narrow k1.0 b0.30 (finalist_3)** | 40.6% | -30.9% | 1.23 | 1.79 | 1.31 | 1.61 | 1.315 |
| T brd63+semi+sbcorr k1.0 b0.30 | 38.6% | -29.9% | 1.11 | 1.60 | 1.29 | 1.54 | 1.290 |

G1 in this table comes from `g3_lab` (deep panel). It differs slightly from the 28.0% / 0.77 in `g3_synthesis.md`.

What the stages showed on design:
- **Single components replacing breadth.** None comes close to breadth. Every one has Calmar ≤ 0.96 and fails the constraints. Continuous TSMOM made things worse (Calmar about 0.70, max DD about -40%), so trend still hurts even when it is not binary. VRP 0.80 to 0.96, vol-of-vol 0.72 to 0.75, semis 0.81 to 0.96.
- **Pre-registered composites B1-B4.** All 32 fail the constraints, with best Calmar 1.14 (B3). Adding TSMOM, VRP or semis to breadth dilutes it.
- **Overlays on G3.** No single extra component helps beyond noise. The best that passes the constraints is G3 + 0.5·vov at 1.24, against 1.23. The season tilt s = 0.1 gives 1.27.
- **Triple scan.** Across the 45 breadth+X+Y composites, design Calmar has a median of 1.08 (mean 1.08, std 0.14). Only 9 of 45 pass the constraints. The average 3-way composite is therefore worse than G3. brd63+bond+vov, at 1.53, is the single outlier, about 3 std above the mean; the next best is 1.31. **Its in-sample result is partly a best-of-45 pick.**

## Finalists (frozen on design; rule pre-registered in the script docstring)

The rule:
1. Take the best configuration of each distinct component set. Configurations within 0.01 of the set's best count as ties, and ties go to the plainer setting (lower base, then lower k).
2. Keep a set if its neighbourhood median Calmar is at least G3's neighbourhood median of 1.224. Calmar replaced objective here because G3's neighbourhood median *objective* is −inf: most of its neighbours miss the Sharpe ≥ 1.10 floor.
3. Take up to 3 kept sets in order of objective.

The top 3 kept sets all contain `bond` (the 4th was brd63+semi+sbcorr), so the finalists share one idea. That is a concentration risk the lead should know about.

1. **finalist_1: breadth + bond trend + vol-of-vol.** S = mean(z63 log IWM/SPY; clip(t-stat of TLT's 126-day log return, ±3); −z252 of the 21d std of Δlog VIX). f = clip(1 + 1.0·S, 0.5, 1.5). TQQQ weight = min(1, 0.30·f / vol20). The rest goes to UUP, decided on Fridays. Tunable: k, base and the component set (windows 63/126/21/252 were fixed a priori). That makes 2 numeric parameters plus one selection.
2. **finalist_2: breadth + bond trend.** S = mean(z63 IWM/SPY; t-stat of TLT's 126-day return). f = clip(1 + 0.5·S, 0.5, 1.5). Base 0.30, rest UUP. Tunable: k and base, plus the component pick.
3. **finalist_3: breadth + bond trend + anti-narrowness.** S = mean(z63 IWM/SPY; TLT t126; −z63 log QQQ/SPY). k = 1.0, base 0.30, rest UUP. This set came from the triple scan, so it also carries selection bias.

| strategy | design CAGR / DD / Sharpe / Sortino / Calmar | RECENT 2023-26 CAGR / DD / Sharpe / Calmar | 2010-26 CAGR / DD / Calmar | avg TQQQ wt | trades/yr design / recent |
|---|---|---|---|---:|---|
| G1 | 29.1% / -36.3% / 0.92 / 1.28 / 0.80 | 41.8% / -30.8% / 1.22 / 1.36 | 31.9% / -36.3% / 0.88 | 66% | 28.7 / 33.5 |
| G3 | 35.1% / -28.5% / 1.10 / 1.60 / 1.23 | 36.0% / -28.2% / 1.14 / 1.28 | 35.3% / -28.5% / 1.24 | 61% | 31.6 / 35.1 |
| finalist_1 | 40.9% / -26.7% / 1.21 / 1.74 / **1.53** | 34.7% / -29.1% / 1.10 / 1.19 | 39.5% / -29.1% / 1.36 | 64% | 30.6 / 34.3 |
| finalist_2 | 38.4% / -29.2% / 1.14 / 1.64 / 1.31 | 36.9% / -27.0% / 1.18 / **1.37** | 38.1% / -29.2% / 1.30 | 65% | 32.5 / 36.1 |
| finalist_3 | 40.6% / -30.9% / 1.23 / 1.79 / 1.31 | 33.0% / -27.2% / 1.07 / 1.22 | 38.8% / -30.9% / 1.26 | 61% | 36.5 / 32.0 |
| (ref) G3 + season 0.1 | 35.2% / -27.8% / 1.11 / 1.61 / 1.27 | 35.8% / -27.1% / 1.14 / 1.32 | n/a | 61% | 30.9 / 35.6 |

Trades per year counts the days on which any sleeve's target weight moves by more than 3 points. Decisions are weekly, so the maximum is about 50. PF weekly on RECENT: G3 1.55, F1 1.52, F2 1.56, F3 1.52.

Calendar years:

| year | G1 | G3 | F1 | F2 | F3 |
|---|---:|---:|---:|---:|---:|
| 2010 (from Mar) | 31% | 22% | 54% | 32% | 34% |
| 2011 | 19% | 22% | 21% | 22% | 48% |
| 2012 | 41% | 43% | 46% | 48% | 35% |
| 2013 | 113% | 114% | 96% | 99% | 94% |
| 2014 | 30% | 24% | 31% | 38% | 35% |
| 2015 | 4% | 20% | 17% | 21% | 31% |
| 2016 | -2% | 14% | 17% | 13% | 24% |
| 2017 | 89% | 80% | 76% | 72% | 76% |
| 2018 | 2% | 9% | 30% | 23% | 29% |
| 2019 | 55% | 47% | 71% | 65% | 64% |
| 2020 | 44% | 74% | 76% | 71% | 55% |
| 2021 | 40% | 36% | 35% | 32% | 46% |
| 2022 | -30% | -11% | -7% | -10% | -19% |
| 2023 | 90% | 49% | 61% | 62% | 52% |
| 2024 | 45% | 32% | 24% | 38% | 46% |
| 2025 | 26% | 29% | 31% | 29% | 19% |
| 2026 (to Dec 4) | 12% | 31% | 23% | 19% | 16% |

## Robustness

**Parameter neighbourhood on design** (k one step either side, base ±0.05; Calmar, with "fails" where a constraint is missed):

| rule | k | base 0.25 | base 0.30 | base 0.35 |
|---|---|---|---|---|
| G3 | 0.25 / 0.5 / 0.75 | 1.22 / 1.25 / 1.27 | 1.25 / **1.23** / 1.16 | 1.18 / 1.10 / 1.02 |
| F1 | 0.75 / 1.0 / 1.5 | 1.36 / 1.43 / 1.45 | 1.47 / **1.53** / 1.52 | 1.47 / 1.53 / 1.53 |
| F2 | 0.25 / 0.5 / 0.75 | 1.19 / 1.30 / 1.26 | 1.18 / **1.31** / 1.21 | 1.26 / 1.27 / 1.22 |
| F3 | 0.75 / 1.0 / 1.5 | 1.33 / 1.29 / 1.27 | 1.33 / **1.31** / 1.30 | 1.36 / 1.39 / 1.37 |

Each cell lists the three k values in order. All 9 F1 cells and all 9 F3 cells pass the CAGR and Sharpe constraints. Only 2 of G3's 9 cells pass.

**Window perturbations on design** (one component window changed at a time; Calmar):
- F1:
  - breadth 42 / 126: 1.50 / 1.28
  - bond 63 / 252 / IEF instead of TLT: 1.50 / 1.43 / 1.48
  - vov z-window 126 / 504: 1.41 / 1.48
  - vov std window 10 / 42: 1.48 / 1.50
  - All 9 perturbations stay at or above 1.28.
- F2:
  - breadth 42 / 126: 1.33 / 1.31
  - bond 63 / 252 / IEF: 1.32 / 1.16 (fails the Sharpe floor) / 1.24
- F3: 1.23 to 1.49.

**Decision weekday** (design Calmar | RECENT Calmar):

| rule | Mon | Tue | Wed | Thu | Fri | mean |
|---|---|---|---|---|---|---|
| G3 | 1.30 \| 1.20 | 1.25 \| 1.27 | 1.17 \| 1.29 | 1.12 \| 1.30 | 1.23 \| 1.28 | 1.21 \| 1.27 |
| F1 | 1.49 \| 1.18 | 1.43 \| 1.22 | 1.22 \| 1.24 | 1.30 \| 1.15 | 1.53 \| 1.19 | 1.39 \| 1.20 |
| F2 | 1.57 \| 1.37 | 1.49 \| 1.32 | 1.27 \| 1.38 | 1.17 \| 1.37 | 1.31 \| 1.37 | 1.36 \| 1.36 |
| F3 | 1.33 \| 1.09 | 1.26 \| 1.23 | 1.25 \| 1.18 | 1.24 \| 1.29 | 1.32 \| 1.22 | 1.28 \| 1.20 |

RECENT CAGR averaged over the 5 weekdays: G3 34.7%, F1 33.5%, F2 35.9%, F3 31.8%.

## Honest verdict

- **The search found one real idea: bond trend. Most of the design gain did not hold up on RECENT.** Adding TLT's 126-day trend to breadth improves design Calmar in every variant tested. The improvement holds across k, base, windows, IEF instead of TLT, and all five weekdays. Adding vol-of-vol on top (F1) lifts design Calmar from 1.23 to 1.53, with higher CAGR (40.9% against 35.1%), lower drawdown (-26.7% against -28.5%) and a smooth neighbourhood.
- **On 2023-26, F1 is slightly worse than G3** on every weekday (Calmar 1.19 against 1.28; CAGR 34.7% against 36.0%). The triple scan shows F1 was the best of 45 three-way composites. A typical one is *worse* than G3. Read F1's 1.53 as optimistic, and expect perhaps G3-like results out of sample.
- **F2 (breadth + bond, 2 components) is the most credible.** Its design gain is smaller (Calmar 1.31 against 1.23; CAGR +3.3 pts). It matched or beat G3 on RECENT on all 5 weekdays (mean Calmar 1.36 against 1.27, max DD -27.0% against -28.2%). One weakness: bond@252 fails the Sharpe floor.
- **F3 looks good on design but has the worst 2022 (-19%) and the weakest RECENT result.** I would not promote it.
- **Structural risk shared by all three finalists.** The bond component rewards falling yields. 2010-2021 was a secular bond bull, and the 1990-2009 DEEP test is mostly a bond bull too, so it may flatter these rules. A persistent bond bear market (rising yields, as in 2022-23) would keep exposure lower.
- **Failed in this area:** continuous TSMOM (alone and in composites), VRP, vol-of-vol alone, semis leadership, VIX level, stock-bond correlation, the dollar, narrowness alone, and all four pre-registered economic composites. Halloween seasonality is a tiny, harmless tilt (+0.04 Calmar) that is not worth the parameter.
- **Recommendation.** If the lead takes one rule into the DEEP test, take **finalist_2**, with finalist_1 as the higher-upside alternative. Otherwise keep G3: none of these is a clear out-of-sample improvement.
