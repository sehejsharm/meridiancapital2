# Research log: MCX micro/mini system (INR 50,000)

This is a complete record of what was tested, in order. It includes every out-of-sample (OOS) look and every protocol change made after seeing results. The final tables are in `reports/RESEARCH_REPORT.md`, and the raw terminal output of the last full run is in `reports/research_run.txt`.

## Fixed protocol

* **Data.**
  * Synthetic MCX prices: COMEX/NYMEX continuous futures from Yahoo (GC=F, SI=F, CL=F, NG=F) × USDINR=X.
  * Bullion gets the import-duty schedule; roll gaps are stripped and the series ratio back-adjusted.
  * A 3%/yr INR–USD carry drift is applied.
  * Daily bars run 2010-01-04 → 2026-12-04.
* **Split.** 60/40 by bars: in-sample (IS) 2010-01-04 → 2020-02-28, OOS 2020-03-02 → 2026-12-04 (6.8 years).
* **Execution model.**
  * Signals are computed on the close and filled at the next open, with 0.05% adverse slippage per side (at least one tick).
  * Stops are checked intraday against the bar's high/low; a gap through the stop fills at the open.
  * Every order pays the full MCX charge set (brokerage, CTT, exchange, SEBI, stamp, GST).
* **Sizing.**
  * Risk at the stop, including slippage and round-trip charges, is ≤ risk% × min(equity, 50k).
  * Margin is ≤ 60% of capital, with at most 2 lots in total.
  * Positions exit or roll 2 business days before expiry.
* **Selection.**
  * The parameter grid runs on IS only.
  * The chosen point maximises the median IS profit factor (PF) of itself and its grid neighbours, among points meeting an IS trade floor.
  * There is one OOS run per chosen point, checked against the gates: PF > 1.30, trades ≥ 60, max drawdown < 20%.
* **Trades.** Legs joined by rolls count as one trade.
* **Parameters.** At most 4 tunable parameters per strategy (enforced in `strategies/base.py`).

## Structural finding: only gold is tradable

With INR 50k, a 2% risk cap and ATR stops, a single lot of SILVERMIC (1 kg), CRUDEOILM (10 bbl) or NATGASMINI (250 mmBtu) at a 2×ATR stop risks about 7–17% of capital. The sizer therefore rejects nearly every non-gold signal; see the skip counts in the report.

At today's prices only GOLDPETAL × 1–2 fits. Each round trip then costs about INR 55 in charges plus slippage, roughly 0.3% of notional. The research is therefore really "which daily gold rule survives these costs often enough to make 60 trades in 6.8 years".

## Rounds

| Round | Change | Candidates (OOS PF / trades) | Outcome |
|---|---|---|---|
| 0 | Engine debugging smoke test: A, B and C default parameters run over the FULL history (IS and OOS) | — | Disclosure: an OOS look before the protocol was fixed |
| 1 | Risk 1.5%, IS trade floor 60 | A 1.36/31, B 0.37/57, C 0.95/40, D 1.20/54, E 1.57/41 | All fail (trade count or PF) |
| — | **Risk raised 1.5% → 2%** after seeing 19 OOS gold signals rejected by the risk cap (still inside the brief's 1.5–2% band) | | Disclosure: decided after an OOS look |
| 2 | Risk 2%; F (Bollinger dip, simpler filter) and G (IBS reversion) added | A 1.01/54, B 1.19/59, C 0.85/46, D 1.05/58, E 1.40/39, F 1.22/42, G 0.73/100 | All fail |
| 3 | Diagnosis: E has an edge but trades about 6 times a year. H (dip union) and J (N-day low) added for more entries | H 1.43/42, J 1.27/58 (DD 5.8%) | Fail. J's gross PF of 1.97 fell to 1.27 net because charges (INR 3,059) took 66% of gross profit (INR 4,637) |
| 4 | Diagnosis: J exits on the first up-close, so its small moves are swamped by fixed charges. K holds to a new N-day closing high | **K(10,5,2) 1.92/54, DD 4.4%** | Fails the trade-count gate only |
| — | **IS trade floor changed 60 → 91** (= 60 × IS years / OOS years). A flat 60 let IS selection pick settings that cannot produce 60 OOS trades | | Disclosure: decided after an OOS look |
| 5 | All families re-selected under floor 91; L (deep-dip union) added | A 1.01/54, B 1.19/59, C 0.82/77, D 1.05/63, E 1.40/15, F 1.13/68, G 0.73/100, H 1.03/72, J 0.97/79, K(7,3,2) 1.19/82, L = K | All fail: settings frequent enough for 60 OOS trades have OOS PF of about 1.0–1.2 |
| 6 | M = K made long/short (mirror short at an N-day high below the 200-day EMA); same 3 parameters and grid | M(5,3,2) IS 1.04/244 → OOS 0.79/145 | Fail. Short side PF is 0.63 IS and 0.49 OOS: gold in INR has a strong upward drift |

### Why the iteration stopped after round 6

About 40 OOS evaluations have now been made: 27 chosen-parameter runs, 8 sensitivity runs, 3 cost-stress runs and the round-0 smoke test. Each further OOS look turns the OOS period into training data. A strategy that "passed" after many more attempts would be the curve-fit result the brief forbids (rule 3), so it would carry no information. The binding constraint is structural: one tradable instrument, and a fixed cost of about 0.3% per round trip. It is not a missing indicator.

## Candidate recommended for paper trading: K(10, 5, 2.0)

These parameters were chosen in-sample under the **round-4 protocol (floor 60)**. Under the final floor of 91 the same family selects (7,3,2), which fails OOS (PF 1.19). K(10,5,2) is offered because it is the only candidate whose OOS edge survived costs. It is **not** a validated pass.

* **OOS results:** PF 1.92, 54 trades, win rate 66.7%, max DD 4.4%, net INR 4,463, CAGR 1.27%.
* **Sensitivity (±10–20%, one parameter at a time):** OOS PF ranges 1.32–2.24 and IS PF 1.54–2.26. No cliff.
* **n_low = 8 variant:** this sensitivity variant clears all three OOS gates (PF 1.57, 65 trades, DD 4.5%). It was found by looking at OOS results, so it is **not** promoted.
* **Cost stress:** OOS PF is 1.74 at 0.10% slippage, 1.60 at 0.15%, and 1.45 at 0.10% plus INR 30 brokerage. IS PF falls to 1.21 in the worst case.
* **Random entries** (same exits and entry count, 300 runs): K beats 100% in both IS and OOS (random median PF 0.68 IS, 0.76 OOS). This test does **not** correct for selection across 13 strategy families.
* **OOS yearly net P&L (INR):**

  | Year | Net P&L |
  |---|---:|
  | 2020 | 1,117 |
  | 2021 | −356 |
  | 2022 | 197 |
  | 2023 | −858 |
  | 2024 | 824 |
  | 2025 | 3,744 |
  | 2026 | −205 |

  2025 alone is 84% of the OOS profit.
* **Buy-and-hold** rolled gold (GOLDPETAL × 2), OOS: net INR 2,390 with a 20.5% max DD.

## What could legitimately change the verdict

1. **Forward paper trading** of K(10,5,2) unchanged until OOS plus paper trades reach 60. This uses genuinely unseen data.
2. **A brief change:** more capital or a wider risk/lot cap would make silver, crude and natural gas tradable. That is a different mandate and would need a fresh IS/OOS run.
3. **Real MCX history** (`data/csv/`, see README) to replace the synthetic proxy. Re-run the whole protocol once rather than tuning against it.
