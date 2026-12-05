# Audit of the Pre-open Fade backtest (retracted)

Date: 5 Dec 2026. Triggered by: broker confirms pre-open (09:00–09:08) entries are not allowed; profit factor 17.6 with a 3.8% drawdown judged unrealistic.

## Verdict

The strategy is **not tradable** and the reported metrics are **not realistic**. The arithmetic was correct; the assumptions were not.

## Checks

| # | Check | Result |
|---|---|---|
| 1 | Recompute PF, drawdown, win rate from the saved trade and equity files | PF 17.58, max DD −3.78%, 947 trades, 28 losers: the code computed what it assumed |
| 2 | Same signal, entry at the 09:16 open (first price tradable after seeing the auction), exit 09:16–09:30 VWAP, 0.306% round-trip cost | 1,187 trades, avg −0.28%, win 11%, **PF 0.08** |
| 3 | Same, exit at 15:15 | avg −0.26%, win 30%, **PF 0.45** |
| 4 | Where the "profit" sits | median move from auction print to 09:16 open: 0.31–0.98% by ETF; from 09:16 to 09:30: 0.05–0.14%. All of the edge is the jump from a price you cannot trade |
| 5 | Plausibility of the 09:15 print | 09:15 bar range 10–20× a normal minute; NIFTYBEES auction > 0.2% above the 09:16 price on 67% of days, below on 11%. In the most liquid Indian ETF this should be arbitraged away. Either a pre-open quirk reachable only inside the auction, or a vendor artifact. External verification (Yahoo) was blocked from this environment; the earlier 28-of-29 match could not be re-checked |

## Why the metrics looked so good

1. **Fills inside the auction.** A trade was recorded only when the auction print was already far from the previous close, and was then measured against the price a minute later. Entry condition and profit came from the same dislocated print, so 97% of trades won.
2. **Look-ahead in sizing.** The "concentrated" headline split capital using which orders the *final* auction price showed would fill. Without it, the 2026 return at 1× was 7%.
3. **Fitted after the holdout.** The volatility band that removed the gold losses was added after seeing them.
4. **Compounding a tiny, capped edge** at daily frequency produced three-digit CAGRs that capacity and fills would not allow.

## What is realistic on this data (entries from 09:15, all charges)

- Five conventional intraday families (opening-range breakout, intraday momentum, gap fade, VWAP reversion, NIFTYBEES lead-lag): **none reached PF 1.3 even on the design data at 0.03% slippage; all lost on the 2024–26 holdout** (reports/preopen_fade/conventional_scan.csv).
- E3 trend rotation (daily): PF 1.85, CAGR 3.6%, max DD 5.4%, about 20 trades a year.
- A positive edge of a few percent a year cannot be levered to 80–100% within intraday margin limits, and leverage multiplies negative intraday edges.

**Conclusion:** 80–100% a year with PF > 1.3 is not achievable on these five index ETFs with entries from 09:15.
