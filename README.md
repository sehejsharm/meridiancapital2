# MCX micro/mini algorithmic trading system (INR 50,000)

This is a research, backtest and execution stack for MCX micro and mini commodity futures: GOLDPETAL, GOLDGUINEA, SILVERMIC, CRUDEOILM and NATGASMINI. It has no full-size contracts and no option selling.

> **Status: research complete, no strategy passed every validation gate.** The recommended candidate is `K_dip_swing_long(n_low=10, n_exit=5, stop_atr=2.0)`. It has OOS PF 1.92 and max DD 4.4%, but only 54 OOS trades against the required 60. Run it in **paper mode only** until forward trades complete the sample.
>
> See `EXECUTIVE_SUMMARY.md` (one page), `RESEARCH_LOG.md` (every round and disclosure) and `reports/RESEARCH_REPORT.md` (full tables). Nothing here is investment advice.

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
               roll-gap stripping), loader.py (Yahoo or your own CSVs)
backtest/      engine.py (event-driven daily engine: next-open fills, intraday stops, expiry roll, MTM),
               costs.py (MCX charges + slippage), sizing.py (risk/margin/lot caps), expiry.py (calendar),
               metrics.py, research.py (IS grid, selection, gates), suite.py (full research run)
strategies/    A-M rule families (each has 4 or fewer tunable parameters), indicators.py, registry in __init__.py
execution/     broker.py (abstract interface), paper.py (paper broker), adapters/ (zerodha, dhan, upstox),
               trader.py (live/paper loop), scheduler.py (MCX session), risk.py (rate limiter, kill switch),
               auth.py (daily token refresh hook), rule_log.py (white-box JSONL decision log)
tests/         pytest suite: costs, sizing, calendar, session hours, engine fills, no-lookahead, data
               cleaning, kill switch, rate limiter, scripted paper entry -> stop-out
reports/       research output (RESEARCH_REPORT.md, research_results.json, research_run.txt)
state/, logs/  runtime state and decision logs (git-ignored)
main.py        command-line entry point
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
* **Live mode** sends orders at broker LTP, but signals are still computed on the configured daily data source. Use real MCX daily bars (`source: csv`) before trading live.

## Risk controls (all enforced in code)

| Control | Setting | Where |
|---|---|---|
| Risk per trade | ≤ 2% of min(equity, 50k), measured at the stop including slippage and round-trip charges | `backtest/sizing.py` |
| Margin | ≤ 60% of capital (INR 30k); at least INR 20k MTM buffer | sizing, `execution/risk.py` |
| Concurrency | ≤ 2 lots in total and ≤ 2 positions | sizing |
| Hard stop | Every entry places an exchange SL order at entry ± stop_atr × ATR(20) | `execution/trader.py` |
| Expiry | Flat or rolled 2 business days before expiry. A contract within 5 business days of its forced exit is never opened | `backtest/expiry.py`, trader |
| Daily loss | A loss of 3% of capital on the day flattens all positions and blocks new orders for the rest of the day | `execution/risk.py`, trader |
| Drawdown | −15% from peak equity flattens everything and halts until `reset-kill-switch` | `execution/risk.py`, trader |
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
