# Position sizing & risk framework (agent: sizing_risk)

Script: `research_loop/agents/sizing_risk.py` (re-run: `python -m research_loop.agents.sizing_risk`). Engine, costs (0.15%/turnover), INR conversion and protocol: `research_loop/g2_lab.py`.

**Configurations evaluated on design (2010-03-12..2022-12-31): 233** (incl. the 2 baselines). Every evaluation is counted; holdout() was called only after the 3 finalists were fixed, once each.

## What was tested

- 19 volatility forecasts for G1 x target vol 25/30/35/40%: close-to-close 10/20/40/60d, EWMA half-life 5/10/20/40, Parkinson, Garman-Klass, Yang-Zhang 10/20, downside semivol, 3 x underlying (QQQ) vol, VIX-implied (VIX x trailing realised/implied ratio), RMS blend and max of fast/slow vol, GARCH(1,1) refit yearly on an expanding window (grid-MLE, variance targeting, 5-day-ahead forecast).
- Rebalancing/response rules: asymmetric *cut-daily / add-Friday*, hysteresis on the daily cut (10/20%), no-trade bands, slow add-back (+25%/wk), full daily rebalance.
- Vol-of-vol penalty, fractional Kelly (trailing mean / EWMA variance).
- G2 basket: per-sleeve estimator x regime targets, covariance-aware basket vol targeting (EWMA covariance, half-life 10/20/40, regime-tilted sleeve mix).
- Equity-path overlays simulated step by step on the strategy's own INR equity (decision at t uses equity through t-1; cross-checked against g2_lab.run): linear drawdown brake vs trailing-252d high, CPPI-style cushion, equity-curve moving-average filter; applied to G1, G2 Turbo and the best G1/G2 sizing rules.

Parameter-count convention: inherited constants (target vol, vol window, up/down targets, SMA length) and anything varied in the search count as tuned; rules with > 4 are marked ineligible.

## Top 10 design results (by objective)

| # | Config | Family | Params | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk | Eligible |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | G2best eqma200 | G2-overlay | 5 | 27.3% | -30.1% | 0.90 | 1.25 | 0.91 | 1.43 | no |
| 2 | G2 cc20 0.45/0.3 cutdaily x0.1 | G2-sleeve-asym | 5 | 32.0% | -36.5% | 0.93 | 1.30 | 0.88 | 1.42 | no |
| 3 | G2 cc20 0.4/0.25 cutdaily x0.1 | G2-sleeve-asym | 5 | 29.8% | -34.0% | 0.93 | 1.30 | 0.88 | 1.42 | no |
| 4 | G2 und_ew10 0.4/0.25 cutdaily | G2-sleeve-asym | 4 | 29.9% | -34.3% | 0.94 | 1.31 | 0.87 | 1.42 | yes |
| 5 | G2 cc20 0.5/0.3 cutdaily | G2-sleeve-asym | 4 | 33.0% | -38.0% | 0.93 | 1.31 | 0.87 | 1.42 | yes |
| 6 | G2 cc20 0.45/0.3 cutdaily | G2-sleeve-asym | 4 | 31.7% | -36.4% | 0.93 | 1.30 | 0.87 | 1.42 | yes |
| 7 | G2 cc20 0.4/0.25 cutdaily | G2-sleeve-asym | 4 | 29.5% | -34.0% | 0.92 | 1.30 | 0.87 | 1.42 | yes |
| 8 | G2 und_ew10 0.45/0.3 cutdaily | G2-sleeve-asym | 4 | 32.5% | -37.6% | 0.94 | 1.33 | 0.86 | 1.42 | yes |
| 9 | G2 cc20 0.4/0.25 cutdaily x0.2 | G2-sleeve-asym | 5 | 29.4% | -34.4% | 0.91 | 1.28 | 0.86 | 1.41 | no |
| 10 | G2 ew10 0.45/0.3 cutdaily | G2-sleeve-asym | 4 | 32.2% | -37.7% | 0.94 | 1.33 | 0.85 | 1.42 | yes |
| ref | G1 baseline | baseline | 2 | 28.0% | -36.3% | 0.89 | 1.25 | 0.77 | 1.40 | reference |
| ref | G2 Turbo baseline | baseline | 4 | 30.2% | -39.5% | 0.87 | 1.22 | 0.76 | 1.39 | fails Sortino constraint |

