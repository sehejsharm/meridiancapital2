# Search agent B: US / global ETFs (incl. 3x leveraged), INR returns, Rs 50,000

Code: `research_loop/search_global.py`. Data: Yahoo daily adjusted closes, truncated at 2025-12-31 (2026 lockbox untouched).

**Protocol.**
- Design: 2010-03-12 to 2022-12-31.
- Validation: 2023 to 2025, top picks run once each.
- Fills: signal at close t, fill at close t+1.
- Costs: 0.15% per side.
- Returns: in INR via USDINR.
- Not modelled: LRS TCS, remittance fees, Indian tax.

**Search.** 588 configurations across five families:
- trend filters on TQQQ/UPRO/SOXL/TECL;
- dual momentum;
- volatility targeting;
- UPRO/TQQQ + TMF mixes;
- trend + TMF/UGL rotation.

## Result

**No configuration met the target on design.** None reached CAGR > 50% with drawdown better than -40% and PF > 1.2.
- **Best design CAGR overall:** 47.7%, with a -59% drawdown (SOXL with an SMH 150-day filter).
- **Configurations passing both the DD and PF gates:** 21 (4 trend, 17 vol-target). Their best design CAGR is 28%.

| Pick (best per family that passed design gates) | Design CAGR / DD / PF | Validation 2023-25 CAGR / DD / PF | Rs 50k at end of 2025 |
|---|---|---|---|
| TQQQ vol-target 30% (20d vol), weekly, rest BIL | 28.0% / -36.3% / 1.40 | 52.0% / -30.5% / 1.69 | Rs 1.74 lakh (whole shares Rs 1.73 lakh) |
| UPRO above its 200-day SMA, else BIL | 21.6% / -37.8% / 4.60 (trades) | 34.2% / -29.0% / 5.85 | Rs 1.20 lakh |

## Caveats
- The validation CAGR of 52% reflects an exceptional US tech bull market (QQQ +54% in 2023), not a 50% edge.
- The design period, which includes 2011, 2015-16, 2018, 2020 and 2022, says about 28%.
- 3x ETFs suffer volatility decay.
- The ETF choice (US tech) is hindsight-favoured.
