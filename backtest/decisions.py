"""Close-of-day decisions shared by the backtester and the live/paper runner.

Both call exactly these functions, so a signal produces the same orders in
research and in production.
"""
from __future__ import annotations

import numpy as np

from config.settings import Settings

CASH_BUFFER = 0.004   # headroom for charges and an adverse open when sizing at the close


def size_position(equity: float, price: float, stop_dist: float, avail_cash: float, settings: Settings,
                  risk_pt: float, slip: float) -> int:
    """Whole shares: min(risk budget / stop distance, notional cap, cash available)."""
    if not (np.isfinite(price) and np.isfinite(stop_dist)) or price <= 0 or stop_dist <= 0:
        return 0
    rk = settings.risk
    unit = price * (1 + slip + CASH_BUFFER)
    budget = min(rk.max_alloc_per_position * equity, avail_cash) / unit
    return max(int(min(risk_pt * equity / stop_dist, budget)), 0)


def exit_decisions(t: int, holdings: dict[int, int], sig, has_bar: np.ndarray, already: set | None = None) -> dict[int, str]:
    """holdings: {column j: entry bar index}.  Returns {j: reason} to sell at the next open."""
    out: dict[int, str] = {}
    already = already or set()
    rot = sig.rebalance is not None and bool(sig.rebalance[t])
    for j, entry_t in holdings.items():
        if j in already or not has_bar[j]:          # no bar today: no rule is read for this holding
            continue
        if sig.exit is not None and sig.exit[t, j]:
            out[j] = "rule"
        elif sig.max_hold is not None and t - entry_t + 1 >= sig.max_hold:
            out[j] = "time"
        elif rot and sig.keep is not None and not sig.keep[t, j]:
            out[j] = "rotate"
    return out


def entry_decisions(t: int, held: set, n_staying: int, sig, tradable_row: np.ndarray, close_row: np.ndarray,
                    equity: float, avail_cash: float, settings: Settings, risk_pt: float, slip: float) -> list[tuple[int, int, float]]:
    """Ranked entries for the next open: [(column j, quantity, stop distance)]."""
    free = settings.risk.max_positions - n_staying
    if free <= 0:
        return []
    ok = sig.entry[t] & tradable_row & np.isfinite(sig.stop_dist[t]) & (sig.stop_dist[t] > 0)
    cand = [j for j in np.flatnonzero(ok) if j not in held]
    if not cand:
        return []
    cand.sort(key=lambda j: -sig.score[t, j] if np.isfinite(sig.score[t, j]) else np.inf)
    out = []
    for j in cand[:free]:
        px, sd = close_row[j], sig.stop_dist[t, j]
        qty = size_position(equity, px, sd, avail_cash, settings, risk_pt, slip)
        if qty < 1:
            continue
        out.append((int(j), qty, float(sd)))
        avail_cash -= qty * px * (1 + slip + CASH_BUFFER)
    return out