## Best design result per idea family

| Family | Configs | Best config | Design Calmar | CAGR | Sortino |
|---|---|---|---|---|---|
| G1-asym | 37 | G1 und_cc20 tv0.250 cutdaily | 0.846 | 25.7% | 1.36 |
| G1-est | 75 | G1 und_cc20 tv0.25 | 0.833 | 25.5% | 1.30 |
| G1-kelly | 6 | G1 kelly k0.5 lb252 | 0.600 (fails constraint) | 26.5% | 1.09 |
| G1-overlay | 28 | G1cut ddlin 0.15/0.35 smin0.5 | 0.826 | 26.9% | 1.29 |
| G1-vov | 6 | G1 vov ew10 lam2.0 tv0.35 | 0.743 | 26.4% | 1.28 |
| G2-overlay | 12 | G2best eqma200 | 0.908 | 27.3% | 1.25 |
| G2-port | 18 | G2port hl10 0.4/0.3 | 0.678 (fails constraint) | 29.8% | 1.17 |
| G2-port-asym | 3 | G2port hl10 0.4/0.25 cutdaily | 0.754 | 31.5% | 1.26 |
| G2-sleeve | 27 | G2 garch 0.5/0.3 | 0.730 | 32.2% | 1.25 |
| G2-sleeve-asym | 19 | G2 cc20 0.45/0.3 cutdaily x0.1 | 0.877 | 32.0% | 1.30 |
| baseline | 2 | G1 baseline | 0.771 | 28.0% | 1.25 |

## Finalists (selection rule fixed before holdout: best eligible config by design objective in each of three mechanism groups: G2 basket sizing / G1 sizing / equity-path overlay)

**finalist_1()** - group *G2 basket sizing* - `G2 und_ew10 0.4/0.25 cutdaily` (design objective 0.872, design turnover 7.4x/yr)

```
G2 basket, underlying-vol sizing, asymmetric rebalancing.
Sleeves TQQQ/TECL/SOXL/UPRO, each weight = 1/4 * min(1, target / (3 x EWMA(halflife 10d) vol of its index)),
index = QQQ/XLK/SMH/SPY, target = 40% if index > its 150-day SMA else 25%.  Full re-set every Friday close;
on any other day a sleeve is cut at the close as soon as its target falls below the weight held (no adds intra-week).
Tuned params (4): up=0.40, down=0.25, SMA n=150, EWMA halflife=10.
```

**finalist_2()** - group *G1 sizing* - `G1 und_cc20 tv0.250 cutdaily` (design objective 0.846, design turnover 8.3x/yr)

```
G1 with underlying-vol sizing, asymmetric rebalancing.
TQQQ weight = min(1, 0.25 / (3 x 20-day close-to-close annualised vol of QQQ)); full re-set every Friday close,
cut on any day the target falls below the weight held; rest BIL.  Tuned params (2): tv=0.25, window=20.
```

**finalist_3()** - group *Equity-path overlay* - `G1cut ddlin 0.15/0.35 smin0.5` (design objective 0.826, design turnover 9.1x/yr)

```
G1 (cut-daily variant) with an own-equity drawdown brake.
Base: TQQQ weight = min(1, 0.30 / 20d vol of TQQQ), re-set Fridays, cut any day the target drops below the holding.
Multiplier s from the strategy's own INR equity through the previous close: dd = equity / max(equity, last 252d) - 1;
s = 1 if dd >= -15%, 0.5 if dd <= -35%, linear in between; s re-set on Fridays and may only fall intra-week.
Tuned params (4): tv=0.30, window=20, d0=0.15, smin=0.5 (d1 = d0 + 0.20; 252d peak look-back fixed).
Live use: compute dd on the real account equity (INR).
```

## Holdout (called once per finalist)

