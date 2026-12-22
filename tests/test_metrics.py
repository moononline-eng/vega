"""Tests for every metric, using made-up values only."""

import math
import random
from datetime import date, timedelta

import pytest

from vega.backtest import buy_and_hold_signals, run_backtest
from vega.costs import Costs
from vega.currency import daily_values_in_sek, sek_to_usd
from vega.metrics import (
    calculate_metrics,
    max_drawdown,
    number_text,
    percent_text,
    sharpe_ratio,
    summarize_trades,
    yearly_return,
    years_between,
)

THURSDAY = date(2020, 1, 2)
FRIDAY = date(2020, 1, 3)
MONDAY = date(2020, 1, 6)
TUESDAY = date(2020, 1, 7)
DAYS = [THURSDAY, FRIDAY, MONDAY, TUESDAY]


# --- Hand-calculated examples from the user ---


def test_users_drawdown_example() -> None:
    assert max_drawdown([100.0, 120.0, 90.0, 110.0]) == pytest.approx(0.25)


def test_users_yearly_return_example() -> None:
    assert yearly_return(10000.0, 12100.0, 2.0) == pytest.approx(0.10)


def test_users_sharpe_example() -> None:
    # Average 0.005. Squared distances add up to 0.0005, divided by 3, square
    # root = 0.0129099. 0.005 / 0.0129099 * sqrt(252) = 6.1482
    sharpe = sharpe_ratio([0.01, -0.01, 0.02, 0.0])
    assert sharpe == pytest.approx(6.148, abs=0.0005)


def test_users_sharpe_example_from_account_values() -> None:
    values = [101.0, 101.0 * 0.99, 101.0 * 0.99 * 1.02, 101.0 * 0.99 * 1.02]
    metrics = calculate_metrics(100.0, DAYS, values, 0.0)
    assert metrics.sharpe == pytest.approx(6.148, abs=0.0005)


# --- Drawdown ---


def test_starting_cash_can_be_the_peak() -> None:
    metrics = calculate_metrics(100.0, DAYS, [80.0, 85.0, 90.0, 95.0], 0.0)
    assert metrics.max_drawdown == pytest.approx(0.20)


def test_drawdown_is_the_largest_fall_not_the_last_or_the_total() -> None:
    # 200 -> 150 is 25%. 300 -> 240 is 20%, although it is more money.
    values = [100.0, 200.0, 150.0, 300.0, 240.0, 290.0]
    assert max_drawdown(values) == pytest.approx(0.25)


def test_drawdown_never_uses_a_later_peak() -> None:
    assert max_drawdown([50.0, 100.0, 200.0]) == 0.0


# --- Returns ---


def test_first_days_loss_counts() -> None:
    metrics = calculate_metrics(100.0, DAYS, [90.0, 90.0, 90.0, 90.0], 0.0)
    assert metrics.total_return == pytest.approx(-0.10)


def test_years_come_from_calendar_days() -> None:
    # Four years always contain one leap day here: 1461 days / 365.25 = 4
    assert years_between(date(2001, 1, 1), date(2005, 1, 1)) == 4.0
    assert years_between(date(2001, 1, 1), date(2003, 1, 1)) == 730 / 365.25


def test_yearly_return_from_dates() -> None:
    # 1.1 ^ 4 = 1.4641
    metrics = calculate_metrics(
        10000.0, [date(2001, 1, 1), date(2005, 1, 1)], [10000.0, 14641.0], 0.0
    )
    assert metrics.total_return == pytest.approx(0.4641)
    assert metrics.yearly_return == pytest.approx(0.10)


def test_negative_yearly_return() -> None:
    # 0.9 ^ 2 = 0.81
    assert yearly_return(100.0, 81.0, 2.0) == pytest.approx(-0.10)


# --- Sharpe and the cash rate ---


def test_cash_rate_is_subtracted_per_calendar_day() -> None:
    # 3.65% per year is 0.01% per day: nothing on the first day, then 1, 3 and
    # 1 days. The returns are chosen so that the rest is +1%, -1%, +2%, 0%.
    values = []
    value = 100.0
    for daily_return in [0.01, -0.01 + 0.0001, 0.02 + 0.0003, 0.0 + 0.0001]:
        value *= 1 + daily_return
        values.append(value)
    metrics = calculate_metrics(100.0, DAYS, values, 0.0365)
    assert metrics.sharpe == pytest.approx(6.1482, abs=0.0001)


