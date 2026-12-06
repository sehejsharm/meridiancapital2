# Search agent D: defined-risk directional index options on Rs 50,000

Engine: `research_loop/search_options50k.py` (uses fo_options costs, slippage, closing-price fills, cash settlement).
Lockbox: no entry or expiry on or after 2026-01-01 was ever built. Design 2019-2022; validation 2023-2025 (top 3 design picks, run once).

**Configurations:** 1728 at the specified sizing (2 indices x 4 entry days x 12 signals x 9 structures x 2 exits), plus a design-only re-sizing scan at 10/20/40% risk per trade (5112 sized variants).

**Targets:** CAGR > 50%, max drawdown better than -40%, profit factor > 1.2.

## Result: no configuration meets the targets, even in design
- At the specified sizing (lots = floor(0.8 x equity / max loss)): 0 configs meet PF and DD in design; 0 meet all three. Risking 80% of equity on a defined-risk directional bet means one max-loss trade is a -80% hit.
- At 10-40% risk per trade (design only): 44 sized variants meet PF > 1.2 and DD > -40%; best CAGR 23.5%; 0 reach 50%.
- Sanity: median config loses 2.2% of risk per trade; buying a weekly ATM NIFTY call every week loses about 6% of premium per trade (theta + costs), as expected.

## Top 3 design picks (specified sizing), validation run once

| Rule | Period | End Rs | CAGR | Max DD | PF | Trades/yr | Meets all |
|:---|:---|---:|---:|---:|---:|---:|:---|
| BANKNIFTY n=3 always_bull credit_0.5_1.0 managed | design | 152,264 | 32.1% | -97.6% | 1.02 | 51 | False |
| BANKNIFTY n=3 always_bull credit_0.5_1.0 managed | design_slip2x | 44,351 | -3.0% | -97.6% | 1.00 | 49 | False |
| BANKNIFTY n=3 always_bull credit_0.5_1.0 managed | validation | 7,869 | -46.0% | -95.7% | 0.89 | 29 | False |
| BANKNIFTY n=3 always_bull credit_0.5_1.0 managed | validation_slip2x | 4,810 | -54.2% | -96.9% | 0.84 | 19 | False |
| NIFTY n=5 trend50 credit_0.5_1.0 hold | design | 42,249 | -4.1% | -96.0% | 0.99 | 25 | False |
| NIFTY n=5 trend50 credit_0.5_1.0 hold | design_slip2x | 32,854 | -10.0% | -95.3% | 0.99 | 26 | False |
| NIFTY n=5 trend50 credit_0.5_1.0 hold | validation | 2,514 | -63.1% | -97.8% | 0.66 | 7 | False |
| NIFTY n=5 trend50 credit_0.5_1.0 hold | validation_slip2x | 2,657 | -62.4% | -97.3% | 0.61 | 7 | False |
| NIFTY n=3 always_bull credit_0.0_1.0 managed | design | 33,154 | -9.8% | -97.4% | 0.98 | 37 | False |
| NIFTY n=3 always_bull credit_0.0_1.0 managed | design_slip2x | 4,705 | -44.6% | -93.3% | 0.65 | 7 | False |
| NIFTY n=3 always_bull credit_0.0_1.0 managed | validation | 1,990 | -65.9% | -96.0% | 0.62 | 16 | False |
| NIFTY n=3 always_bull credit_0.0_1.0 managed | validation_slip2x | 2,351 | -63.9% | -95.3% | 0.48 | 11 | False |

## Caveats
- Daily bhavcopy only: entries/exits at the official close; stops and targets checked only at daily closes (intraday paths unseen).
- BANKNIFTY weekly expiries ended Nov 2024, so its 2025 validation trades are monthly only.
- Whole-lot sizing on Rs 50k skips many expiries when one lot's max loss exceeds the risk budget.
- Files: design_grid.csv, design_risk_sensitivity.csv, results.json, run.log.
