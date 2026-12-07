"""Weekly signal for G2 Turbo (reports/tqqq/return_boost.md).

Rule: a quarter of the account each for TQQQ, TECL, SOXL and UPRO. For each one, after Friday's US close:
  target vol = 45% if its index (QQQ, XLK, SMH, SPY) closes above its 150-day average, else 30%;
  sleeve weight = 1/4 x min(1, target vol / 20-day annualised volatility of the 3x ETF).
The rest stays in cash (or BIL). Trade at Monday's close, only sleeves more than 3 points from target.

    python -m research_loop.turbo_signal --equity-usd 600 --current TQQQ=0.05,TECL=0.04,SOXL=0.06,UPRO=0.05
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd
import yfinance as yf

UND = {"TQQQ": "QQQ", "TECL": "XLK", "SOXL": "SMH", "UPRO": "SPY"}
UP, DOWN, SMA, LOOKBACK, BAND = 0.45, 0.30, 150, 20, 0.03


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--equity-usd", type=float, default=None)
    ap.add_argument("--current", default="", help="current weights, e.g. TQQQ=0.05,TECL=0.04,SOXL=0.06,UPRO=0.05")
    a = ap.parse_args()
    cur = {k: float(v) for k, v in (x.split("=") for x in a.current.split(",") if x)}
    px = yf.download(list(UND) + list(UND.values()), period="1y", auto_adjust=True, progress=False)["Close"].ffill()
    fri = px.index[px.index.dayofweek == 4][-1]
    px = px[:fri]
    print(f"Friday close used: {fri.date()}")
    total = 0.0
    for etf, idx in UND.items():
        trend = px[idx].iloc[-1] > px[idx].rolling(SMA).mean().iloc[-1]
        tv = UP if trend else DOWN
        vol = float(px[etf].pct_change().dropna().iloc[-LOOKBACK:].std() * np.sqrt(252))
        w = 0.25 * min(1.0, tv / vol)
        total += w
        line = (f"{etf}: {idx} {'above' if trend else 'below'} 150-day avg -> target {tv:.0%}; 20-day vol {vol:.0%}; "
                f"weight {w:.1%}")
        if etf in cur:
            gap = w - cur[etf]
            if abs(gap) <= BAND:
                line += f" | now {cur[etf]:.1%}: no trade"
            else:
                line += f" | now {cur[etf]:.1%}: {'BUY' if gap > 0 else 'SELL'} {abs(gap):.1%} of account"
                if a.equity_usd:
                    line += f" (~${abs(gap) * a.equity_usd:,.0f})"
        print(line)
    print(f"Total in 3x ETFs: {total:.1%}; cash/BIL: {1 - total:.1%}")


if __name__ == "__main__":
    main()
