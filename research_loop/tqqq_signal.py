"""Weekly signal for the TQQQ 30% volatility-target rule (reports/search/lockbox/TQQQ_RULES.md).

Run on Saturday (IST) after Friday's US close:
    python -m research_loop.tqqq_signal --equity-usd 540 --tqqq-pct 0.20

Prints the 20-day realised volatility, the target TQQQ weight, and whether to trade on Monday's close.
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from research_loop.lockbox_2026 import yahoo

TARGET_VOL, LOOKBACK, BAND = 0.30, 20, 0.05


def target_weight(adj: pd.Series) -> tuple[float, float, pd.Timestamp]:
    """Weight = min(1, 30% / annualised std of the last 20 daily returns), as of the last Friday close in `adj`."""
    fri = adj[adj.index.dayofweek == 4].index
    if len(fri) == 0:
        raise SystemExit("no Friday close in the data")
    d = fri[-1]
    r = adj[:d].pct_change().dropna().iloc[-LOOKBACK:]
    vol = float(r.std() * np.sqrt(252))              # sample std (ddof=1), as in the backtest
    return min(1.0, TARGET_VOL / vol), vol, d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--equity-usd", type=float, default=None, help="total account value in USD (TQQQ + BIL + cash)")
    ap.add_argument("--tqqq-pct", type=float, default=None, help="current TQQQ share of the account, 0..1")
    a = ap.parse_args()
    end = pd.Timestamp.today().normalize() + pd.Timedelta(days=1)
    px = yahoo("TQQQ", start=str((end - pd.Timedelta(days=90)).date()), end=str(end.date()))
    w, vol, d = target_weight(px.adj)
    print(f"Friday close used: {d.date()}  TQQQ close {px.close[d]:.2f}")
    print(f"20-day realised vol (annualised): {vol:.1%}")
    print(f"Target TQQQ weight: {w:.1%}   rest in BIL: {1 - w:.1%}")
    if a.tqqq_pct is not None:
        gap = w - a.tqqq_pct
        if abs(gap) <= BAND:
            print(f"Current {a.tqqq_pct:.1%} is within 5 points of target: NO TRADE this week.")
        else:
            act = "BUY" if gap > 0 else "SELL"
            msg = f"{act} TQQQ worth {abs(gap):.1%} of the account at Monday's close"
            if a.equity_usd:
                msg += f" (about ${abs(gap) * a.equity_usd:,.0f}, {abs(gap) * a.equity_usd / px.close[d]:.3f} shares at Friday's price)"
            print(msg + "; do the opposite in BIL.")


if __name__ == "__main__":
    main()
