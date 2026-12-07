# Round 2, agent "defensive": what the idle money holds

Script: `research_loop/agents2/defensive.py` (re-run: `python -m research_loop.agents2.defensive`, about 11 s). Every design result is in `reports/tqqq/agents2/defensive_design.csv`; finalist and baseline numbers are in `defensive_summary.json`. The engine, costs (0.15% per unit of turnover), INR conversion, periods and objective all come from `research_loop/g3_lab.py`, unchanged. No metric was computed on dates before 2010 (pre-2010 data is used only to warm up rolling windows).

## Scope and protocol

- The TQQQ leg is exactly G3's: weight min(1, 0.30·f / vol20), with f = clip(1 + 0.5·z, 0.5, 1.5), set on Friday closes. Only the idle money R = 1 − w_TQQQ is searched. That is 39% of the account on average over design and 49% over RECENT.
- One exception, family B: the TQQQ weight is multiplied by g while the sleeve has nothing that hedges. This is the only change to the TQQQ leg, and it is part of the defensive logic.
- Signals use closes up to day t; `g3_lab.run` adds the 1-day execution delay. If GLD has no data, its share goes to BIL.
- **Configurations evaluated on design: 187.** That is 163 rules plus 24 weekday-robustness siblings. The search ran in stages:

| Stage | Configs | What was tested |
|---|---:|---|
| 1 | 122 | Fixed a priori. S: static single assets and EW / inverse-vol ("risk-parity") blends. T: time-series momentum per asset (positive excess return over BIL; lookback 63, 126, 252 days or a 3-lookback vote), switched-off share to BIL. TU: same, but UUP as the core that receives the switched-off share. TR: top-k relative momentum with an absolute filter. C: equity-bond correlation switch. E: partial 1x SPY / QQQ / IWM in the idle sleeve during strong breadth or a QQQ uptrend. |
| 2 | 32 | Declared after reading stage-1 design results. TU variants (inverse vol, UUP-core thirds, bonds gated by correlation); B: "hedge-quality cut" (TQQQ × g when corr(SPY, IEF) > 0, or when the dollar is up and bonds are down); neighbours of the corr-switch threshold. |
| 3 | 21 | Robustness: decision weekday Mon–Thu for G3 and the three family leaders, plus untested neighbours (thr −0.4, n = 126, TU126 + cut, corr252). |
| 4 | 12 | One combination: corr switch + cut on a single correlation signal (4 parameters), with weekday siblings. |

Results by family (design objective = Calmar if CAGR ≥ 33% and Sharpe ≥ 1.10; G3 = 1.232):

| Family | Configs | Pass constraints | Beat G3 | Best objective |
|---|---:|---:|---:|---:|
| S static | 11 | 10 | 0 | 1.232 (UUP = G3) |
| S risk-parity (inverse vol) | 5 | 5 | 1 | 1.243 |
| T tsmom → BIL | 44 | 37 | 11 | 1.248 |
| TU tsmom, UUP core | 18 | 18 | 18 | 1.348 |
| TU + bond correlation gate | 4 | 4 | 4 | 1.350 |
| TR top-k | 12 | 8 | 7 | 1.309 |
| C corr switch | 20 | 20 | 14 | 1.440 |
| E partial 1x equity | 24 | **0** | 0 | fails the constraints |
| B hedge-quality cut | 21 | 17 | 14 | 1.433 |
| C+B corr switch + cut | 4 | 4 | 4 | 1.552 |

## Top 10 on design (2010-03-12 .. 2022-12-31), with baselines

Weekday siblings are left out of this table because they are robustness checks only.

