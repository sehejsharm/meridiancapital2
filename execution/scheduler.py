"""MCX session calendar (IST).

Non-agri commodities trade 09:00-23:30 IST while the US is on daylight time
(mid-March to early November) and 09:00-23:55 IST while the US is on standard
time, because MCX aligns its close with COMEX/NYMEX. Holidays come from
``config/mcx_holidays.txt``; on many Indian holidays MCX opens for an evening
session only - those days must not be listed as holidays.
"""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
NEW_YORK = ZoneInfo("America/New_York")
OPEN = time(9, 0)
CLOSE_US_DST = time(23, 30)
CLOSE_US_STD = time(23, 55)


def load_holidays(path: str) -> set[date]:
    out: set[date] = set()
    if path and os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line:
                    out.add(date.fromisoformat(line))
    return out


class MCXSession:
    def __init__(self, holidays: set[date] | None = None):
        self.holidays = holidays or set()

    @staticmethod
    def us_on_dst(d: date) -> bool:
        noon_ny = datetime(d.year, d.month, d.day, 12, tzinfo=NEW_YORK)
        return bool(noon_ny.dst())

    def close_time(self, d: date) -> time:
        return CLOSE_US_DST if self.us_on_dst(d) else CLOSE_US_STD

    def is_trading_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def is_open(self, now: datetime | None = None) -> bool:
        now = (now or datetime.now(IST)).astimezone(IST)
        d = now.date()
        return self.is_trading_day(d) and OPEN <= now.time() < self.close_time(d)

    def session_bounds(self, d: date) -> tuple[datetime, datetime]:
        return (datetime.combine(d, OPEN, IST), datetime.combine(d, self.close_time(d), IST))

    def next_open(self, now: datetime | None = None) -> datetime:
        now = (now or datetime.now(IST)).astimezone(IST)
        d = now.date()
        for _ in range(15):
            if self.is_trading_day(d):
                o, _ = self.session_bounds(d)
                if o > now:
                    return o
            d += timedelta(days=1)
        raise RuntimeError("no trading day in the next 15 days")

    def last_completed_session(self, now: datetime | None = None) -> date:
        """Date of the most recent session whose daily candle has CLOSED."""
        now = (now or datetime.now(IST)).astimezone(IST)
        d = now.date()
        if self.is_trading_day(d) and now >= self.session_bounds(d)[1]:
            return d
        d -= timedelta(days=1)
        while not self.is_trading_day(d):
            d -= timedelta(days=1)
        return d
