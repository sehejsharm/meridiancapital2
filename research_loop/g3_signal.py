"""Weekly signal for G3 (reports/tqqq/g3_synthesis.md): G1 + breadth scaler + idle money in UUP.

Rule, after Friday's US close:
  z      = 63-day z-score of log(IWM / SPY), clipped to +-3       (small caps vs large caps: market breadth)
  f      = clip(1 + 0.5 * z, 0.5, 1.5)                            (healthy breadth -> more risk, weak -> less)
  target = 30% x f                                                (volatility target, between 15% and 45%)
  TQQQ   = min(1, target / 20-day annualised volatility of TQQQ)
  UUP    = 1 - TQQQ                                               (US dollar index fund instead of cash)
Trade at Monday's close, only if TQQQ is more than 3 points away from target.

    python -m research_loop.g3_signal --equity-usd 600 --tqqq-pct 0.20
"""
from __future__ import annotations

import argparse

import numpy as np
import yfinance as yf

K, N, BASE, LOOKBACK, BAND = 0.5, 63, 0.30, 20, 0.03


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--equity-usd", type=float, default=None)
    ap.add_argument("--tqqq-pct", type=float, default=None, help="current TQQQ share of the account, 0..1")
    a = ap.parse_args()
    px = yf.download(["TQQQ", "IWM", "SPY", "UUP"], period="1y", auto_adjust=True, progress=False)["Close"].ffill()
    fri = px.index[px.index.dayofweek == 4][-1]
    px = px[:fri]
    x = np.log(px["IWM"] / px["SPY"])
    z = float(np.clip((x.iloc[-1] - x.iloc[-N:].mean()) / x.iloc[-N:].std(), -3, 3))
    f = float(np.clip(1 + K * z, 0.5, 1.5))
    vol = float(px["TQQQ"].pct_change().dropna().iloc[-LOOKBACK:].std() * np.sqrt(252))
    w = min(1.0, BASE * f / vol)
    print(f"Friday close used: {fri.date()}")
    print(f"Breadth z-score (IWM vs SPY, 63d): {z:+.2f} -> risk dial {f:.2f} -> volatility target {BASE * f:.0%}")
    print(f"TQQQ 20-day volatility: {vol:.0%}")
    print(f"Target: TQQQ {w:.1%}, UUP {1 - w:.1%}")
    if a.tqqq_pct is not None:
        gap = w - a.tqqq_pct
        if abs(gap) <= BAND:
            print(f"Current TQQQ {a.tqqq_pct:.1%} is within 3 points: NO TRADE this week.")
        else:
            msg = f"{'BUY' if gap > 0 else 'SELL'} TQQQ worth {abs(gap):.1%} of the account at Monday's close"
            if a.equity_usd:
                msg += f" (~${abs(gap) * a.equity_usd:,.0f})"
            print(msg + "; do the opposite in UUP.")


if __name__ == "__main__":
    main()
