# Meridian: NSE swing-trading system for a Rs 50,000 account

The live strategy is **Shubh Labh** (शुभ लाभ), the ETF trend rotation listed as `E3` in the research.

A complete research → backtest → paper → live pipeline for NSE cash equity
(delivery only, no F&O), sized for Rs 50,000.

- 8 candidate strategies are tested with a fixed in-sample / out-of-sample
  protocol and the full Indian cost model.
- The selected strategy, **Shubh Labh** (E3 ETF trend rotation), passes every gate on both
  in-sample and out-of-sample data.
- The same decision code drives the backtester, the paper trader and the live
  broker adapters.

> **Read first.** E3 passes the PF > 1.30 gate with a wide margin (OOS PF 1.78,
> max DD 5.8%), but its *return* is low: about 3% CAGR at 1% risk per trade
> (about 6% if idle cash earns 5% in a liquid fund). NIFTYBEES buy-and-hold made
> 15.4% a year over the same OOS period, with a 16% drawdown. A backtest is not
> a forecast. See [EXECUTIVE_SUMMARY.md](EXECUTIVE_SUMMARY.md) for the risks.

## 1. Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
python -m data.downloader            # ~180 Yahoo .NS tickers + ^NSEI, 2009 → today, cached as parquet
```

```bash
python -m pytest -q                  # 20 tests: costs, engine, look-ahead, execution controls, paper == backtest
```

Optional: the NSE bhavcopy, used to cross-check Yahoo's prices (about 60 MB).

```bash
curl -L -o data/cache/bhavcopy_master.parquet https://huggingface.co/datasets/Abhishek9045/nse-bhavcopy-data/resolve/main/Master_EQ_Bhavcopy_Till_July.parquet
```

```bash
python -m data.bhavcopy              # Yahoo vs NSE close, per ETF
```

## 2. Backtesting and research

```bash
python -m research_loop.run_research          # all 8 strategies: IS grid → plateau pick → one OOS run (~25 s)
```

```bash
python -m research_loop.validate              # robustness suite for the winner (~30 s)
```

```bash
python -m backtest.run --strategy E3          # one strategy: IS / OOS / full table with gates
```

```bash
python -m backtest.run --strategy C --params '{"lookback": 126, "rebal_days": 10, "keep_rank": 10, "stop_atr": 3.0}'
```

```bash
python -m backtest.run --strategy E3 --risk 0.015 --start 2015-01-01 --end 2020-12-31 --trades reports/e3_trades.csv
```

The research and validation commands write these files:

- `reports/strategy_comparison.md`
- `reports/research_results.json`
- `reports/grid_*.csv`
- `reports/winner.json`
- `reports/validation_E3_etf_trend_rotation.{md,json}`
- `reports/trades_E3_etf_trend_rotation.csv`
- `reports/equity_E3_etf_trend_rotation.png`

The round-by-round diagnosis is in `reports/research_log.md`.

Strategy aliases: `A` breakout, `B` RSI(2) pullback, `C` stock momentum
rotation, `C2` volatility-adjusted momentum, `C3` daily-checked stock momentum,
`D` momentum pullback, `E` ETF dual momentum, `E3` ETF trend rotation (selected; also
`--strategy shubh-labh`).

## 3. Paper trading (default mode)

Run once per trading day after the close, once Yahoo has published the day's
bar (about 18:30 IST or later).

```bash
python -m execution.runner                    # refresh data → settle paper fills → kill switch → signals → AMO orders
```

```bash
python -m execution.runner --status           # cash, holdings, kill-switch state, last equity
```

```bash
python -m execution.runner --no-refresh       # use the cached data
```

```bash
python -m execution.runner --reset-kill-switch
```

What each run does:

- Orders are queued as after-market orders and fill at the next day's open,
  with slippage and full charges, exactly like the backtest.
- State lives in `execution/state/`, which is git-ignored:
  `paper_state.json`, `run_state_paper.json` and `audit_paper.jsonl`.
- If the feed has today's bar without a close, the runner uses the last complete
  bar and logs `latest_bar_incomplete`.
- A second run on the same day does nothing.

Example cron (IST, Monday–Friday):

```bash
45 18 * * 1-5 cd /path/to/meridiancapital2 && .venv/bin/python -m execution.runner >> execution/state/cron.log 2>&1
```

## 4. Live trading (Zerodha Kite Connect; Dhan and Upstox are stubs)

1. Copy the example config. Then set `"broker": "kite"`, `"static_ip"` to your
   server's whitelisted IP, and `"verify_static_ip": true`.

   ```bash
   cp config/live.example.json config/live.json
   ```

2. Install the broker library and export the secrets. Use environment variables
   only; `config/live.json` and `.env` are git-ignored.

   ```bash
   pip install kiteconnect
   ```

   ```bash
   export KITE_API_KEY=... KITE_API_SECRET=...
   ```

3. **Every morning:** log in with OAuth + TOTP 2FA. The token expires at 06:00 IST.

   ```bash
   python -m execution.runner --login --broker kite
   ```

4. **After the open (about 09:20 IST):** place GTT protective stops for
   yesterday's filled buys.

   ```bash
   python -m execution.runner --mode live --broker kite --phase morning
   ```

5. **After the close (about 18:45 IST):** generate signals and place AMO
   MARKET CNC orders.

   ```bash
   python -m execution.runner --mode live --broker kite
   ```

Live mode refuses to start in these cases:

- the public IP does not match `static_ip`;
- the token is missing or expired;
- the latest bar is incomplete. An order placed on a stale bar would fill a
  session late.

The live adapters were written against the published broker APIs but have
**not** been exercised against a real account from this repository. Run them
alongside paper mode, with the smallest possible size, first.

## 5. Risk and compliance controls

| Control | Where | Default |
|---|---|---|
| Risk per trade | `config/settings.py` `RiskModel` | 1% of equity: qty = min(1% × equity / stop distance, ⅓ of equity, cash) |
| Max concurrent positions | same | 3 |
| Hard stop on every trade | strategy `stop_dist`; live: GTT stop | entry − 4 × ATR(20). A gap below the stop fills at the open. |
| Daily loss kill switch | `execution/risk.py` | equity −3% in a day → no new entries next session |
| Drawdown kill switch | same | −15% from peak → all orders halted until `--reset-kill-switch` |
| Manual kill | create `execution/state/KILL` | blocks every order |
| Order rate limiter | `execution/rate_limiter.py` | 5 orders/s; the constructor rejects ≥ 10/s (SEBI retail-algo threshold); 20 orders/day |
| Pre-trade checks | `execution/risk.py` | in universe, qty > 0, value ≤ 1.05 × cap, no duplicate, daily cap |
| Bad-data guard | `execution/runner.py` | a > 20% one-day move blocks trading; incomplete latest bar handled |
| White-box audit trail | `execution/audit.py` | hash-chained JSONL: rules, signals, orders, fills, kill events; `verify()` detects edits |
| Daily OAuth / 2FA token | `execution/auth.py` | token file with chmod 600 and broker-specific IST expiry; secrets never written |
| Static IP | `execution/auth.py` `check_static_ip` | brokers whitelist the static IP that API orders come from (SEBI retail-algo framework, circular of 4 Feb 2025, rolled out through 2025–26) |
| Algo tag | `config/live.json` `algo_tag` | attached to every order |

## 6. Cost model (`backtest/costs.py`)

Every simulated fill pays:

- brokerage: Rs 0 on delivery (Rs 20 or 0.03% per order intraday);
- STT: 0.1% on buy and on sell (delivery);
- exchange transaction charges: 0.00297%;
- SEBI fee: Rs 10 per crore;
- stamp duty: 0.015% on buys;
- GST: 18% on brokerage, exchange and SEBI charges;
- DP charge: Rs 15.93 per scrip per sell day;
- slippage: **0.10% per side** against us (twice the brief's minimum).

A Rs 16,666 round trip costs Rs 53 in charges (0.32%) plus 0.20% slippage.
Results are also reported post-tax: STCG of 20% from FY25 and 15% before, with
losses carried forward.

## 7. Project structure

```
config/          settings.py (cost, risk, data dataclasses), live.example.json
data/            downloader.py (yfinance cache), universe.py (tickers, survivorship notes),
                 panel.py (cleaning, split/pow10 repair, NSE calendar, point-in-time liquidity universe),
                 bhavcopy.py (NSE bhavcopy loader and Yahoo cross-check)
