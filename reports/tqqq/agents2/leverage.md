# Round 2 agent: leverage mechanics and optimal exposure

Script: `research_loop/agents2/leverage.py`. Re-run it with `python -m research_loop.agents2.leverage`. Every design result is in `reports/tqqq/agents2/leverage_design.csv`. The engine, costs, periods and objective all come from `research_loop/g3_lab.py`, unchanged. Returns are in INR. Decisions are made at the Friday close and executed one day later, at 0.15% per unit of turnover. Idle capital goes to UUP. No metric was computed on any date before 2010-01-01, `G3_LEAD` was never set, and nothing was selected on RECENT.

## Framing

Each rule is written as a target **effective Nasdaq exposure** E_t (units of QQQ) and then built from QQQ, QLD and TQQQ:

    E_t = clip( Eref * f_t * (0.15 / sigma_t)^p , 0, Emax )        TQQQ weight = E/3, rest UUP (default)

- `f_t` is the G3 breadth scaler, clip(1 + 0.5 z63(log IWM/SPY), 0.5, 1.5), or an alternative mu forecast.
- `sigma_t` is a QQQ-equivalent vol forecast.
- `p = 1` is a vol target, which assumes a constant Sharpe ratio. G3 is exactly `Eref = 2.0, p = 1, Emax = 3, sigma = vol20(TQQQ)/3`.
- `p = 2` is growth-optimal Kelly, mu/sigma^2, with a flat mu. This is the Moreira-Muir / Gayed-Bilello idea of leveraging only when markets are calm.

G3's implicit exposure averages 1.83x QQQ on design (p10 0.64, median 1.68, p90 3.0) and is at the 3x cap 24% of the time.

**A note on the mechanics.** `run()` resets the target weights every day, so funds do not drift within a week and that drift is not charged. When a portfolio is rebalanced daily, its volatility drag depends only on E (log growth ~ E mu - E^2 sigma^2/2), not on which fund supplies E. So 0.5 TQQQ, 0.75 QLD and 1.5x QQQ have the same decay; they differ only in fund carry and in what the idle capital earns.

Measured on design, against L x QQQ minus (L-1) x BIL:

| Fund | Carry per unit of exposure |
|---|---:|
| TQQQ | -0.89% / yr |
| QLD | -0.75% / yr |

TQQQ leaves the most capital free for UUP, which returned +1.6% / yr and has a correlation of -0.16 with QQQ. I re-simulated the finalists with true weekly buy-and-hold drift (`drift_run`), and their CAGR moved by less than 1 point. The daily-reset simplification therefore does not matter here.

## Configurations tested: 186 on design (+2 baselines)

Stages S1 to S6 were fixed in advance. Each later stage takes the best design configurations of the earlier stages. S7 was declared after I had read the S1-S6 design results, and it is counted like everything else. S8 tests the neighbours of the frozen finalists.

| Stage | Configs | Pass constraints | Best objective | Best design Calmar (any) |
|---|---:|---:|---:|---|
| S1 power p {1, 1.5, 2} x Eref {1.6..2.4} x Emax {2, 2.5, 3} (+3 no-breadth controls) | 48 | 2 | 1.281 | 1.37 (Eref 1.6 p1 Emax 2.5; CAGR 30.3%, fails) |
| S2 vol input: TQQQ vol/3, QQQ 10/40d, EWMA hl10, max(10d, 40d), VIX blend | 18 | 4 | 1.282 | 1.38 (p1.5 Emax 2 EWMA; CAGR 26.5%, fails) |
| S3 mu forecast: trend t-stat 126/252d, breadth+trend, breadth+SMA distance, k {0.5, 1} | 18 | 1 | 1.208 | 1.28 |
| S4 stress caps on E (vol > 25/30%, VIX > 25, QQQ < SMA200) at {1, 1.5, 2} | 24 | 11 | 1.314 | 1.45 (low-leverage base, fails CAGR) |
| S5 fund mix: min-leverage ladder QQQ/QLD/TQQQ, QLD only, QLD when vol > 20/25/30%, BIL instead of UUP | 18 | 3 | 1.265 | 1.26 |
| S6 weekly no-trade band on E {0.15, 0.3, 0.5} | 9 | 5 | 1.342 (5 params) | 1.34 |
| S7 extension: p {0.5, 0.75}; SMA200 cap x Eref {1.8..2.2}; VIX blend + cap; daily relative band {0.2, 0.35} | 21 | 14 | 1.321 | 1.32 |
| S8 finalist neighbours: Eref ±0.1, k {0.25, 0.75}, n {42, 126}, cap/band ±, weekday Mon-Thu | 30 | 17 | n/a | n/a |

