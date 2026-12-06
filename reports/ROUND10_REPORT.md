# Round 10: combination search across every daily family

Target: out-of-sample CAGR >= 75%, PF > 1.30, max DD <= 40%. In-sample 2010-01-04 -> 2020-02-28; out-of-sample 2020-03-02 -> 2026-12-04. INR 50,000 start, compounding, all MCX charges and 0.05%/side slippage.

5,488 portfolios (1-3 of 32 components: 16 families x all-commodity or bullion-only) were scored on in-sample returns only.

## Pick: D_rsi_pullback_long[bullion] + F_bollinger_dip_long_v2[bullion]

In-sample at research sizing (10% risk, 60% margin): Sharpe 0.91, CAGR 13.4%, max DD 24%, PF 2.47, 178 trades.

Leverage chosen in-sample: 20% risk per trade, 60% margin cap.

| Segment | CAGR | Max DD | PF | Trades | Sharpe |
|---|---:|---:|---:|---:|---:|
| IS | 27.4% | 37% | 2.52 | 180 | 0.98 |
| OOS | 6.7% | 38% | 1.18 | 144 | 0.37 |

Target met out of sample: **no**.

## Information only: the 10 best in-sample portfolios, out of sample at research sizing

| Portfolio | IS Sharpe | IS CAGR | IS DD | OOS CAGR | OOS DD | OOS PF | OOS Sharpe |
|---|---:|---:|---:|---:|---:|---:|---:|
| D[bullion] + F[bullion] | 0.91 | 13.4% | 24% | 5.2% | 18% | 1.40 | 0.42 |
| D[bullion] + E[bullion] | 0.91 | 12.9% | 20% | 6.0% | 19% | 1.44 | 0.47 |
| D[bullion] + F[bullion] + G[all] | 0.91 | 13.9% | 22% | 5.5% | 22% | 1.27 | 0.50 |
| D[bullion] + E[bullion] + G[all] | 0.90 | 13.7% | 23% | 6.1% | 18% | 1.29 | 0.53 |
| D[bullion] + E[bullion] + F[bullion] | 0.90 | 13.5% | 23% | 5.8% | 17% | 1.41 | 0.45 |
| D[bullion] + E[bullion] + J[bullion] | 0.90 | 12.8% | 23% | 7.5% | 18% | 1.55 | 0.58 |
| D[bullion] + F[bullion] + J[bullion] | 0.89 | 13.1% | 25% | 7.0% | 17% | 1.53 | 0.55 |
| D[bullion] + E[bullion] + L[bullion] | 0.88 | 12.1% | 21% | 7.0% | 18% | 1.56 | 0.56 |
| E[bullion] + F[bullion] + G[all] | 0.88 | 14.4% | 24% | 6.1% | 24% | 1.27 | 0.51 |
| D[bullion] + F[bullion] + L[bullion] | 0.88 | 12.4% | 24% | 6.5% | 16% | 1.54 | 0.53 |
