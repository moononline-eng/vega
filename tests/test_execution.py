"""Tests for costs, trades and interest, using made-up prices only."""

import random
from datetime import date
from pathlib import Path

import pytest

from vega.config import load_config
from vega.costs import Costs, brokerage_fee, costs_from_config, multiply_costs
from vega.execution import (
    BUY,
    FINAL_SALE,
    SELL,
    SIGNAL,
    Order,
    Portfolio,
    SafetyError,
    add_interest,
    buy,
    close_position,
    execute_order,
    plan_orders,
    sell,
)
from vega.strategy import Signal

HOLD = Signal.HOLD
CASH = Signal.CASH

THURSDAY = date(2020, 1, 2)
FRIDAY = date(2020, 1, 3)
MONDAY = date(2020, 1, 6)
TUESDAY = date(2020, 1, 7)

COSTS = Costs(
    brokerage_rate=0.001,
    minimum_fee_usd=1.0,
    spread_rate=0.0002,
    exchange_fee_rate=0.0025,
)
NO_COSTS = Costs(0.0, 0.0, 0.0, 0.0)

BUY_ORDER = Order(THURSDAY, FRIDAY, HOLD)
SELL_ORDER = Order(FRIDAY, MONDAY, CASH)


# --- Hand-calculated example from the user ---


def test_users_hand_calculated_example() -> None:
    portfolio = Portfolio(cash=1000.0)

    # Buy price 100 * 1.0001 = 100.01. The minimum fee of 1 applies.
    # Shares (1000 - 1) / 100.01 = 9.989001
    execute_order(portfolio, BUY_ORDER, 100.0, COSTS)
    assert portfolio.shares == pytest.approx(9.9890, abs=0.00005)
    assert portfolio.cash == 0.0

    # Sell price 110 * 0.9999 = 109.989. Value 9.989001 * 109.989 = 1098.680.
    # Fee 0.10% = 1.09868. Final cash 1097.5816.
    execute_order(portfolio, SELL_ORDER, 110.0, COSTS)
    assert portfolio.cash == pytest.approx(1097.58, abs=0.005)
    assert portfolio.shares == 0.0


def test_trade_list_of_the_example() -> None:
    portfolio = Portfolio(cash=1000.0)
    execute_order(portfolio, BUY_ORDER, 100.0, COSTS)
    execute_order(portfolio, SELL_ORDER, 110.0, COSTS)
    purchase, sale = portfolio.trades

    assert (purchase.signal_day, purchase.trade_day, purchase.side) == (THURSDAY, FRIDAY, BUY)
    assert purchase.market_price == 100.0
    assert purchase.fill_price == pytest.approx(100.01)
    assert purchase.value == pytest.approx(999.0)
    assert purchase.fee == 1.0
    # 9.989001 shares * 0.01
    assert purchase.spread_cost == pytest.approx(0.09989001)
    assert purchase.cash_after == 0.0
    assert (purchase.reason, sale.reason) == (SIGNAL, SIGNAL)

    assert (sale.signal_day, sale.trade_day, sale.side) == (FRIDAY, MONDAY, SELL)
    assert sale.market_price == 110.0
    assert sale.fill_price == pytest.approx(109.989)
    assert sale.shares == purchase.shares
    assert sale.value == pytest.approx(1098.680232, abs=0.00001)
    assert sale.fee == pytest.approx(1.09868, abs=0.00001)
    # 9.989001 shares * 0.011
    assert sale.spread_cost == pytest.approx(0.109879, abs=0.00001)
    assert sale.cash_after == portfolio.cash
    assert portfolio.skipped_orders == []


# --- Fees and all-in buying ---


@pytest.mark.parametrize(
    "trade_value, expected_fee",
    [
        (999.0, 1.0),  # 0.10% is 0.999, so the minimum applies
        (1000.0, 1.0),  # exactly equal
        (1001.0, 1.001),  # the percentage applies
    ],
)
def test_minimum_fee_boundary(trade_value: float, expected_fee: float) -> None:
    assert brokerage_fee(trade_value, COSTS) == pytest.approx(expected_fee, abs=1e-12)


@pytest.mark.parametrize(
    "cash, expected_value, expected_fee",
    [
        # Buying at the boundary needs 1001: a value of 1000 plus a fee of 1.
        (1000.0, 999.0, 1.0),
        (1001.0, 1000.0, 1.0),
        # 1002.001 / 1.001 = 1001
        (1002.001, 1001.0, 1.001),
    ],
)
def test_all_in_buy_at_the_minimum_fee_boundary(
    cash: float, expected_value: float, expected_fee: float
) -> None:
    portfolio = Portfolio(cash=cash)
    execute_order(portfolio, BUY_ORDER, 100.0, COSTS)
    trade = portfolio.trades[0]
    assert trade.value == pytest.approx(expected_value, abs=1e-9)
    assert trade.fee == pytest.approx(expected_fee, abs=1e-9)
    assert portfolio.cash == 0.0


