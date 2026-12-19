# Trishul: Meridian program

`trishul.py` is the balanced portfolio from the research (reports `reports/balanced_2006/`) as a single-file
Meridian program, format spec v1. It holds NSE delivery positions for weeks, so it is unlike the intraday option
algorithms the spec was written around. The differences are listed below.

## What it does each day

1. **09:05** (server start). The program loads its state and logs in to Angel. In live mode, before the open, it
   checks the ledger against the demat holdings.
2. It downloads the previous session's **NSE bhavcopy** (`nsearchives.nseindia.com`, the official end-of-day file)
   into `trishul_data/` and keeps 300 sessions. If NSE has not answered by 09:08, it builds that session from
   Angel daily candles for the 300 most traded symbols.
3. It decides on the previous close, exactly as the backtest:
   - month-end reset of the sleeves to 65/35;
   - for each tranche, the daily exits (75% trailing stop on closes, 100-day average, breadth < 50%), and a
     rebalance on its day (T1 on trading day 1, T2 on day 8, T3 on day 14);
   - the gold sleeve: GOLDBEES above its 200-day average, else LIQUIDBEES.
4. **09:15**. The orders go in at market, product DELIVERY: all sells first, then, once the sells are confirmed,
   the buys within each book's cash. Paper mode fills at the quoted open. Paper without Angel credentials fills
   the next morning at the bhavcopy open.
5. During the day it marks holdings every 30 s, writes the status every 3 s and reads `gk50k_control.json`. A
   stock trading 35% below its highest close is sold at once (safety net).
6. **15:25 SIGINT**. The program cancels unfilled orders, saves its state, writes the STOPPED status and exits 0.
   **It does not sell.** Holdings are kept overnight by the owner's decision.

## Before it trades real money

- [ ] Run `python trishul.py --selftest`: expect `SELFTEST: 63 passed, 0 failed`.
- [ ] On the VM, run `python trishul.py --fetch` once from the program's folder. It downloads about 430
      days, a few minutes. **Not tested here: this sandbox cannot reach nseindia.com.** If NSE refuses the VM
      (HTTP 403), the program says so in the Journal and makes no decisions.
- [ ] **DDPI (or POA) on the Angel account.** Without it, Angel rejects API sells of demat holdings (they need a
      CDSL TPIN each time).
- [ ] Check Angel's delivery brokerage. The program assumes min(Rs 20, 0.1%) per order (`BROKERAGE_RS`,
      `BROKERAGE_PCT`); if your plan is Rs 0, set `BROKERAGE_RS = 0`. This only changes the paper figures and
      the buy-size reserve: live equity comes from Angel.
- [ ] At least 3 full paper sessions on the desk. One session includes a rebalance day (trading day 1, 8 or 14)
      or a month start.
- [ ] `LIVE_CAPITAL_LIMIT` (Rs 50,000) caps what the books take from Angel's cash at the first live start. After
      that, the books grow with their own P&L only.
- [ ] Live trades only while no other algorithm is live (one Angel account).

## The spec's checklist, and where this program differs

