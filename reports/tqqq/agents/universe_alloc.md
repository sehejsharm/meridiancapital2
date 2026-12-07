# Universe and cross-asset allocation (agent: universe_alloc)

Script: `research_loop/agents/universe_alloc.py` (re-runnable end to end; full grid in `reports/tqqq/agents/universe_alloc_grid.csv`). Engine, costs, periods and objective: `research_loop/g2_lab.py` unchanged. Returns in INR, weekly (Friday close) decisions, 1-day execution delay, 0.15% per unit turnover, max 100% invested, remainder in BIL.

**Configurations evaluated on design: 243** (+2 debugging runs, total 245). 72 met both constraints (design CAGR >= 25% and Sortino >= G1's 1.25). Holdout was run only on the 3 finalists and the 2 baselines.

## Families tested (design 2010-03-12 .. 2022-12-31)

| Family | Configs | Pass constraints | Best objective | Best config | 2022 of best-objective config |
|---|---|---|---|---|---|
| F1 single sleeve vol-target | 27 | 5 | 0.77 | TQQQ tv=0.3 | -29.8% |
| F2 equal-weight sleeves vol-target | 18 | 0 | -inf | G2-4 tv=0.3 (best Calmar, fails constraints) | -24.7% |
| F3 relative-strength top-k (3x equity) | 18 | 0 | -inf | X5 top3 L=126 tv=0.3 (best Calmar, fails constraints) | -10.7% |
| F4 all-weather risk budget | 52 | 43 | 0.81 | TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3 | -34.1% |
| F5 covariance allocators (7 sleeves) | 16 | 6 | 0.76 | U7 iv n=60 tv=0.3 | -30.8% |
| F6 dual momentum + defensive | 36 | 2 | 0.71 | mom252 tv=0.3 fill def=unlev | -8.6% |
| F7 baseline + defensive leftover | 18 | 16 | 0.84 | G2 Turbo fill=mom_lev | -36.3% |
| F8 per-sleeve absolute filter | 24 | 0 | -inf | G2-4 sma200 tv=0.3 (best Calmar, fails constraints) | -7.2% |
| F9 portfolio-level vol target | 18 | 0 | -inf | 2x4 EW port tv=0.3 n=20 (best Calmar, fails constraints) | -25.5% |
| F10 cross-asset relative strength | 16 | 0 | -inf | eq+def4 top2 L=126 tv=0.3 (best Calmar, fails constraints) | -13.8% |

## Top 10 design results

| # | Config | Family | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | 2022 | Turnover/yr |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | G2 Turbo fill=mom_lev | F7 baseline + defensive leftover | 33.6% | -40.1% | 0.95 | 1.33 | 0.84 | 1.44 | -36.3% | 7.7x |
| 2 | G1 tv=0.3 fill=UUP | F7 baseline + defensive leftover | 29.0% | -34.9% | 0.92 | 1.29 | 0.83 | 1.42 | -25.3% | 7.0x |
| 3 | TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3 | F4 all-weather risk budget | 32.4% | -40.2% | 1.08 | 1.54 | 0.81 | 1.51 | -34.1% | 4.8x |
| 4 | TQQQ+UGL/TMF b_eq=0.9 iv tv=0.3 | F4 all-weather risk budget | 30.3% | -37.7% | 0.97 | 1.37 | 0.80 | 1.45 | -31.4% | 6.3x |
| 5 | TQQQ+UGL b_eq=0.9 iv tv=0.3 | F4 all-weather risk budget | 28.9% | -36.0% | 0.94 | 1.32 | 0.80 | 1.43 | -29.1% | 6.3x |
| 6 | TQQQ+UGL/TMF/UUP b_eq=0.9 iv tv=0.3 | F4 all-weather risk budget | 28.8% | -36.0% | 0.97 | 1.37 | 0.80 | 1.45 | -30.2% | 5.3x |
| 7 | TQQQ+TMF b_eq=0.9 iv tv=0.3 | F4 all-weather risk budget | 31.5% | -39.5% | 1.00 | 1.41 | 0.80 | 1.46 | -33.7% | 6.2x |
| 8 | TQQQ+UGL b_eq=0.75 iv tv=0.3 | F4 all-weather risk budget | 28.4% | -35.6% | 0.97 | 1.38 | 0.80 | 1.45 | -27.4% | 5.1x |
| 9 | TQQQ+TMF b_eq=0.75 iv tv=0.3 | F4 all-weather risk budget | 35.7% | -45.1% | 1.15 | 1.65 | 0.79 | 1.54 | -40.3% | 4.8x |
| 10 | TQQQ+TMF b_eq=0.9 rb tv=0.3 | F4 all-weather risk budget | 36.5% | -46.4% | 1.22 | 1.75 | 0.79 | 1.58 | -41.8% | 4.3x |
| - | G1 (baseline) | - | 28.0% | -36.3% | 0.89 | 1.25 | 0.77 | 1.40 | -29.8% | 7.1x |
| - | G2 Turbo (baseline) | - | 30.2% | -39.5% | 0.87 | 1.22 | 0.76 | 1.39 | -33.6% | 5.4x |

G2 Turbo's design objective is -inf (its Sortino 1.22 < G1's 1.25), shown for reference only.

