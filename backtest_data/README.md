# Backtest data

All the market data used in the backtests so far, kept for future testing. Everything is Parquet; `load.py` reads it into pandas.

```python
from backtest_data.load import fo, cash, etf_1min, us_etf, crypto, nse_index
```

| Dataset | Path | Rows | Dates | Contents |
|---|---|---|---|---|
| NSE F&O daily bhavcopy | `nse_fo_daily/fo_YYYY.parquet` (one file per year) | 8.05 M | 2019-01-01 – 2026-11-30 | NIFTY and BANKNIFTY index options (every strike and expiry); index futures; stock futures (357 symbols, survivorship-free) |
| NSE cash-market daily bhavcopy | `nse_cash_daily/cm_YYYY.parquet` (one file per year) | 4.35 M | 2018-01-01 – 2026-11-30 | All EQ and BE series: 3,923 symbols over 2,198 sessions, delisted names included |
| NSE ETF 1-minute bars | `nse_etf_1min_2022_2026.parquet` | 2.25 M | 2022-01-03 09:15 – 2026-11-13 15:29 IST | NIFTYBEES, BANKBEES, JUNIORBEES, GOLDBEES, MON100 |
| NSE indices daily | `nse_index_daily.parquet` | 6,583 | 2018-01-01 – 2026-12-04 | NIFTY, BANKNIFTY, INDIAVIX |
| US ETFs daily | `us_etf_daily.parquet` | 69,745 | 2009-01-02 – 2026-11-30 | QQQ, SPY, SMH, TQQQ, UPRO, SOXL, TECL, TLT, TMF, GLD, UGL, BIL, plus USDINR; IEF and SHY only up to 2025-12-31 |
| Crypto daily (USD) | `crypto_daily.parquet` | 48,021 | 2017-01-01 – 2026-12-01 | BTC, ETH, BNB, XRP, ADA, LTC, BCH, BSV, EOS, TRX, XLM, XMR; DOGE, LINK and SOL only up to 2025-12-31 |

## Columns

- **F&O** (`fo_*.parquet`)
  - Columns: `date, instr, symbol, expiry, strike, opt, open, high, low, close, settle, contracts, oi, underlying, lot`.
  - `instr` is `OPTIDX`, `FUTIDX` or `FUTSTK`.
  - `opt` is `CE`, `PE`, or `XX` for futures; futures have `strike` 0.
  - `underlying` is the spot close and `lot` is the lot size on that date.
- **Cash market** (`cm_*.parquet`): `date, symbol, series, open, high, low, close, prevclose, volume, value`.
- **ETF 1-minute:** `timestamp` (tz-aware, Asia/Kolkata), `symbol, open, high, low, close, volume`.
- **US ETFs:** `date, symbol, close, adj`. `adj` is adjusted for dividends and splits, so use it for returns.
- **Crypto:** `date, symbol, open, high, low, close, volume`.
- **Indices:** `date, symbol, open, high, low, close`.

## Things to know before backtesting

- **Unadjusted NSE prices.** Cash-market and F&O prices are not adjusted for splits, bonuses or demergers. These show up as one-day moves of −40% to −90%.
  - Filter them out before computing returns.
  - Earlier work zeroed every one-day move below −38%, except YESBANK on 2020-03-06, which was a real collapse.
- **The cash-market file also includes ETFs and liquid funds** (LIQUIDBEES, CASHIETF and similar). Exclude them from any stock universe.
- **Fills.** The NSE closing price is the volume-weighted average of the last 30 minutes. Assume you trade at the next session's close, never the close that produced the signal.
  - The broker does not allow pre-open orders, so do not book fills at the open auction.
- **Lot sizes and expiries changed over time.**
  - Read `lot` from the row's own date.
  - BANKNIFTY weekly expiries ended in November 2024, when SEBI allowed only one weekly expiry per exchange.
- **Costs used so far:**
  - F&O: Rs 20 per order, STT that changes by date (0.05%, then 0.0625%, then 0.1% on option sales; 0.125% on exercise), exchange, SEBI and stamp charges, 18% GST.
  - F&O slippage: the larger of Rs 0.25 or 1% for NIFTY options, and of Rs 0.5 or 1.5% for BANKNIFTY options.
  - US ETFs: 0.15% per side.
- **Sources:**
  - NSE archives: F&O and cash-market bhavcopies.
  - Yahoo Finance: indices, US ETFs and crypto.
  - Uploaded by you: the 1-minute ETF file.
- **Untested period.** December 2026 onward has not been used in any backtest so far, so it is still a clean test period.

## Where the old work is

The strategies, reports and research code that used this data were deleted from the branch on 11 Dec 2026. They are still in git history. The last commits before the cleanup are `e008e45` and `139f6a7`. `139f6a7` holds the later TQQQ G2–G4 research from another session. To see them:

```bash
git log --oneline -1 e008e45
```

```bash
git log --oneline -1 139f6a7
```

To restore any file from it:

```bash
git checkout 139f6a7 -- <path>
```
