"""Calculate results. The exact definitions are in docs/evaluation.md.

A metric that cannot be calculated is None, never 0.
"""

import math
import statistics
from dataclasses import dataclass
from datetime import date

from vega.execution import DAYS_PER_YEAR, FINAL_SALE, Trade

AVERAGE_DAYS_PER_YEAR = 365.25
TRADING_DAYS_PER_YEAR = 252

# Daily returns that differ less than this only differ by rounding errors.
SMALLEST_DEVIATION = 1e-12


@dataclass(frozen=True)
class Metrics:
    total_return: float | None
    yearly_return: float | None
    sharpe: float | None
    max_drawdown: float | None


@dataclass(frozen=True)
class TradeSummary:
    signal_trades: int
    final_sales: int
    fees: float
    spread_costs: float
    total_costs: float


def calculate_metrics(
    starting_value: float,
    days: list[date],
    daily_values: list[float],
    yearly_cash_rate: float,
) -> Metrics:
    """Calculate all metrics. daily_values has one value per day."""
    if len(days) != len(daily_values):
        raise ValueError("There must be exactly one value per day")
    values = [starting_value] + daily_values
    for value in values:
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"An account value must be above 0, got {value}")

    total = None
    yearly = None
    if len(values) >= 2:
        total = values[-1] / values[0] - 1
        years = years_between(days[0], days[-1])
        yearly = yearly_return(values[0], values[-1], years)

    # Calendar days that cash earned interest before each value. The first
    # value of the first day comes after no nights at all.
    cash_days = []
    for i in range(len(days)):
        if i == 0:
            cash_days.append(0)
        else:
            cash_days.append((days[i] - days[i - 1]).days)
    excess_returns = []
    for i in range(1, len(values)):
        cash_return = yearly_cash_rate * cash_days[i - 1] / DAYS_PER_YEAR
        excess_returns.append(values[i] / values[i - 1] - 1 - cash_return)

    return Metrics(
        total_return=total,
        yearly_return=yearly,
        sharpe=sharpe_ratio(excess_returns),
        max_drawdown=max_drawdown(values),
    )


def years_between(first_day: date, last_day: date) -> float:
    return (last_day - first_day).days / AVERAGE_DAYS_PER_YEAR


def yearly_return(first_value: float, last_value: float, years: float) -> float | None:
    """The same growth every year that would give the total growth."""
    if years <= 0:
        return None
    return (last_value / first_value) ** (1 / years) - 1


def max_drawdown(values: list[float]) -> float | None:
    """The largest fall from an earlier peak, as a positive share."""
    if len(values) < 2:
        return None
    peak = values[0]
    largest_fall = 0.0
    for value in values:
        if value > peak:
            peak = value
        fall = (peak - value) / peak
        if fall > largest_fall:
            largest_fall = fall
    return largest_fall


def sharpe_ratio(excess_returns: list[float]) -> float | None:
    """Average daily return above cash, compared with how much it varies."""
    if len(excess_returns) < 2:
        return None
    # stdev is the sample standard deviation: it divides by the count minus one.
    deviation = statistics.stdev(excess_returns)
    if deviation < SMALLEST_DEVIATION:
        return None
    average = statistics.mean(excess_returns)
    return average / deviation * math.sqrt(TRADING_DAYS_PER_YEAR)


def summarize_trades(trades: list[Trade]) -> TradeSummary:
    """Count trades and add up brokerage fees and spread, in USD."""
    signal_trades = 0
    final_sales = 0
    fees = 0.0
    spread_costs = 0.0
    for trade in trades:
        if trade.reason == FINAL_SALE:
            final_sales += 1
        else:
            signal_trades += 1
        fees += trade.fee
        spread_costs += trade.spread_cost
    return TradeSummary(
        signal_trades, final_sales, fees, spread_costs, fees + spread_costs
    )


def percent_text(value: float | None) -> str:
    if value is None:
        return "cannot be calculated"
    return f"{value:.2%}"


def number_text(value: float | None) -> str:
    if value is None:
        return "cannot be calculated"
    return f"{value:.3f}"
