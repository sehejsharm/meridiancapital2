# Multi-agent strategy search: 2026 lockbox result

**Goal set by the user:** Rs 50,000 capital, any market. Targets: **CAGR > 50%, max drawdown < 40%, profit factor > 1.2**.

**Verdict:** **no strategy met the goal on data it had not seen.** All six finalists and the pre-registered blend fell short in the 2026 lockbox (1 Jan – 30 Nov 2026). Only one of them was profitable by a useful amount.

## Protocol

- **Four independent search agents**, each with its own market:
  - Indian options at Rs 50k (`search_options50k`).
  - Crypto (`search_crypto`).
  - Global ETFs and leveraged ETFs (`search_global`).
  - Indian cash equities and ETFs (`search_india_cash`).
- **Data periods:**
  - Each agent picked its rules on design data.
  - The rules were then checked on 2023–2025 validation data.
  - No agent had 2026 data: their caches stop at 2025-12-31.
- **Finalists:**
  - Fixed before any 2026 data was downloaded.
  - Each was then run **once** on 2026 (`research_loop/lockbox_2026.py`).
  - Nothing was retuned afterwards.
- **Configurations tried:** about 3,980 across the four agents:
  - Options: 1,728
  - Crypto: 584
  - Global: 588
  - India cash: 1,080
  - Earlier F&O study and NIFTY hedged-strangle grids come on top of this.

  With that many tries, some configurations will look good on the 2023–25 data by luck alone. That is why the lockbox exists.

## Results

| Finalist | 2023–25 validation: CAGR / max DD / PF | 2026 lockbox: return / max DD / PF | Rs 50k at 30 Nov 2026 |
|---|---|---|---|
| G1 TQQQ, 30% volatility target (weekly) | 52.0% / −30.5% / 1.69 | **+13.6%** / −28.5% / 1.24 | Rs 56,821 |
| G2 UPRO above its 200-day average, else cash | 34.2% / −29.0% / 1.50 | −2.2% / −27.2% / 1.04 | Rs 48,905 |
| C1 ETH Donchian 55/20, 80% volatility target | 29.9% / −28.3% / 1.63 | −11.9% / −17.2% / 0.71 | Rs 44,073 |
| C2 crypto basket trend (50-day, BTC > 100-day) | 19.8% / −42.9% / 1.38 | −0.7% / −11.9% / 1.04 | Rs 49,642 |
| C3 crypto cross-sectional momentum, top 2 | 2.9% / −54.4% / 1.16 | −1.7% / −22.2% / 1.06 | Rs 49,130 |
| I1 India momentum, 5 stocks, breadth filter | 15.9% / −22.2% / 1.56 | +0.5% / −0.3% / n/m (6 trades) | Rs 50,239 |
| **BLEND (equal weight of G1, G2, C1, I1)** | 35.2% / −14.6% / 1.74 | **+1.5%** / −16.3% / 1.07 | **Rs 50,761** |

Notes on the table:

- **PF** is the profit factor on weekly P&L. For I1 it is on trades, and with only 6 trades that number is not meaningful (n/m).
- **Validation design check for G1:** over the full 2010–2022 design period, G1 made only about 28% a year. Its 52% in 2023–25 came from an unusually strong Nasdaq run.
- **What 2026 markets did** (to the end of November): QQQ +7.5%, TQQQ −3.9%, UPRO +8%, BTC −32%, ETH −44%, INR +3.6% against the USD. The crypto trend systems lost much less than holding crypto would have, but they still lost.
- **Flaw in I1:** in 2026 I1 sat mostly in cash. Its six trades were all liquid or cash ETFs (AONELIQUID, LIQUIDPLUS, HDFCLIQUID, CASHIETF, LIQUID1). Those funds should never have been in a stock-momentum universe; they also appear in its 2023–25 trades (14 of 79, with about zero P&L). This is a universe bug. It does not change the verdict.

## What this means

- **50% a year with a drawdown under 40%:** none of the ~4,000 configurations delivered this out of sample, in any market tested.
- **The closest candidate is G1, TQQQ with a 30% volatility target.** It is held through the Liberalised Remittance Scheme (LRS) in a US brokerage account.
- **A realistic expectation for G1** is the long-run figure: about 25–30% a year with drawdowns of around 30–35%. The 2023–25 result of 52% is not a realistic expectation.
- **Do not deploy anything here on the strength of its validation numbers.** The one strategy that cleared every bar in 2023–25 earned 13.6% in 2026.

## Files

- `results.json`: all metrics for each finalist, for design, validation and lockbox periods.
- `daily_returns.csv`: daily returns of each finalist.
- `blend_daily.csv`: daily returns of the blend.
- `india_trades_2026.csv`: I1's trades in 2026.
- Code: `research_loop/lockbox_2026.py`. It relies on `data/cm_bhavcopy.py --open-lockbox` to download 2026 cash-market data.
