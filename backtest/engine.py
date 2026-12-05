"""Event-driven daily portfolio backtester with strict no-look-ahead execution.

Timeline of one trading day t
-----------------------------
open   1. pending exits (decided at close t-1) sell at Open[t]
       2. pending entries (decided at close t-1) buy at Open[t]; the stop is
          set at fill - stop_dist (stop_dist was fixed at the signal close)
intra  3. hard stop: if Low[t] <= stop, sell at min(Open[t], stop) (a gap
          through the stop fills at the open, not at the stop); profit target:
          if High[t] >= target, sell at max(Open[t], target).  When both are
          touched the same day the stop is assumed first (conservative).
close  4. trailing stop ratchets up from closes known at t (never down)
       5. equity marked to market at Close[t]
       6. exit rules read at Close[t] -> exit at Open[t+1]
       7. entry signals read at Close[t]; candidates ranked by score; size
          from equity at Close[t] -> buy at Open[t+1]

Slippage is applied against us on every fill; Indian delivery charges
(backtest.costs) are deducted on every leg.  Position size is the smallest of
(risk_per_trade x equity / stop_dist), (max_alloc x equity / price) and the
cash available, in whole shares.  At most ``max_positions`` are held.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from backtest import costs as K
from backtest import decisions as D
from config.settings import DEFAULT, Settings
from data.panel import Panel


@dataclass
class Signals:
    """What a strategy hands to the engine (all arrays T x N, read at the close)."""

    entry: np.ndarray                         # bool: open a position at the next open
    score: np.ndarray                         # rank when more candidates than free slots (higher first)
    stop_dist: np.ndarray                     # initial stop distance in price units (> 0)
    exit: np.ndarray | None = None            # bool: close the position at the next open
    trail_dist: np.ndarray | None = None      # chandelier: stop >= highest close since entry - trail_dist
    target_r: float | None = None             # profit target at entry + target_r x stop_dist
    max_hold: int | None = None               # time stop in bars
    rebalance: np.ndarray | None = None       # (T,) bool: rotation day
    keep: np.ndarray | None = None            # (T x N) bool: names allowed to stay on a rotation day
    risk_per_trade: float | None = None       # override settings.risk.risk_per_trade


@dataclass
class Position:
    j: int
    qty: int
    entry_t: int
    entry_px: float
    stop: float
    stop_dist: float
    target: float | None
    high_close: float
    buy_charges: float


@dataclass
class Result:
    trades: pd.DataFrame
    equity: pd.Series
    cash: pd.Series
    start: pd.Timestamp
    end: pd.Timestamp
    capital: float
    meta: dict = field(default_factory=dict)


def run(panel: Panel, sig: Signals, start=None, end=None, settings: Settings | None = None,
        slippage: float | None = None) -> Result:
    s = settings or DEFAULT
    cm, rk = s.costs, s.risk
    slip = cm.slippage_pct if slippage is None else slippage
    risk_pt = sig.risk_per_trade if sig.risk_per_trade is not None else rk.risk_per_trade
    O, H, L, C = panel.O, panel.H, panel.L, panel.C
    T, N = C.shape
    t0, t1 = panel.slice_dates(start or panel.dates[0], end)
    t1 = min(t1, T)

    cash = rk.capital
    pos: dict[int, Position] = {}
    pend_exit: dict[int, str] = {}
    pend_entry: list[tuple[int, int, float]] = []   # (j, qty, stop_dist)
    trades: list[tuple] = []
    eq = np.full(t1 - t0, np.nan)
    cash_hist = np.full(t1 - t0, np.nan)
    last_close = np.full(N, np.nan)

    def close_pos(j: int, t: int, ref_px: float, reason: str) -> None:
        nonlocal cash
        p = pos.pop(j)
        px = ref_px * (1 - slip)
        sell_ch = K.leg_charges(px, p.qty, "SELL", "CNC", cm).total
        cash += px * p.qty - sell_ch
        gross = (px - p.entry_px) * p.qty
        net = gross - p.buy_charges - sell_ch
        trades.append((panel.syms[j], panel.dates[p.entry_t], panel.dates[t], p.qty, p.entry_px, px, gross,
                       p.buy_charges + sell_ch, net, net / (p.qty * p.stop_dist), reason, t - p.entry_t))

    for t in range(t0, t1):
        # ---- open: exits, then entries -------------------------------------------------
        for j, reason in list(pend_exit.items()):
            if j in pos and np.isfinite(O[t, j]):
                close_pos(j, t, O[t, j], reason)
                pend_exit.pop(j)
            elif j not in pos:
                pend_exit.pop(j)
        for j, qty, sd in pend_entry:
            if j in pos or not np.isfinite(O[t, j]) or len(pos) >= rk.max_positions:
                continue
            px = O[t, j] * (1 + slip)
            ch = K.leg_charges(px, qty, "BUY", "CNC", cm).total
            while qty > 0 and qty * px + ch > cash:
                qty -= 1
                ch = K.leg_charges(px, qty, "BUY", "CNC", cm).total
            if qty < 1:
                continue
            cash -= qty * px + ch
            tgt = px + sig.target_r * sd if sig.target_r else None
            pos[j] = Position(j, qty, t, px, px - sd, sd, tgt, max(px, C[t, j] if np.isfinite(C[t, j]) else px), ch)
        pend_entry = []

        # ---- intraday: hard stop / target ----------------------------------------------
        for j in list(pos):
            if not np.isfinite(L[t, j]):
                continue
            p = pos[j]
            if L[t, j] <= p.stop:
                ref = min(O[t, j], p.stop) if t > p.entry_t else min(max(O[t, j], p.stop), p.stop)
                close_pos(j, t, ref, "stop")
                pend_exit.pop(j, None)
            elif p.target is not None and H[t, j] >= p.target:
                ref = max(O[t, j], p.target) if t > p.entry_t else p.target
                close_pos(j, t, ref, "target")
                pend_exit.pop(j, None)

        # ---- close: trail, mark to market, exit rules, entries ---------------------------
        fin = np.isfinite(C[t])
        last_close[fin] = C[t, fin]
        for j, p in pos.items():
            if fin[j]:
                p.high_close = max(p.high_close, C[t, j])
                if sig.trail_dist is not None and np.isfinite(sig.trail_dist[t, j]):
                    p.stop = max(p.stop, p.high_close - sig.trail_dist[t, j])
        equity = cash + sum(p.qty * last_close[j] for j, p in pos.items())
        eq[t - t0] = equity
        cash_hist[t - t0] = cash
        if t == t1 - 1:
            break

        pend_exit.update(D.exit_decisions(t, {j: p.entry_t for j, p in pos.items()}, sig, fin, set(pend_exit)))
        avail = cash + sum(pos[j].qty * last_close[j] * (1 - slip) for j in pend_exit if j in pos)
        pend_entry = D.entry_decisions(t, set(pos), len(pos) - len(pend_exit), sig, panel.tradable[t], C[t],
                                       equity, avail, s, risk_pt, slip)

    # ---- end of window: close everything at the last close -------------------------------
    tl = t1 - 1
    for j in list(pos):
        close_pos(j, tl, last_close[j], "end")
    if len(eq):
        eq[-1] = cash
        cash_hist[-1] = cash
    cols = ["symbol", "entry_date", "exit_date", "qty", "entry_px", "exit_px", "gross", "charges", "net", "r_multiple",
            "reason", "bars"]
    idx = panel.dates[t0:t1]
    return Result(pd.DataFrame(trades, columns=cols), pd.Series(eq, index=idx, name="equity"),
                  pd.Series(cash_hist, index=idx, name="cash"), panel.dates[t0], panel.dates[tl], rk.capital)