def test_cash_that_only_earns_the_cash_rate_has_no_sharpe() -> None:
    values = [1000.0, 1000.10, 1000.10 * 1.0003, 1000.10 * 1.0003 * 1.0001]
    metrics = calculate_metrics(1000.0, DAYS, values, 0.0365)
    assert metrics.sharpe is None


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_metrics_match_a_separate_calculation(seed: int) -> None:
    generator = random.Random(seed)
    days = []
    values = []
    value = 1000.0
    for i in range(500):
        value *= generator.uniform(0.97, 1.03)
        days.append(date(2000, 1, 1) + timedelta(days=i))
        values.append(value)
    metrics = calculate_metrics(1000.0, days, values, 0.0)

    everything = [1000.0] + values
    total = 0.0
    for i in range(500):
        total += everything[i + 1] / everything[i] - 1
    average = total / 500
    squares = 0.0
    for i in range(500):
        squares += (everything[i + 1] / everything[i] - 1 - average) ** 2
    expected_sharpe = average / math.sqrt(squares / 499) * math.sqrt(252)
    assert metrics.sharpe == pytest.approx(expected_sharpe)

    # Slow but simple: compare every value with every later value.
    expected_drawdown = 0.0
    for i in range(501):
        for j in range(i, 501):
            expected_drawdown = max(expected_drawdown, 1 - everything[j] / everything[i])
    assert metrics.max_drawdown == pytest.approx(expected_drawdown)


# --- Edge cases ---


def test_constant_values_have_no_sharpe_but_real_zeros() -> None:
    metrics = calculate_metrics(100.0, DAYS, [100.0, 100.0, 100.0, 100.0], 0.0)
    assert metrics.total_return == 0.0
    assert metrics.yearly_return == 0.0
    assert metrics.max_drawdown == 0.0
    assert metrics.sharpe is None


def test_only_the_starting_value_gives_no_metrics() -> None:
    metrics = calculate_metrics(100.0, [], [], 0.0)
    assert metrics.total_return is None
    assert metrics.yearly_return is None
    assert metrics.sharpe is None
    assert metrics.max_drawdown is None


def test_a_single_day_has_no_yearly_return_and_no_sharpe() -> None:
    metrics = calculate_metrics(100.0, [THURSDAY], [90.0], 0.0)
    assert metrics.total_return == pytest.approx(-0.10)
    assert metrics.max_drawdown == pytest.approx(0.10)
    assert metrics.yearly_return is None
    assert metrics.sharpe is None


def test_text_says_when_a_metric_cannot_be_calculated() -> None:
    assert percent_text(None) == "cannot be calculated"
    assert number_text(None) == "cannot be calculated"
    assert percent_text(0.0) == "0.00%"
    assert percent_text(-0.1234) == "-12.34%"
    assert number_text(6.1482) == "6.148"


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_bad_values_are_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="above 0"):
        calculate_metrics(100.0, [THURSDAY, FRIDAY], [100.0, bad], 0.0)


def test_different_lengths_are_refused() -> None:
    with pytest.raises(ValueError, match="one value per day"):
        calculate_metrics(100.0, [THURSDAY], [], 0.0)


# --- Together with the backtest ---


def test_whole_chain_from_sek_to_sek_by_hand() -> None:
    # 10,000 SEK at 10 = 1,000 USD, minus 0.25% = 997.50 USD.
    # Buy Friday at 100.01 with a fee of 1: 996.50 / 100.01 = 9.964004 shares.
    # Friday's close of 90: 896.7603 USD.
    # Final sale Monday at 110 * 0.9999 = 109.989: 1095.9308, fee 1.0959,
    # leaving 1094.8349 USD. At a rate of 9, minus 0.25%: 9828.8804 SEK.
    costs = Costs(0.001, 1.0, 0.0002, 0.0025)
    start_usd = sek_to_usd(10000.0, 10.0, costs.exchange_fee_rate)
    result = run_backtest(
        [THURSDAY, FRIDAY, MONDAY],
        [100.0, 100.0, 100.0],
        [100.0, 90.0, 110.0],
        buy_and_hold_signals(3),
        FRIDAY,
        start_usd,
        costs,
        0.0,
    )
    usd_values = []
    for daily in result.daily_values:
        usd_values.append(daily.value)
    assert usd_values == pytest.approx([896.7603, 1094.8349], abs=0.0001)

    days = [FRIDAY, MONDAY]
    usd = calculate_metrics(start_usd, days, usd_values, 0.0)
    # 1094.8349 / 997.50 - 1, and 1 - 896.7603 / 997.50
    assert usd.total_return == pytest.approx(0.097579, abs=0.000001)
    assert usd.max_drawdown == pytest.approx(0.100992, abs=0.000001)

    sek_values = daily_values_in_sek(days, usd_values, days, [10.0, 9.0], 0.0025, 5)
    assert sek_values == pytest.approx([8967.603, 9828.880], abs=0.001)
    sek = calculate_metrics(10000.0, days, sek_values, 0.0)
    assert sek.total_return == pytest.approx(-0.017112, abs=0.000001)
    assert sek.max_drawdown == pytest.approx(0.103240, abs=0.000001)

    # Spread: 9.964004 * 0.01 + 9.964004 * 0.011 = 0.209244
    summary = summarize_trades(result.portfolio.trades)
    assert (summary.signal_trades, summary.final_sales) == (1, 1)
    assert summary.fees == pytest.approx(2.095931, abs=0.000001)
    assert summary.spread_costs == pytest.approx(0.209244, abs=0.000001)
    assert summary.total_costs == pytest.approx(2.305175, abs=0.000001)


def test_no_trades_cost_nothing() -> None:
    summary = summarize_trades([])
    assert (summary.signal_trades, summary.final_sales) == (0, 0)
    assert summary.total_costs == 0.0
