# MCX micro/mini algorithmic trading system (INR 50,000)

This is a research, backtest and execution stack for MCX micro and mini commodity futures: GOLDPETAL, GOLDGUINEA, SILVERMIC, CRUDEOILM and NATGASMINI. It has no full-size contracts and no option selling.

> **Status.** There are two risk profiles. Neither comes close to 75–100% a year.
>
> * **Conservative** (the original brief: 2% risk, 2 lots, 60% margin): `K_dip_swing_long(10, 5, 2.0)`.
>   * Out-of-sample: PF 1.92, max DD 4.4%, but only 54 trades (gate: 60) and about 1.3% a year.
>   * It did not pass every gate.
> * **Growth** (`--profile growth`: compounding, 15% risk per trade, 90% margin cap, up to 4 positions, all four commodities): `K_dip_swing_long(10, 3, 3.0)`.
>   * Out-of-sample: 21.6% a year with a 35% max drawdown, PF 1.58, 171 trades.
>   * In-sample: 13.3% a year with a 59% drawdown.
>   * The candidate was chosen with hindsight, so expect less.
> * **Why not more.** More risk or margin does not reach 75–100% a year. Growth peaks around 15–30% risk, and higher settings wipe the account out. These daily strategies have Sharpe ratios of 0.3–0.7, which caps compounded growth at about 15–25% a year.
> * **Intraday (round 8): all six families lose money.** They were tested on 17 years of 5-minute data. Before costs they make a few basis points per trade. A round trip costs more than that: 0.10% slippage, about 0.02% charges, and INR 47 of brokerage, which is 6–20 bp on a INR 50k account.
> * **Combination search (round 10):** 5,488 portfolios of 1–3 strategies were scored in-sample. The best made 27.4% a year in-sample but only 6.7% out-of-sample (38% drawdown).
> * **Trend following and seasonality (round 9): none meets 75% a year with a ≤ 40% drawdown.** Time-series momentum and EMA-crossover trend lost money in 2010–2020. In 2020–2026 they made about 30% a year with 52–58% drawdowns. Even choosing leverage with hindsight, the best out-of-sample result within a 40% drawdown is still the growth profile's 21.6% a year.
>
> See `EXECUTIVE_SUMMARY.md`, `RESEARCH_LOG.md` and the reports in `reports/`: `RESEARCH_REPORT.md`, `GROWTH_REPORT.md`, `INTRADAY_REPORT.md`, `ROUND9_REPORT.md` and `ROUND10_REPORT.md`. Run either profile in **paper mode** first. Nothing here is investment advice.

## Setup

Requires Python 3.10+ (tested on 3.13 with pandas 3.0, numpy 2.5 and yfinance 1.8).

```bash
python -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
python -m pytest -q
```

The first command that needs data downloads it from Yahoo Finance into `data/cache/`. Later runs reuse the cache for 12 hours.

## Project structure

```
config/        contracts.py (lot sizes, margins, expiry rules), settings.py (costs, risk, data, execution),
               mcx_holidays.txt (fill in the MCX holiday list each year)
data/          yahoo.py (cached download), synthetic.py (USD futures x USDINR -> INR MCX units, duty,
               roll-gap stripping), loader.py (Yahoo or your own CSVs), intraday.py (OANDA 5-minute bars
               from Hugging Face -> MCX session, INR units)
backtest/      engine.py (event-driven daily engine: next-open fills, intraday stops, expiry roll, MTM),
               costs.py (MCX charges + slippage), sizing.py (risk/margin/lot caps), expiry.py (calendar),
               metrics.py, research.py (IS grid, selection, gates), suite.py (full research run),
               growth.py (growth mandate, risk frontier, Sharpe/Kelly check),
               intraday.py (5-minute day-grid engine and portfolio sizer), intraday_research.py (round 8),
               round9.py (trend/seasonal families, drawdown-capped leverage, combinations)
strategies/    A-M and N1-N4 (trend_family.py) daily families, I1-I6 intraday families (intraday.py), each with 4 or fewer tunable
               parameters, indicators.py, registry in __init__.py
execution/     broker.py (abstract interface), paper.py (paper broker), adapters/ (zerodha, dhan, upstox),
               trader.py (live/paper loop), scheduler.py (MCX session), risk.py (rate limiter, kill switch),
               auth.py (daily token refresh hook), rule_log.py (white-box JSONL decision log)
tests/         pytest suite: costs, sizing, calendar, session hours, engine fills, no-lookahead, data
               cleaning, kill switch, rate limiter, scripted paper entry -> stop-out, compounding/growth sizing,
               intraday fills, square-off, portfolio P&L and no-lookahead
reports/       research output (RESEARCH_REPORT.md, GROWTH_REPORT.md, INTRADAY_REPORT.md, ROUND9_REPORT.md,
               *_results.json, *_run.txt)
state/, logs/  runtime state and decision logs (git-ignored)
main.py        command-line entry point
config/growth.json  growth-profile preset (compounding, higher risk and margin)
research/      (separate, earlier NSE equity/options research on this branch; not used by the MCX system)
```

