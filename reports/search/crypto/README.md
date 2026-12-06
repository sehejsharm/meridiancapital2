# Search agent A: crypto (spot, Rs 50,000, no leverage)

- Data: Yahoo daily closes, truncated at 2025-12-31 (2026 lockbox untouched).
- Universe: the 12 coins that were top-10 by market cap on 1 Jan 2019 (BTC, ETH, XRP, BCH, EOS, XLM, LTC, TRX, ADA, BSV, BNB, XMR). Later winners such as SOL and DOGE are excluded, so the list isn't picked with hindsight.
- Fills: signal at close t, executed at close t+1.
- Costs: 0.35% per side. Not modelled: 30% tax on gains and 1% TDS.
- Search: 584 configurations scored on design 2019–22 (trend, Donchian, time-series momentum, basket trend, cross-sectional momentum, volatility targeting, BTC regime filter).
  - 41 passed DD better than −40% and PF above 1.2.
  - 22 of those also made more than 50% a year.
- Validation: the best design setting from each of 3 different families was run once on 2023–25.

| Pick | Design CAGR / DD / PF (weekly) | Validation CAGR / DD / PF (weekly) |
|---|---|---|
| Cross-sectional momentum: 14-day lookback, top 2, rebalance every 14 days, BTC above 100-day SMA, 60% vol target, own momentum above 0 | 107% / −39% / 2.49 | 3% / −54% / 1.16 |
| Basket trend: each coin held while above its 50-day SMA (1/N), BTC above 100-day SMA | 76% / −40% / 2.02 | 20% / −43% / 1.38 |
| ETH Donchian 55/20, 80% vol target | 75% / −39% / 2.28 | 30% / −28% / 1.63 |
| BTC buy-and-hold (reference) | 45% / −77% | 74% / −32% |

**Verdict:** no configuration meets more than 50% CAGR, DD better than −40% and PF above 1.2 on both periods. The design-period winners came from the 2020–21 bull run.

See `results.json`, `design_grid.csv` and `daily_*.csv`.