| Spec item | Here |
|---|---|
| Single file < 512 KB, `__main__`, `--paper`/`--live`, `MERIDIAN_TRADING_MODE` | yes (about 106 KB) |
| No credentials; `Refusing to start: ... missing` + exit 2 in live | yes (tested) |
| Paper never places an order | yes: `Broker.place` raises in paper mode |
| Files beside the program, relative | yes: state per mode, status, trades, `trishul_data/`, token cache |
| **SIGINT: sell, record, exit 0 in 75 s** | **differs by design**: cancels unfilled orders, saves, STOPPED status, exit 0 (2.7 s in a real-signal test); it does not sell |
| **Flat before 15:25** | **differs by design**: holds overnight; `entry_window.force_close` is null |
| Restart with an open position | state re-read; live: holdings reconciled before the open; order ids re-checked |
| Status every 2–5 s, atomic, `ts`/`pid`/`equity` | every 3 s from a heartbeat thread (also during downloads). Live `equity` = Angel RMS `net` + the program's holdings at Angel LTP; `book_equity` = the program's own ledger |
| `position` null when flat | yes; otherwise a summary with a `holdings` list (book, symbol, qty, entry, LTP, highest close, stop) |
| Trades CSV, one row per close, `paper` in the paper name | one row per sell (partial sells too). `right` = EQ/ETF, `tsym` = symbol, `lots` = `qty` = shares, `entry_prem`/`exit_prem` = share prices; **`strike` = a unique trade number** so the desk's key (entry_ts, right, strike, mode) never merges two sells of one holding |
| `gk50k_control.json` via `control_state(` | yes. Halt = no new buys (sells and stops continue). Sell now = every holding sold, reason MANUAL; later rebalances buy again unless entries are halted |
| Guards as UPPER_CASE constants | see the list below |
| Journal forms | ENTER / EXIT / order placed / FILLED / REJECTED by Angel / ORDER FAILED / WARNING / ERROR / DAILY KILL / WEEKLY KILL / MAX DRAWDOWN / Refusing to start / END OF DAY, plus the startup settings block |
| Hard stop resting at the exchange | **not at the exchange**: checked by the program on LTP while it runs (09:15–15:25) |
| Backtest on real 1-minute data | **daily** bhavcopy (2006–2026): the strategy decides on daily closes and trades at the open, so minute data would not change its decisions (see the replay below) |

Guards (all block new **buys** only; sells are never blocked):

| Constant | Value | Over 2006–2026 in the replay |
|---|---|---|
| `MAX_ORDERS_DAY` | 40 | a month-start day needs about 15 |
| `DAILY_LOSS_LIMIT_PCT` | 6% of the book | 3 days |
| `WEEKLY_LOSS_LIMIT_PCT` | 10% | 0 weeks |
| `CONSEC_LOSS_HALT` | 6 sessions in a row with a realised loss → no buys next session | fired 11 times; cost nothing measurable (CAGR 18.96% with it, 18.88% without) |
| `MAX_DRAWDOWN_STOP` | 30% below peak book equity | never reached (worst −28.5%) |
| `MAX_SYMBOL_FRAC` | one stock ≤ 45% of the book across tranches | −0.2 point of CAGR |
| `HARD_STOP_FRAC` | intraday sell 35% below the highest close | not in the daily replay |
| `PRICE_SANITY` | skip an order if the quote is > 20% from the last close (split or bad data) | not in the daily replay |

## Replay: the program's own code on real data (`research/replay_trishul.py`)

The replay drives the program's pure functions session by session: decisions at each close, fills at the next
open with 0.1% slippage. Data: NSE bhavcopy 2006-02-01 to 2026-11-13, survivorship-free, Rs 50,000.

| Check | Program | Backtest | Agreement |
|---|---|---|---|
| A. three momentum tranches vs `mom2.sim` (backtest rules for names that stop trading) | 25.50% CAGR, −35.95% DD, Rs 56,06,733 | same | **identical every day** |
| A2. same, with the program's rule for names that stop trading | 25.26%, −35.95% | 25.50%, −35.95% | the backtest sells a vanished name at once (it peeks ahead); the program retries 6 sessions |
| B. gold book vs `sleeves.gold_sleeve` | 10.88%, −25.82%, Rs 4,27,612 | same | **identical every day** |
| C. program as deployed vs the report curve | **18.88%, −28.49%**, Rs 18.2 lakh | 21.66%, −25.45%, Rs 29.4 lakh | see below |
| C2. as C, with the gold sleeve's idle cash at 4.5% a year as the backtest assumed | 20.01%, −26.53% | 21.66%, −25.45% | |

What separates C from the report (each step adds to the previous one):

| Step | CAGR | Max DD |
|---|---|---|
| program, backtest's cost assumptions, 4.5% on idle gold-sleeve cash | 21.38% | −25.59% |
| + brokerage min(Rs 20, 0.1%) per order (the report assumed Rs 0) and a Rs 24 reserve per buy | 20.28% | −26.64% |
| + the 45% per-stock cap | 20.06% | −26.50% |
| + idle gold-sleeve cash in LIQUIDBEES at 0% (its yield comes as extra units, not in the bhavcopy prices) | 18.97% | −28.34% |