| Config | Params | CAGR | Max DD | Sharpe | Sortino | Calmar | PF weekly | 2022 | Trade days/yr |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **G1** (baseline) | 1 | 29.1% | -36.3% | 0.92 | 1.28 | 0.80 | 1.42 | -29.8% | 29 |
| **G3** (baseline) | – | 35.1% | -28.5% | 1.10 | 1.60 | 1.23 | 1.54 | -11.3% | 32 |
| corrTLT n63 thr-0.3 + TQQQ x0.8 if corr63>0 (**finalist_1**) | 4 | 40.5% | -26.1% | 1.26 | 1.83 | 1.55 | 1.65 | -12.9% | 32 |
| corrTLT n63 thr-0.3 + TQQQ x0.67 if corr63>0 | 4 | 40.1% | -26.1% | 1.26 | 1.83 | 1.54 | 1.66 | -11.7% | 32 |
| corrTLT n126 thr-0.3 + TQQQ x0.8 if corr126>0 | 4 | 39.4% | -26.6% | 1.22 | 1.77 | 1.48 | 1.63 | -10.8% | 32 |
| corrTLT n126 thr-0.3 + TQQQ x0.67 if corr126>0 | 4 | 39.4% | -26.6% | 1.23 | 1.78 | 1.48 | 1.64 | -7.8% | 32 |
| corr n=63 thr=-0.3 TLT else UUP (**finalist_2**) | 3 | 41.1% | -28.5% | 1.25 | 1.82 | 1.44 | 1.65 | -14.9% | 32 |
| TU63 sleeve + TQQQ x0.8 if corr126>0 (**finalist_3**) | 4 | 38.1% | -26.6% | 1.19 | 1.72 | 1.43 | 1.60 | -11.7% | 33 |
| TU63 sleeve + TQQQ x0.67 if corr126>0 | 4 | 37.9% | -26.6% | 1.19 | 1.72 | 1.43 | 1.61 | -8.8% | 33 |
| TU63 sleeve + TQQQ x0.8 if corr252>0 | 4 | 37.9% | -26.6% | 1.18 | 1.70 | 1.42 | 1.60 | -14.9% | 33 |
| TU63 sleeve + TQQQ x0.5 if corr126>0 | 4 | 37.7% | -26.6% | 1.19 | 1.72 | 1.42 | 1.61 | -4.9% | 33 |
| TU126 sleeve + TQQQ x0.8 if corr126>0 | 4 | 37.6% | -26.6% | 1.17 | 1.70 | 1.41 | 1.59 | -15.5% | 33 |

Other results worth knowing (design Calmar):

- TU63 without the cut: 1.34.
- top1 of UUP/IEF/TLT/GLD on 252-day momentum: 1.31.
- Static GLD: 1.15 (DD -33.6%).
- Static TLT: 0.89 (DD -42.9%).
- Static BIL: 1.15 (fails the Sharpe constraint).
- Every partial-equity variant lowered Calmar (0.92–1.19).

## What the search showed

1. **The sleeve choice alone cannot lower G3's max drawdown.** G3's -28.5% trough is Aug–Nov 2022. In that window UUP (+7.7% in INR) was already the best defensive asset; IEF, TLT and GLD all fell. Every sleeve-only rule therefore has max DD ≥ 28.5%. The gains from a sleeve-only rule are in CAGR, Sharpe and Sortino, and they come from holding TLT or GLD in 2010, 2011, 2015-16 and 2020 instead of UUP.
2. **What lowers the 2022 drawdown is cutting TQQQ when the sleeve cannot hedge**: positive stock-bond correlation means nothing defensive except the dollar works. With this cut, the 2022 intra-year drawdown improves from -28.5% to -22.3%. The design max DD then moves to 2010 (-26.1%) or 2018 (-26.6%). Those are pure TQQQ-leg drawdowns, which this sleeve cannot reach. Max DD falls by 2.4 points, not "much lower".
3. Time-series momentum with BIL as the fallback is weaker than using UUP as the fallback. UUP's carry plus INR gains beat T-bills, so "trend-off → UUP" is the better default.
4. Adding 1x equity to the idle sleeve adds beta in exactly the weeks TQQQ is already down-sized for high volatility. It raised drawdown in every variant.
5. The corr switch is sensitive to its threshold: with TLT and n = 63, thr 0 / −0.1 / −0.2 / −0.3 / −0.4 give 1.00 / 1.12 / 1.37 / 1.44 / 1.39. At thr ≥ −0.1 it holds TLT into 2022. At thr ≤ −0.2 it switches to UUP in time. The finalists use −0.3, in the middle of the stable zone.

## Finalists (frozen on design; importable `finalist_1()`..`finalist_3()`)

Rule for picking finalists, fixed before any RECENT number was computed: the best design objective in each of the three leading families (C+B, C, B on the TU sleeve). Each also had to beat G3's same-weekday Calmar on all 5 decision weekdays.

- **finalist_1: corr switch + hedge-quality cut** (4 params: TLT, n = 63, thr = −0.3, g = 0.8; the cut threshold of 0 was fixed a priori). Every Friday, c = 63-day correlation of daily SPY and IEF returns.
  - Idle money: TLT if c < −0.3, else UUP.
  - TQQQ: G3's weight × 0.8 while c > 0, with the freed money going to the sleeve.
  - On design, TLT is held 67% of the time and the cut is on 13% of the time.
- **finalist_2: corr switch only** (3 params). TQQQ exactly as G3. Idle money: TLT if 63-day corr(SPY, IEF) < −0.3, else UUP.
- **finalist_3: UUP-core trend sleeve + cut** (4 params: set {TLT, GLD}, lookback 63, g = 0.8, n = 126).
  - Idle money: 50% TLT and 50% GLD, each only while its 63-day return beats BIL's. A switched-off half goes to UUP.
  - TQQQ: × 0.8 while 126-day corr(SPY, IEF) > 0.

