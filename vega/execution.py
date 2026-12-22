"""Turn signals into simulated trades, with spread, fees and interest.

The portfolio is always either all in cash or all in shares. Shares may be
fractional.
"""

import math
from dataclasses import dataclass, field
from datetime import date

from vega.costs import Costs, brokerage_fee
from vega.strategy import Signal

BUY = "buy"
SELL = "sell"
DAYS_PER_YEAR = 365


@dataclass(frozen=True)
class Order:
    """What the strategy wants after signal_day, to be done on trade_day."""

    signal_day: date
    trade_day: date
    signal: Signal


@dataclass(frozen=True)
class Trade:
    signal_day: date
    trade_day: date
    side: str
    market_price: float  # the open, before the spread
    fill_price: float  # the price paid or received, after the spread
    shares: float
    value: float  # shares * fill_price, before the fee
    fee: float
    spread_cost: float
    cash_after: float


@dataclass(frozen=True)
class SkippedOrder:
    """An order that was wanted but could not be done."""

    signal_day: date
    trade_day: date
    side: str
    reason: str


@dataclass
class Portfolio:
    cash: float
    shares: float = 0.0
    trades: list[Trade] = field(default_factory=list)
    skipped_orders: list[SkippedOrder] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not math.isfinite(self.cash) or self.cash < 0:
            raise ValueError(f"Bad starting cash: {self.cash}")
        if not math.isfinite(self.shares) or self.shares < 0:
            raise ValueError(f"Bad starting shares: {self.shares}")


def plan_orders(days: list[date], signals: list[Signal | None]) -> list[Order | None]:
    """For each day, return the order to carry out at that day's open.

    The order comes from the previous trading day's signal. The first day has
    no earlier signal. The last day's signal has no next open, so it is left out.
    """
    if len(days) != len(signals):
        raise ValueError("There must be exactly one signal per day")
    orders: list[Order | None] = []
    for i in range(len(days)):
        if i == 0 or signals[i - 1] is None:
            orders.append(None)
        else:
            orders.append(Order(days[i - 1], days[i], signals[i - 1]))
    return orders


def execute_order(
    portfolio: Portfolio, order: Order, open_price: float, costs: Costs
) -> None:
    """Carry out one order at the open, if it requires a trade.

    Changes the portfolio and records the trade, or the reason for skipping it.
    """
    if order.trade_day <= order.signal_day:
        raise ValueError(
            f"Look-ahead: signal from {order.signal_day} cannot trade on {order.trade_day}"
        )
    if not math.isfinite(open_price) or open_price <= 0:
        raise ValueError(f"Bad open price on {order.trade_day}: {open_price}")

    if order.signal == Signal.HOLD and portfolio.shares == 0:
        _buy_all_in(portfolio, order, open_price, costs)
    elif order.signal == Signal.CASH and portfolio.shares > 0:
        _sell_everything(portfolio, order, open_price, costs)


def add_interest(
    portfolio: Portfolio, yearly_rate: float, from_day: date, to_day: date
) -> float:
    """Add interest for every calendar day between two trading days.

    Must be called before the trade on to_day, because the cash was held until
    then. Returns the interest that was added.
    """
    if to_day <= from_day:
        raise ValueError(f"Interest needs a later day: {from_day} to {to_day}")
    if not math.isfinite(yearly_rate) or yearly_rate < 0:
        raise ValueError(f"Bad interest rate: {yearly_rate}")
    calendar_days = (to_day - from_day).days
    interest = portfolio.cash * yearly_rate * calendar_days / DAYS_PER_YEAR
    portfolio.cash += interest
    return interest


def _buy_all_in(
    portfolio: Portfolio, order: Order, open_price: float, costs: Costs
) -> None:
    # Trade value plus fee must equal the cash. The fee is the larger of the
    # percentage and the minimum, so the value is the smaller of these two.
    value_with_percentage_fee = portfolio.cash / (1 + costs.brokerage_rate)
    value_with_minimum_fee = portfolio.cash - costs.minimum_fee_usd
    value = min(value_with_percentage_fee, value_with_minimum_fee)
    if value <= 0:
        _skip(portfolio, order, BUY, f"cash {portfolio.cash:.2f} does not cover the fee")
        return

    # Half the spread is paid when buying, the other half when selling.
    fill_price = open_price * (1 + costs.spread_rate / 2)
    shares = value / fill_price
    fee = brokerage_fee(value, costs)
    # All cash is spent by design. Setting exactly 0 removes any tiny rounding
    # error, which could otherwise leave cash just below zero.
    portfolio.cash = 0.0
    portfolio.shares = shares
    _record_trade(portfolio, order, BUY, open_price, fill_price, shares, fee)


def _sell_everything(
    portfolio: Portfolio, order: Order, open_price: float, costs: Costs
) -> None:
    shares = portfolio.shares
    fill_price = open_price * (1 - costs.spread_rate / 2)
    value = shares * fill_price
    fee = brokerage_fee(value, costs)
    cash_after = portfolio.cash + value - fee
    if cash_after < 0:
        _skip(portfolio, order, SELL, f"sale value {value:.2f} does not cover the fee")
        return

    portfolio.cash = cash_after
    portfolio.shares = 0.0
    _record_trade(portfolio, order, SELL, open_price, fill_price, shares, fee)


def _record_trade(
    portfolio: Portfolio,
    order: Order,
    side: str,
    open_price: float,
    fill_price: float,
    shares: float,
    fee: float,
) -> None:
    portfolio.trades.append(
        Trade(
            signal_day=order.signal_day,
            trade_day=order.trade_day,
            side=side,
            market_price=open_price,
            fill_price=fill_price,
            shares=shares,
            value=shares * fill_price,
            fee=fee,
            spread_cost=shares * abs(fill_price - open_price),
            cash_after=portfolio.cash,
        )
    )


def _skip(portfolio: Portfolio, order: Order, side: str, reason: str) -> None:
    portfolio.skipped_orders.append(
        SkippedOrder(order.signal_day, order.trade_day, side, reason)
    )
