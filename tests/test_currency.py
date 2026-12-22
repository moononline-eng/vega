"""Tests for SEK/USD conversion, using made-up rates only."""

from datetime import date

import pytest

from vega.currency import (
    MissingRateError,
    daily_values_in_sek,
    find_rate,
    sek_to_usd,
    usd_to_sek,
)

FEE = 0.0025
RATE_DAYS = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 7)]
RATES = [10.0, 9.5, 9.0]


def test_users_hand_calculated_example() -> None:
    # 10,000 / 10 = 1,000, minus 0.25% = 997.50
    usd = sek_to_usd(10000.0, 10.0, FEE)
    assert usd == pytest.approx(997.50, abs=1e-9)
    # 997.50 * 1.10 = 1,097.25, * 9 = 9,875.25, minus 0.25% = 9,850.561875
    sek = usd_to_sek(usd * 1.10, 9.0, FEE)
    assert sek == pytest.approx(9850.56, abs=0.005)
    assert sek == pytest.approx(9850.561875, abs=1e-8)


def test_doubled_exchange_fee() -> None:
    assert sek_to_usd(10000.0, 10.0, 0.005) == pytest.approx(995.0)


def test_rate_of_the_same_day_is_used() -> None:
    assert find_rate(RATE_DAYS, RATES, date(2020, 1, 3), 5) == 9.5


def test_latest_earlier_rate_is_used_on_a_holiday_never_a_later_one() -> None:
    assert find_rate(RATE_DAYS, RATES, date(2020, 1, 6), 5) == 9.5


def test_missing_first_rate_is_an_error() -> None:
    with pytest.raises(MissingRateError, match="No USD/SEK rate"):
        find_rate(RATE_DAYS, RATES, date(2020, 1, 1), 5)
    with pytest.raises(MissingRateError, match="No USD/SEK rate"):
        find_rate([], [], date(2020, 1, 1), 5)


def test_rate_may_be_five_days_old_but_not_six() -> None:
    assert find_rate(RATE_DAYS, RATES, date(2020, 1, 12), 5) == 9.0
    with pytest.raises(MissingRateError, match="is from 2020-01-07"):
        find_rate(RATE_DAYS, RATES, date(2020, 1, 13), 5)


@pytest.mark.parametrize("bad", [0.0, -9.0, float("nan")])
def test_invalid_rate_is_an_error(bad: float) -> None:
    with pytest.raises(MissingRateError, match="not valid"):
        find_rate([date(2020, 1, 2)], [bad], date(2020, 1, 2), 5)


def test_daily_values_use_each_days_rate_and_the_last_pays_the_fee() -> None:
    days = [date(2020, 1, 2), date(2020, 1, 6), date(2020, 1, 7)]
    values = daily_values_in_sek(days, [100.0, 100.0, 200.0], RATE_DAYS, RATES, FEE, 5)
    # 100 * 10, 100 * 9.5, and 200 * 9 = 1800 minus 0.25% = 1795.50
    assert values == pytest.approx([1000.0, 950.0, 1795.50])


def test_missing_rate_stops_the_whole_conversion() -> None:
    days = [date(2020, 1, 7), date(2020, 1, 20)]
    with pytest.raises(MissingRateError):
        daily_values_in_sek(days, [100.0, 100.0], RATE_DAYS, RATES, FEE, 5)


def test_changing_a_later_rate_never_changes_earlier_values() -> None:
    days = [date(2020, 1, 2), date(2020, 1, 6), date(2020, 1, 7)]
    usd = [100.0, 100.0, 200.0]
    original = daily_values_in_sek(days, usd, RATE_DAYS, RATES, FEE, 5)
    changed = daily_values_in_sek(days, usd, RATE_DAYS, [10.0, 9.5, 50.0], FEE, 5)
    assert changed[:2] == original[:2]
    assert changed[2] != original[2]


def test_different_lengths_are_refused() -> None:
    with pytest.raises(ValueError):
        find_rate(RATE_DAYS, [10.0], date(2020, 1, 3), 5)
    with pytest.raises(ValueError):
        daily_values_in_sek([date(2020, 1, 2)], [], RATE_DAYS, RATES, FEE, 5)
