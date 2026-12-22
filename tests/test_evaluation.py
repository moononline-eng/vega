"""Tests for the user's success criterion, using made-up metrics only."""

from dataclasses import replace

import pytest

from vega.evaluation import Condition, check_criterion, criterion_passed
from vega.metrics import Metrics

# With this benchmark the limits are: drawdown 35%, yearly return 8%, Sharpe 0.5.
BENCHMARK = Metrics(total_return=1.0, yearly_return=0.10, sharpe=0.5, max_drawdown=0.50)
# Passes every condition with a wide margin.
GOOD = Metrics(total_return=1.0, yearly_return=0.10, sharpe=0.8, max_drawdown=0.20)


def passed(strategy: Metrics, benchmark: Metrics = BENCHMARK) -> list[bool]:
    results = []
    for condition in check_criterion(strategy, benchmark):
        results.append(condition.passed)
    return results


def test_good_strategy_passes_everything() -> None:
    assert passed(GOOD) == [True, True, True, True]
    assert criterion_passed(check_criterion(GOOD, BENCHMARK))


@pytest.mark.parametrize(
    "drawdown, expected", [(0.349999, True), (0.35, True), (0.350001, False)]
)
def test_condition_1_relative_drawdown(drawdown: float, expected: bool) -> None:
    result = passed(replace(GOOD, max_drawdown=drawdown))
    assert result == [expected, True, True, True]


@pytest.mark.parametrize(
    "yearly_return, expected", [(0.079999, False), (0.08, True), (0.080001, True)]
)
def test_condition_2_yearly_return(yearly_return: float, expected: bool) -> None:
    result = passed(replace(GOOD, yearly_return=yearly_return))
    assert result == [True, expected, True, True]


@pytest.mark.parametrize(
    "sharpe, expected", [(0.499999, False), (0.5, False), (0.500001, True)]
)
def test_condition_3_sharpe(sharpe: float, expected: bool) -> None:
    result = passed(replace(GOOD, sharpe=sharpe))
    assert result == [True, True, expected, True]


@pytest.mark.parametrize(
    "drawdown, expected", [(0.399999, True), (0.40, True), (0.400001, False)]
)
def test_condition_4_absolute_drawdown(drawdown: float, expected: bool) -> None:
    # Buy-and-hold falls 80% here, so condition 1 allows up to 56%.
    benchmark = replace(BENCHMARK, max_drawdown=0.80)
    result = passed(replace(GOOD, max_drawdown=drawdown), benchmark)
    assert result == [True, True, True, expected]


def test_rounding_errors_do_not_fail_a_result_exactly_at_the_limit() -> None:
    # The computer calculates 0.05 - 0.02 as slightly more than 0.03.
    assert 0.05 - 0.02 > 0.03
    benchmark = replace(BENCHMARK, yearly_return=0.05)
    assert passed(replace(GOOD, yearly_return=0.03), benchmark)[1]


def test_rounding_errors_do_not_turn_an_equal_sharpe_into_a_pass() -> None:
    assert 0.1 + 0.2 > 0.3
    benchmark = replace(BENCHMARK, sharpe=0.3)
    assert not passed(replace(GOOD, sharpe=0.1 + 0.2), benchmark)[2]


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"max_drawdown": None}, [False, True, True, False]),
        ({"yearly_return": None}, [True, False, True, True]),
        ({"sharpe": None}, [True, True, False, True]),
    ],
)
def test_missing_strategy_number_fails(change: dict, expected: list[bool]) -> None:
    assert passed(replace(GOOD, **change)) == expected


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"max_drawdown": None}, [False, True, True, True]),
        ({"yearly_return": None}, [True, False, True, True]),
        ({"sharpe": None}, [True, True, False, True]),
    ],
)
def test_missing_benchmark_number_fails(change: dict, expected: list[bool]) -> None:
    assert passed(GOOD, replace(BENCHMARK, **change)) == expected


def test_one_failed_condition_fails_the_whole_criterion() -> None:
    for failed in range(4):
        conditions = []
        for i in range(4):
            conditions.append(Condition("made up", i != failed))
        assert not criterion_passed(conditions)


def test_no_conditions_is_not_a_pass() -> None:
    assert not criterion_passed([])
