"""Returns after a report, with made-up prices calculated by hand."""

from datetime import date, datetime, timedelta, timezone

import pytest

from vega_llm.returns import (
    DayPrice, PriceHistory, ReturnError, Window, calculate, find_window,
)
from vega_llm.timing import load_trading_days

DAYS = load_trading_days(date(2025, 1, 2), date(2025, 7, 31))
BEFORE = date(2025, 2, 3)
HELD = (date(2025, 2, 4), date(2025, 2, 5), date(2025, 2, 6), date(2025, 2, 7), date(2025, 2, 10))
WINDOW = Window(BEFORE, HELD)


def at(day: int, hour: int, minute: int, month: int = 2) -> datetime:
    """A New York winter time, which is UTC minus 5 hours."""
    return datetime(2025, month, day, hour, minute, tzinfo=timezone(timedelta(hours=-5)))


def flat(open_price: float, close: float, adjusted: float | None = None) -> DayPrice:
    adj_close = close if adjusted is None else adjusted
    return DayPrice(BEFORE, open_price, max(open_price, close), min(open_price, close), close,
                    adj_close)


def history(prices: list[DayPrice], days=(BEFORE,) + HELD, dividends=None, splits=None):
    table = {}
    for day, price in zip(days, prices):
        table[day] = price
    return PriceHistory("TEST", table, dividends or {}, splits or {})


# SPY: 100 before, opens at 101, ends at 103.02: +1% at the open, +2% afterwards.
SPY = history([flat(100, 100), flat(101, 101), flat(101, 101), flat(101, 101), flat(101, 101),
               flat(101, 103.02)])
# The stock: 50 before, opens at 55, ends at 57.2: +10% at the open, +4% afterwards.
STOCK = [flat(50, 50), flat(55, 56), flat(56, 56), flat(56, 56), flat(56, 56), flat(56, 57.2)]


@pytest.mark.parametrize(
    "accepted, before, entry",
    [
        (at(4, 7, 0), date(2025, 2, 3), date(2025, 2, 4)),  # before the open
        (at(4, 9, 29), date(2025, 2, 3), date(2025, 2, 4)),
        (at(4, 9, 30), date(2025, 2, 3), date(2025, 2, 5)),  # exactly at the open
        (at(4, 12, 0), date(2025, 2, 3), date(2025, 2, 5)),  # during the day
        (at(4, 15, 59), date(2025, 2, 3), date(2025, 2, 5)),
        (at(4, 16, 0), date(2025, 2, 4), date(2025, 2, 5)),  # exactly at the close
        (at(7, 17, 0), date(2025, 2, 7), date(2025, 2, 10)),  # Friday evening
        (at(14, 8, 0), date(2025, 2, 13), date(2025, 2, 14)),
        (at(14, 17, 0), date(2025, 2, 14), date(2025, 2, 18)),  # Monday is a holiday
    ],
)
def test_the_right_days_are_used(accepted: datetime, before: date, entry: date) -> None:
    window = find_window(accepted, DAYS)
    assert window.close_before == before
    assert window.days[0] == entry
    assert len(window.days) == 5


def test_summer_time_and_short_days() -> None:
    # 9:15 in New York in June is 13:15 UTC, before the open.
    june = find_window(datetime(2025, 6, 10, 13, 15, tzinfo=timezone.utc), DAYS)
    assert june.days[0] == date(2025, 6, 10)
    # July 3 closed at 13:00 New York time, so 13:30 is after the close.
    july = find_window(datetime(2025, 7, 3, 17, 30, tzinfo=timezone.utc), DAYS)
    assert (july.close_before, july.days[0]) == (date(2025, 7, 3), date(2025, 7, 7))


def test_a_calendar_that_is_too_short_is_refused() -> None:
    with pytest.raises(ReturnError):
        find_window(at(28, 8, 0, month=7), DAYS[:-2])
    with pytest.raises(ReturnError):
        find_window(at(2, 8, 0, month=1), DAYS)


def test_return_and_reaction_above_spy() -> None:
    found = calculate(history(STOCK), SPY, WINDOW)
    assert found.above_spy == pytest.approx(0.04 - 0.02)
    assert found.first_reaction == pytest.approx(0.10 - 0.01)
    assert (found.missing, found.notes) == (None, ())


