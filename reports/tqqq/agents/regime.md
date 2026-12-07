# Regime and macro risk signals (agent: regime)

Script: `research_loop/agents/regime.py` (re-runnable: `python research_loop/agents/regime.py`). Full design grid: `reports/tqqq/agents/regime_design_grid.csv`; frozen finalists: `reports/tqqq/agents/regime_finalists.json`.

## Method

Each macro/regime signal is converted to a benign score (positive = risk-on) with a sign fixed a priori (see the script docstring), clipped to [-3, 3], using only data up to the decision-day close. The score scales the vol target continuously: `f = clip(1 + k*score + s*season, 0.5, 1.5)`, target = base x f (G1: base 30%/35%; G2 Turbo: each sleeve's 45%/30% SMA150 target x mult x f). Composites average the component scores (no single signal is fitted) and rescale by the composite's own rolling 252d std. A second rule family switches between two targets on the sign of the composite. All decisions are weekly (Friday close), executed via `g2_lab.run()` (one-day delay, 0.15% cost, INR).

Stages: A = 11 single signals x 2 variants x k{0.25,0.5} on G1 and G2, plus Halloween tilt alone; B = 4 composites (macro, volatility, all, top4 = best 4 distinct signals from stage A by design Calmar) x k{0.25,0.5,0.75} x season{0,0.1} x base{2} on G1 and G2; C = 4 composites x 4 (hi, lo) target pairs on G1 and G2.

**Configurations evaluated on design: 220** (plus the 2 baselines). Top-4 set chosen in stage A: breadth_iwm(63), breadth_rsp(126), rates(126), vrp(z).

Configs passing the constraints (CAGR >= 25%, Sortino >= G1's 1.249): 108 of 220; of those, beating G1's design Calmar 0.771: 51.

## Top 10 design results (2010-03-12 .. 2022-12-31)

| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| **baseline G1 (30% vt)** | 28.0% | -36.3% | 0.89 | 1.25 | 0.77 | 1.40 |
| **baseline G2 Turbo** | 30.2% | -39.5% | 0.87 | 1.22 | 0.76 | 1.39 |
| B G1 scale top4 k=0.5 base=0.3 s=0.0 | 34.9% | -27.1% | 1.10 | 1.59 | 1.28 | 1.54 |
| B G1 scale top4 k=0.5 base=0.3 s=0.1 | 34.8% | -27.1% | 1.10 | 1.59 | 1.28 | 1.54 |
| B G1 scale top4 k=0.75 base=0.3 s=0.1 | 35.2% | -27.5% | 1.12 | 1.62 | 1.28 | 1.55 |
| B G1 scale top4 k=0.25 base=0.3 s=0.0 | 33.8% | -26.8% | 1.06 | 1.52 | 1.26 | 1.51 |
| B G1 scale top4 k=0.75 base=0.3 s=0.0 | 34.8% | -27.7% | 1.10 | 1.60 | 1.25 | 1.55 |
| B G1 scale top4 k=0.75 base=0.35 s=0.1 | 36.6% | -29.9% | 1.08 | 1.56 | 1.22 | 1.52 |
| B G1 scale top4 k=0.5 base=0.35 s=0.0 | 36.4% | -29.8% | 1.07 | 1.53 | 1.22 | 1.51 |
| B G1 scale top4 k=0.75 base=0.35 s=0.0 | 36.4% | -30.3% | 1.08 | 1.55 | 1.20 | 1.52 |
| B G1 scale top4 k=0.5 base=0.35 s=0.1 | 36.1% | -30.2% | 1.06 | 1.53 | 1.20 | 1.51 |
| B G1 scale top4 k=0.25 base=0.3 s=0.1 | 32.5% | -27.8% | 1.03 | 1.48 | 1.17 | 1.49 |

## Finalists (frozen on design before any holdout call)

**finalist_1()** - G1 scaled by composite of breadth_iwm(63), breadth_rsp(126), rates(126), vrp(z): f = clip(1 + 0.5 x score, 0.5, 1.5); TQQQ weight = min(1, 30% x f / 20d vol); weekly, rest BIL.  
Design: CAGR 34.9%, max DD -27.1%, Sharpe 1.10, Sortino 1.59, Calmar 1.28, PF wk 1.54, avg invested 60%, turnover 11.1x/yr.

**finalist_2()** - G1 scaled by signal breadth_iwm:63: f = clip(1 + 0.5 x score, 0.5, 1.5); TQQQ weight = min(1, 30% x f / 20d vol); weekly, rest BIL.  
Design: CAGR 34.1%, max DD -30.0%, Sharpe 1.08, Sortino 1.57, Calmar 1.14, PF wk 1.53, avg invested 60%, turnover 10.5x/yr.

**finalist_3()** - G1 regime switch on composite of breadth_iwm(63), breadth_rsp(126), rates(126), vrp(z): TQQQ weight = min(1, T / 20d vol), T = 40% if composite > 0 else 20%; weekly (Friday close), rest BIL.  
Design: CAGR 33.7%, max DD -31.4%, Sharpe 1.06, Sortino 1.52, Calmar 1.07, PF wk 1.51, avg invested 61%, turnover 10.4x/yr.

Signal definitions used by the finalists (all windows end at the decision-day close; z(x, n) = (x - mean_n) / std_n, clipped to [-3, 3], 0 during warm-up):

- breadth_iwm(63) = z(log(IWM/SPY), 63)
- breadth_rsp(126) = z(log(RSP/SPY), 126)
- rates(126) = -z(^TNX, 126)   (10y yield above its 126d mean = negative score)
- vrp(z) = z(log(^VIX / SPY 20d realised vol in %), 126)
- composite = mean of the component scores / its own rolling 252d std (63d min), clipped to [-3, 3]

Tunable parameters: finalist_2 has 3 (lookback 63, k 0.5, base 30%). finalist_1 has 2 numeric (k 0.5, base 30%) plus the discrete stage-A choice of the 4 components and their variants; finalist_3 has 2 numeric (40% / 20%) plus the same component choice. Fixed constants (clip +/-3, f in [0.5, 1.5], 252d rescale, 20d vol, weekly Friday decisions) were set before the search. The component selection is the main degree of freedom and the main overfitting risk.

Best G2-basket result: A scale breadth_iwm:63 k=0.5 mult=1.0 (design CAGR 34.2%, max DD -33.8%, Sortino 1.44, Calmar 1.01); it did not make the top 3 by objective.

## Holdout (called once per finalist)

### Validation 2023-2025

| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 (30% vt) | 52.0% | -30.8% | 1.46 | 2.11 | 1.69 | 1.68 |
| G2 Turbo | 53.6% | -39.7% | 1.25 | 1.80 | 1.35 | 1.56 |
| finalist_1 | 52.7% | -26.4% | 1.57 | 2.37 | 2.00 | 1.85 |
| finalist_2 | 39.7% | -27.6% | 1.31 | 1.87 | 1.44 | 1.63 |
| finalist_3 | 55.9% | -28.2% | 1.62 | 2.43 | 1.98 | 1.86 |

### Lockbox 2026 (to Dec 4)

| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 (30% vt) | 13.2% | -28.5% | 0.52 | 0.73 | 0.46 | 1.22 |
| G2 Turbo | 30.5% | -34.0% | 0.82 | 1.15 | 0.90 | 1.38 |
| finalist_1 | 0.2% | -22.6% | 0.17 | 0.23 | 0.01 | 1.05 |
| finalist_2 | 26.5% | -24.2% | 0.81 | 1.16 | 1.09 | 1.37 |
| finalist_3 | 0.6% | -26.6% | 0.20 | 0.26 | 0.02 | 1.06 |

### Full 2010-2026

| Config | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 (30% vt) | 31.1% | -36.3% | 0.97 | 1.36 | 0.86 | 1.44 |
| G2 Turbo | 34.1% | -39.7% | 0.94 | 1.32 | 0.86 | 1.42 |
| finalist_1 | 35.6% | -27.1% | 1.13 | 1.63 | 1.31 | 1.56 |
| finalist_2 | 34.7% | -30.0% | 1.10 | 1.59 | 1.16 | 1.54 |
| finalist_3 | 35.3% | -31.4% | 1.10 | 1.58 | 1.12 | 1.53 |

## Verdict

Written after the single holdout pass; nothing was re-tuned afterwards (re-running the script re-computes the same
frozen rules and the same numbers).

**Mostly a negative result for macro signals, with one partial exception (breadth).**

1. *Design*: of 11 pre-specified macro/regime signals, only breadth (IWM/SPY, and weakly RSP/SPY and the 10y-yield
   trend) improved G1's design Calmar of 0.77. Credit (HYG/IEF, HYG/LQD), curve slope, dollar, commodities,
   VIX term structure, VRP and VIX level as continuous scalers all left Calmar at or below G1's (0.41-0.74 on G1).
   The pre-specified composites (all 11 signals, the volatility trio) were worse than G1; the "macro" composite was
   roughly equal. Halloween tilt alone: 0.66, i.e. harmful. Two-target regime switches were worse than continuous
   scaling on G1 for every signal set (on G2 the macro-composite switch, Calmar 0.85, was the one exception). The best design results all come from the "top4" composite, whose membership was
   itself chosen on design data (selection bias on top of the 220-config search), so its 1.29 design Calmar is
   optimistic.
2. *Holdout, risk*: all three finalists had smaller drawdowns than G1 in both holdout windows (2023-25: -26% to
   -28% vs -31%; 2026: -23% to -27% vs -29%). That part generalised.
3. *Holdout, return*: inconsistent. finalist_1 (top4 composite) and finalist_3 (top4 switch) matched/beat G1 in
   2023-25 (Calmar ~2.0 vs 1.69) but were flat in 2026 (CAGR ~0% vs G1 +13%, G2 Turbo +31%): the composite,
   driven mainly by the 10y-yield component, stayed negative through the Apr-Oct 2026 rally and kept them
   under-invested (avg 45% invested vs G1's 53%). finalist_2 (IWM/SPY breadth
   alone) did the opposite: worse than G1 in 2023-25 (CAGR 40% vs 52%, Calmar 1.44 vs 1.69) but better in 2026
   (CAGR 26.5%, DD -24%, Calmar 1.09 vs 0.46). No finalist beat G1 in both holdout windows on Calmar.
   Full-period figures include the design years and are therefore flattering.

**Recommendation**: do not replace G1/G2 Turbo with any of these rules on this evidence. The one idea worth carrying
forward is breadth (small-cap / equal-weight relative strength) as a mild drawdown dampener, ideally tested as one
input in a pre-registered blend rather than tuned further here. Macro signals (credit, curve, dollar, commodities)
should be considered failed for this account: they did not even help in-sample.

