from datetime import date, datetime

from backtest import expiry as X
from config.contracts import CONTRACTS
from execution.scheduler import IST, MCXSession


def test_last_business_day_rule():
    # 30 Nov 2025 is a Sunday -> Friday 28 Nov
    assert X.expiry_date(CONTRACTS["GOLDPETAL"], 2025, 11) == date(2025, 11, 28)
    assert X.expiry_date(CONTRACTS["GOLDGUINEA"], 2026, 7) == date(2026, 7, 31)


def test_crude_and_natgas_rules_land_mid_and_late_month():
    e = X.expiry_date(CONTRACTS["CRUDEOILM"], 2025, 12)
    assert e.weekday() < 5 and 15 <= e.day <= 22
    n = X.expiry_date(CONTRACTS["NATGASMINI"], 2025, 12)
    assert n.weekday() < 5 and 22 <= n.day <= 29


def test_exit_two_business_days_before_expiry():
    c = CONTRACTS["GOLDPETAL"]
    e = X.expiry_date(c, 2026, 7)                 # Fri 31 Jul 2026
    assert X.exit_by(c, e, 2) == date(2026, 7, 29)


def test_new_positions_use_next_contract_near_expiry():
    c = CONTRACTS["GOLDPETAL"]
    assert X.active_contract_expiry(c, date(2026, 7, 6), 2, 5) == date(2026, 7, 31)
    # 27 Jul: July contract must be exited on 29 Jul -> open August instead
    assert X.active_contract_expiry(c, date(2026, 7, 27), 2, 5) == date(2026, 8, 31)


def test_silvermic_bimonthly_expiries():
    exps = X.upcoming_expiries("SILVERMIC", date(2026, 1, 1), 5)
    assert [e.month for e in exps] == [2, 4, 6, 8, 11]


def test_holidays_are_skipped():
    X.set_holidays(["2026-07-31"])
    try:
        assert X.expiry_date(CONTRACTS["GOLDPETAL"], 2026, 7) == date(2026, 7, 30)
    finally:
        X.set_holidays([])


def test_mcx_session_hours_follow_us_dst():
    s = MCXSession()
    assert s.close_time(date(2026, 1, 15)).strftime("%H:%M") == "23:55"   # US standard time
    assert s.close_time(date(2026, 7, 15)).strftime("%H:%M") == "23:30"   # US daylight time
    assert s.is_open(datetime(2026, 7, 15, 10, 0, tzinfo=IST))
    assert not s.is_open(datetime(2026, 7, 15, 8, 59, tzinfo=IST))
    assert not s.is_open(datetime(2026, 7, 15, 23, 40, tzinfo=IST))
    assert s.is_open(datetime(2026, 1, 15, 23, 40, tzinfo=IST))
    assert not s.is_open(datetime(2026, 7, 18, 12, 0, tzinfo=IST))         # Saturday


def test_last_completed_session():
    s = MCXSession()
    assert s.last_completed_session(datetime(2026, 7, 15, 12, 0, tzinfo=IST)) == date(2026, 7, 14)
    assert s.last_completed_session(datetime(2026, 7, 15, 23, 45, tzinfo=IST)) == date(2026, 7, 15)
    assert s.last_completed_session(datetime(2026, 7, 20, 10, 0, tzinfo=IST)) == date(2026, 7, 17)
