# G3: synthesis of the five optimisation agents

Five agents tested about 1,170 configurations (entry/exit, sizing, universe, regime, ensembles); see `reports/tqqq/agents/`. None beat G1 robustly on its own. This step combines the three components that helped on design with a simple economic reason (breadth scaler, same-day cuts, idle money in UUP) on both bases: 16 configurations, fixed in advance, winner chosen on design only.

## All 16 combinations on design (2010-03 to 2022-12)

| Configuration | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | Objective |
|---|---:|---:|---:|---:|---:|---:|---:|
| G1 + breadth + uup | 35.1% | -28.5% | 1.11 | 1.61 | 1.23 | 1.55 | 1.23 |
| G1 + breadth + cut + uup | 32.8% | -28.2% | 1.10 | 1.60 | 1.16 | 1.54 | 1.16 |
| G1 + breadth | 34.1% | -30.0% | 1.08 | 1.57 | 1.14 | 1.53 | 1.14 |
| G2 + breadth + cut + uup | 33.7% | -30.3% | 1.04 | 1.48 | 1.11 | 1.50 | 1.11 |
| G2 + breadth + uup | 35.1% | -32.3% | 1.03 | 1.47 | 1.09 | 1.49 | 1.09 |
| G1 + breadth + cut | 31.8% | -29.6% | 1.07 | 1.55 | 1.07 | 1.53 | 1.07 |
| G2 + breadth | 34.2% | -33.8% | 1.01 | 1.44 | 1.01 | 1.48 | 1.01 |
| G2 + breadth + cut | 32.8% | -33.2% | 1.01 | 1.45 | 0.99 | 1.48 | 0.99 |
| G2 + cut + uup | 32.8% | -35.8% | 0.95 | 1.34 | 0.92 | 1.43 | 0.92 |
| G2 + cut | 31.7% | -36.4% | 0.93 | 1.30 | 0.87 | 1.42 | 0.87 |
| G1 + cut + uup | 29.9% | -34.6% | 0.97 | 1.37 | 0.86 | 1.44 | 0.86 |
| G1 + uup | 29.1% | -34.9% | 0.92 | 1.29 | 0.83 | 1.42 | 0.83 |
| G1 + cut | 28.6% | -35.3% | 0.94 | 1.32 | 0.81 | 1.42 | 0.81 |
| G2 + uup | 31.2% | -39.6% | 0.90 | 1.25 | 0.79 | 1.41 | 0.79 |
| G1 | 28.0% | -36.3% | 0.89 | 1.25 | 0.77 | 1.40 | 0.77 |
| G2 | 30.2% | -39.5% | 0.87 | 1.22 | 0.76 | 1.39 | fails constraint |

**Winner on design: G1 + breadth + uup.**

## Winner vs baselines on data it was not chosen on

### Validation 2023-25

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |
|---|---:|---:|---:|---:|---:|---:|
| G1 + breadth + uup | 36.8% | -28.2% | 1.24 | 1.76 | 1.30 | 1.59 |
| G1 | 52.0% | -30.8% | 1.46 | 2.11 | 1.69 | 1.68 |
| G2 | 53.6% | -39.7% | 1.25 | 1.80 | 1.35 | 1.56 |

### 2026 (unseen)

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |
|---|---:|---:|---:|---:|---:|---:|
| G1 + breadth + uup | 33.5% | -22.1% | 0.95 | 1.38 | 1.52 | 1.44 |
| G1 | 13.2% | -28.5% | 0.52 | 0.73 | 0.46 | 1.22 |
| G2 | 30.5% | -34.0% | 0.82 | 1.15 | 0.90 | 1.38 |

### Full 2010-26

| Strategy | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly |
|---|---:|---:|---:|---:|---:|---:|
| G1 + breadth + uup | 35.3% | -28.5% | 1.12 | 1.61 | 1.24 | 1.55 |
| G1 | 31.1% | -36.3% | 0.97 | 1.36 | 0.86 | 1.44 |
| G2 | 34.1% | -39.7% | 0.94 | 1.32 | 0.86 | 1.42 |

## Calendar years

| Year | G1 + breadth + uup | G1 | G2 |
|---|---:|---:|---:|
| 2010 | 20.9% | 17.5% | 23.8% |
| 2011 | 22.1% | 18.6% | 0.1% |
| 2012 | 42.6% | 41.3% | 24.9% |
| 2013 | 114.4% | 113.1% | 133.7% |
| 2014 | 24.1% | 29.7% | 38.7% |
| 2015 | 20.1% | 4.3% | -4.2% |
| 2016 | 14.3% | -1.6% | 20.8% |
| 2017 | 79.9% | 89.2% | 93.8% |
| 2018 | 9.1% | 1.5% | -10.1% |
| 2019 | 47.3% | 55.1% | 83.7% |
| 2020 | 74.4% | 43.7% | 34.9% |
| 2021 | 36.3% | 40.1% | 75.5% |
| 2022 | -11.3% | -29.8% | -33.6% |
| 2023 | 48.9% | 89.8% | 95.2% |
| 2024 | 32.2% | 45.4% | 36.3% |
| 2025 | 29.3% | 26.4% | 35.2% |
| 2026 | 30.6% | 12.1% | 27.9% |

