"""Step through the days one at a time and simulate one portfolio.

The strategy and buy-and-hold use exactly the same code. Only their signals
differ.
"""

import math
from dataclasses import dataclass
from datetime import date

from vega.costs import Costs
from vega.execution import (
    Portfolio,
    Trade,
    add_interest,
    close_position,
    execute_order,
    plan_orders,
)
from vega.strategy import Signal


@dataclass(frozen=True)
class DailyValue:
    """The account at the end of one day, after that day's trades."""

    day: date
    cash: float
    shares: float
    close: float
    value: float


@dataclass(frozen=True)
class BacktestResult:
    starting_cash: float
    daily_values: list[DailyValue]
    portfolio: Portfolio
    total_interest: float


@dataclass(frozen=True)
class FlaggedTrade:
    trade: Trade
    reasons: list[str]


def find_start_day(days: list[date], signals: list[Signal | None]) -> date:
    """The first day that can trade: the day after the first signal."""
    if len(days) != len(signals):
        raise ValueError("There must be exactly one signal per day")
    for i in range(1, len(days)):
        if signals[i - 1] is not None:
            return days[i]
    raise ValueError("Too few days: there is no trading day after a first signal")


def buy_and_hold_signals(day_count: int) -> list[Signal | None]:
    """The benchmark is a strategy that always says hold."""
    signals: list[Signal | None] = []
    for _ in range(day_count):
        signals.append(Signal.HOLD)
    return signals


def run_backtest(
    days: list[date],
    opens: list[float],
    closes: list[float],
    signals: list[Signal | None],
    start_day: date,
    starting_cash: float,
    costs: Costs,
    yearly_interest_rate: float,
) -> BacktestResult:
    """Simulate from the open of start_day to the final sale at the last close.

    Days before start_day are only used for the signal from the day before it.
    """
    _check_input(days, opens, closes, signals)
    if start_day not in days:
        raise ValueError(f"The start day {start_day} is not a trading day")
    start = days.index(start_day)
    orders = plan_orders(days, signals)
    if orders[start] is None:
        raise ValueError(f"There is no signal from the day before {start_day}")

    portfolio = Portfolio(cash=starting_cash)
    daily_values = []
    total_interest = 0.0
    last = len(days) - 1

    for i in range(start, len(days)):
        # 1. Interest on cash held since the previous trading day.
        if i > start:
            total_interest += add_interest(
                portfolio, yearly_interest_rate, days[i - 1], days[i]
            )
        # 2. At the open, trade on the previous day's signal.
        order = orders[i]
        if order is not None:
            execute_order(portfolio, order, opens[i], costs)
        # 3. On the last day, sell everything at the close.
        if i == last:
            close_position(portfolio, days[i], closes[i], costs)
        # 4. Record what the account is worth at the close.
        daily_values.append(
            DailyValue(
                day=days[i],
                cash=portfolio.cash,
                shares=portfolio.shares,
                close=closes[i],
                value=portfolio.cash + portfolio.shares * closes[i],
            )
        )

    return BacktestResult(starting_cash, daily_values, portfolio, total_interest)


def flag_trades(
    trades: list[Trade], doubtful_days: dict[date, list[str]]
) -> list[FlaggedTrade]:
    """List the trades made on days with doubtful prices.

    This only reports. The trades still count in the result.
    """
    flagged = []
    for trade in trades:
        if trade.trade_day in doubtful_days:
            flagged.append(FlaggedTrade(trade, doubtful_days[trade.trade_day]))
    return flagged


def _check_input(
    days: list[date],
    opens: list[float],
    closes: list[float],
    signals: list[Signal | None],
) -> None:
    if not len(days) == len(opens) == len(closes) == len(signals):
        raise ValueError("Days, opens, closes and signals must have the same length")
    for i in range(1, len(days)):
        if days[i] <= days[i - 1]:
            raise ValueError(f"Days are not in order: {days[i - 1]}, {days[i]}")
    for i in range(len(days)):
        for price in [opens[i], closes[i]]:
            if not math.isfinite(price) or price <= 0:
                raise ValueError(f"Bad price on {days[i]}: {price}")