def test_a_dividend_during_the_5_days_counts() -> None:
    # $1.10 is paid on day 3. The close before it was 56, so earlier adjusted prices are
    # multiplied by 1 - 1.1 / 56.
    factor = 1 - 1.1 / 56
    prices = [flat(50, 50, 50 * factor), flat(55, 56, 56 * factor), flat(56, 56, 56 * factor),
              flat(54.9, 54.9), flat(54.9, 54.9), flat(54.9, 56.1)]
    found = calculate(history(prices, dividends={HELD[2]: 1.1}), SPY, WINDOW)
    # 56.1 / (55 x factor) - 1 = 4.044%. The simple sum, (56.1 + 1.1) / 55, gives 4.0%.
    assert found.above_spy == pytest.approx(0.040438 - 0.02, abs=1e-5)
    assert found.first_reaction == pytest.approx(0.09)


def test_a_dividend_on_the_entry_day_only_changes_the_reaction() -> None:
    # $1 is paid on the entry day: 50 becomes 49 without any real loss.
    prices = [flat(50, 50, 49), flat(49, 49), flat(49, 49), flat(49, 49), flat(49, 49),
              flat(49, 49)]
    found = calculate(history(prices, dividends={HELD[0]: 1.0}), SPY, WINDOW)
    assert found.first_reaction == pytest.approx(0 - 0.01)
    assert found.above_spy == pytest.approx(0 - 0.02)


def test_wrong_adjusted_prices_are_not_used() -> None:
    found = calculate(history(STOCK, dividends={HELD[2]: 5.0}), SPY, WINDOW)
    assert found.above_spy is None
    assert "don't match the dividends" in found.missing


def test_a_split_is_noted() -> None:
    found = calculate(history(STOCK, splits={HELD[1]: "2:1"}), SPY, WINDOW)
    assert found.above_spy == pytest.approx(0.02)
    assert found.notes == ("split 2:1 on 2025-02-05",)


def test_a_stock_that_stops_trading_is_sold_at_its_last_close() -> None:
    found = calculate(history(STOCK[:3]), SPY, WINDOW)
    # Sold at 56 on day 2: 56 / 55 - 1 = 1.818%. SPY still counts all 5 days.
    assert found.above_spy == pytest.approx(0.0181818 - 0.02, abs=1e-6)
    assert found.notes == ("stopped trading, sold at the close on 2025-02-05",)


def test_a_hole_in_the_data_is_not_taken_for_a_delisting() -> None:
    later = date(2025, 2, 11)
    found = calculate(history(STOCK, days=(BEFORE,) + HELD[:4] + (later,)), SPY, WINDOW)
    assert found.above_spy is None
    assert "exit day" in found.missing


@pytest.mark.parametrize(
    "position, bad, reason",
    [
        (0, DayPrice(BEFORE, None, None, None, None, None), "the day before"),
        (1, DayPrice(BEFORE, 0, 56, 0, 56, 56), "the entry day"),
        (1, DayPrice(BEFORE, 60, 56, 55, 56, 56), "the entry day"),  # open above the high
        (5, DayPrice(BEFORE, 56, 58, 55, float("nan"), 57), "the exit day"),
    ],
)
def test_bad_prices_give_a_reason(position: int, bad: DayPrice, reason: str) -> None:
    prices = list(STOCK)
    prices[position] = bad
    found = calculate(history(prices), SPY, WINDOW)
    assert found.above_spy is None
    assert reason in found.missing


def test_a_company_without_prices_is_kept_with_a_reason() -> None:
    assert calculate(None, SPY, WINDOW).missing == "no price history found"


def test_missing_spy_prices_stop_everything() -> None:
    with pytest.raises(ReturnError, match="SPY"):
        calculate(history(STOCK), history(STOCK[:5]), WINDOW)


def test_large_moves_are_kept_but_noted() -> None:
    prices = list(STOCK)
    prices[5] = flat(56, 110)
    found = calculate(history(prices), SPY, WINDOW)
    assert found.above_spy == pytest.approx(1.0 - 0.02)
    assert "large move" in found.notes[0]
