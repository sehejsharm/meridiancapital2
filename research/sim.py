"""Fills, charges and statistics shared by every backtest.

Fill model (long options only, as every strategy here buys premium):

* A signal is read on the close of index minute t. The option is bought at the
  OPEN of its next traded minute in t+1..t+3, plus slippage. No trade in that
  window -> no fill (the backtest never buys a contract that did not trade).
* A premium stop is checked against each minute's LOW, from the entry minute
  on. When hit, the fill is the stop price, or the minute's open if the option
  opened below the stop (a gap), less slippage. A target is checked against the
  HIGH, from the minute after entry; if the stop and the target are both inside
  one minute the stop is assumed to have come first.
* An exit decided on an index close is filled at the option's next traded open.
* The forced close sells at that minute's close (last traded price if the
  minute had no trade).

Charges per order, from the published schedules (Nov 2026), deliberately at the
higher end: Rs 20 brokerage, STT 0.15% of premium on the sell side (Budget
2026-27 rate; 0.1% before April 2026), exchange 0.0325% (BSE) / 0.03503% (NSE)
of premium, SEBI Rs 10 per crore, stamp 0.003% on the buy side, GST 18% on
brokerage + exchange + SEBI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from research.data import N_MIN


@dataclass
class Costs:
    exchange: str = "BSE"
    brokerage: float = 20.0
    stt_sell: float = 0.0015
    slip_pct: float = 0.005
    slip_min: float = 0.5

    def exch_rate(self) -> float:
        return 0.000325 if self.exchange == "BSE" else 0.0003503

    def order_charges(self, price: float, qty: int, side: str) -> float:
        turn = price * qty
        exch = turn * self.exch_rate()
        sebi = turn * 1e-6
        stt = turn * self.stt_sell if side == "SELL" else 0.0
        stamp = turn * 3e-5 if side == "BUY" else 0.0
        gst = 0.18 * (self.brokerage + exch + sebi)
        return self.brokerage + exch + sebi + stt + stamp + gst

    def slip(self, price: float) -> float:
        return max(self.slip_min, self.slip_pct * price)


def first_traded(bars: dict, start: int, window: int = 3) -> int | None:
    o = bars["o"]
    for m in range(start, min(start + window, N_MIN)):
        if not math.isnan(o[m]):
            return m
    return None


def last_price(bars: dict, m: int) -> float:
    c = bars["c"]
    for k in range(m, -1, -1):
        if not math.isnan(c[k]):
            return float(c[k])
    return float("nan")


@dataclass
class Leg:
    entry_m: int
    entry_px: float          # after slippage
    exit_m: int = -1
    exit_px: float = float("nan")
    reason: str = ""
    peak: float = 0.0        # best price seen (pre-slippage)


def manage_long(bars: dict, entry_m: int, entry_raw: float, costs: Costs, *,
                stop_frac: float, force_m: int, target_frac: float | None = None,
                be_at: float | None = None, trail_at: float | None = None, trail_gap: float | None = None,
                max_hold: int | None = None, spot_exit=None) -> Leg:
    """Walk one bought option from entry to exit under the fill model above.

    stop_frac   initial stop, fraction of the entry price below entry
    target_frac take-profit, fraction above entry
    be_at       once the best price is this fraction above entry, stop -> entry
    trail_at/trail_gap  once the best price is trail_at above entry, the stop
                trails trail_gap (fraction of entry) behind the best price
    max_hold    minutes after entry to sell at the next traded open
    spot_exit   f(m) -> str|None, an index-based exit read on minute m's close
    """
    e = entry_raw + costs.slip(entry_raw)
    leg = Leg(entry_m=entry_m, entry_px=e, peak=entry_raw)
    stop = entry_raw * (1 - stop_frac)
    target = entry_raw * (1 + target_frac) if target_frac else None
    o, h, l, c = bars["o"], bars["h"], bars["l"], bars["c"]
    pending: str | None = None
    for m in range(entry_m, N_MIN):
        traded = not math.isnan(o[m])
        if pending and traded:
            px = o[m]
            leg.exit_m, leg.exit_px, leg.reason = m, px - costs.slip(px), pending
            return leg
        if m >= force_m:
            px = last_price(bars, m)
            leg.exit_m, leg.exit_px, leg.reason = m, px - costs.slip(px), "TIME"
            return leg
        if traded:
            if l[m] <= stop:
                px = min(o[m], stop) if m > entry_m else stop
                leg.exit_m, leg.exit_px = m, px - costs.slip(px)
                leg.reason = "STOP" if stop < entry_raw - 1e-9 else ("BE" if abs(stop - entry_raw) < 1e-9 else "TRAIL")
                return leg
            if target is not None and m > entry_m and h[m] >= target:
                px = max(o[m], target)
                leg.exit_m, leg.exit_px, leg.reason = m, px - costs.slip(px), "TARGET"
                return leg
            leg.peak = max(leg.peak, h[m] if m > entry_m else c[m])
            gain = leg.peak / entry_raw - 1
            if be_at is not None and gain >= be_at:
                stop = max(stop, entry_raw)
            if trail_at is not None and gain >= trail_at:
                stop = max(stop, leg.peak - trail_gap * entry_raw)
        if max_hold is not None and m - entry_m >= max_hold and pending is None:
            pending = "HOLD"
        if spot_exit is not None and pending is None:
            r = spot_exit(m)
            if r:
                pending = r
    px = last_price(bars, N_MIN - 1)
    leg.exit_m, leg.exit_px, leg.reason = N_MIN - 1, px - costs.slip(px), "EOD"
    return leg


@dataclass
class Trade:
    d: object
    side: str            # CE / PE / STRADDLE
    strike: int
    lots: int
    qty: int
    entry_m: int
    exit_m: int
    entry_px: float
    exit_px: float
    reason: str
    gross: float
    charges: float
    net: float
    extra: dict = field(default_factory=dict)


def book(d, side, strike, lots, lot_size, leg: Leg, costs: Costs, **extra) -> Trade:
    qty = lots * lot_size
    gross = (leg.exit_px - leg.entry_px) * qty
    ch = costs.order_charges(leg.entry_px, qty, "BUY") + costs.order_charges(max(leg.exit_px, 0.0), qty, "SELL")
    return Trade(d, side, strike, lots, qty, leg.entry_m, leg.exit_m, leg.entry_px, leg.exit_px,
                 leg.reason, gross, ch, gross - ch, extra)


def stats(trades: list[Trade], capital: float = 50_000.0) -> dict:
    if not trades:
        return {"n": 0}
    pnl = np.array([t.net for t in trades])
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    eq = capital + np.cumsum(pnl)
    peak = np.maximum.accumulate(np.concatenate([[capital], eq]))[1:]
    dd = (eq - peak)
    pf = wins.sum() / -losses.sum() if losses.sum() < 0 else float("inf")
    return {
        "n": len(pnl),
        "pf": round(pf, 3),
        "win%": round(100 * len(wins) / len(pnl), 1),
        "net": round(pnl.sum()),
        "avg": round(pnl.mean()),
        "avg_win": round(wins.mean()) if len(wins) else 0,
        "avg_loss": round(losses.mean()) if len(losses) else 0,
        "max_dd": round(dd.min()),
        "max_dd%": round(100 * (dd / peak).min(), 1),
        "worst": round(pnl.min()),
        "best": round(pnl.max()),
        "charges": round(sum(t.charges for t in trades)),
    }


def frame(trades: list[Trade]) -> pd.DataFrame:
    rows = []
    for t in trades:
        r = {k: getattr(t, k) for k in ("d", "side", "strike", "lots", "qty", "entry_m", "exit_m",
                                         "entry_px", "exit_px", "reason", "gross", "charges", "net")}
        r.update(t.extra)
        rows.append(r)
    return pd.DataFrame(rows)


def by_period(trades: list[Trade], freq: str = "half") -> pd.DataFrame:
    df = frame(trades)
    if df.empty:
        return df
    d = pd.to_datetime(df["d"])
    key = d.dt.year.astype(str) + ("H" + ((d.dt.month > 6) + 1).astype(str) if freq == "half" else "")
    g = df.groupby(key)["net"]
    out = pd.DataFrame({
        "n": g.size(),
        "net": g.sum().round(),
        "pf": g.apply(lambda s: s[s > 0].sum() / -s[s <= 0].sum() if (s <= 0).any() and s[s <= 0].sum() < 0 else np.inf).round(2),
        "win%": g.apply(lambda s: 100 * (s > 0).mean()).round(1),
    })
    return out
