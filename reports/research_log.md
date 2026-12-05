# Research log: how the strategy was found

Every number below is after full Indian delivery charges and 0.10% slippage per
side (twice the brief's 0.05% minimum), on a Rs 50,000 account with at most
three positions, 1% risk per trade and a hard stop on every trade.

The protocol was fixed before any out-of-sample (OOS) number was looked at:

- 60% in-sample (IS), 2011-01-03 to 2020-07-30; 40% OOS, 2020-07-31 to 2026-12-04.
- Each strategy has at most four parameters. Its grid is run on IS only.
- Parameters are chosen as the IS "plateau": the best median PF over each grid
  point and its neighbours, among points with ≥ 100 IS trades and IS max DD < 20%.
- The chosen point is run once on OOS.
- PASS means the gates (PF > 1.30, ≥ 60 trades, max DD < 20%) hold on both IS
  and OOS.
- Among passers, the winner is the highest IS neighbourhood PF. OOS is never a
  tie-break.

Reproduce: `python -m research_loop.run_research` (about 25 s), then
`python -m research_loop.validate`.

## Round 1: the three strategies the brief asked for

| Strategy | Result | Diagnosis |
|---|---|---|
| **A** Trend breakout (N-day high) + NIFTY regime + ATR trail | FAIL: IS PF 1.02, OOS PF 1.12, OOS DD 26.7%; 0 of 54 grid points pass IS | Single-stock breakouts in NIFTY 100 names whipsaw: win rate 26–32%, and the winners are not big enough to pay for the losers plus ~0.52% round-trip cost. Wider trails and slower regimes only moved the losses around (median IS PF 0.82). |
| **B** RSI(2) pullback above the 200-day average + regime | FAIL: no grid point meets the IS rule; median IS PF 0.60 | Short-horizon mean reversion earns about 0.5–1% per trade before costs. Delivery STT on both sides plus slippage take ~0.52% of that. Overtrading on thin edges is exactly what the Indian cost model punishes. |
| **C** Relative-strength rotation, top 3 of the 60 most liquid stocks, every 10 days | PASS on paper: IS PF 1.55, OOS PF 1.68 | See timing luck below. |

**Timing luck in C.** C rebalances every 10 trading days. Moving the start of
that calendar by 0–9 days with the same parameters swung IS PF from **0.92 to
1.56**. The "pass" partly depended on which days the calendar happened to land
on, so it is not a property of the rule. From then on, every rotation calendar
is anchored to a fixed epoch (`strategies/base.py`), and every rebalancing
strategy was phase-tested.

## Round 2: diagnose C and widen the search

| Strategy | Result | Diagnosis |
|---|---|---|
| **C2** Volatility-adjusted momentum (return / volatility) | PASS but weak: IS PF 1.33, OOS PF 1.42, DD 18–19%; 4% of the grid passes IS | Close to every gate. A small change in costs or parameters breaks it. |
| **D** Pullbacks inside momentum leaders (RSI(3) dip in the top RS decile) | FAIL: IS PF 0.98, OOS PF 0.95 | 61% win rate, but average loss > average win after costs: the B problem again. |
| **E** ETF dual momentum: 5 risk ETFs, top 2 every 10 days, cash when trend is negative | PASS: IS PF 1.48, OOS PF 1.51 | IS PF 1.21–1.54 across all 10 calendar phases. Far more stable than C: five broad, uncorrelated ETFs (large caps, next-50, banks, gold, Nasdaq-100) trend more cleanly than single stocks and cost less to trade. |

## Round 3: remove the calendar entirely

Both rotations were rebuilt so that the rule is checked **every day**: buy when
an asset enters the top-k, sell when it falls below rank k+1. There is no
rebalance date to be lucky about.

| Strategy | Result | Diagnosis |
|---|---|---|
| **C3** Daily-checked stock momentum (rank buffer) | FAIL: IS PF 1.14; 0% of the grid passes IS (OOS PF 1.68) | Without a lucky calendar, single-stock momentum had **no IS edge** in 2011–2020. C's pass was mostly timing luck, so it is not selected despite its OOS numbers. |
| **E3** Daily-checked ETF trend rotation | **PASS**: IS PF 1.85, OOS PF 1.78, OOS DD 5.8%; **64% of the grid passes IS**; neighbourhood PF 1.79 | Winner. Best IS plateau by a wide margin, and it holds up under every robustness test below. |

## Data problems found along the way (all fixed in `data/panel.py`)

- **Yahoo power-of-ten errors in ETF histories:** prices ×10 or ÷10 for days or
  months at a time. Repaired automatically, and checked against the official NSE
  bhavcopy: after cleaning, 99.96–100% of ETF closes match NSE within 0.5%
  (`python -m data.bhavcopy`).
- **False split repairs:** the first split detector "repaired" 42 circuit moves
  and bad opening prints. It now needs both open and close at the new level, and
  factors ≤ 2/3. Two real corporate actions (the TMPV demerger and the CONCOR
  bonus) are in an explicit table. 205 bad opens are fixed; 1,433 zero-volume
  rows are dropped.
- **Calendar bug:** ETF panels first built their trading calendar from ETF rows
  only, which silently dropped ~14% of sessions and shifted every indicator.
  Every panel now shares one NSE calendar (NIFTY 50 days ∪ days when ≥ 30% of
  stocks traded). Indicators tolerate gaps, and exit rules are skipped on
  no-bar days.
- **Look-ahead guard:** a minimum-price filter on back-adjusted prices would leak
  future splits, so it was removed. `tests/test_no_lookahead.py` truncates the
  data at random dates and checks that every past signal is unchanged.

## Robustness of the winner (`reports/validation_E3_etf_trend_rotation.md`)

- **Parameters:** each parameter ±10% and ±20% on its own, and 60 joint ±20%
  draws. Every draw passes the OOS gates; OOS PF ranges from 1.38 to 2.58.
- **Costs:** slippage up to 0.30% per side still passes (OOS PF 1.45). **Rs 20
  per order brokerage breaks it (OOS PF 1.20)**, so a zero-delivery-brokerage
  account is required. ETFs actually pay far less STT than modelled; with the
  real rate, OOS PF is 1.99.
- **Universe:** passes with any one ETF removed, including MON100 (OOS PF 1.69).
- **Independent data:** on NSE bhavcopy prices instead of Yahoo
  (2018-07 to 2026-08), the system makes the same 156 trades and PF 1.79 on both
  sources.
- **Walk-forward:** parameters re-selected every year on prior data only give a
  stitched PF of 1.45, CAGR 1.9% and max DD 17.0%. This is weaker than the
  single split and is the more honest estimate of live performance.
- **Bootstrap:** the 90% interval of OOS PF is 1.06–2.88.
- **Concentration:** OOS PF without the three best trades is 1.20. The edge is a
  few long trends.
- **Paper equals backtest:** the paper runner, stepped day by day over
  2023-01 to 2025-06, reproduces the backtester's trades exactly
  (`tests/test_paper_matches_backtest.py`).