backtest/        costs.py, indicators.py, engine.py (event-driven, next-open fills, intraday stops),
                 decisions.py (entry/exit/sizing shared with the live runner), metrics.py, validation.py,
                 run.py (single-strategy CLI)
strategies/      base.py, registry.py, and one file per strategy (A, B, C, C2, C3, D, E, E3)
research_loop/   run_research.py (grid + plateau selection + comparison), validate.py (robustness suite)
execution/       broker_base.py, paper_broker.py, adapters/{kite,dhan,upstox}.py, runner.py,
                 risk.py (kill switch, pre-trade), rate_limiter.py, audit.py, auth.py, models.py
tests/           costs, engine, no-look-ahead, execution controls, paper-vs-backtest replay
reports/         comparison table, grids, validation report, equity chart, research log
research/        earlier, separate research on index/stock options and intraday (not used by this system)
```

## 8. Data caveats

- **Prices:** Yahoo `.NS` prices are split-adjusted but not dividend-adjusted.
  This is conservative.
- **Cleaning:** Yahoo has scaling errors and missing days. `data/panel.py`
  repairs them, and the panel's QA dictionary records every fix.
- **ETF cross-check:** ETF prices match the NSE bhavcopy on 99.96–100% of days.
- **Survivorship:** the stock universe still has some survivorship bias, because
  Yahoo does not serve delisted companies. The ETF strategy is unaffected.