### Design vs RECENT (RECENT = 2023-01 .. 2026-12-04, already seen, not used for selection)

| Strategy | Design CAGR / DD / Sharpe / Sortino / Calmar / PF | RECENT CAGR / DD / Sharpe / Sortino / Calmar / PF | 2022 year / 2022 intra-year DD |
|---|---|---|---|
| G1 | 29.1% / -36.3% / 0.92 / 1.28 / 0.80 / 1.42 | 41.8% / -30.8% / 1.22 / 1.74 / 1.36 / 1.56 | -29.8% / -32.5% |
| G3 | 35.1% / -28.5% / 1.10 / 1.60 / 1.23 / 1.54 | 36.0% / -28.2% / 1.14 / 1.64 / 1.28 / 1.55 | -11.3% / -28.5% |
| finalist_1 | 40.5% / -26.1% / 1.26 / 1.83 / 1.55 / 1.65 | 33.4% / -24.2% / 1.20 / 1.73 / 1.38 / 1.59 | -12.9% / -22.3% |
| finalist_2 | 41.1% / -28.5% / 1.25 / 1.82 / 1.44 / 1.65 | 35.1% / -28.2% / 1.12 / 1.60 / 1.25 / 1.54 | -14.9% / -28.5% |
| finalist_3 | 38.1% / -26.6% / 1.19 / 1.72 / 1.43 / 1.60 | 32.6% / -25.1% / 1.13 / 1.62 / 1.30 / 1.56 | -11.7% / -22.3% |

### Decision-weekday robustness (design CAGR / max DD / Calmar)

| Strategy | Mon | Tue | Wed | Thu | Fri (chosen) |
|---|---|---|---|---|---|
| G3 | 37.5%/-28.9%/1.30 | 35.7%/-28.6%/1.25 | 34.9%/-30.0%/1.17 | 34.5%/-30.7%/1.12 | 35.1%/-28.5%/1.23 |
| finalist_1 | 43.3%/-25.9%/1.67 | 41.6%/-27.2%/1.53 | 41.0%/-26.1%/1.57 | 39.9%/-26.8%/1.49 | 40.5%/-26.1%/1.55 |
| finalist_2 | 43.9%/-28.9%/1.52 | 42.1%/-30.8%/1.37 | 41.9%/-30.0%/1.40 | 40.4%/-28.9%/1.40 | 41.1%/-28.5%/1.44 |
| finalist_3 | 40.8%/-26.2%/1.56 | 38.7%/-29.7%/1.30 | 37.5%/-26.8%/1.40 | 35.9%/-30.0%/1.19 | 38.1%/-26.6%/1.43 |
| TU63, no cut (not a finalist) | 41.3%/-28.9%/1.43 | 39.3%/-33.6%/1.17 | 38.0%/-30.9%/1.23 | 36.1%/-30.0%/1.20 | 38.3%/-28.5%/1.34 |

### Calendar years (INR)

| Year | G1 | G3 | finalist_1 | finalist_2 | finalist_3 |
|---|---:|---:|---:|---:|---:|
| 2010* | 31.2% | 21.6% | 38.3% | 38.3% | 36.3% |
| 2011 | 18.6% | 22.1% | 45.1% | 45.1% | 32.9% |
| 2012 | 41.3% | 42.6% | 50.9% | 50.9% | 42.6% |
| 2013 | 113.1% | 114.4% | 96.8% | 107.0% | 93.4% |
| 2014 | 29.7% | 24.1% | 26.1% | 28.1% | 26.4% |
| 2015 | 4.3% | 20.1% | 13.8% | 15.4% | 13.0% |
| 2016 | -1.6% | 14.3% | 27.9% | 25.0% | 21.7% |
| 2017 | 89.2% | 79.9% | 87.0% | 87.0% | 86.9% |
| 2018 | 1.5% | 9.1% | 10.0% | 10.0% | 10.5% |
| 2019 | 55.1% | 47.3% | 51.3% | 51.3% | 54.2% |
| 2020 | 43.7% | 74.4% | 100.3% | 100.3% | 93.6% |
| 2021 | 40.1% | 36.3% | 30.6% | 33.0% | 31.8% |
| 2022 | -29.8% | -11.3% | -12.9% | -14.9% | -11.7% |
| 2023 | 89.8% | 48.9% | 41.3% | 45.2% | 38.5% |
| 2024 | 45.4% | 32.2% | 33.0% | 32.2% | 37.3% |
| 2025 | 26.4% | 29.3% | 30.6% | 29.3% | 45.7% |
| 2026** | 12.1% | 30.6% | 25.5% | 30.6% | 8.8% |

