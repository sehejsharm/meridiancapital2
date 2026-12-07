# Entry / exit rules on top of vol sizing (G1 / G2 Turbo)

Script: `research_loop/agents/entry_exit.py` (re-runnable: `python -m research_loop.agents.entry_exit`). Full design table: `reports/tqqq/agents/entry_exit_design.csv`. Engine, costs (0.15%/turnover), INR conversion and protocol from `research_loop/g2_lab.py`.

## Search

* **Configurations tested on design: 255** (237 in round 1 + 18 in round 2; round 2 was declared after reading round-1 design results only: it extended grid edges of the VIX threshold and loss-stop cooldown, tested daily vs exit-fast/enter-slow timing for the VIX rule, and one 2-rule combination).
* Families (each applied to G1 at tv 30% and 40%, and to the G2 Turbo basket per sleeve with the sleeve's own index): SMA with hysteresis band (n 100/150/200, band 0/2/4%), dual-EMA crossover, Donchian breakout, time-series-momentum vote (on/off or partial), % trailing stop and ATR (chandelier) stop on the ETF's own closes with k-day-high re-entry, partial trend score (distance to SMA, or share of 50/100/200 SMAs), N-day-loss stop with cooldown, minimum-hold SMA200 +-2%, VIX/VIX3M term-structure exit, EMA+VIX combo.
* Timing modes: W (all Friday), D (exit/entry any day, vol size weekly), XF (exit any day, enter Fridays).
* Only **18 of 255** configs pass the objective's constraints (design CAGR >= 25% and Sortino >= G1's 1.249). Every SMA-band, Donchian, TSMOM, trailing-stop (% and ATR), trend-score and min-hold variant fails: on 3x ETFs that are already vol-scaled, trend exits whipsaw (2011, 2015-16, 2018-19) and cost more CAGR than they save in drawdown. Only the VIX term-structure exit, short-window loss stops and the slow EMA 50/200 cross survive the constraints.

Best design objective (Calmar, constrained) by family:

| family | basket | n configs | n passing | best Calmar (unconstrained) | best objective |
|---|---|---:|---:|---:|---:|
| donchian | G1 | 16 | 0 | 0.458 | fails |
| donchian | G2 | 8 | 0 | 0.361 | fails |
| ema_cross | G1 | 12 | 1 | 0.797 | 0.797 |
| ema_cross | G2 | 6 | 0 | 0.579 | fails |
| ema_vix | G1 | 2 | 2 | 0.735 | 0.735 |
| ema_vix | G2 | 1 | 1 | 0.614 | 0.614 |
| loss_stop | G1 | 20 | 2 | 0.769 | 0.641 |
| loss_stop | G2 | 10 | 1 | 0.757 | 0.676 |
| score_band | G1 | 24 | 0 | 0.708 | fails |
| score_band | G2 | 12 | 0 | 0.711 | fails |
| score_multi | G1 | 4 | 0 | 0.528 | fails |
| score_multi | G2 | 2 | 0 | 0.566 | fails |
| sma_band | G1 | 36 | 0 | 0.705 | fails |
| sma_band | G2 | 18 | 0 | 0.676 | fails |
| sma_minhold | G1 | 4 | 0 | 0.487 | fails |
| sma_minhold | G2 | 2 | 0 | 0.548 | fails |
| trail_atr | G1 | 12 | 0 | 0.378 | fails |
| trail_atr | G2 | 6 | 0 | 0.424 | fails |
| trail_pct | G1 | 12 | 0 | 0.722 | fails |
| trail_pct | G2 | 6 | 0 | 0.721 | fails |
| tsmom | G1 | 16 | 0 | 0.733 | fails |
| tsmom | G2 | 8 | 0 | 0.709 | fails |
| vix_ts | G1 | 12 | 7 | 0.801 | 0.801 |
| vix_ts | G2 | 6 | 4 | 0.833 | 0.833 |

## Top 10 on design (2010-03-12 .. 2022-12-31), ranked by objective

