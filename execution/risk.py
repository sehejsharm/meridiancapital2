"""Kill switch and pre-trade checks.

Kill switch (state persisted in the run state file):
* DAILY: equity down more than ``daily_loss_limit`` (3%) from the previous
  close -> no new entries for the next session (exits and stops still run).
* DRAWDOWN: equity more than ``max_drawdown_limit`` (15%) below its peak ->
  HALT: no new entries until an operator resets it (``--reset-kill-switch``).
* MANUAL: if the file ``<state_dir>/KILL`` exists, no order of any kind is
  sent (emergency stop: ``touch execution/state/KILL``).

Pre-trade checks on every order: positive whole quantity, symbol in the
strategy universe, order value within the per-position cap, no duplicate
same-side order for a symbol, daily order cap.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from config.settings import RiskModel
from execution.models import Order


@dataclass
class KillState:
    halted: bool = False
    reason: str = ""
    peak_equity: float = 0.0
    prev_equity: float = 0.0
    block_entries_until: str = ""      # ISO date: no entries placed on runs dated <= this


class KillSwitch:
    def __init__(self, risk: RiskModel, state_dir: str, state: dict | None = None):
        self.risk = risk
        self.state_dir = state_dir
        st = state or {}
        self.s = KillState(**{k: st[k] for k in KillState.__dataclass_fields__ if k in st})

    @property
    def manual_kill(self) -> bool:
        return os.path.exists(os.path.join(self.state_dir, "KILL"))

    def update(self, equity: float, today: str) -> list[str]:
        """Feed the latest marked-to-market equity; returns events triggered."""
        ev = []
        if self.s.peak_equity <= 0:
            self.s.peak_equity = equity
        if self.s.prev_equity > 0 and equity / self.s.prev_equity - 1 <= -self.risk.daily_loss_limit:
            self.s.block_entries_until = today
            ev.append(f"DAILY_LOSS {equity / self.s.prev_equity - 1:.2%}: entries blocked for the next session")
        self.s.peak_equity = max(self.s.peak_equity, equity)
        dd = equity / self.s.peak_equity - 1
        if not self.s.halted and dd <= -self.risk.max_drawdown_limit:
            self.s.halted, self.s.reason = True, f"drawdown {dd:.2%} from peak {self.s.peak_equity:,.0f}"
            ev.append(f"HALT {self.s.reason}")
        self.s.prev_equity = equity
        return ev

    def entries_allowed(self, today: str) -> tuple[bool, str]:
        if self.manual_kill:
            return False, "manual KILL file present"
        if self.s.halted:
            return False, f"halted: {self.s.reason}"
        if self.s.block_entries_until and today <= self.s.block_entries_until:
            return False, "daily loss limit hit"
        return True, ""

    def orders_allowed(self) -> tuple[bool, str]:
        if self.manual_kill:
            return False, "manual KILL file present"
        return True, ""

    def reset(self) -> None:
        self.s.halted, self.s.reason, self.s.block_entries_until = False, "", ""

    def to_dict(self) -> dict:
        return dict(self.s.__dict__)


def pre_trade_check(order: Order, equity: float, ref_price: float, universe: set[str], pending: list[Order],
                    risk: RiskModel, sent_today: int) -> tuple[bool, str]:
    if order.qty <= 0 or int(order.qty) != order.qty:
        return False, "quantity must be a positive whole number"
    if order.symbol not in universe:
        return False, f"{order.symbol} not in strategy universe"
    if order.side == "BUY" and order.qty * ref_price > risk.max_alloc_per_position * equity * 1.05:
        return False, f"order value {order.qty * ref_price:,.0f} above cap"
    if any(o.symbol == order.symbol and o.side == order.side and o.status == "PENDING" and o.reason != "stop"
           for o in pending):
        return False, "duplicate pending order"
    if sent_today >= risk.max_orders_per_day:
        return False, "daily order cap reached"
    return True, ""
