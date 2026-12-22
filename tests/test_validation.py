"""Tests for the data checks, using small made-up series."""

from datetime import date

import pandas as pd
import pytest

from vega.data import Snapshot
from vega.validation import (
    CLOSE_TO_CLOSE,
    CLOSE_TO_OPEN,
    OPEN_IS_PREVIOUS_CLOSE,
    OPEN_TO_CLOSE,
    ValidationError,
    check_adjustment,
    check_dates,
    check_open_close_in_range,
    check_price_values,
    check_rate_age,
    check_rate_values,
    check_sessions,
    find_doubtful_days,
    find_price_moves,
    find_rate_moves,
    nyse_sessions,
    open_quality_by_year,
    stop_if_unusable,
    validate_snapshot,
)

# Thursday, Friday, Monday
DAY_1 = date(2020, 1, 2)
DAY_2 = date(2020, 1, 3)
DAY_3 = date(2020, 1, 6)
DAYS = [DAY_1, DAY_2, DAY_3]


def make_prices(
    opens: list[float], closes: list[float], days: list[date] = DAYS
) -> pd.DataFrame:
    """Prices without dividends. High and low are always wide enough."""
    prices = pd.DataFrame({"date": pd.to_datetime(days), "open": opens, "close": closes})
    prices["high"] = 1000.0
    prices["low"] = 1.0
    prices["adj_close"] = prices["close"]
    prices["adj_open"] = prices["open"]
    prices["volume"] = 1000.0
    return prices