## Commands

### Data and research

Download the data and print a data-quality report:

```bash
python main.py fetch
```

Run the full research suite: every strategy family through the IS grid, selection and one OOS run, then the candidate deep-dive (sensitivity, cost stress, random-entry test, buy-and-hold). It takes about 1 minute once data is cached.

```bash
python main.py research
```

Run a subset of strategies, or force a re-download:

```bash
python main.py research --strategies K_dip_swing_long M_dip_swing_ls --refresh
```

### Backtesting

Backtest the recommended candidate. It prints IS, OOS and full-period metrics:

```bash
python main.py backtest
```

Backtest any strategy, with your own parameters and dates, and write the trades to CSV:

```bash
python main.py backtest --strategy E_bollinger_dip_long --param length=20 --param bb_k=2.0 --start 2015-01-01 --end 2020-12-31 --trades reports/e_test
```

### Paper trading (default mode)

Run one decision cycle and exit. This is useful from cron:

```bash
python main.py paper --once
```

Run continuously. The process sleeps outside MCX hours and polls every 5 minutes inside them:

```bash
python main.py paper
```

Show positions, equity and the kill-switch state:

```bash
python main.py status
```

Paper mode simulates fills against the latest synthetic price, with slippage and full charges, and keeps state in `state/paper_state.json`. Every decision is written to `logs/rules_paper.jsonl`: indicator values, the rule that fired, the sizing decision and orders.

### Live trading (only after the go-live checklist)

```bash
python main.py live --broker zerodha --confirm-live --config my_live.json
```

Live mode refuses to start in three cases:

* without `--confirm-live`;
* with the paper broker;
* when `execution.expected_static_ip` is not set.

The static-IP check only confirms the setting exists. Your broker enforces the whitelist.

Clear a kill-switch halt after you have reviewed what happened:

```bash
python main.py reset-kill-switch --state state/live_state.json
```

### Growth profile and risk frontier

Re-run the growth study: every family under the growth mandate, the risk frontier, and a Sharpe/Kelly check. It writes `reports/GROWTH_REPORT.md` in about 30 seconds.

```bash
python main.py growth
```

Show CAGR and max drawdown for any strategy across risk-per-trade and margin-cap settings:

```bash
python main.py frontier --strategy K_dip_swing_long --param n_low=10 --param n_exit=3 --param stop_atr=3.0 --risks 0.1,0.15,0.2,0.3 --margins 0.6,0.9
```

`--profile growth` applies `config/growth.json` to any command and makes the growth candidate the default strategy:

```bash
python main.py --profile growth backtest
```

```bash
python main.py --profile growth paper --state state/growth_paper.json
```

The growth preset (`config/growth.json`) sets:

* compounding;
* 15% risk per trade;
* a 90% margin cap;
* up to 4 positions;
* no practical lot cap;
* kill switches at a 25% daily loss (of day-start equity) and a 60% drawdown.

Edit the file to choose your own point on the frontier. Expect drawdowns of 35–60% at these settings.

**Recommended paper-trading setup** (`config/paper_recommended.json`): the same K(10,3,3) strategy at 10% risk per trade, a 60% margin cap and up to 4 positions. This is the leverage chosen in-sample under a 40% drawdown cap (round 9). Backtest: 8.4% a year with a 38% max drawdown in-sample, 10.4% a year with a 26% drawdown out-of-sample (PF 1.51, 132 trades). Kill switches: −20% in a day, −40% from peak.

```bash
python main.py --profile growth --config config/paper_recommended.json paper --state state/paper_k10.json
```

### Intraday research (round 8)

Run every intraday family through the IS grid, selection and one OOS run, then the cost breakdown and Sharpe check. It writes `reports/INTRADAY_REPORT.md`:

```bash
python main.py intraday
```

The first run downloads about 134 MB of OANDA 5-minute bars from Hugging Face into `data/cache/intraday/` and caches the converted grids. Later runs take about 20 seconds. Add `--refresh` to fetch the latest month again.

### Trend following and seasonality (round 9)

Run the trend, breakout and seasonal families, the in-sample leverage choice under a 40% drawdown cap, and the combination test. It writes `reports/ROUND9_REPORT.md`:

```bash
python main.py round9
```

### Configuration overrides

Any field in `config/settings.py` can be overridden with a JSON file passed via `--config`. For example, `my_live.json`:

```json
{
  "risk": {"risk_per_trade": 0.015, "daily_loss_limit": 0.02},
  "execution": {"broker": "zerodha", "expected_static_ip": "203.0.113.10", "order_tag": "MCXALGO1"}
}
```

## Data