| config | objective | CAGR | max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---:|---:|---:|---:|---:|---:|---:|
| **G1 (baseline)** | 0.771 | 28.0% | -36.3% | 0.89 | 1.25 | 0.77 | 1.40 |
| **G2 Turbo (baseline)** | -inf | 30.2% | -39.5% | 0.87 | 1.22 | 0.76 | 1.39 |
| G2 vix_ts XF thr=1.1 | 0.833 | 32.7% | -39.3% | 0.95 | 1.33 | 0.83 | 1.42 |
| G1 vix_ts XF tv=0.30 thr=1.1 | 0.801 | 29.1% | -36.3% | 0.94 | 1.32 | 0.80 | 1.42 |
| G1 ema_cross XF tv=0.30 f=50 s=200 | 0.797 | 27.2% | -34.1% | 0.90 | 1.25 | 0.80 | 1.42 |
| G2 vix_ts XF thr=1.15 | 0.785 | 31.0% | -39.5% | 0.91 | 1.27 | 0.79 | 1.40 |
| G1 vix_ts XF tv=0.30 thr=1.2 | 0.773 | 28.1% | -36.3% | 0.91 | 1.27 | 0.77 | 1.41 |
| G2 vix_ts D thr=1.1 | 0.773 | 31.0% | -40.1% | 0.91 | 1.27 | 0.77 | 1.40 |
| G2 vix_ts XF thr=1.2 | 0.772 | 31.1% | -40.3% | 0.90 | 1.26 | 0.77 | 1.40 |
| G1 vix_ts XF tv=0.30 thr=1.15 | 0.769 | 27.9% | -36.3% | 0.91 | 1.27 | 0.77 | 1.41 |
| G1 vix_ts D tv=0.30 thr=1.1 | 0.753 | 27.5% | -36.4% | 0.90 | 1.26 | 0.75 | 1.40 |
| G1 ema_vix XF tv=0.30 f=50 s=200 thr=1.1 | 0.735 | 29.0% | -39.4% | 0.96 | 1.35 | 0.74 | 1.45 |

(G2 Turbo itself fails the constraint: design Sortino 1.217 < 1.249.)

## Finalists (pre-registered rule: best objective per distinct (family, basket); max 3)

1. **finalist_1 (G2 Turbo + VIX term-structure exit).** Sleeves TQQQ/TECL/SOXL/UPRO, each sized every Friday close at 1/4 x min(1, T/vol20) with T = 45% if its index (QQQ/XLK/SMH/SPY) > SMA150 else 30% (unchanged G2 Turbo). Overlay: if ^VIX/^VIX3M > 1.10 at any daily close, all sleeves go to 0 (100% BIL) from the next session; exposure is restored only at a Friday close on which ^VIX/^VIX3M <= 1.10. Params: thr=1.10 (+ timing mode XF).
2. **finalist_2 (G1 + VIX term-structure exit).** TQQQ weight = min(1, 30%/vol20) set every Friday close. Overlay: if ^VIX/^VIX3M > 1.10 at any daily close, weight -> 0 (BIL) from the next session; re-enter only at a Friday close with ^VIX/^VIX3M <= 1.10. Params: tv=0.30, thr=1.10 (+ timing mode XF).
3. **finalist_3 (G1 + EMA 50/200 crossover on QQQ).** TQQQ weight = min(1, 30%/vol20) set every Friday close. Overlay: if EMA50(QQQ) <= EMA200(QQQ) at any daily close, weight -> 0 (BIL) from the next session; re-enter only at a Friday close with EMA50 > EMA200 (EMAs: span, adjust=False). Params: tv=0.30, fast=50, slow=200 (+ timing mode XF).

Design neighbourhood (same family/basket, one parameter step away) -- fragility check:

* finalist_1 design Calmar across its grid: thr 1.00 XF: 0.489, thr 1.05 XF: 0.625, thr 1.10 XF: 0.833, thr 1.15 XF: 0.785, thr 1.20 XF: 0.772, thr 1.10 D: 0.773
* finalist_2 design Calmar across its grid: thr 1.00 XF: 0.529, thr 1.05 XF: 0.639, thr 1.10 XF: 0.801, thr 1.15 XF: 0.769, thr 1.20 XF: 0.773, thr 1.10 D: 0.753
* finalist_3 design Calmar across its grid: 10/50 W: 0.251, 10/50 XF: 0.319, 20/100 W: 0.393, 20/100 XF: 0.380, 50/200 W: 0.691, 50/200 XF: 0.797

## Holdout (run once per finalist, after selection; nothing re-tuned)

### Validation 2023-2025

