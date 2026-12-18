"""NSE cash equities (delivery), daily frameworks, Rs 50,000 account (round 8).

Data: NSE equity bhavcopy master (Hugging Face Abhishek9045/nse-bhavcopy-data),
every EQ symbol, Jul 2017 - Aug 2026, raw prices. Checked against an
independently adjusted NIFTY 500 set: the raw/adjusted ratio moves only on
corporate-action dates. Splits and bonuses are adjusted here when the close-to-
open ratio matches a standard factor within 3% (1/2, 1/3, 1/4, 1/5, 1/10, 2/3,
3/4, 4/5, 3/5); other gaps are left as real moves.

No survivorship bias: the tradable universe on each day is the top N symbols
by median traded value (close x volume) over the previous 60 sessions, using
only data up to that day; delisted and fallen stocks are included while they
qualified.

Execution: signals on day t's close; orders at day t+1's open (exits as stated
per rule), slippage 0.1% per fill; fixed Rs 15,000 per position, at most 3 at
a time (fits Rs 50,000). Charges per delivery trade: Rs 20 brokerage per order,
STT 0.1% each side, exchange 0.00297%, SEBI Rs 10/crore, stamp 0.015% on buys,
GST 18% on brokerage+exchange+SEBI, DP Rs 15.93 per sell.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from research import data as D

PATH = os.path.join(D.DATA, "hf", "equity", "bhav.parquet")
POS_RS = 15_000.0
MAX_POS = 3
SLIP = 0.001
FACTORS = np.array([1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10, 2 / 3, 3 / 4, 4 / 5, 3 / 5])
# Split detection from the open alone also fires on crash-day gap-down opens that recover by the close
# (13 Mar 2020, 7 Apr 2025) and on bad opening prints: ~2,300 false events in 2005-17 and ~440 in 2017-26.
# MERIDIAN_SPLIT_CONFIRM=1 requires the close to confirm the factor (within 15%). Off by default so that
# earlier rounds reproduce; see "Unseen history 2006-2018" in RESULTS.md.
SPLIT_CONFIRM = os.environ.get("MERIDIAN_SPLIT_CONFIRM", "0") == "1"


@dataclass
class Panel:
    dates: pd.DatetimeIndex
    syms: list
    O: np.ndarray
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray
    rank: np.ndarray        # liquidity rank (1 = most traded) known at each day's close; large if absent


@lru_cache(maxsize=1)
def panel() -> Panel:
    b = pd.read_parquet(PATH)
    b = b[(b.Close > 0) & (b.Open > 0)]
    f = {k: b.pivot_table(index="TradeDate", columns="Symbol", values=k, aggfunc="last") for k in ("Open", "High", "Low", "Close", "Volume")}
    dates, syms = f["Close"].index, list(f["Close"].columns)
    O, H, L, C, V = (f[k].reindex(index=dates, columns=syms).to_numpy(float) for k in ("Open", "High", "Low", "Close", "Volume"))
    # split / bonus adjustment (backward), from the close -> next open ratio
    adj = np.ones_like(C)
    prevC = np.vstack([np.full((1, C.shape[1]), np.nan), C[:-1]])
    ratio = O / prevC
    rclose = C / prevC
    for j in range(C.shape[1]):
        r = ratio[:, j]
        ev = np.where(np.isfinite(r) & (r < 0.85))[0]
        for t in ev:
            k = np.argmin(np.abs(FACTORS - r[t]))
            if abs(r[t] / FACTORS[k] - 1) < 0.03:
                if SPLIT_CONFIRM and not abs(rclose[t, j] / FACTORS[k] - 1) < 0.15:
                    continue        # a gap-down open that the close did not confirm: not a split
                adj[:t, j] *= FACTORS[k]
    O, H, L, C = O * adj, H * adj, L * adj, C * adj
    V = V / adj
    tv = pd.DataFrame(C * V).rolling(60, min_periods=40).median().to_numpy()
    rank = pd.DataFrame(tv).rank(axis=1, ascending=False).to_numpy()
    rank = np.where(np.isfinite(rank), rank, 1e9)
    return Panel(dates, syms, O, H, L, C, V, rank)


def charges(buy_px, sell_px, qty):
    def side(px, sell):
        turn = px * qty
        exch, sebi = turn * 0.0000297, turn * 1e-6
        tax = turn * 0.001 + (0.0 if sell else turn * 0.00015)
        return 20.0 + exch + sebi + tax + 0.18 * (20.0 + exch + sebi) + (15.93 if sell else 0.0)
    return side(buy_px, False) + side(sell_px, True)


def trade_pnl(buy_px, sell_px):
    e = buy_px * (1 + SLIP)
    x = sell_px * (1 - SLIP)
    qty = POS_RS / e
    return (x - e) * qty - charges(e, x, qty)


def sma(a, n):
    return pd.DataFrame(a).rolling(n, min_periods=n).mean().to_numpy()


def rsi(a, n):
    d = np.diff(a, axis=0, prepend=np.nan)
    up = pd.DataFrame(np.clip(d, 0, None)).ewm(alpha=1 / n, adjust=False).mean().to_numpy()
    dn = pd.DataFrame(np.clip(-d, 0, None)).ewm(alpha=1 / n, adjust=False).mean().to_numpy()
    return 100 - 100 / (1 + up / np.maximum(dn, 1e-12))


def simulate(p: Panel, entry_mask: np.ndarray, score: np.ndarray, exit_fn, max_hold: int, start, end,
             entry_at="open", max_pos=MAX_POS):
    """Event loop: entry_mask[t, j] -> buy j at t+1 (open, or close if entry_at == 'close' of t+1 for
    same-day rules); exit_fn(t, j, entry_t) -> 'open'/'close'/None evaluated at day t.
    Candidates ranked by score (lower = better). Returns list of trades."""
    dates = p.dates
    t0 = np.searchsorted(dates, pd.Timestamp(start)); t1 = np.searchsorted(dates, pd.Timestamp(end), side="right")
    open_pos = {}   # j -> (entry_t, buy_px)
    trades = []
    for t in range(max(t0, 200), min(t1, len(dates) - 1)):
        # exits decided on day t
        for j in list(open_pos):
            et, bp = open_pos[j]
            how = exit_fn(t, j, et)
            if how is None and t - et >= max_hold:
                how = "close"
            if how is not None:
                px = p.C[t, j] if how == "close" else p.O[t + 1, j]
                if not np.isfinite(px):
                    px = p.C[t, j] if np.isfinite(p.C[t, j]) else bp
                trades.append((dates[et], dates[t], p.syms[j], bp, px, trade_pnl(bp, px)))
                del open_pos[j]
        # entries for t+1
        free = max_pos - len(open_pos)
        if free <= 0:
            continue
        cand = np.where(entry_mask[t] & np.isfinite(p.O[t + 1]))[0]
        cand = [j for j in cand if j not in open_pos]
        if not cand:
            continue
        cand = sorted(cand, key=lambda j: score[t, j])[:free]
        for j in cand:
            bp = p.O[t + 1, j]
            open_pos[j] = (t + 1, bp)
    return trades


def stats(trades):
    if not trades:
        return {"n": 0}
    x = np.array([tr[5] for tr in trades])
    w, l = x[x > 0].sum(), -x[x < 0].sum()
    srt = np.sort(x)[::-1]
    w3 = srt[3:]
    eq = np.cumsum(x)
    return {"n": len(x), "pf": round(w / l, 3) if l > 0 else np.inf, "win%": round(100 * (x > 0).mean(), 1),
            "net": round(x.sum()), "avg": round(x.mean(), 1), "dd": round((eq - np.maximum.accumulate(eq)).min()),
            "pf_ex3": round(w3[w3 > 0].sum() / -w3[w3 < 0].sum(), 3) if (w3 < 0).any() else np.inf}