* **Default source: synthetic MCX prices.** Prices are built as COMEX/NYMEX continuous futures from Yahoo (GC=F, SI=F, CL=F, NG=F) × USDINR=X, converted to MCX units (INR per gram, per kg, per barrel, per mmBtu).
  * Bullion includes the Indian import-duty schedule.
  * Yahoo's roll gaps are detected and ratio back-adjusted. The P&L engine also uses the unadjusted price, so roll gaps never count as profit or loss.
  * A 3%/yr carry drift approximates the INR–USD rate differential.
  * This is a proxy: real MCX prices, spreads and liquidity differ, especially in GOLDPETAL.
* **Your own MCX data.** Put one CSV per contract in `data/csv/<CONTRACT>.csv` with columns `date,open,high,low,close`. You can add an optional `raw_close` holding the unadjusted price if `close` is back-adjusted. Prices are in the exchange's quoted units. Then set `{"data": {"source": "csv"}}` in a `--config` file.
* **Intraday data (research only).** OANDA 5-minute mid prices for gold, silver, WTI and natural gas, from the Hugging Face datasets `bunqi/OANDA_*`. The datasets state no license, so use them for personal research only.
  * Bars are converted like the daily series: IST timestamps, MCX hours only, × the previous day's USD/INR close, × the bullion import duty.
  * Against real MCX gold futures (Aug–Nov 2026), returns correlate 0.82 at 5 minutes and 0.94 per session. Real MCX prices sat about 9% above the converted level.
* **Live mode** sends orders at broker LTP, but signals are still computed on the configured daily data source. Use real MCX daily bars (`source: csv`) before trading live.

## Risk controls (all enforced in code)

| Control | Setting | Where |
|---|---|---|
| Risk per trade | ≤ 2% of min(equity, 50k), measured at the stop including slippage and round-trip charges (growth: 15% of current equity) | `backtest/sizing.py` |
| Margin | ≤ 60% of capital (INR 30k); at least INR 20k MTM buffer (growth: 90% of equity, so little MTM buffer) | sizing, `execution/risk.py` |
| Concurrency | ≤ 2 lots in total and ≤ 2 positions (growth: lots limited by margin, ≤ 4 positions) | sizing |
| Hard stop | Every entry places an exchange SL order at entry ± stop_atr × ATR(20) | `execution/trader.py` |
| Expiry | Flat or rolled 2 business days before expiry. A contract within 5 business days of its forced exit is never opened | `backtest/expiry.py`, trader |
| Daily loss | A loss of 3% of capital on the day flattens all positions and blocks new orders for the rest of the day (growth: 25% of day-start equity) | `execution/risk.py`, trader |
| Drawdown | −15% from peak equity flattens everything and halts until `reset-kill-switch` (growth: −60%) | `execution/risk.py`, trader |
| Manual kill | A file named `KILL` next to the state file flattens and halts at the next poll, until `reset-kill-switch` | `execution/risk.py`, trader |
| Order rate | Token bucket, default 5/s, hard-capped at 9/s (< 10/s) | `execution/risk.py` |

## Broker adapters and SEBI retail-algo notes

* **paper** (default): fully working.
* **zerodha**: KiteConnect adapter with the real call shapes (`NRML` product, `MCX` exchange, instrument lookup, SL orders, order tags).
  * Credentials come from environment variables: `KITE_API_KEY`, `KITE_API_SECRET`, plus `KITE_REQUEST_TOKEN` for the daily login (or `KITE_ACCESS_TOKEN`).
  * Access tokens are kept in process memory only and never written to disk.
  * **It has not been run against a live account. Test it in a sandbox or with 1 lot first.**
* **dhan, upstox**: interface stubs that raise `NotImplementedError`, with mapping notes.

SEBI's retail algorithmic-trading framework, as implemented by brokers, expects the following. Confirm the current rules with your broker before going live.

* **Static IP.** API orders come from a static IP registered with the broker. Set `execution.expected_static_ip`.
* **Daily login.** OAuth login with 2FA/TOTP every day. Broker tokens typically expire around 06:00 IST. `execution/auth.py` calls a refresh hook before each session; Zerodha's needs a fresh `KITE_REQUEST_TOKEN`.
* **Order tagging.** Orders carry `execution.order_tag`.
* **Order rate.** Algos sending 10 or more orders per second need exchange registration. This system never exceeds 9/s.
* **Broker kill switch.** Know where your broker's kill switch is, in addition to this system's.

## MCX session handling

`execution/scheduler.py` runs on IST:

* The session opens at 09:00.
* It closes at 23:30 while the US is on daylight time and at 23:55 otherwise.
* Weekends and dates in `config/mcx_holidays.txt` are skipped. **Update that file each year** from the MCX circular.

Decisions are taken once per completed daily candle, at the first poll after the session open (plus `entry_delay_minutes`). Stops live at the exchange between polls.
