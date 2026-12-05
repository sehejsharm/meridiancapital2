"""Order-rate limiter (token bucket).

SEBI's retail-algo framework (circular of 4 Feb 2025) treats a client sending
more than 10 orders per second through a broker API as running an algo that
must be registered with the exchange.  This system places a handful of orders a
day; the limiter is a hard guard that keeps it far below that threshold.
"""
from __future__ import annotations

import threading
import time

SEBI_OPS_THRESHOLD = 10.0


class RateLimiter:
    def __init__(self, rate_per_sec: float = 5.0, max_per_day: int = 20, clock=time.monotonic, sleep=time.sleep):
        if not 0 < rate_per_sec < SEBI_OPS_THRESHOLD:
            raise ValueError(f"order rate must be below {SEBI_OPS_THRESHOLD}/s (got {rate_per_sec})")
        self.rate = float(rate_per_sec)
        self.capacity = max(1.0, self.rate)
        self.tokens = self.capacity
        self.max_per_day = max_per_day
        self.sent_today = 0
        self._clock, self._sleep = clock, sleep
        self._last = clock()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            if self.sent_today >= self.max_per_day:
                raise RuntimeError(f"daily order cap reached ({self.max_per_day})")
            while True:
                now = self._clock()
                self.tokens = min(self.capacity, self.tokens + (now - self._last) * self.rate)
                self._last = now
                if self.tokens >= 1.0 - 1e-9:
                    self.tokens = max(self.tokens - 1.0, 0.0)
                    self.sent_today += 1
                    return
                self._sleep(max((1.0 - self.tokens) / self.rate, 1e-3))

    def reset_day(self) -> None:
        with self._lock:
            self.sent_today = 0