@pytest.mark.parametrize("cash", [1.01, 50.0, 1000.99, 1001.01, 12345.67, 1000000.0])
def test_buy_spends_exactly_all_cash_including_the_fee(cash: float) -> None:
    portfolio = Portfolio(cash=cash)
    execute_order(portfolio, BUY_ORDER, 123.45, COSTS)
    trade = portfolio.trades[0]
    assert trade.value + trade.fee == pytest.approx(cash, rel=1e-12)


def test_no_costs_means_no_loss() -> None:
    portfolio = Portfolio(cash=1000.0)
    execute_order(portfolio, BUY_ORDER, 100.0, NO_COSTS)
    assert portfolio.shares == 10.0
    execute_order(portfolio, SELL_ORDER, 100.0, NO_COSTS)
    assert portfolio.cash == 1000.0


# --- Too little money ---


@pytest.mark.parametrize("cash", [0.0, 0.5, 1.0])
def test_too_little_cash_means_no_buy_and_is_logged(cash: float) -> None:
    portfolio = Portfolio(cash=cash)
    execute_order(portfolio, BUY_ORDER, 100.0, COSTS)

    assert portfolio.cash == cash
    assert portfolio.shares == 0.0
    assert portfolio.trades == []
    assert len(portfolio.skipped_orders) == 1
    skipped = portfolio.skipped_orders[0]
    assert (skipped.signal_day, skipped.trade_day) == (THURSDAY, FRIDAY)
    assert skipped.side == BUY
    assert "does not cover the fee" in skipped.reason


def test_sale_worth_less_than_the_fee_is_skipped_and_logged() -> None:
    portfolio = Portfolio(cash=0.0, shares=0.005)
    execute_order(portfolio, SELL_ORDER, 100.0, COSTS)

    assert portfolio.cash == 0.0
    assert portfolio.shares == 0.005
    assert portfolio.trades == []
    assert len(portfolio.skipped_orders) == 1
    assert portfolio.skipped_orders[0].side == SELL


# --- Safety: no borrowing and no short selling ---