In live, LIQUIDBEES earns its yield, so expect between C and C2. If Angel delivery brokerage is Rs 0, add about one
point. By period, as deployed: 2006–2018 (never used in design) 12.2% / −28.5%; 2018–2026 (design period)
30.3% / −14.6%.

## Watching it live

- **Slippage.** Each live fill is compared with that session's official open (the price the backtest uses) and
  logged as `FILLED ... (+12 bps vs the open ...; average ... over N fills, backtest assumes 10)`; the status file
  carries the running figure under `slippage`. Each 0.1% (10 bps) above the assumed 10 costs about 1.4 points of
  return a year (`research/study_levers.py`). Paper fills are simulated, so this is measured in live only.
- **Refused sells.** If Angel refuses a sell, the Journal says so and suggests checking DDPI/POA or authorising
  the holding (eDIS) in the Angel app; the sell is retried at the next open for up to 6 sessions.
- **Tax.** `python -m research.tax_report trishul_trades.csv` sums gains by financial year, short-term and
  long-term, with ETF gains shown apart, as a starting point for the CA.
- **The 30% drawdown halt** (`MAX_DRAWDOWN_STOP`) never fired in the 2006–2026 replay (worst fall −26.5%), so 30%
  and 35% give identical results. Tighter halts would have stopped buying in 2008 and cost a lot: 25% → 16.7% a
  year, 20% → 14.4%, 15% → 7.0%, against 20.0% (`research/study_ops.py`).

## Trishul RB (paper variant)

`trishul_rb.py` is this program with two changes: a breadth reading below 50% sells a tranche's stocks only at
that tranche's rebalance (`REGIME_DAILY = False`), and the momentum sleeve has four tranches, rebalancing on
trading days 1, 6, 11 and 16 (`TRANCHE_OFFSETS = (0, 5, 10, 15)`). It is generated by
`python -m research.make_trishul_rb` (re-run after any change here) and runs as its own algorithm, with its own
state files, on paper beside the live Trishul. Its tranches match the backtest (`mom2.sim`, `regime_daily=False`,
the same four days) on every session of 2006–2026.

As deployed (program replay, parked gold cash at 4.5%):

| Account | Trishul | Trishul RB |
|---|---|---|
| Rs 50,000 | 20.0% a year, −26.5% worst fall | 23.2%, −25.2% |
| Rs 2 lakh | 21.2%, −25.5% | 24.0%, −24.8% |
| Rs 10 lakh | 21.6%, −25.1% | 24.5%, −24.4% |

At Rs 50,000: 2006–2018 17.3% vs 13.2%, 2018–2026 32.5% vs 30.8%. In the backtest, with the tranches moved to
three other sets of trading days, it stayed ahead in both halves every time (2006–2018 +3.2 to +4.5 points,
2018–2026 +0.1 to +1.9 at the same risk). It was picked from about 130 variants, so a run on paper comes first.
A live account cannot switch by editing `TRANCHE_OFFSETS`: the books are created at the first start.

## Other limits

- **Corporate actions.** Splits and bonuses are detected from NSE's own adjusted previous close, then from the
  price-ratio rules of the backtest. On a split, the ledger's quantity and highest close are converted. Bonus shares
  can reach the demat days after the ex-date: a sell never asks for more than Angel holds, and the rest is retried.
- **Renames** (ANGELBRKG → ANGELONE) are followed by ISIN: the history and the ledger move to the new symbol.
- **Dividends** are not modelled; in live they arrive as cash in the account.
- **Muhurat and special sessions** count as sessions if NSE publishes a bhavcopy for them, as in the backtest.
- **Tested offline only.** `research/smoke_trishul.py` runs the whole program (main loop, status, queue, fills,
  SIGINT, restarts each morning) on a simulated clock with a fake NSE and a fake Angel API, in three modes. NSE,
  Angel login, the scrip master and real order placement have not been exercised against the real services.