## 2022 (stocks and bonds both down) by idea

Best 2022 return among configs that pass the constraints, per family, vs the family's top-objective config. G1 2022: -29.8%; G2 Turbo 2022: -33.6%.

| Family | Top-objective config 2022 | Best 2022 (any config in family) | Config |
|---|---|---|---|
| F1 single sleeve vol-target | -29.8% | -20.0% | USD tv=0.3 |
| F2 equal-weight sleeves vol-target | (none pass) | -24.0% | X5 tv=0.3 |
| F3 relative-strength top-k (3x equity) | (none pass) | -10.7% | X5 top3 L=126 tv=0.3 |
| F4 all-weather risk budget | -34.1% | 0.2% | TQQQ+UGL/TMF/UUP b_eq=0.6 rb tv=0.45 |
| F5 covariance allocators (7 sleeves) | -30.8% | -15.9% | U7 minvar n=60 tv=0.45 |
| F6 dual momentum + defensive | -8.6% | -3.6% | sma200 tv=0.3 fallback def=unlev |
| F7 baseline + defensive leftover | -36.3% | -25.3% | G1 tv=0.3 fill=UUP |
| F8 per-sleeve absolute filter | (none pass) | -5.4% | X5 sma200 tv=0.3 |
| F9 portfolio-level vol target | (none pass) | -24.5% | X5 EW port tv=0.3 n=20 |
| F10 cross-asset relative strength | (none pass) | -2.3% | eq+def7 top1 L=126 tv=0.3 |

## Finalists (selected on design only)