\* from 2010-03-12; \*\* to 2026-12-04.

### Trading load (USD 0.35 IBKR minimum on a USD 590 account)

| Strategy | Trade days/yr (any sleeve moves > 3 pts), design / RECENT | Orders/yr (asset changes > 3 pts), design / RECENT | Rs 50k IBKR sim 2010-03 → 2026-12: final value, orders/yr, commissions |
|---|---|---|---|
| G1 | 29 / 34 | 57 / 67 | Rs 5.47m, 63, USD 371 |
| G3 | 32 / 35 | 63 / 70 | Rs 8.66m, 65, USD 382 |
| finalist_1 | 32 / 35 | 65 / 70 | Rs 14.00m, 68, USD 396 |
| finalist_2 | 32 / 35 | 65 / 71 | Rs 15.27m, 67, USD 393 |
| finalist_3 | 33 / 38 | 84 / 94 | Rs 11.16m, 87, USD 510 |

About the IBKR simulation:

- It is the `g3_synthesis.broker` logic run on the g3_lab panel: fractional shares, USD 0.35 per order, 0.05% slippage, 3-point band.
- It runs continuously over design and RECENT. Its design-slice results are slightly better than `run()`'s, because the band trades less: finalist_1 42.0% / -26.1% / Calmar 1.61; G3 35.9% / -28.9% / 1.24.
- finalists 1 and 2 add almost no orders over G3. The sleeve switches only when the correlation regime changes, which happens a few times a year.
- finalist_3 adds about 20 orders a year because it holds three sleeve assets. At USD 590 each order costs about 0.06% of the account, so in the early years that is roughly 1.2%/yr more drag than G3.

## Honest verdict

- **Best design result: finalist_1.** Compared with G3 on design:
  - Calmar 1.55 vs 1.23.
  - CAGR 40.5% vs 35.1%.
  - Sharpe 1.26 vs 1.10, Sortino 1.83 vs 1.60.
  - Max DD -26.1% vs -28.5%.
  - It beats G3 on every decision weekday, with a Calmar range of 1.49–1.67 against G3's 1.12–1.30.
  - On RECENT it has a better drawdown (-24.2% vs -28.2%), Sharpe (1.20 vs 1.14) and Calmar (1.38 vs 1.28), but a lower CAGR (33.4% vs 36.0%).
- **The drawdown improvement is modest.** The idle sleeve cannot offset a 3x Nasdaq loss. With the cut, the binding drawdowns become 2010 and 2018, which come from the TQQQ leg itself. Drawdowns much below -26% have to come from the TQQQ leg (other agents' areas).
- **Most of the design gain comes from TLT during 2010-2021.** That was a period of negative stock-bond correlation and a falling-yield bond bull: TLT is held 67% of design weeks, but only 4% of RECENT weeks.
  - Since 2023 the 63-day correlation has been positive 63% of the time. finalist_1 has spent most of RECENT in UUP with TQQQ cut to 0.8×. That is why its RECENT CAGR is lower and its drawdown smaller.
  - finalist_2 in RECENT is almost exactly G3 (CAGR 35.1% vs 36.0%, identical DD). Its design edge depends on a regime that has not been present recently.
- **2022.**
  - finalist_1: calendar year -12.9% (G3 -11.3%), but intra-year drawdown -22.3% vs -28.5%. TLT was held only in January. The sleeve was UUP from February, and the cut was on from late June to year end, covering the Aug–Nov leg that sets G3's trough.
  - finalist_2: -14.9%, DD -28.5%. Holding TLT in January 2022 was the main reason it trailed G3 by 3.6 points.
  - finalist_3: -11.7%, DD -22.3%.
- **Risk for the lead's 1990-2009 check:**
  - The stock-bond correlation was mostly positive through the 1990s. Expect finalists 1 and 3 to hold UUP and run TQQQ at 0.8× for long stretches of the 1990s bull, which costs CAGR. The cut is mild (0.8) for this reason.
  - In 2000-02 and 2008 the correlation was negative, so TLT is held, which should help.
  - Before 2002 the bond funds are synthetic (built from 10-year yields).
  - This agent did not compute anything before 2010.
- **Ranking:**
  1. finalist_1: strongest, robust over weekdays and neighbouring parameters (n 63/126 and g 0.67/0.8 all ≥ 1.48).
  2. finalist_3: different sleeve (gold plus bonds, trend-based), similar drawdown, more orders; weak in 2026 (8.8%).
  3. finalist_2: the simplest change to G3 (only the sleeve), but no drawdown gain and no RECENT gain.