def test_purchase_costing_more_than_the_cash_is_refused() -> None:
    # 10 shares at 100.01 cost 1000.10, plus a fee of 1.0001 = 1001.1001
    portfolio = Portfolio(cash=1001.10)
    with pytest.raises(SafetyError, match="Purchase refused"):
        buy(portfolio, 10.0, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio == Portfolio(cash=1001.10)


def test_purchase_within_the_cash_is_accepted() -> None:
    portfolio = Portfolio(cash=1001.11)
    buy(portfolio, 10.0, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio.shares == 10.0
    assert portfolio.cash == pytest.approx(0.0099)


def test_purchase_covered_by_cash_only_without_the_fee_is_refused() -> None:
    portfolio = Portfolio(cash=1000.10)
    with pytest.raises(SafetyError, match="Purchase refused"):
        buy(portfolio, 10.0, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio == Portfolio(cash=1000.10)


def test_sale_larger_than_the_holding_is_refused() -> None:
    portfolio = Portfolio(cash=50.0, shares=10.0)
    with pytest.raises(SafetyError, match="Sale refused"):
        sell(portfolio, 10.000001, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio == Portfolio(cash=50.0, shares=10.0)


def test_sale_without_a_holding_is_refused() -> None:
    portfolio = Portfolio(cash=1000.0)
    with pytest.raises(SafetyError, match="Sale refused"):
        sell(portfolio, 1.0, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio == Portfolio(cash=1000.0)


def test_sale_of_exactly_the_holding_is_accepted() -> None:
    # 10 * 99.99 = 999.90, minus the minimum fee of 1
    portfolio = Portfolio(cash=0.0, shares=10.0)
    sell(portfolio, 10.0, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio.shares == 0.0
    assert portfolio.cash == pytest.approx(998.90)


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_bad_number_of_shares_is_refused(bad: float) -> None:
    portfolio = Portfolio(cash=1000.0, shares=10.0)
    with pytest.raises(ValueError, match="Bad number of shares"):
        buy(portfolio, bad, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    with pytest.raises(ValueError, match="Bad number of shares"):
        sell(portfolio, bad, 100.0, COSTS, FRIDAY, THURSDAY, SIGNAL)
    assert portfolio == Portfolio(cash=1000.0, shares=10.0)


# --- Final sale ---


def test_final_sale_pays_costs_and_is_labelled() -> None:
    portfolio = Portfolio(cash=0.0, shares=10.0)
    close_position(portfolio, FRIDAY, 100.0, COSTS)
    trade = portfolio.trades[0]
    assert (trade.side, trade.reason) == (SELL, FINAL_SALE)
    assert (trade.signal_day, trade.trade_day) == (None, FRIDAY)
    assert portfolio.shares == 0.0
    assert portfolio.cash == pytest.approx(998.90)


def test_final_sale_without_shares_does_nothing() -> None:
    portfolio = Portfolio(cash=1000.0)
    close_position(portfolio, FRIDAY, 100.0, COSTS)
    assert portfolio == Portfolio(cash=1000.0)


def test_final_sale_worth_less_than_the_fee_is_skipped_and_logged() -> None:
    portfolio = Portfolio(cash=0.0, shares=0.005)
    close_position(portfolio, FRIDAY, 100.0, COSTS)
    assert portfolio.shares == 0.005
    assert portfolio.trades == []
    assert len(portfolio.skipped_orders) == 1
    assert portfolio.skipped_orders[0].signal_day is None


# --- No change means no trade ---


def test_hold_while_holding_costs_nothing() -> None:
    portfolio = Portfolio(cash=1000.0)
    execute_order(portfolio, BUY_ORDER, 100.0, COSTS)
    shares = portfolio.shares
    execute_order(portfolio, Order(FRIDAY, MONDAY, HOLD), 150.0, COSTS)

    assert portfolio.shares == shares
    assert portfolio.cash == 0.0
    assert len(portfolio.trades) == 1
    assert portfolio.skipped_orders == []


def test_cash_while_in_cash_costs_nothing() -> None:
    portfolio = Portfolio(cash=1000.0)
    execute_order(portfolio, Order(THURSDAY, FRIDAY, CASH), 100.0, COSTS)

    assert portfolio.cash == 1000.0
    assert portfolio.shares == 0.0
    assert portfolio.trades == []
    assert portfolio.skipped_orders == []


# --- Timing ---


def test_signal_trades_at_the_next_open_and_the_last_signal_never_trades() -> None:
    days = [THURSDAY, FRIDAY, MONDAY, TUESDAY]
    signals = [None, HOLD, HOLD, CASH]
    assert plan_orders(days, signals) == [
        None,
        None,
        Order(FRIDAY, MONDAY, HOLD),
        Order(MONDAY, TUESDAY, HOLD),
    ]


def test_trades_use_the_open_of_the_day_after_the_signal() -> None:
    days = [THURSDAY, FRIDAY, MONDAY, TUESDAY]
    opens = [100.0, 200.0, 300.0, 400.0]
    orders = plan_orders(days, [HOLD, CASH, CASH, HOLD])
    portfolio = Portfolio(cash=1000.0)
    for i in range(len(days)):
        if orders[i] is not None:
            execute_order(portfolio, orders[i], opens[i], NO_COSTS)

    # Bought Friday at 200, sold Monday at 300: 1000 / 200 * 300 = 1500.
    # Tuesday's hold signal has no next open.
    found = []
    for trade in portfolio.trades:
        found.append((trade.side, trade.trade_day, trade.market_price))
    assert found == [(BUY, FRIDAY, 200.0), (SELL, MONDAY, 300.0)]
    assert portfolio.cash == 1500.0


def test_one_day_or_no_days_give_no_orders() -> None:
    assert plan_orders([THURSDAY], [HOLD]) == [None]
    assert plan_orders([], []) == []


def test_changing_the_last_signal_changes_no_order() -> None:
    days = [THURSDAY, FRIDAY, MONDAY]
    assert plan_orders(days, [HOLD, CASH, HOLD]) == plan_orders(days, [HOLD, CASH, CASH])


@pytest.mark.parametrize("trade_day", [THURSDAY, FRIDAY])
def test_trading_on_or_before_the_signal_day_is_refused(trade_day: date) -> None:
    with pytest.raises(ValueError, match="Look-ahead"):
        execute_order(Portfolio(1000.0), Order(FRIDAY, trade_day, HOLD), 100.0, COSTS)


def test_wrong_number_of_signals_is_refused() -> None:
    with pytest.raises(ValueError, match="one signal per day"):
        plan_orders([THURSDAY, FRIDAY], [HOLD])


# --- Interest ---


def test_interest_over_one_normal_day() -> None:
    # 3.65% per year is 0.01% per day: 1000 * 0.0001 = 0.10
    portfolio = Portfolio(cash=1000.0)
    interest = add_interest(portfolio, 0.0365, THURSDAY, FRIDAY)
    assert interest == pytest.approx(0.10)
    assert portfolio.cash == pytest.approx(1000.10)


def test_interest_over_a_weekend_is_three_days() -> None:
    portfolio = Portfolio(cash=1000.0)
    interest = add_interest(portfolio, 0.0365, FRIDAY, MONDAY)
    assert interest == pytest.approx(0.30)
    assert portfolio.cash == pytest.approx(1000.30)


def test_zero_interest_changes_nothing() -> None:
    portfolio = Portfolio(cash=1000.0)
    assert add_interest(portfolio, 0.0, FRIDAY, MONDAY) == 0.0
    assert portfolio.cash == 1000.0


def test_shares_earn_no_interest() -> None:
    portfolio = Portfolio(cash=0.0, shares=10.0)
    assert add_interest(portfolio, 0.0365, FRIDAY, MONDAY) == 0.0
    assert portfolio.shares == 10.0


@pytest.mark.parametrize("to_day", [THURSDAY, FRIDAY])
def test_interest_needs_a_later_day(to_day: date) -> None:
    with pytest.raises(ValueError, match="later day"):
        add_interest(Portfolio(1000.0), 0.0365, FRIDAY, to_day)


# --- Doubled costs ---


def test_doubling_doubles_all_four_costs() -> None:
    assert multiply_costs(COSTS, 2.0) == Costs(
        brokerage_rate=0.002,
        minimum_fee_usd=2.0,
        spread_rate=0.0004,
        exchange_fee_rate=0.005,
    )


@pytest.mark.parametrize("trade_value", [10.0, 999.0, 1000.0, 1001.0, 50000.0])
def test_doubled_fee_is_twice_the_fee_at_every_size(trade_value: float) -> None:
    doubled = multiply_costs(COSTS, 2.0)
    assert brokerage_fee(trade_value, doubled) == 2 * brokerage_fee(trade_value, COSTS)


def test_doubled_costs_in_a_trade() -> None:
    # Fee 2. Buy price 100 * 1.0002 = 100.02. Shares 998 / 100.02 = 9.978004.
    portfolio = Portfolio(cash=1000.0)
    execute_order(portfolio, BUY_ORDER, 100.0, multiply_costs(COSTS, 2.0))
    assert portfolio.trades[0].fee == 2.0
    assert portfolio.trades[0].fill_price == pytest.approx(100.02)
    assert portfolio.shares == pytest.approx(9.978004, abs=0.000001)


def test_costs_come_from_the_settings_file() -> None:
    config = load_config(Path(__file__).parent.parent / "config.toml")
    assert costs_from_config(config) == COSTS


@pytest.mark.parametrize("bad", [-0.1, 1.0, float("nan")])
def test_bad_costs_are_refused(bad: float) -> None:
    with pytest.raises(ValueError):
        Costs(bad, 1.0, 0.0002, 0.0025)
    with pytest.raises(ValueError):
        Costs(0.001, 1.0, bad, 0.0025)


# --- Invalid input ---


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_bad_open_price_is_refused(bad: float) -> None:
    portfolio = Portfolio(cash=1000.0)
    with pytest.raises(ValueError, match="Bad open price"):
        execute_order(portfolio, BUY_ORDER, bad, COSTS)
    assert portfolio.cash == 1000.0


@pytest.mark.parametrize("bad", [-1.0, float("nan")])
def test_bad_starting_cash_is_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="starting cash"):
        Portfolio(cash=bad)


# --- Many random trades ---


def run_random_trades(seed: int, start_cash: float) -> tuple[Portfolio, float, float]:
    """Hold or cash at random. Also return the gain before costs and last price."""
    generator = random.Random(seed)
    portfolio = Portfolio(cash=start_cash)
    gain_before_costs = 0.0
    price = 100.0
    for i in range(500):
        previous_price = price
        price *= generator.uniform(0.97, 1.03)
        gain_before_costs += portfolio.shares * (price - previous_price)
        order = Order(
            date.fromordinal(730000 + i),
            date.fromordinal(730001 + i),
            generator.choice([HOLD, CASH]),
        )
        execute_order(portfolio, order, price, COSTS)
        assert portfolio.cash >= 0
        assert portfolio.shares >= 0
        # All in cash or all in shares, never both.
        assert portfolio.cash == 0 or portfolio.shares == 0
    return portfolio, gain_before_costs, price


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("start_cash", [20.0, 1000.0, 100000.0])
def test_every_dollar_is_accounted_for(seed: int, start_cash: float) -> None:
    portfolio, gain_before_costs, last_price = run_random_trades(seed, start_cash)
    assert len(portfolio.trades) > 5
    costs = 0.0
    for trade in portfolio.trades:
        costs += trade.fee + trade.spread_cost
    end_value = portfolio.cash + portfolio.shares * last_price
    assert end_value == pytest.approx(start_cash + gain_before_costs - costs, abs=1e-6)


def test_same_input_gives_same_output() -> None:
    first, _, _ = run_random_trades(1, 1000.0)
    second, _, _ = run_random_trades(1, 1000.0)
    assert first == second