## Real Rs 50,000 account at IBKR (2010-2026, USD 0.35 minimum per order, 3-point band)

| Strategy | Orders / year | Commissions (USD) | Rs 50k becomes | CAGR | Max DD | Sharpe | Sortino |
|---|---:|---:|---:|---:|---:|---:|---:|
| G1 + breadth + uup | 65 | 382 | Rs 8,437,997 | 35.9% | -28.9% | 1.14 | 1.64 |
| G1 | 31 | 184 | Rs 4,760,040 | 31.4% | -37.4% | 0.98 | 1.37 |
| G2 | 39 | 229 | Rs 6,264,725 | 33.5% | -41.5% | 0.93 | 1.30 |

## Robustness: nearby settings and decision weekday (G1 + breadth + UUP)

Breadth strength k (0.5 chosen) and z-score window n days (63 chosen); and the weekday the weekly decision is made. G1 on each weekday shown for comparison: timing luck alone moves G1's design Calmar between 0.75 and 0.85.

| Setting | Design CAGR / max DD / Sharpe / Calmar | 2023-25 CAGR / max DD | 2026 CAGR / max DD | Full CAGR / max DD / Sharpe |
|---|---|---|---|---|
| k0.25 n42 | 32.4%/-28%/Sh1.03/Cal1.18 | 44.4%/-28% | 24.1%/-26% | 34.0%/-28%/Sh1.08 |
| k0.25 n63 | 33.8%/-27%/Sh1.07/Cal1.25 | 41.7%/-27% | 22.7%/-23% | 34.5%/-27%/Sh1.09 |
| k0.25 n126 | 33.6%/-27%/Sh1.07/Cal1.26 | 38.2%/-25% | 27.4%/-22% | 34.0%/-27%/Sh1.09 |
| k0.5 n42 | 34.2%/-26%/Sh1.08/Cal1.32 | 40.2%/-29% | 34.6%/-27% | 35.3%/-29%/Sh1.11 |
| k0.5 n63 | 35.1%/-29%/Sh1.11/Cal1.23 | 36.8%/-28% | 33.5%/-22% | 35.3%/-29%/Sh1.12 |
| k0.5 n126 | 33.8%/-30%/Sh1.09/Cal1.14 | 31.6%/-25% | 34.7%/-23% | 33.5%/-30%/Sh1.09 |
| k0.75 n42 | 34.2%/-27%/Sh1.08/Cal1.28 | 37.7%/-29% | 36.3%/-28% | 34.9%/-29%/Sh1.10 |
| k0.75 n63 | 35.0%/-30%/Sh1.11/Cal1.16 | 35.7%/-28% | 39.3%/-23% | 35.4%/-30%/Sh1.12 |
| k0.75 n126 | 33.3%/-30%/Sh1.09/Cal1.12 | 30.2%/-25% | 33.1%/-24% | 32.7%/-30%/Sh1.07 |
| k1.0 n42 | 34.2%/-27%/Sh1.09/Cal1.25 | 35.5%/-30% | 35.2%/-28% | 34.5%/-30%/Sh1.09 |
| k1.0 n63 | 34.9%/-30%/Sh1.11/Cal1.15 | 35.6%/-28% | 39.8%/-23% | 35.3%/-30%/Sh1.12 |
| k1.0 n126 | 33.1%/-30%/Sh1.08/Cal1.12 | 28.1%/-26% | 33.4%/-25% | 32.2%/-30%/Sh1.06 |
| decide Mon | 37.1%/-29%/Sh1.17/Cal1.28 | 38.4%/-30% | 26.9%/-20% | 36.8%/-30%/Sh1.15 |
| decide Tue | 35.2%/-29%/Sh1.12/Cal1.23 | 38.2%/-28% | 25.7%/-23% | 35.1%/-29%/Sh1.11 |
| decide Wed | 33.7%/-30%/Sh1.08/Cal1.12 | 33.5%/-26% | 32.6%/-23% | 33.6%/-30%/Sh1.07 |
| decide Thu | 33.9%/-30%/Sh1.09/Cal1.15 | 35.6%/-26% | 27.3%/-22% | 33.8%/-30%/Sh1.08 |
| decide Fri | 35.1%/-29%/Sh1.11/Cal1.23 | 36.8%/-28% | 33.5%/-22% | 35.3%/-29%/Sh1.12 |
| G1 decide Mon | 30.1%/-36%/Sh0.95/Cal0.85 | 52.5%/-31% | 10.0%/-28% | 32.6%/-36%/Sh1.01 |
| G1 decide Tue | 30.1%/-35%/Sh0.95/Cal0.85 | 51.3%/-32% | 10.1%/-27% | 32.5%/-35%/Sh1.00 |
| G1 decide Wed | 28.8%/-38%/Sh0.91/Cal0.75 | 48.3%/-34% | 10.2%/-28% | 30.9%/-38%/Sh0.96 |
| G1 decide Thu | 29.0%/-38%/Sh0.92/Cal0.77 | 52.4%/-31% | 5.3%/-30% | 31.4%/-38%/Sh0.98 |
| G1 decide Fri | 28.0%/-36%/Sh0.89/Cal0.77 | 52.0%/-31% | 13.2%/-29% | 31.1%/-36%/Sh0.97 |
