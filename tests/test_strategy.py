"""Tests for the moving-average signal, using made-up prices only."""

import ast
import random
from pathlib import Path

import pytest

import vega.strategy
from vega.strategy import Signal, calculate_signals

HOLD = Signal.HOLD
CASH = Signal.CASH


def random_cents(seed: int, count: int, lowest: int, highest: int) -> list[int]:
    """Made-up prices in whole cents. The same seed gives the same prices."""
    generator = random.Random(seed)
    cents = []
    for _ in range(count):
        cents.append(generator.randint(lowest, highest))
    return cents


def to_dollars(cents: list[int]) -> list[float]:
    dollars = []
    for value in cents:
        dollars.append(value / 100)
    return dollars


def simple_signals(cents: list[int], days: int) -> list[Signal | None]:
    """A separate calculation in whole cents, which has no rounding at all.

    close > total / days is the same as close * days > total.
    """
    signals: list[Signal | None] = []
    for today in range(len(cents)):
        if today < days - 1:
            signals.append(None)
            continue
        total = 0
        for days_ago in range(days):
            total += cents[today - days_ago]
        if cents[today] * days > total:
            signals.append(HOLD)
        else:
            signals.append(CASH)
    return signals


# --- Hand-calculated ---


def test_hand_calculated_signals() -> None:
    # 3-day average by hand:
    # day 3: (10 + 11 + 12) / 3 = 11, close 12 is above -> hold
    # day 4: (11 + 12 + 10) / 3 = 11, close 10 is below -> cash
    # day 5: (12 + 10 + 11) / 3 = 11, close 11 is equal -> cash
    # day 6: (10 + 11 + 15) / 3 = 12, close 15 is above -> hold
    closes = [10.0, 11.0, 12.0, 10.0, 11.0, 15.0]
    assert calculate_signals(closes, 3) == [None, None, HOLD, CASH, CASH, HOLD]


# --- The 200-day boundary ---


def test_199_closes_give_no_signal() -> None:
    closes = [100.0] * 198 + [150.0]
    assert calculate_signals(closes, 200) == [None] * 199


def test_200_closes_give_the_first_signal() -> None:
    closes = [100.0] * 199 + [150.0]
    assert calculate_signals(closes, 200) == [None] * 199 + [HOLD]


def test_close_number_201_drops_the_first_close() -> None:
    # Closes 2 to 201 are 199 times 100 and then 101: the average is 100.005,
    # so 101 is above it. If the first close of 1000 were still included, the
    # average would be about 104.48 and the answer would be cash.
    closes = [1000.0] + [100.0] * 199 + [101.0]
    signals = calculate_signals(closes, 200)
    assert signals[199] == CASH
    assert signals[200] == HOLD


def test_no_closes_give_no_signals() -> None:
    assert calculate_signals([], 200) == []


# --- Above, below and equal ---


@pytest.mark.parametrize(
    "last_close, expected", [(100.01, HOLD), (99.99, CASH), (100.0, CASH)]
)
def test_one_cent_above_below_and_equal(last_close: float, expected: Signal) -> None:
    closes = [100.0] * 199 + [last_close]
    assert calculate_signals(closes, 200)[-1] == expected


def test_one_cent_above_still_counts_at_a_high_price() -> None:
    closes = [5000.0] * 199 + [5000.01]
    assert calculate_signals(closes, 200)[-1] == HOLD


@pytest.mark.parametrize("price", [0.1, 1.1, 33.33, 23.97536277770996, 100.0, 4999.99])
def test_constant_prices_always_mean_cash(price: float) -> None:
    signals = calculate_signals([price] * 1000, 200)
    assert signals == [None] * 199 + [CASH] * 801


def test_constant_prices_after_a_large_change_mean_cash() -> None:
    # A running average could carry a rounding error over from the old prices.
    closes = [98765.43] * 200 + [0.07] * 400
    signals = calculate_signals(closes, 200)
    assert signals[399:] == [CASH] * 201


def test_rounding_errors_cannot_turn_equal_into_above() -> None:
    # The average of price - step, price + step and price is exactly price,
    # but the computer cannot store most of these decimals exactly.
    simple_comparison_was_wrong = 0
    for price_cents in range(1000, 1200):
        for step_cents in range(1, 20):
            closes = to_dollars(
                [price_cents - step_cents, price_cents + step_cents, price_cents]
            )
            assert calculate_signals(closes, 3)[-1] == CASH
            if closes[2] > sum(closes) / 3:
                simple_comparison_was_wrong += 1
    # Proves that this test contains cases where rounding really matters.
    assert simple_comparison_was_wrong > 0


# --- Separate calculation ---


@pytest.mark.parametrize("days", [1, 2, 5, 20, 200])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_signals_match_a_separate_calculation(seed: int, days: int) -> None:
    cents = random_cents(seed, 1000, 9000, 11000)
    assert calculate_signals(to_dollars(cents), days) == simple_signals(cents, days)


def test_signals_match_when_many_closes_equal_the_average() -> None:
    # Only five possible prices, so equality happens often.
    cents = random_cents(4, 2000, 9998, 10002)
    equal_days = 0
    for i in range(4, len(cents)):
        if cents[i] * 5 == sum(cents[i - 4 : i + 1]):
            equal_days += 1
    assert equal_days > 100
    assert calculate_signals(to_dollars(cents), 5) == simple_signals(cents, 5)


# --- No look-ahead, and repeatable ---


def test_changing_future_prices_never_changes_earlier_signals() -> None:
    closes = to_dollars(random_cents(5, 300, 9000, 11000))
    original = calculate_signals(closes, 200)
    for today in range(len(closes)):
        for future_price in [0.01, 1000000.0]:
            changed = closes[: today + 1] + [future_price] * (len(closes) - today - 1)
            signals = calculate_signals(changed, 200)
            assert signals[: today + 1] == original[: today + 1]


def test_removing_future_prices_never_changes_earlier_signals() -> None:
    closes = to_dollars(random_cents(6, 300, 9000, 11000))
    original = calculate_signals(closes, 200)
    for count in range(len(closes) + 1):
        assert calculate_signals(closes[:count], 200) == original[:count]


def test_rescaling_all_prices_does_not_change_signals() -> None:
    # This is what a later dividend does to all earlier adjusted prices.
    cents = random_cents(7, 1000, 9998, 10002)
    closes = to_dollars(cents)
    scaled = []
    for close in closes:
        scaled.append(close * 0.9837)
    assert calculate_signals(scaled, 5) == calculate_signals(closes, 5)


def test_same_input_gives_same_output_and_is_not_changed() -> None:
    closes = to_dollars(random_cents(8, 500, 9000, 11000))
    before = closes.copy()
    assert calculate_signals(closes, 200) == calculate_signals(closes, 200)
    assert closes == before


# --- Invalid input ---


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_invalid_close_is_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="Close number 2"):
        calculate_signals([100.0, bad, 100.0], 2)


def test_invalid_number_of_days_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        calculate_signals([100.0], 0)


# --- The strategy is separate from everything else ---


def test_strategy_imports_no_other_project_code() -> None:
    source = Path(vega.strategy.__file__).read_text(encoding="utf-8")
    imported = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for name in node.names:
                imported.add(name.name)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {"math", "enum"}
