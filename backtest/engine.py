"""Portfolio backtester for daily bars with strict no-lookahead execution.

Timeline of one trading day ``d`` for every underlying that has a bar on ``d``:

1. OPEN  - forced expiry exit (and roll into the next contract if the strategy
           still holds), exits signalled at the previous close, stop gaps.
           Entries signalled at the previous close are filled at the open,
           sized from the previous close's equity.
2. INTRA - stop-loss checked against the bar's low/high (filled at the stop
           price, or at the open when the open gapped through it).
3. CLOSE - trailing stops ratchet using today's bar, time stops and exit
           signals are evaluated, new entry signals are queued for the NEXT
           open. Equity is marked to market at the close.

Prices in ``bars`` are back-adjusted INR per base unit; ``scale`` converts
them to the real traded level (P&L uses the scale fixed at entry, so a Yahoo
roll gap never shows up as profit or loss). Every fill pays adverse slippage
of max(0.05%, 1 tick) and the full MCX charge schedule.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from backtest import expiry as X
from backtest.costs import order_cost, slip
from backtest.sizing import risk_base, size_position
from config.contracts import Contract
from config.settings import Settings


@dataclass
class Position:
    underlying: str
    contract: Contract
    direction: int
    lots: int
    entry_date: date
    entry_price: float       # adjusted fill price (after slippage)
    scale: float             # raw/adjusted factor at entry
    stop: float              # adjusted stop level
    expiry: date
    exit_by: date
    best: float              # highest high (long) / lowest low (short) since entry
    campaign: int
    entry_reason: str
    entry_cost: float
    bars_held: int = 0
    margin_inr: float = 0.0
    risk_inr: float = 0.0

    @property
    def units(self) -> float:
        return self.lots * self.contract.lot_units


@dataclass
class Result:
    legs: pd.DataFrame
    trades: pd.DataFrame          # campaigns (rolled legs merged)
    equity: pd.Series
    skipped: dict
    settings: Settings
    start: pd.Timestamp
    end: pd.Timestamp
    log: list = field(default_factory=list)


class Backtester:
    def __init__(self, bars: dict[str, pd.DataFrame], signals: dict[str, pd.DataFrame],
                 settings: Settings, max_hold: int | None = None, log_rules: bool = False):
        self.bars, self.signals, self.s = bars, signals, settings
        self.max_hold = max_hold
        self.log_rules = log_rules

    # ------------------------------------------------------------------ run
    def run(self, start=None, end=None) -> Result:
        s, rc, cm = self.s, self.s.risk, self.s.costs
        unds = [u for u in self.bars if u in self.signals]
        idx = sorted(set().union(*[self.bars[u].index for u in unds]))
        dates = pd.DatetimeIndex(idx)
        if start is not None:
            dates = dates[dates >= pd.Timestamp(start)]
        if end is not None:
            dates = dates[dates <= pd.Timestamp(end)]

        A = {}
        for u in unds:
            b = self.bars[u].reindex(dates)
            g = self.signals[u].reindex(dates)
            A[u] = dict(
                has=b["close"].notna().to_numpy(),
                o=b["open"].to_numpy(), h=b["high"].to_numpy(), l=b["low"].to_numpy(),
                c=b["close"].to_numpy(), sc=b["scale"].to_numpy(),
                entry=g["entry"].fillna(0).astype(int).to_numpy(),
                xl=g["exit_long"].fillna(False).astype(bool).to_numpy(),
                xs=g["exit_short"].fillna(False).astype(bool).to_numpy(),
                sd=g["stop_dist"].to_numpy(dtype=float),
                td=g["trail_dist"].to_numpy(dtype=float),
            )

        cash = rc.capital
        positions: dict[str, Position] = {}
        pend_exit: dict[str, str] = {}
        pend_entry: dict[str, tuple] = {}
        last_close: dict[str, float] = {}
        legs: list[dict] = []
        skipped: dict[str, dict] = {u: {} for u in unds}
        equity_curve = np.full(len(dates), np.nan)
        rule_log: list = []
        campaign_id = 0
        prev_equity = cash

        def note(d, u, msg, **kw):
            if self.log_rules:
                rule_log.append({"date": str(d.date()), "underlying": u, "event": msg, **kw})

        def margin_used():
            return sum(p.margin_inr for p in positions.values())

        def lots_used():
            return sum(p.lots for p in positions.values())

        def close_leg(p: Position, px_ref: float, reason: str, d, tick_adj: float):
            nonlocal cash
            side = "sell" if p.direction > 0 else "buy"
            fill = slip(px_ref, side, cm, tick_adj)
            turnover = fill * p.scale * p.units
            xc = order_cost(turnover, side, cm).total
            gross = p.direction * (fill - p.entry_price) * p.units * p.scale
            cash += gross - xc
            legs.append(dict(
                campaign=p.campaign, underlying=p.underlying, contract=p.contract.symbol,
                direction=p.direction, lots=p.lots, entry_date=p.entry_date, exit_date=d.date(),
                entry_price=p.entry_price * p.scale, exit_price=fill * p.scale,
                expiry=p.expiry, gross_pnl=gross, costs=p.entry_cost + xc,
                net_pnl=gross - p.entry_cost - xc, entry_reason=p.entry_reason,
                exit_reason=reason, bars_held=p.bars_held, risk_inr=p.risk_inr))
            note(d, p.underlying, "exit", reason=reason, contract=p.contract.symbol,
                 price=round(fill * p.scale, 2), pnl=round(gross - p.entry_cost - xc, 2))
            del positions[p.underlying]

        def open_leg(u, contract, direction, lots, px_ref, sc, d, reason, campaign,
                     stop=None, stop_dist=None, best=None, bars_held=0, risk_inr=0.0):
            nonlocal cash
            side = "buy" if direction > 0 else "sell"
            tick_adj = contract.tick_base / sc
            fill = slip(px_ref, side, cm, tick_adj)
            units = lots * contract.lot_units
            ec = order_cost(fill * sc * units, side, cm).total
            cash -= ec
            if stop is None and stop_dist is not None:
                stop = fill - direction * stop_dist
            e = X.active_contract_expiry(contract, d.date(), rc.exit_bdays_before_expiry,
                                         rc.min_bdays_to_roll_on_entry)
            p = Position(u, contract, direction, lots, d.date(), fill, sc,
                         stop if stop is not None else np.nan, e,
                         X.exit_by(contract, e, rc.exit_bdays_before_expiry),
                         best if best is not None else fill, campaign, reason, ec,
                         bars_held, lots * contract.lot_units * fill * sc * contract.margin_pct,
                         risk_inr)
            positions[u] = p
            note(d, u, "entry", reason=reason, contract=contract.symbol, direction=direction,
                 lots=lots, price=round(fill * sc, 2), stop=round(p.stop * sc, 2),
                 expiry=str(e), risk_inr=round(risk_inr, 2))
            return p

        for i, d in enumerate(dates):
            dd = d.date()
            # ---------------- 1. OPEN: expiry guard, pending exits, gap stops
            for u in unds:
                a = A[u]
                if not a["has"][i]:
                    continue
                o, h, l = a["o"][i], a["h"][i], a["l"][i]
                p = positions.get(u)
                if p is None:
                    pend_exit.pop(u, None)
                    continue
                tick_adj = p.contract.tick_base / p.scale
                if dd >= p.exit_by:
                    still_wanted = pend_exit.pop(u, None) is None
                    roll = still_wanted and rc.roll_positions
                    keep = (p.contract, p.direction, p.lots, p.stop, p.best, p.bars_held,
                            p.campaign, p.risk_inr)
                    close_leg(p, o, "expiry_roll" if roll else "expiry", d, tick_adj)
                    # Roll = re-open the SAME contract type and lot count in the next expiry,
                    # keeping the (adjusted) stop. Only the margin cap is re-checked. No roll if
                    # the open is already through the stop.
                    c_, dir_, lots_, stop_, best_, held_, camp_, risk_ = keep
                    if roll and np.isfinite(stop_) and dir_ * (o - stop_) > 0:
                        sc = a["sc"][i]
                        m_need = lots_ * c_.lot_units * o * sc * c_.margin_pct
                        if margin_used() + m_need <= rc.max_margin_util * risk_base(prev_equity, self.s):
                            open_leg(u, c_, dir_, lots_, o, sc, d, "roll", camp_,
                                     stop=stop_, best=best_, bars_held=held_, risk_inr=risk_)
                        else:
                            skipped[u]["roll_margin"] = skipped[u].get("roll_margin", 0) + 1
                    continue
                if u in pend_exit:
                    close_leg(p, o, pend_exit.pop(u), d, tick_adj)
                    continue
                if np.isfinite(p.stop):
                    if p.direction > 0 and o <= p.stop:
                        close_leg(p, o, "stop_gap", d, tick_adj)
                    elif p.direction < 0 and o >= p.stop:
                        close_leg(p, o, "stop_gap", d, tick_adj)

            # ---------------- 1b. OPEN: entries queued at the previous close
            for u in list(pend_entry):
                a = A[u]
                if not a["has"][i]:
                    continue
                direction, stop_dist, reason = pend_entry.pop(u)
                if u in positions:
                    continue
                if len(positions) >= rc.max_open_positions:
                    skipped[u]["max_positions"] = skipped[u].get("max_positions", 0) + 1
                    continue
                o, sc = a["o"][i], a["sc"][i]
                dec = size_position(u, o * sc, stop_dist * sc, prev_equity, margin_used(),
                                    lots_used(), self.s)
                if dec.contract is None:
                    skipped[u][dec.reason] = skipped[u].get(dec.reason, 0) + 1
                    note(d, u, "skip", reason=dec.reason)
                    continue
                campaign_id += 1
                open_leg(u, dec.contract, direction, dec.lots, o, sc, d, reason, campaign_id,
                         stop_dist=stop_dist, risk_inr=dec.risk_inr)

            # ---------------- 2. INTRADAY: stop-loss on the bar's range
            for u in unds:
                a = A[u]
                p = positions.get(u)
                if p is None or not a["has"][i] or not np.isfinite(p.stop):
                    continue
                tick_adj = p.contract.tick_base / p.scale
                if p.direction > 0 and a["l"][i] <= p.stop:
                    close_leg(p, min(p.stop, a["o"][i]), "stop", d, tick_adj)
                elif p.direction < 0 and a["h"][i] >= p.stop:
                    close_leg(p, max(p.stop, a["o"][i]), "stop", d, tick_adj)

            # ---------------- 3. CLOSE: trail, time stop, exit + entry signals
            for u in unds:
                a = A[u]
                if not a["has"][i]:
                    continue
                c = a["c"][i]
                last_close[u] = c
                p = positions.get(u)
                if p is not None:
                    p.bars_held += 1
                    if p.direction > 0:
                        p.best = max(p.best, a["h"][i])
                        if np.isfinite(a["td"][i]):
                            p.stop = max(p.stop, p.best - a["td"][i])
                        if a["xl"][i]:
                            pend_exit[u] = "signal"
                    else:
                        p.best = min(p.best, a["l"][i])
                        if np.isfinite(a["td"][i]):
                            p.stop = min(p.stop, p.best + a["td"][i])
                        if a["xs"][i]:
                            pend_exit[u] = "signal"
                    if self.max_hold and p.bars_held >= self.max_hold and u not in pend_exit:
                        pend_exit[u] = "time"
                sig = a["entry"][i]
                if sig != 0 and np.isfinite(a["sd"][i]) and a["sd"][i] > 0:
                    if p is None or u in pend_exit:
                        pend_entry[u] = (sig, a["sd"][i], "signal")
                    elif p.direction != sig:
                        pend_exit[u] = "reverse"
                        pend_entry[u] = (sig, a["sd"][i], "signal")

            # ---------------- 4. mark to market
            unreal = sum(p.direction * (last_close[p.underlying] - p.entry_price) * p.units * p.scale
                         for p in positions.values() if p.underlying in last_close)
            equity_curve[i] = cash + unreal
            prev_equity = equity_curve[i]

        # flatten at the end of the window
        if len(dates):
            d = dates[-1]
            for u, p in list(positions.items()):
                close_leg(p, last_close[u], "end_of_data", d, p.contract.tick_base / p.scale)
            equity_curve[-1] = cash

        legs_df = pd.DataFrame(legs)
        trades_df = _campaigns(legs_df)
        return Result(legs_df, trades_df, pd.Series(equity_curve, index=dates, name="equity"),
                      skipped, self.s, dates[0] if len(dates) else None,
                      dates[-1] if len(dates) else None, rule_log)


def _campaigns(legs: pd.DataFrame) -> pd.DataFrame:
    """Merge legs linked by rolls into one trade (P&L and costs summed)."""
    if legs.empty:
        return pd.DataFrame(columns=["campaign", "underlying", "direction", "entry_date",
                                     "exit_date", "net_pnl", "gross_pnl", "costs", "legs",
                                     "exit_reason", "bars_held", "contract", "lots", "risk_inr"])
    g = legs.groupby("campaign", sort=True)
    out = pd.DataFrame({
        "underlying": g["underlying"].first(),
        "contract": g["contract"].first(),
        "direction": g["direction"].first(),
        "lots": g["lots"].first(),
        "entry_date": g["entry_date"].first(),
        "exit_date": g["exit_date"].last(),
        "entry_price": g["entry_price"].first(),
        "exit_price": g["exit_price"].last(),
        "gross_pnl": g["gross_pnl"].sum(),
        "costs": g["costs"].sum(),
        "net_pnl": g["net_pnl"].sum(),
        "legs": g.size(),
        "exit_reason": g["exit_reason"].last(),
        "bars_held": g["bars_held"].last(),
        "risk_inr": g["risk_inr"].first(),
    }).reset_index()
    return out