Selection rule: the 3 highest design objectives. (I had intended 'best config per family, top 3 families'; before any holdout run that rule turned out to pick G1 itself as #3 and the next family's best was below G1 on design, so I fell back to the protocol's plain top-3.)

### `finalist_1()` = G2 Turbo fill=mom_lev  (design objective 0.838)

G2 Turbo, with the uninvested remainder parked in the best leveraged defensive sleeve. Equity: G2 Turbo unchanged (1/4 each TQQQ/TECL/SOXL/UPRO, 1/4*min(1, tgt/vol20), tgt 45% if the sleeve's index > SMA150 else 30%). Remainder R = 1 - sum(equity). Defensive: among UGL, TMF, UUP take the one with the highest 126-day return in excess of BIL's 126-day return, if that excess is > 0; hold min(R, 0.30/vol20(asset)) of it; if none is positive the remainder stays in BIL. Decided Friday close.

Design trades/yr (sleeve weight changes > 0.5%): 140 (G1 41, G2 Turbo 96); turnover 7.7x/yr.

### `finalist_2()` = G1 tv=0.3 fill=UUP  (design objective 0.832)

G1 with the remainder in UUP instead of BIL: TQQQ = min(1, 0.30/vol20(TQQQ)); UUP = min(1 - TQQQ, 0.30/vol20(UUP)) (in practice all of the remainder, UUP's vol is ~8%). Decided Friday close.

Design trades/yr (sleeve weight changes > 0.5%): 83 (G1 41, G2 Turbo 96); turnover 7.0x/yr.

### `finalist_3()` = TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3  (design objective 0.806)

Leveraged all-weather, inverse-vol with an equity tilt: assets TQQQ, UGL, TMF; raw weights proportional to budget/vol60 with budgets 0.75 / 0.125 / 0.125, normalised to 100%; then scaled by min(1, 0.30 / portfolio vol) using the trailing 20-day covariance. Decided Friday close.

Design trades/yr (sleeve weight changes > 0.5%): 98 (G1 41, G2 Turbo 96); turnover 4.8x/yr.

Tunable parameters: finalist_1 adds 3 constants to G2 Turbo (defensive set UGL/TMF/UUP, 126-day lookback, 0.30 fill vol target; only the set was searched, 126/0.30 were fixed a priori) on top of G2 Turbo's own 3 inherited constants (45%/30%/150d), so 6 in total: over the 4-parameter budget if the inherited ones count. finalist_2: 2 (G1's 30% target, the fill asset UUP). finalist_3: 4 (asset list, equity budget 0.75, inverse-vol method, 30% portfolio target; the 60d/20d lookbacks were fixed a priori).

## Holdout (run once per finalist, no re-tuning)

### Validation 2023-2025

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |
|---|---|---|---|---|---|---|
| G1 (baseline) | 52.0% | -30.8% | 1.46 | 2.11 | 1.69 | 1.68 |
| G2 Turbo (baseline) | 53.6% | -39.7% | 1.25 | 1.80 | 1.35 | 1.56 |
| finalist_1 (G2 Turbo fill=mom_lev) | 76.2% | -34.1% | 1.53 | 2.22 | 2.23 | 1.75 |
| finalist_2 (G1 tv=0.3 fill=UUP) | 49.8% | -32.1% | 1.42 | 2.04 | 1.55 | 1.67 |
| finalist_3 (TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3) | 55.1% | -30.0% | 1.56 | 2.31 | 1.84 | 1.75 |

### Unseen 2026 (to 2026-12-04)

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |
|---|---|---|---|---|---|---|
| G1 (baseline) | 13.2% | -28.5% | 0.52 | 0.73 | 0.46 | 1.22 |
| G2 Turbo (baseline) | 30.5% | -34.0% | 0.82 | 1.15 | 0.90 | 1.38 |
| finalist_1 (G2 Turbo fill=mom_lev) | 22.9% | -33.1% | 0.67 | 0.93 | 0.69 | 1.29 |
| finalist_2 (G1 tv=0.3 fill=UUP) | 18.4% | -27.5% | 0.65 | 0.90 | 0.67 | 1.27 |
| finalist_3 (TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3) | 0.1% | -28.9% | 0.18 | 0.25 | 0.00 | 1.06 |

### Full 2010-03-12 .. 2026-12-04

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |
|---|---|---|---|---|---|---|
| G1 (baseline) | 31.1% | -36.3% | 0.97 | 1.36 | 0.86 | 1.44 |
| G2 Turbo (baseline) | 34.1% | -39.7% | 0.94 | 1.32 | 0.86 | 1.42 |
| finalist_1 (G2 Turbo fill=mom_lev) | 39.7% | -40.1% | 1.04 | 1.47 | 0.99 | 1.49 |
| finalist_2 (G1 tv=0.3 fill=UUP) | 31.9% | -34.9% | 0.99 | 1.39 | 0.91 | 1.45 |
| finalist_3 (TQQQ+UGL/TMF b_eq=0.75 iv tv=0.3) | 34.1% | -40.2% | 1.11 | 1.59 | 0.85 | 1.52 |

### Calendar-year returns (INR)

| Strategy | 2018 | 2020 | 2022 | 2023 | 2024 | 2025 | 2026 YTD |
|---|---|---|---|---|---|---|---|
| G1 (baseline) | 1.5% | 43.7% | -29.8% | 89.8% | 45.4% | 26.4% | 12.1% |
| G2 Turbo (baseline) | -10.1% | 34.9% | -33.6% | 95.2% | 36.3% | 35.2% | 27.9% |
| finalist_1 | -13.6% | 39.3% | -36.3% | 97.4% | 55.2% | 76.8% | 21.0% |
| finalist_2 | 5.8% | 37.4% | -25.3% | 89.7% | 48.0% | 18.9% | 16.9% |
| finalist_3 | -0.9% | 53.8% | -34.1% | 89.5% | 42.0% | 37.7% | 0.1% |

## Verdict

**Short version: no universe or allocation change gives a convincing, robust improvement over G1 / G2 Turbo.
Do not switch on this evidence.** (Written after the single holdout run. Nothing was re-tuned.)

1. **The design gains are small and could be noise.** The best of 245 configs beats G1's design Calmar by only
   +0.03 to +0.07 (0.84 / 0.83 / 0.81 vs 0.77). After this many tries, a gap that size is about what luck alone
   would give.
2. **finalist_1 (G2 Turbo + best leveraged defensive in the remainder)** had the best holdout numbers: 2023-25 Calmar
   2.23 vs 1.35 for G2 Turbo; full-period Calmar 0.99 vs 0.86. But almost all of that edge is one trade: 2x gold (UGL)
   in 2024-25. UGL averaged ~22% of the portfolio in 2023-25, and the strategy beat G2 Turbo by +19 points in 2024 and
   +42 points in 2025. In the unseen 2026 it lagged G2 Turbo (21.0% vs 27.9%, Calmar 0.69 vs 0.90). It was also worse
   in 2022 (-36.3% vs -33.6%). With G2 Turbo's inherited constants it has 6 parameters, which breaks the 4-parameter
   budget. It also trades ~140 sleeve adjustments a year across up to 7 ETFs. Verdict: a gold bet in disguise, not
   proven.
3. **finalist_2 (G1 with the remainder in UUP instead of BIL)** is the only simple, economically sensible tweak.
   It has 2 parameters, and the idea is that a long-dollar position cushions equity crashes; for an INR investor it
   doubles up on USD. It improved the full period (Calmar 0.91 vs 0.86, max DD -34.9% vs -36.3%), 2022 (-25.3% vs
   -29.8%) and 2026 (16.9% vs 12.1%), but lost in 2023-25 (Calmar 1.55 vs 1.69) because the dollar fell in 2025.
   Evidence is mixed: at best a marginal candidate for further testing, not an upgrade.
4. **finalist_3 (TQQQ + UGL + TMF, inverse-vol tilted to equity, 30% portfolio vol)** was good in 2023-25 (Calmar
   1.84) but flat in 2026 (+0.1% vs G1 +12.1%). Full-period Calmar 0.85 is no better than G1's. Rejected.

**Robust negative findings (design, many configs agree):**
- Trend or momentum on/off filters and relative-strength rotation among leveraged ETFs hurt badly in 2010-22. Per-
  sleeve SMA200 / 126-day filters, top-k rotation and dual momentum mostly gave design CAGR of 9-25% vs 28% for G1.
  The few above 25% were 12-month dual momentum at 40-50% vol targets, and they had -46% to -52% drawdowns. Weekly
  whipsaws in 2011, 2015-16, 2018 and 2020 cost more than the crashes they avoided. The conservative variants did
  help in 2022 (about -4% to -15% vs -30% for G1).
- 2x ETFs (QLD, SSO, ROM, USD) did not beat 3x at the same vol target on Calmar (QLD 0.75 vs TQQQ 0.77; slightly
  better Sortino, lower CAGR). TNA (Calmar 0.14), SOXL, USD and UPRO alone are clearly worse than TQQQ. Equal-weight
  baskets of 3x sleeves (Calmar 0.61-0.73) diversify too little to beat TQQQ alone.
- Defensive sleeves: TMF/TLT made 2022 worse in every mix (TQQQ55/TMF45 static: max DD -73%). UUP was the only asset
  that helped in 2022. Gold helped in 2024-25. Min-variance and HRP over 7 sleeves drift into low-return defensives and
  fail the 25% CAGR constraint.
- Equal-risk mixes of TQQQ + UGL + TMF + UUP had very low design drawdowns (-12% to -22%, Calmar 1.1-1.3) but only
  15-21% CAGR, so they fail the return constraint. They were not holdout-tested. Worth a look only if the mandate ever
  relaxes the 25% CAGR floor.

**Small-account caveat:** the engine charges 0.15% of turnover. At Rs 50,000 (~$580), IBKR's per-order minimum
(about $0.35 tiered, $1 fixed) makes every extra sleeve and every small weekly re-size much more expensive than
modelled. Sleeve adjustments >0.5% per year in design: G1 ~41, G2 Turbo ~96, finalist_1 ~140. At $0.35 each, 140
orders is ~$49/yr, ~8% of the account. Any multi-sleeve rule needs a no-trade band, and that cost is a further reason
to stay with the simplest rule.
