"""Live risk controls: order rate limiter, kill switch, pre-trade checks."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass

from config.settings import Settings

log = logging.getLogger(__name__)

SEBI_OPS_THRESHOLD = 10.0     # orders/second above which a retail algo must be exchange-registered
HARD_MAX_OPS = 9.0            # this system never exceeds 9 orders/second, whatever the config says


class RateLimiter:
    """Token bucket: at most ``rate`` orders per second (hard-capped below 10/s)."""

    def __init__(self, rate: float, burst: int = 1):
        self.rate = min(float(rate), HARD_MAX_OPS)
        if self.rate <= 0:
            raise ValueError("rate must be positive")
        self.capacity = max(1, burst)
        self.tokens = float(self.capacity)
        self.t = time.monotonic()
        self.lock = threading.Lock()

    def acquire(self) -> None:
        with self.lock:
            while True:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.t) * self.rate)
                self.t = now
                if self.tokens >= 1:
                    self.tokens -= 1
                    return
                time.sleep((1 - self.tokens) / self.rate)


@dataclass
class KillDecision:
    halt: bool
    reason: str = ""
    permanent: bool = False


class KillSwitch:
    """Daily-loss and drawdown kill switch with a persistent halt flag.

    * daily loss >= ``daily_loss_limit`` x capital (x day-start equity when compounding)
      -> flatten, halt for the rest of the day
    * drawdown from peak >= ``max_drawdown_halt``     -> flatten, halt until manual reset
    * a file named ``KILL`` next to the state file   -> flatten, halt until manual reset
    """

    def __init__(self, settings: Settings, state: dict, state_path: str):
        self.rc = settings.risk
        self.state = state
        self.kill_file = os.path.join(os.path.dirname(state_path) or ".", "KILL")

    def evaluate(self, equity: float, today: str) -> KillDecision:
        st = self.state
        if st.get("halted_permanent"):
            return KillDecision(True, st.get("halt_reason", "halted"), True)
        if os.path.exists(self.kill_file):
            return self._halt("manual KILL file present", permanent=True)
        if st.get("day") != today:
            st["day"] = today
            st["day_start_equity"] = equity
            st.pop("halted_day", None)
        st["equity_peak"] = max(st.get("equity_peak", equity), equity)
        if st.get("halted_day") == today:
            return KillDecision(True, st.get("halt_reason", "daily halt"))
        # conservative profile: limit is a share of the fixed capital; growth profile: of today's opening equity
        cap = st["day_start_equity"] if self.rc.compound else self.rc.capital
        day_loss = st["day_start_equity"] - equity
        if day_loss >= self.rc.daily_loss_limit * cap:
            st["halted_day"] = today
            return self._halt(f"daily loss INR {day_loss:,.0f} >= {self.rc.daily_loss_limit:.0%} of {'day-start equity' if self.rc.compound else 'capital'}")
        dd = (st["equity_peak"] - equity) / st["equity_peak"]
        if dd >= self.rc.max_drawdown_halt:
            return self._halt(f"drawdown {dd:.1%} >= {self.rc.max_drawdown_halt:.0%}", permanent=True)
        return KillDecision(False)

    def _halt(self, reason: str, permanent: bool = False) -> KillDecision:
        self.state["halt_reason"] = reason
        if permanent:
            self.state["halted_permanent"] = True
        log.error("KILL SWITCH: %s", reason)
        return KillDecision(True, reason, permanent)

    @staticmethod
    def reset(state_path: str) -> None:
        if os.path.exists(state_path):
            with open(state_path) as fh:
                st = json.load(fh)
            for k in ("halted_permanent", "halted_day", "halt_reason"):
                st.pop(k, None)
            with open(state_path, "w") as fh:
                json.dump(st, fh, indent=1)
        kill = os.path.join(os.path.dirname(state_path) or ".", "KILL")
        if os.path.exists(kill):
            os.remove(kill)


def margin_ok(margin_used: float, new_margin: float, equity: float, settings: Settings) -> bool:
    rc = settings.risk
    base = equity if rc.compound else min(equity, rc.capital)
    return margin_used + new_margin <= rc.max_margin_util * base