def make_dividends(days: list[date], amounts: list[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {"date": pd.to_datetime(days), "amount": pd.Series(amounts, dtype="float64")}
    )


def make_rates(values: list[float]) -> pd.DataFrame:
    return pd.DataFrame({"date": pd.to_datetime(DAYS), "sek_per_usd": values})


def make_snapshot(prices: pd.DataFrame, rates: pd.DataFrame) -> Snapshot:
    return Snapshot(prices, make_dividends([], []), rates, DAY_1, DAY_3)


def test_good_data_has_no_problems() -> None:
    snapshot = make_snapshot(
        make_prices([100.0, 101.0, 102.0], [101.0, 102.0, 103.0]),
        make_rates([9.0, 9.1, 9.2]),
    )
    problems = validate_snapshot(snapshot, stop_move=0.15, max_fx_age_days=5)
    assert problems == []
    stop_if_unusable(problems)


def test_nyse_sessions_skip_weekends_holidays_and_special_closures() -> None:
    assert nyse_sessions(date(2001, 9, 10), date(2001, 9, 17)) == [
        date(2001, 9, 10),
        date(2001, 9, 17),
    ]
    assert nyse_sessions(date(2020, 1, 1), DAY_3) == DAYS


def test_missing_and_unexpected_days_stop_the_run() -> None:
    saturday = date(2020, 1, 4)
    problems = check_sessions([DAY_1, DAY_3, saturday], DAYS)
    assert len(problems) == 2
    assert (problems[0].day, problems[0].check) == (DAY_2, "missing day")
    assert (problems[1].day, problems[1].check) == (saturday, "unexpected day")
    assert problems[0].stops_run and problems[1].stops_run


def test_duplicate_and_unordered_days_stop_the_run() -> None:
    problems = check_dates("SPY", [DAY_1, DAY_1, DAY_3, DAY_2])
    assert len(problems) == 2
    assert (problems[0].day, problems[0].check) == (DAY_1, "duplicate day")
    assert (problems[1].day, problems[1].check) == (DAY_2, "wrong order")
    assert problems[0].stops_run and problems[1].stops_run


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
@pytest.mark.parametrize("column", ["open", "close", "adj_close"])
def test_bad_trading_price_stops_the_run(column: str, bad: float) -> None:
    prices = make_prices([100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    prices.loc[1, column] = bad
    problems = check_price_values(prices)
    assert len(problems) == 1
    assert problems[0].day == DAY_2
    assert problems[0].stops_run


@pytest.mark.parametrize("column", ["high", "low", "volume"])
def test_bad_value_not_used_for_trading_is_only_reported(column: str) -> None:
    prices = make_prices([100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    prices.loc[1, column] = 0.0
    problems = check_price_values(prices)
    assert len(problems) == 1
    assert not problems[0].stops_run


def test_open_and_close_outside_low_and_high_are_reported() -> None:
    prices = make_prices([100.0, 89.0, 100.0], [100.0, 100.0, 111.0])
    prices["low"] = 90.0
    prices["high"] = 110.0
    before = prices.copy()

    problems = check_open_close_in_range(prices)

    assert len(problems) == 2
    assert problems[0].day == DAY_2
    assert problems[0].detail.startswith("open 89")
    assert problems[1].day == DAY_3
    assert problems[1].detail.startswith("close 111")
    assert not problems[0].stops_run
    # Nothing may be fixed silently.
    pd.testing.assert_frame_equal(prices, before)


def test_open_exactly_at_the_low_or_high_is_fine() -> None:
    prices = make_prices([90.0, 110.0, 100.0], [110.0, 90.0, 100.0])
    prices["low"] = 90.0
    prices["high"] = 110.0
    assert check_open_close_in_range(prices) == []


def test_correct_dividend_adjustment_is_accepted() -> None:
    # A dividend of 2 on day 2, after a close of 100. By hand, day 1 is
    # adjusted by 1 - 2/100 = 0.98, so 100 becomes 98.
    prices = make_prices([100.0, 98.0, 98.0], [100.0, 98.0, 98.0])
    prices["adj_close"] = [98.0, 98.0, 98.0]
    assert check_adjustment(prices, make_dividends([DAY_2], [2.0])) == []


def test_wrong_dividend_adjustment_is_reported() -> None:
    prices = make_prices([100.0, 98.0, 98.0], [100.0, 98.0, 98.0])
    # Not adjusted at all, although a dividend was paid.
    problems = check_adjustment(prices, make_dividends([DAY_2], [2.0]))
    assert len(problems) == 1
    assert problems[0].day == DAY_2


def test_adjustment_without_a_dividend_is_reported() -> None:
    prices = make_prices([100.0, 100.0, 100.0], [100.0, 100.0, 100.0])
    prices["adj_close"] = [98.0, 98.0, 100.0]
    problems = check_adjustment(prices, make_dividends([], []))
    assert len(problems) == 1
    assert problems[0].day == DAY_3


def test_moves_use_three_measures_with_the_right_sizes() -> None:
    # Day 2: close to open 100 -> 110 is +10%, open to close 110 -> 99 is
    # -10%, close to close 100 -> 99 is only -1%.
    # Day 3: close to close 99 -> 108.9 is +10%, close to open is 0%,
    # open to close 99 -> 108.9 is +10%.
    prices = make_prices([100.0, 110.0, 99.0], [100.0, 99.0, 108.9])
    moves = find_price_moves(prices, 0.07)

    found = []
    for move in moves:
        found.append((move.day, move.measure, round(move.size, 10)))
    assert found == [
        (DAY_2, CLOSE_TO_OPEN, 0.10),
        (DAY_2, OPEN_TO_CLOSE, -0.10),
        (DAY_3, CLOSE_TO_CLOSE, 0.10),
        (DAY_3, OPEN_TO_CLOSE, 0.10),
    ]


def test_move_exactly_at_the_limit_is_not_listed() -> None:
    # 100 -> 125 is exactly 25%, which floating point stores exactly.
    prices = make_prices([100.0, 100.0, 125.0], [100.0, 100.0, 125.0])
    assert find_price_moves(prices, 0.25) == []
    assert len(find_price_moves(prices, 0.24)) == 2


def test_extreme_price_move_stops_the_run() -> None:
    snapshot = make_snapshot(
        make_prices([100.0, 100.0, 100.0], [100.0, 100.0, 80.0]),
        make_rates([9.0, 9.0, 9.0]),
    )
    problems = validate_snapshot(snapshot, stop_move=0.15, max_fx_age_days=5)
    with pytest.raises(ValidationError, match="extreme move"):
        stop_if_unusable(problems)


def test_move_between_review_and_stop_limits_does_not_stop_the_run() -> None:
    snapshot = make_snapshot(
        make_prices([100.0, 100.0, 100.0], [100.0, 100.0, 90.0]),
        make_rates([9.0, 9.0, 9.0]),
    )
    problems = validate_snapshot(snapshot, stop_move=0.15, max_fx_age_days=5)
    stop_if_unusable(problems)
    assert len(find_price_moves(snapshot.prices, 0.07)) == 2


def test_rate_moves_and_bad_rates() -> None:
    moves = find_rate_moves(make_rates([10.0, 9.0, 9.0]), 0.07)
    assert len(moves) == 1
    assert moves[0].day == DAY_2
    assert round(moves[0].size, 10) == -0.10

    problems = check_rate_values(make_rates([10.0, 0.0, float("nan")]))
    assert len(problems) == 2
    assert problems[0].stops_run and problems[1].stops_run


def test_rate_may_be_five_days_old_but_not_six() -> None:
    rate_days = [date(2020, 1, 1)]
    assert check_rate_age(rate_days, [date(2020, 1, 6)], 5) == []
    assert len(check_rate_age(rate_days, [date(2020, 1, 7)], 5)) == 1


def test_later_rate_is_never_used() -> None:
    problems = check_rate_age([DAY_2], [DAY_1, DAY_2], 5)
    assert len(problems) == 1
    assert problems[0].day == DAY_1


def test_doubtful_days_list_every_reason() -> None:
    # Day 2: open 100 equals the previous close, then +10% to the close, which
    # is also +10% close to close. Day 3: nothing unusual.
    prices = make_prices([99.0, 100.0, 111.0], [100.0, 110.0, 112.0])
    assert find_doubtful_days(prices, 0.07) == {
        DAY_2: [
            OPEN_IS_PREVIOUS_CLOSE,
            "large move, close to close: +10.00%",
            "large move, open to close: +10.00%",
        ]
    }


def test_doubtful_open_uses_raw_prices_not_adjusted() -> None:
    # The raw open equals the raw previous close. The adjusted prices differ,
    # as they do on a dividend day.
    prices = make_prices([99.0, 100.0, 101.5], [100.0, 101.0, 102.0])
    prices["adj_close"] = [98.0, 101.0, 102.0]
    assert find_doubtful_days(prices, 0.07) == {DAY_2: [OPEN_IS_PREVIOUS_CLOSE]}


def test_open_quality_by_year() -> None:
    days = [date(2019, 12, 30), date(2019, 12, 31), DAY_1, DAY_2]
    # 2019-12-31: open 100 equals the previous close.
    # 2020-01-02: open 102 after a close of 100 is a move of 2%.
    # 2020-01-03: open 96 after a close of 100 is a move of 4%, at the low.
    prices = make_prices([99.0, 100.0, 102.0, 96.0], [100.0, 100.0, 100.0, 98.0], days)
    prices.loc[3, "low"] = 96.0
    rows = open_quality_by_year(prices).to_dict("records")

    assert len(rows) == 2
    assert rows[0]["year"] == 2019
    assert rows[0]["days"] == 1
    assert rows[0]["open_is_previous_close"] == 1
    assert rows[0]["open_is_previous_close_share"] == 1.0
    assert rows[1]["year"] == 2020
    assert rows[1]["days"] == 2
    assert rows[1]["open_is_previous_close"] == 0
    assert rows[1]["open_is_high_or_low_share"] == 0.5
    assert round(rows[1]["median_overnight_move"], 10) == 0.03
