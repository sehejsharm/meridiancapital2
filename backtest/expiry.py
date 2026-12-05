"""Approximate MCX expiry calendar and the expiry/rollover guard.

Rules (verify against the current MCX contract specifications; MCX holidays can
be supplied as a list of dates and are skipped like weekends):

* ``last_bday`` : last business day of the contract month (GOLDPETAL,
  GOLDGUINEA, SILVERMIC).
* ``crude``     : one business day before the NYMEX WTI last trade date, which is
  three business days before the 25th calendar day of the month (the 25th
  itself moved back to a business day if needed). Lands around the 18th-20th.
* ``natgas``    : one business day before the NYMEX Henry Hub last trade date,
  which is three business days before the first day of the next month.

The guard: a position must be flat ``exit_bdays_before_expiry`` business days
before its contract expires (no physical delivery risk), and new positions are
opened in the next contract when the front one is about to hit that date.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import pandas as pd

from config.contracts import CONTRACTS, Contract

_HOLIDAYS: frozenset = frozenset()


def set_holidays(days) -> None:
    """Register MCX trading holidays (iterable of dates/strings)."""
    global _HOLIDAYS
    _HOLIDAYS = frozenset(pd.Timestamp(d).date() for d in days)
    _expiry_cached.cache_clear()


def is_bday(d: date) -> bool:
    return d.weekday() < 5 and d not in _HOLIDAYS


def add_bdays(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    while n:
        d += timedelta(days=step)
        if is_bday(d):
            n -= step
    return d


def prev_or_same_bday(d: date) -> date:
    while not is_bday(d):
        d -= timedelta(days=1)
    return d


def _last_day(y: int, m: int) -> date:
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


def expiry_date(contract: Contract, year: int, month: int) -> date:
    return _expiry_cached(contract.expiry_rule, year, month)


@lru_cache(maxsize=4096)
def _expiry_cached(rule: str, year: int, month: int) -> date:
    if rule == "last_bday":
        return prev_or_same_bday(_last_day(year, month))
    if rule == "crude":
        ref = prev_or_same_bday(date(year, month, 25))
        nymex = add_bdays(ref, -3)
        return add_bdays(nymex, -1)
    if rule == "natgas":
        first_next = date(year + (month == 12), month % 12 + 1, 1)
        nymex = add_bdays(first_next, -3)
        return add_bdays(nymex, -1)
    raise ValueError(f"unknown expiry rule {rule}")


def exit_by(contract: Contract, expiry: date, bdays_before: int) -> date:
    """First date on which a position in the contract must already be closed."""
    return add_bdays(expiry, -bdays_before)


def active_contract_expiry(contract: Contract, d: date, bdays_before: int, min_bdays: int) -> date:
    """Expiry of the contract a NEW position opened on ``d`` should use.

    The nearest listed contract whose forced-exit date is more than ``min_bdays``
    business days after ``d``.
    """
    y, m = d.year, d.month
    for _ in range(36):
        if m in contract.expiry_months:
            e = expiry_date(contract, y, m)
            if exit_by(contract, e, bdays_before) > add_bdays(d, min_bdays):
                return e
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    raise RuntimeError("no contract found")


def upcoming_expiries(symbol: str, start: date, n: int = 6) -> list[date]:
    c = CONTRACTS[symbol]
    out, y, m = [], start.year, start.month
    while len(out) < n:
        if m in c.expiry_months:
            e = expiry_date(c, y, m)
            if e >= start:
                out.append(e)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out