The parameter count covers every number that was chosen by search in this round or an earlier one: Eref (= G3's base), breadth k and breadth n, plus p if it is not 1, Emax if it is not 3, the cap level (and its threshold unless it is the standard SMA200), the band, and any fund-switch threshold. The following are treated as structural and not counted: p = 1, Emax = 3 (100% TQQQ, the no-margin limit), the 20-day vol window, the 15% anchor and the [0.5, 1.5] clip.

## Top 10 on design (2010-03-12 .. 2022-12-31), by objective

| Config | Stage | Params | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk | Trade days/yr | Objective |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **G1** (TQQQ 30%/vol20, rest BIL) | baseline | 2 | 29.1% | -36.3% | 0.92 | 1.28 | 0.80 | 1.42 | 29 | fails |
| **G3** (breadth x G1, rest UUP) | baseline | 3 | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.54 | 32 | 1.232 |
| Eref1.8 cap(SMA200, 2.0) band 0.15 | S6 | 5 | 33.2% | -24.8% | 1.12 | 1.62 | 1.34 | 1.56 | 28 | 1.342 (too many params) |
| **Eref1.8 cap(SMA200, 2.5)** = F1 | S7 | 4 | 33.8% | -25.6% | 1.13 | 1.64 | 1.32 | 1.56 | 34 | 1.321 |
| Eref1.8 cap(SMA200, 2.0) | S4 | 4 | 33.6% | -25.6% | 1.13 | 1.64 | 1.31 | 1.56 | 33 | 1.314 |
| Eref1.8 cap(SMA200, 1.5) | S4 | 4 | 33.0% | -25.6% | 1.12 | 1.62 | 1.29 | 1.55 | 33 | 1.291 |
| Eref2.0 cap(SMA200, 2.0) band 0.3 | S7 | 5 | 35.3% | -27.4% | 1.11 | 1.61 | 1.29 | 1.55 | 18 | 1.287 (too many params) |
| **Eref1.8 (TQQQ vol)** = F3 | S2 | 3 | 33.7% | -26.3% | 1.12 | 1.63 | 1.28 | 1.56 | 33 | 1.282 |
| Eref1.8 cap(vol > 25%, 2.0) | S4 | 5 | 33.7% | -26.3% | 1.12 | 1.63 | 1.28 | 1.56 | 33 | 1.282 (cap never binds) |
| Eref1.8 cap(vol > 30%, 1.5) | S4 | 5 | 33.7% | -26.3% | 1.12 | 1.63 | 1.28 | 1.56 | 33 | 1.282 (cap never binds) |
| Eref1.8 cap(vol > 30%, 2.0) | S4 | 5 | 33.7% | -26.3% | 1.12 | 1.63 | 1.28 | 1.56 | 33 | 1.282 (cap never binds) |
| Eref1.9 cap(SMA200, 2.5) | S7 | 4 | 34.6% | -27.0% | 1.12 | 1.62 | 1.28 | 1.55 | 33 | 1.281 |

F2 (Eref1.8, band 0.3) ranks 14th: 34.2% / -26.8% / Sharpe 1.13 / Sortino 1.64 / Calmar 1.28 / PF 1.57, with 20 trade days per year.

## What the leverage-mechanics tests say (design)

1. **Inverse-vol (p = 1) is the best exposure law. Kelly with a flat mu (1/sigma^2) is worse.** At equal Eref and Emax = 3, Sharpe falls from 1.12 (p = 1) to 1.10 (p = 1.5) and 1.07 (p = 2), and DD gets worse. Going the other way also hurts: p = 0.75 and p = 0.5 give DD of -30% and -36%. On 2010-22 Nasdaq the data favour constant-Sharpe sizing (expected return scales with vol), not a constant expected return.
2. **Building E from lower-leverage funds is strictly worse.** Holding the same E:
   - the min-leverage ladder (QQQ, then QLD, then TQQQ) loses about 3 points of CAGR (30.4% vs 33.6%; Sharpe 1.04 vs 1.13);
   - QLD only loses about 6 points, because it is capped at 2x;
   - switching to QLD when vol is high costs 0.5 to 1 point.

   Decay depends on E, not on the fund. The real difference is that TQQQ frees capital for UUP. Putting the remainder in UUP instead of BIL is worth about +0.8 points of CAGR and 0.8 points less DD.
3. **The level of E is the main lever, and the CAGR >= 33% constraint binds.** Every rule sits on a roughly linear trade-off between CAGR and DD. Cutting G3's base from 0.30 to 0.27 (Eref 2.0 to 1.8) moves G3 from 35.1% / -28.5% to 33.7% / -26.3%. At Eref 1.6 with Emax 2.5, DD is -22% but CAGR is 30%, which fails. Lowering the cap (Emax < 3) costs more CAGR than it saves in DD unless the level is also lowered.
4. **Trend as a mu forecast is harmful.** Replacing breadth with a 126- or 252-day trend t-stat gives Sharpe 0.86-0.91 and DD -38% to -41%. Blending trend into breadth also hurts (Sharpe 0.98-1.03). This matches round 1: the vol target already cuts exposure after sell-offs, and trend cuts it a second time and buys back late.
5. **Stress caps.** Caps triggered by vol > 25/30% or VIX > 25 barely bind, because the vol target already puts E below about 1.2 in those regimes. A cap of 2-2.5x while QQQ is below its 200-day SMA (Gayed-Bilello, continuous form) trims DD by about 0.7 points (2022). It only matters on the rare days when E is above 2 in a downtrend.
6. **Vol inputs.** EWMA (half-life 10), QQQ 40-day vol and a VIX/realised blend raise Sharpe to 1.13-1.14 but also raise DD, so their Calmar is no better. Using max(10d, 40d) vol is too defensive and fails the CAGR constraint.
7. **Execution.** A weekly no-trade band of 0.3 on E cuts trade days from 33 to 20 per year at no performance cost. A daily relative band is worse, with DD of -28% to -33%.

## Finalists (frozen on design, before any RECENT number and before the S8 neighbours)

Selection rule:

- **F1:** the best objective among rules with 4 or fewer parameters.
- **F2:** the best among rules with 4 or fewer parameters and at most 22 trade days per year (because of the IBKR USD 0.35 minimum).
- **F3:** the best rule with 4 or fewer parameters that changes only the exposure level. It shows how much of the gain comes simply from running less leverage.

All three use f = clip(1 + 0.5 z, 0.5, 1.5), with z = the 63-day z-score of log(IWM/SPY) clipped to ±3, and sigma = vol20(TQQQ)/3. All decide at the Friday close. TQQQ = E/3, and the rest goes to UUP.

- **`finalist_1()` LEV-F1 "delevered G3 + downtrend cap"** (4 params: 1.8, 0.5, 63, 2.5). E = min(3, 1.8 f x 0.15/sigma). While QQQ closes below its 200-day SMA, E is capped at 2.5. Equivalently: TQQQ = min(1, 0.27 f / vol20(TQQQ)), and at most 83% TQQQ below the SMA200.
- **`finalist_2()` LEV-F2 "delevered G3 + exposure band"** (4 params: 1.8, 0.5, 63, 0.3). The same E without the cap. On Fridays, re-trade only if the target E has moved more than 0.3 from the E currently held; otherwise keep the existing weights.
- **`finalist_3()` LEV-F3 "delevered G3"** (3 params). This is G3 with a base of 0.27 instead of 0.30: TQQQ = min(1, 0.27 f / vol20(TQQQ)), rest UUP.

### Design vs RECENT (RECENT 2023-01..2026-12 has already been seen in earlier rounds: reported for information, not selected on)

| Strategy | Period | CAGR | Max DD | Sharpe | Sortino | Calmar | PF wk | Trade days/yr | Orders/yr | Drift-sim CAGR / DD |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| G1 | design | 29.1% | -36.3% | 0.92 | 1.28 | 0.80 | 1.42 | 29 | n/a | 29.1% / -37.0% |
| G3 | design | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.54 | 32 | 63 | 35.4% / -28.4% |
| LEV-F1 | design | 33.8% | -25.6% | 1.13 | 1.64 | 1.32 | 1.56 | 34 | 67 | 34.0% / -25.6% |
| LEV-F2 | design | 34.2% | -26.8% | 1.12 | 1.64 | 1.28 | 1.57 | 20 | 41 | 33.8% / -26.3% |
| LEV-F3 | design | 33.7% | -26.3% | 1.12 | 1.63 | 1.28 | 1.56 | 33 | 67 | 33.9% / -25.6% |
| G1 | recent | 41.8% | -30.8% | 1.22 | 1.74 | 1.36 | 1.56 | 34 | n/a | 41.0% / -30.4% |
| G3 | recent | 36.0% | -28.2% | 1.14 | 1.64 | 1.28 | 1.55 | 35 | 70 | 35.3% / -28.2% |
| LEV-F1 | recent | 34.2% | -25.8% | 1.18 | 1.68 | 1.33 | 1.57 | 36 | 71 | 33.6% / -25.8% |
| LEV-F2 | recent | 34.5% | -25.7% | 1.19 | 1.70 | 1.35 | 1.57 | 21 | 42 | 35.7% / -25.8% |
| LEV-F3 | recent | 34.2% | -25.8% | 1.18 | 1.68 | 1.33 | 1.57 | 36 | 71 | 33.6% / -25.8% |

How to read the table:

- **Trade days/yr** counts the days on which any sleeve's target weight changes by more than 3 percentage points.
- **Orders/yr** counts sleeve changes greater than 3 percentage points; each is about one IBKR ticket.
- **Commission drag.** At USD 0.35 per order on USD 590, year-one commission drag is about 3.7-4.2% for G3, F1 and F3, against 2.4% for F2. This cost is not in the 0.15% model, and it shrinks as the account grows.
- **F1 and F3 have identical RECENT numbers.** The SMA200 cap never bound in 2023-26.

Calendar years (INR):

| Year | 2010 | 2011 | 2012 | 2013 | 2014 | 2015 | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| G3 | 21.6 | 22.1 | 42.6 | 114.4 | 24.1 | 20.1 | 14.3 | 79.9 | 9.1 | 47.3 | 74.4 | 36.3 | -11.3 | 48.9 | 32.2 | 29.3 | 30.6 |
| F1 | 20.7 | 24.9 | 41.5 | 100.6 | 21.8 | 19.7 | 12.6 | 77.0 | 11.9 | 44.6 | 67.4 | 34.0 | -7.9 | 44.7 | 31.1 | 28.1 | 30.0 |
| F2 | 18.3 | 28.3 | 41.3 | 103.0 | 20.0 | 22.0 | 6.8 | 81.4 | 7.4 | 47.2 | 76.2 | 34.8 | -6.8 | 43.6 | 35.5 | 26.0 | 30.0 |

### Robustness (S8, design)

The finalists sit on the CAGR constraint, so most neighbours fail it while keeping a similar Calmar:

| Finalist | Neighbour | Result |
|---|---|---|
| F1 | Eref 1.7 | Calmar 1.36, CAGR 32.9% (fails) |
| F1 | Eref 1.9 | 1.28 |
| F1 | k 0.25 / 0.75 | 1.31 (fails) / 1.25 |
| F1 | n 42 / 126 | 1.28 / 1.21 (both fail CAGR) |
| F1 | cap 2.25 / 2.75 | 1.32 / 1.32 |
| F1 | decision weekday Mon / Tue / Wed / Thu | 1.37 / 1.26 / 1.20 (fails) / 1.04 (fails, DD -31%) |
| F2 | Eref 1.7 | 1.35 (34.0%, -25.2%, passes) |
| F2 | Eref 1.9 | 1.29 |
| F2 | k 0.25 / 0.75 | 1.20 / 1.23 |
| F2 | n 42 / 126 | 1.26 / 1.19 (both fail CAGR) |
| F2 | band 0.2 / 0.4 | 1.31 / 1.28 |
| F3 | (all) | Same pattern as F1 |

The spread across weekdays (Calmar 1.04-1.37) is larger than the whole improvement over G3 (1.23 to 1.28-1.32).

## Verdict

My area does not deliver the goal of much lower drawdown at a higher return. The CAGR >= 33% constraint binds, and every mechanic I tested either sits on G3's CAGR/DD line or falls below it:

- the exposure law (p),
- the fund mix,
- the vol input,
- trend-based mu,
- stress caps.

The finalists' design gain (Calmar 1.23 to 1.28-1.32; DD -28.5% to -25.6%; Sharpe 1.10 to 1.13) comes almost entirely from running about 10% less leverage. That gain is smaller than G3's own spread across decision weekdays. RECENT points the same way (DD about -26% vs -28%, Sharpe 1.18 vs 1.14), but with about 2 points less CAGR.

What I would keep:

- **Hold TQQQ + UUP rather than QLD or QQQ.** This is a structural result: decay depends on E, not on the fund.
- **Keep inverse-vol sizing (p = 1).** It beats Kelly-style 1/sigma^2.
- **Consider F2's exposure band on a USD 590 account.** It cuts tickets by about 40% (about 1.5% a year of commission in year one) at no design cost.

If the lead is willing to accept a CAGR around 30%, the same family reaches DD of -22% (Eref 1.6, Emax 2.5; design Calmar 1.37). That is a choice about the level of leverage, not a new edge.