### Design 2010-03-12..2022

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 baseline | 28.0% | -36.3% | 0.89 | 1.25 | 0.77 | 1.40 |
| G2 Turbo baseline | 30.2% | -39.5% | 0.87 | 1.22 | 0.76 | 1.39 |
| finalist_1: G2 und_ew10 0.4/0.25 cutdaily | 29.9% | -34.3% | 0.94 | 1.31 | 0.87 | 1.42 |
| finalist_2: G1 und_cc20 tv0.250 cutdaily | 25.7% | -30.3% | 0.96 | 1.36 | 0.85 | 1.44 |
| finalist_3: G1cut ddlin 0.15/0.35 smin0.5 | 26.9% | -32.6% | 0.92 | 1.29 | 0.83 | 1.41 |

### Validation 2023-2025

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 baseline | 52.0% | -30.8% | 1.46 | 2.11 | 1.69 | 1.68 |
| G2 Turbo baseline | 53.6% | -39.7% | 1.25 | 1.80 | 1.35 | 1.56 |
| finalist_1: G2 und_ew10 0.4/0.25 cutdaily | 43.4% | -35.9% | 1.20 | 1.70 | 1.21 | 1.53 |
| finalist_2: G1 und_cc20 tv0.250 cutdaily | 40.2% | -25.5% | 1.40 | 2.01 | 1.57 | 1.65 |
| finalist_3: G1cut ddlin 0.15/0.35 smin0.5 | 43.8% | -28.6% | 1.34 | 1.91 | 1.53 | 1.61 |

### Lockbox 2026 (to 2026-12-04)

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 baseline | 13.2% | -28.5% | 0.52 | 0.73 | 0.46 | 1.22 |
| G2 Turbo baseline | 30.5% | -34.0% | 0.82 | 1.15 | 0.90 | 1.38 |
| finalist_1: G2 und_ew10 0.4/0.25 cutdaily | 16.7% | -31.5% | 0.59 | 0.82 | 0.53 | 1.26 |
| finalist_2: G1 und_cc20 tv0.250 cutdaily | 9.9% | -24.3% | 0.47 | 0.65 | 0.41 | 1.20 |
| finalist_3: G1cut ddlin 0.15/0.35 smin0.5 | 9.5% | -26.8% | 0.44 | 0.60 | 0.35 | 1.18 |

### Full 2010-2026

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---|---|---|---|---|---|
| G1 baseline | 31.1% | -36.3% | 0.97 | 1.36 | 0.86 | 1.44 |
| G2 Turbo baseline | 34.1% | -39.7% | 0.94 | 1.32 | 0.86 | 1.42 |
| finalist_1: G2 und_ew10 0.4/0.25 cutdaily | 31.4% | -35.9% | 0.96 | 1.35 | 0.88 | 1.43 |
| finalist_2: G1 und_cc20 tv0.250 cutdaily | 27.2% | -30.3% | 1.01 | 1.43 | 0.90 | 1.46 |
| finalist_3: G1cut ddlin 0.15/0.35 smin0.5 | 28.7% | -32.6% | 0.96 | 1.36 | 0.88 | 1.43 |

### Calendar-year returns (INR)

| Year | G1 baseline | G2 Turbo baseline | finalist_1: G2 und_ew10 0.4/0.25 cutdaily | finalist_2: G1 und_cc20 tv0.250 cutdaily | finalist_3: G1cut ddlin 0.15/0.35 smin0.5 |
|---|---|---|---|---|---|
| 2010 | 17.5% | 23.8% | 19.7% | 12.8% | 13.2% |
| 2011 | 18.6% | 0.1% | 5.7% | 18.4% | 13.4% |
| 2012 | 41.3% | 24.9% | 19.5% | 36.9% | 40.5% |
| 2013 | 113.1% | 133.7% | 125.8% | 88.2% | 107.7% |
| 2014 | 29.7% | 38.7% | 37.9% | 25.1% | 29.0% |
| 2015 | 4.3% | -4.2% | -10.7% | 2.8% | -2.3% |
| 2016 | -1.6% | 20.8% | 15.9% | -0.2% | -3.7% |
| 2017 | 89.2% | 93.8% | 92.8% | 79.3% | 89.9% |
| 2018 | 1.5% | -10.1% | -3.1% | 4.5% | 3.5% |
| 2019 | 55.1% | 83.7% | 69.4% | 45.3% | 43.1% |
| 2020 | 43.7% | 34.9% | 48.2% | 47.4% | 57.4% |
| 2021 | 40.1% | 75.5% | 68.7% | 33.7% | 39.9% |
| 2022 | -29.8% | -33.6% | -26.5% | -21.5% | -25.0% |
| 2023 | 89.8% | 95.2% | 74.4% | 67.3% | 78.3% |
| 2024 | 45.4% | 36.3% | 30.1% | 36.1% | 39.2% |
| 2025 | 26.4% | 35.2% | 29.2% | 20.3% | 19.2% |
| 2026 | 12.1% | 27.9% | 15.3% | 9.1% | 8.7% |

