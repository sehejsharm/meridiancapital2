"""Unseen-history test: the frozen balanced portfolio (and its momentum sleeve alone) on 2006-2018.

    MERIDIAN_DATA=<root> python -m research.backtest_2006

Data: <root>/hf/equity/bhav.parquet = NSE daily bhavcopy from the Hugging Face dataset
``lavish5555/nse-intraday-parquet`` (raw_2005 ... raw_2024; survivorship-free: Satyam, Kingfisher, Jet
Airways, DHFL, Unitech and other delisted names are present) before 3 Jul 2017, then the round-8 master
extended to 13 Nov 2026 (forward_upstox.py). On the 2.8 million overlapping rows (Jul 2017 - Jul 2024) the
two sources agree exactly on open, close and volume.

Rules: exactly as frozen in rounds 16-17 (mom4.R16, three tranches on trading days 1/8/14, gold-trend
sleeve, 65/35 monthly mix, Rs 0 brokerage in the momentum engine as in report_balanced.py). Nothing is
re-tuned. Before GOLDBEES listed (Mar 2007) and until it has 150 days of history, the gold trend is "off":
the gold sleeve is in cash (4.5%/yr) and the momentum sleeve's risk-off money goes to LIQUIDBEES.

Limits: symbol renames start a new series (INFOSYSTCH -> INFY in 2011, ...), so a renamed stock is
ineligible for about a year after the rename; dividends are not credited; LIQUIDBEES earns 0 in the engine.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from research import mom2 as M
from research import mom5 as F
from research import report_balanced as RB

START, END = "2006-02-01", "2026-11-13"
MIXES = {"balanced 65/35": {"mom": 0.65, "gold": 0.35, "etf": 0.0, "cash": 0.0},
         "steady 30/35/35": {"mom": 0.30, "gold": 0.35, "etf": 0.0, "cash": 0.35},
         "momentum alone": {"mom": 1.0, "gold": 0.0, "etf": 0.0, "cash": 0.0}}
PERIODS = {"2006-01 to 2007-12 (no gold ETF yet)": ("2006-02-01", "2007-12-31"),
           "2008 crash year": ("2008-01-01", "2008-12-31"),
           "2008-01 to 2018-06 (unseen, all instruments)": ("2008-01-01", "2018-06-30"),
           "2006-02 to 2018-06 (all unseen)": (START, "2018-06-30"),
           "2018-07 to 2026-08 (design period)": ("2018-07-01", "2026-08-05"),
           "2006-02 to 2026-11 (everything)": (START, END)}


def main():
    RB.START, RB.END = START, END
    curves, trades = RB.build_curves(1.0)
    d = M.D()
    nb = d["syms"].index("NIFTYBEES")
    i0, i1 = np.searchsorted(d["dates"], curves.index[0]), np.searchsorted(d["dates"], curves.index[-1])
    nifty = pd.Series(d["C"][i0:i1 + 1, nb], index=d["dates"][i0:i1 + 1]).ffill().reindex(curves.index).ffill()
    eq = {name: F.mix(curves, w) for name, w in MIXES.items()}
    eq["NIFTYBEES buy and hold"] = nifty / nifty.iloc[0]
    rows = []
    for pname, (a, b) in PERIODS.items():
        for name, e in eq.items():
            s = e.loc[a:b]
            m = F.consistency(s / s.iloc[0])
            rows.append(dict(period=pname, strategy=name, cagr=m["cagr%"], maxdd=m["maxdd%"], calmar=m["calmar"],
                             sharpe=m["sharpe"], worst12m=m.get("worst12m%"), total=round(100 * (s.iloc[-1] / s.iloc[0] - 1), 1)))
    res = pd.DataFrame(rows)
    yr = pd.DataFrame({n: e.resample("YE").last() for n, e in eq.items()})
    yr = (pd.concat([pd.DataFrame({n: [e.iloc[0]] for n, e in eq.items()}, index=[eq["balanced 65/35"].index[0]]), yr])
          .pct_change().dropna() * 100).round(1)
    yr.index = yr.index.year
    gold_on = pd.Series(d["gold_up"][i0:i1 + 1], index=d["dates"][i0:i1 + 1]).resample("YE").mean().round(2)
    yr["gold trend on (share of days)"] = gold_on.values[:len(yr)]
    pd.set_option("display.width", 220)
    print(res.to_string(index=False))
    print(yr.to_string())
    tr = trades[trades.entry.notna()].copy()
    tr["y"] = pd.to_datetime(tr["exit"]).dt.year
    tr = tr[tr.y < 2018]
    p = tr.pnl_rs
    print(f"\nmomentum trades closed 2006-2017: {len(tr)}, PF {p[p > 0].sum() / -p[p < 0].sum():.2f}, win {100 * (p > 0).mean():.0f}%;"
          f" top 10 trades {p.sort_values(ascending=False).head(10).sum() / p.sum():.0%} of net")
    print(tr.groupby("symbol").pnl_rs.sum().sort_values().iloc[[0, 1, 2, -3, -2, -1]].round(0).to_string())
    out = os.path.join(M.E.D.DATA, "cache")
    os.makedirs(out, exist_ok=True)
    res.to_csv(f"{out}/backtest_2006.csv", index=False)
    yr.to_csv(f"{out}/backtest_2006_yearly.csv")
    pd.DataFrame(eq).to_csv(f"{out}/backtest_2006_equity.csv")


if __name__ == "__main__":
    main()