| strategy | CAGR | max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---:|---:|---:|---:|---:|---:|
| G1 (baseline) | 52.0% | -30.8% | 1.46 | 2.11 | 1.69 | 1.68 |
| G2 Turbo (baseline) | 53.6% | -39.7% | 1.25 | 1.80 | 1.35 | 1.56 |
| finalist_1 | 44.6% | -45.4% | 1.12 | 1.58 | 0.98 | 1.48 |
| finalist_2 | 44.5% | -33.0% | 1.33 | 1.89 | 1.35 | 1.60 |
| finalist_3 | 35.7% | -30.8% | 1.14 | 1.62 | 1.16 | 1.53 |

### Lockbox 2026 (to 2026-12-04)

| strategy | CAGR | max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---:|---:|---:|---:|---:|---:|
| G1 (baseline) | 13.2% | -28.5% | 0.52 | 0.73 | 0.46 | 1.22 |
| G2 Turbo (baseline) | 30.5% | -34.0% | 0.82 | 1.15 | 0.90 | 1.38 |
| finalist_1 | 22.4% | -37.4% | 0.68 | 0.95 | 0.60 | 1.30 |
| finalist_2 | 6.7% | -31.7% | 0.36 | 0.50 | 0.21 | 1.14 |
| finalist_3 | 13.2% | -28.5% | 0.52 | 0.73 | 0.46 | 1.22 |

### Full 2010-03-12 .. 2026-12-04

| strategy | CAGR | max DD | Sharpe | Sortino | Calmar | PF wk |
|---|---:|---:|---:|---:|---:|---:|
| G1 (baseline) | 31.1% | -36.3% | 0.97 | 1.36 | 0.86 | 1.44 |
| G2 Turbo (baseline) | 34.1% | -39.7% | 0.94 | 1.32 | 0.86 | 1.42 |
| finalist_1 | 34.2% | -45.4% | 0.96 | 1.35 | 0.75 | 1.43 |
| finalist_2 | 30.3% | -36.3% | 0.97 | 1.37 | 0.84 | 1.44 |
| finalist_3 | 27.9% | -34.1% | 0.92 | 1.28 | 0.82 | 1.43 |

Design-period rows for the same five strategies are in the top-10 table above.

## Verdict

**No. Nothing in this area beat the baseline on design AND held up on holdout. Recommendation: do not add an
entry/exit overlay; keep G1 / G2 Turbo vol sizing as is.**

* Design edges were small and fragile. The best G1 overlays lift design Calmar from 0.771 to 0.80 (+0.03); that is
  well inside what picking the best of 255 configs on one 13-year path produces by chance. The VIX rule peaks
  sharply at thr = 1.10 (1.05 -> 0.63, 1.15 -> 0.77) and its whole design gain comes from two events (Aug 2011,
  Mar 2020); in most other years it costs return. The EMA 50/200 gain comes from 2018 and 2022 and is paid for in
  2011, 2016 and 2019.
* Holdout, validation 2023-25: all three finalists trail their baseline. finalist_1 44.6% CAGR / -45.4% DD vs
  G2 Turbo 53.6% / -39.7%; finalist_2 44.5% / -33.0% vs G1 52.0% / -30.8%; finalist_3 35.7% / -30.8% (it missed
  most of the early-2023 rally while the 2022 death cross was still in force, then the April-2025 rebound).
  The VIX exit fired during the Aug-2024 and Apr-2025 panics, sold near the low and re-entered only on the
  next Friday, after the V-shaped rebound (e.g. TQQQ's 9-Apr-2025 jump). For G2 that also made drawdown worse.
* Lockbox 2026: finalist_2 6.7% vs G1 13.2% (the VIX exit in Nov 2026 again whipsawed); finalist_1 22.4% vs
  G2 Turbo 30.5%; finalist_3 is identical to G1 (no EMA cross in 2026).
* Full period: G1 Calmar 0.86, G2 Turbo 0.86 vs finalists 0.75 / 0.84 / 0.82.
* Takeaway for other agents: with weekly 20-day vol targeting already cutting exposure in turbulent markets, on/off
  timing rules on 3x ETFs mostly add whipsaw and turnover. The extra losses come from missing sharp rebounds,
  which is exactly when vol sizing has already shrunk the position. Any further work on timing should be judged
  by whether it avoids selling into V-bottoms, not only by whether it trims slow bear markets.
