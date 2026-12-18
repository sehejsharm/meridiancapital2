"""Full report for Akshaya Nidhi (the frozen balanced portfolio), Feb 2006 - Nov 2026 (one continuous run).

    MERIDIAN_DATA=<root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.report_2006

<root>/hf/equity/bhav.parquet: the joined 2005-2026 bhavcopy described in backtest_2006.py. Writes
reports/balanced_2006/ (index.html, equity.csv, monthly.csv, trades.csv, gold_switches.csv,
drawdowns.csv, metrics.csv).
"""
from __future__ import annotations

import os

from research import equity as E
from research import report_balanced as RB

START, END = "2006-02-01", "2026-11-13"
OUT = os.path.join(os.path.dirname(__file__), "..", "reports", "balanced_2006")
PERIODS = {
    "Unseen 2006-02 to 2018-06": ("2006-02-01", "2018-06-30"),
    "  of which 2008 crash year": ("2008-01-01", "2008-12-31"),
    "  of which 2015-16 drawdown (Feb 2015 to Jun 2017)": ("2015-02-01", "2017-06-30"),
    "Design period 2018-07 to 2026-08": ("2018-07-01", "2026-08-05"),
    "Forward 2026-08-06 to 2026-11-13": ("2026-08-06", END),
    "Full 2006-02 to 2026-11": (START, END),
}
BENCH = ["Unseen 2006-02 to 2018-06", "  of which 2008 crash year", "Design period 2018-07 to 2026-08",
         "Full 2006-02 to 2026-11"]

INTRO = ("65% momentum stocks (3 stocks per tranche, 3 tranches, gold-trend risk-off) and 35% gold-trend "
         "(GOLDBEES while above its 200-day average, otherwise a liquid fund), rebalanced back to 65/35 each month. "
         "Rs 50,000 from 1 February 2006 to <span class=\"enddate\"></span>, one continuous run, with the rules "
         "frozen as chosen on 2018-26. <b>Unseen</b> (2006 to mid-2018): no rule was ever designed on these years. "
         "<b>Design</b>: the rules and weights were picked on these years, so they flatter the strategy. "
         "<b>Fwd</b>: data after 5 August 2026.")
HOWTO = [
    "Data: NSE daily bhavcopy, Hugging Face lavish5555/nse-intraday-parquet before 3 Jul 2017 (identical to the "
    "later source on 2.8 million overlapping rows), the round-8 bhavcopy master to 5 Aug 2026, Upstox daily bars "
    "to 13 Nov 2026. Delisted stocks are included (Satyam, Kingfisher, Jet Airways, DHFL ...): no survivorship bias.",
    "Splits and bonuses adjusted only when the day's close confirms the factor (MERIDIAN_SPLIT_CONFIRM=1); renamed "
    "stocks start a new price series, so they cannot be picked for about a year after a rename.",
    "Universe: the 200 most traded stocks known on each day; ETFs and liquid funds excluded from the stock list.",
    "GOLDBEES listed in March 2007. Until its 200-day trend exists (late 2007), the gold sleeve holds cash at 4.5% a "
    "year and the momentum sleeve's risk-off money goes to LIQUIDBEES.",
    "Orders are decided on a day's close and filled at the next day's open with 0.1% slippage. Delivery charges are "
    "included; brokerage Rs 0 (zero-brokerage delivery). Money in the liquid fund earns nothing inside the momentum "
    "sleeve; dividends are not credited. Tax is not deducted: short-term gains at 20% would take several points of CAGR.",
    "The 65/35 mix is computed on the two sleeves' daily returns with a monthly reset and 0.15% cost on the amount moved.",
    "The design period (2018-26) was this strategy's best stretch. The unseen years are the fairer guide: about 15% a "
    "year with drawdowns near 25%, against 11% and -60% for NIFTYBEES.",
]


def main():
    assert E.SPLIT_CONFIRM, "run with MERIDIAN_SPLIT_CONFIRM=1"
    RB.START, RB.END = START, END
    RB.build(out=OUT, periods=PERIODS, marks={"test": "2018-07-02", "fwd": "2026-08-06"}, bench_periods=BENCH,
             extra=dict(intro=INTRO, howto=HOWTO, labels=["Unseen", "Design", "Fwd"],
                        shade_note="Log scale. Shaded: design and forward periods."))


if __name__ == "__main__":
    main()