## Verdict

**Short version: nothing here should replace G1 or G2 Turbo. The design gains did not hold up out of sample.**

1. **Better vol forecasts do not help.** Across 19 estimators the plain 20-day close-to-close vol is as good as
   anything on design (EWMA, Yang-Zhang, Garman-Klass, Parkinson, GARCH, VIX-implied, semivol, blends). For a given
   estimator, design Calmar depends far more on the *target level* (lower target, higher Calmar, because the 100% cap
   makes the sizing convex) than on how vol is forecast. Fractional Kelly (Calmar 0.40-0.60), covariance-aware basket
   targeting (0.54-0.68, worse than Turbo's per-sleeve sizing: the four sleeves are 0.83-0.98 correlated, so
   diversification adds little and the 100% cap binds) and the vol-of-vol penalty were all worse than the baseline.
2. **The only consistent design-period improvement was a rebalancing rule, not a forecast:** *cut-daily / add-Friday*
   (re-set every Friday, but cut the same day the vol target drops below the holding). On design it raised Sharpe by
   +0.03 to +0.07 and Calmar by +0.01 to +0.13 in all 25 estimator/target pairs where it was tried, at a cost of about
   1-2 extra turns a year. For G1, full daily rebalancing did about as well (Calmar 0.81 vs 0.81). For the G2 basket,
   cut-daily was clearly better than daily (0.87 vs 0.80).
3. **Equity-path overlays (drawdown brake, CPPI, equity MA)** lower max DD, but usually cost as much CAGR as they save.
   On the plain G1 baseline every overlay fails the 25% CAGR constraint. On cut-daily G1 the best brake added only
   +0.014 Calmar (finalist_3). On cut-daily G2 the brakes lowered Calmar. The best-looking result (Turbo+cut-daily+200d equity MA, Calmar 0.91) had 5
   tuned parameters and sat next to a 100d version at 0.69, which is a sign of fitting noise. It was not eligible.
4. **Holdout.** All three finalists kept their *drawdown* advantage out of sample (max DD lower than the matching
   baseline in 2023-25 and in 2026). But they gave up more return than risk, so Calmar and Sharpe were **worse than the
   baselines in both 2023-25 and 2026**:
   - finalist_1 vs G2 Turbo: Calmar 1.21 vs 1.35 (2023-25), 0.53 vs 0.90 (2026).
   - finalist_2 vs G1: 1.57 vs 1.69 and 0.41 vs 0.46.
   - finalist_3 vs G1: 1.53 vs 1.69 and 0.35 vs 0.46.

   Full-period (2010-26) Calmar is slightly higher for all three (0.88-0.90 vs 0.86), but that is driven by the design
   years they were chosen on. Average exposure is 3-11 points lower than the matching baseline, which costs return in the
   2023-26 bull market.
5. **What to keep.** finalist_2 (G1 with the target cut to 25%, 3 x QQQ vol, cut-daily) is a reasonable *lower-risk
   setting* of G1, not a better strategy. It has 2 parameters. In every period its drawdown is 4-6 points smaller and its
   CAGR is 2-12 points lower. The cut-daily rule is the one idea worth carrying into other agents' combinations, as an
   execution choice to test on design. It needs a daily check of the vol target, which is easy with IBKR. Its own
   out-of-sample effect was *not* isolated: every finalist also changed the target level, and testing the rule alone
   on holdout would have taken a 4th holdout call. Do not expect a Calmar improvement from it. On this evidence the
   sizing layer of G1/G2 is already about as good as simple vol targeting gets, and further gains have to come from
   the signal or the asset mix.
