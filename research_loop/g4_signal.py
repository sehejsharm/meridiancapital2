"""Weekly signal for G4 (reports/tqqq/g4_final.md). Run after Friday's US close (Saturday morning IST).

  breadth  z_b = 63-day z-score of log(IWM / SPY), clipped to +-3
  bonds    z_t = 126-day log return of TLT / (252-day daily std x sqrt(126)), clipped to +-3   (long-bond trend)
  dial     f   = clip(1 + 0.5 x (z_b + z_t) / 2, 0.5, 1.5)
  TQQQ     w   = min(1, 0.30 x f / 20-day annualised volatility of TQQQ)
  hedge    c   = 63-day correlation of SPY and IEF daily returns
           if c > 0 (stocks and bonds falling together): w = 0.8 x w
  rest     TLT if c < -0.3 (bonds are hedging stocks), else UUP (US dollar fund)

Optional crash guard (--trend-guard): hold no TQQQ while QQQ closes below its 200-day average, checked DAILY
(move that money to the hedge asset). Over 1990-2009 it halves the worst fall (-81% -> -46%) but costs about
13 points a year in 2010-2022 and deepens that period's worst fall (-25% -> -42%) through whipsaws.

    python -m research_loop.g4_signal --equity-usd 600 --current TQQQ=0.30,UUP=0.70
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd
import yfinance as yf

BAND = 0.03


def zscore(x: pd.Series, n: int) -> float:
    w = x.iloc[-n:]
    return float(np.clip((w.iloc[-1] - w.mean()) / w.std(), -3, 3))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--equity-usd", type=float, default=None)
    ap.add_argument("--current", default="", help="current weights, e.g. TQQQ=0.30,UUP=0.70")
    ap.add_argument("--trend-guard", action="store_true", help="apply the QQQ 200-day crash guard")
    ap.add_argument("--asof", default=None, help="use the last Friday on or before this date (YYYY-MM-DD)")
    a = ap.parse_args()
    cur = {k: float(v) for k, v in (x.split("=") for x in a.current.split(",") if x)}
    px = yf.download(["TQQQ", "IWM", "SPY", "TLT", "IEF", "UUP", "QQQ"], period="2y", auto_adjust=True,
                     progress=False)["Close"].ffill()
    if a.asof:
        px = px[:a.asof]
    fri = px.index[px.index.dayofweek == 4][-1]
    px = px[:fri]
    r = px.pct_change()
    z_b = zscore(np.log(px["IWM"] / px["SPY"]), 63)
    lr = np.log1p(r["TLT"].fillna(0.0))
    z_t = float(np.clip(lr.iloc[-126:].sum() / (lr.iloc[-252:].std() * np.sqrt(126)), -3, 3))
    f = float(np.clip(1 + 0.5 * (z_b + z_t) / 2, 0.5, 1.5))
    vol = float(r["TQQQ"].iloc[-20:].std() * np.sqrt(252))
    w = min(1.0, 0.30 * f / vol)
    c = float(r["SPY"].iloc[-63:].corr(r["IEF"].iloc[-63:]))
    if c > 0:
        w *= 0.8
    hedge = "TLT" if c < -0.3 else "UUP"
    guard = ""
    if a.trend_guard:
        sma = float(px["QQQ"].rolling(200).mean().iloc[-1])
        if px["QQQ"].iloc[-1] < sma:
            w, guard = 0.0, f" (crash guard ON: QQQ {px['QQQ'].iloc[-1]:.2f} < 200-day avg {sma:.2f}; re-check daily)"
        else:
            guard = f" (crash guard off: QQQ above its 200-day avg {sma:.2f}; re-check daily)"
    print(f"Friday close used: {fri.date()}")
    print(f"Breadth z {z_b:+.2f}, long-bond trend z {z_t:+.2f} -> dial {f:.2f} -> vol target {0.30 * f:.0%}")
    print(f"TQQQ 20-day volatility {vol:.0%}; SPY/IEF 63-day correlation {c:+.2f}"
          f"{' -> TQQQ cut to 80%' if c > 0 else ''}")
    target = {"TQQQ": w, hedge: 1 - w}
    print(f"TARGET: TQQQ {w:.1%}, {hedge} {1 - w:.1%}{guard}")
    for sym in sorted(set(target) | set(cur)):
        gap = target.get(sym, 0.0) - cur.get(sym, 0.0)
        if sym in cur or target.get(sym, 0) > 0:
            if abs(gap) <= BAND and not (target.get(sym, 0) == 0 and cur.get(sym, 0) > 0):
                print(f"  {sym}: now {cur.get(sym, 0):.1%} -> no trade")
            else:
                usd = f" (~${abs(gap) * a.equity_usd:,.0f})" if a.equity_usd else ""
                print(f"  {sym}: now {cur.get(sym, 0):.1%} -> {'BUY' if gap > 0 else 'SELL'} {abs(gap):.1%} of account{usd} at Monday's close")


if __name__ == "__main__":
    main()
