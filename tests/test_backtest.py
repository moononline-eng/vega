"""Tests for the backtest loop, using made-up prices only."""

import random
from datetime import date, timedelta

import pytest

from vega.backtest import (
    BacktestResult,
    buy_and_hold_signals,
    find_start_day,
    flag_trades,
    run_backtest,
)
from vega.costs import Costs
from vega.execution import BUY, FINAL_SALE, SELL, SIGNAL
from vega.strategy import Signal, calculate_signals

HOLD = Signal.HOLD
CASH = Signal.CASH

COSTS = Costs(
    brokerage_rate=0.001,
    minimum_fee_usd=1.0,
    spread_rate=0.0002,
    exchange_fee_rate=0.0025,
)
NO_COSTS = Costs(0.0, 0.0, 0.0, 0.0)

# Thursday, Friday, Monday, Tuesday
DAYS = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6), date(2020, 1, 7)]
OPENS = [100.0, 100.0, 104.0, 110.0]
CLOSES = [100.0, 102.0, 106.0, 120.0]


def run_small(
    signals: list[Signal | None], costs: Costs = COSTS, rate: float = 0.0
) -> BacktestResult:
    return run_backtest(DAYS, OPENS, CLOSES, signals, DAYS[1], 1000.0, costs, rate)


def make_market(seed: int, count: int) -> tuple[list[date], list[float], list[float]]:
    """Made-up weekdays, opens and closes. The same seed gives the same market."""
    generator = random.Random(seed)
    days = []
    opens = []
    closes = []
    day = date(2000, 1, 3)
    close = 100.0
    while len(days) < count:
        if day.weekday() < 5:
            open_price = close * generator.uniform(0.98, 1.02)
            close = open_price * generator.uniform(0.98, 1.02)
            days.append(day)
            opens.append(open_price)
            closes.append(close)
        day += timedelta(days=1)
    return days, opens, closes


# --- Hand-calculated ---


def test_hand_calculated_buy_and_hold() -> None:
    result = run_small(buy_and_hold_signals(4))
    # Friday: buy at 100.01. (1000 - 1) / 100.01 = 9.989001 shares.
    # Values at the close: 9.989001 * 102 = 1018.8781, * 106 = 1058.8341
    # Tuesday, final sale: 120 * 0.9999 = 119.988, * 9.989001 = 1198.5603
    # Fee 0.10% = 1.19856, so 1197.3617 is left.
    values = []
    for daily in result.daily_values:
        values.append(daily.value)
    assert values == pytest.approx([1018.8781, 1058.8341, 1197.3617], abs=0.0001)
    assert result.daily_values[0].day == DAYS[1]
    assert result.portfolio.shares == 0.0


def test_hand_calculated_strategy_that_sells_and_buys_again() -> None:
    # No costs. Friday buy at 100: 10 shares. Monday sell at 104: 1040.
    # Tuesday buy at 110: 9.454545 shares. Final sale at 120: 1134.545455
    result = run_small([HOLD, CASH, HOLD, CASH], NO_COSTS)
    found = []
    for trade in result.portfolio.trades:
        found.append((trade.side, trade.trade_day, trade.market_price, trade.reason))
    assert found == [
        (BUY, DAYS[1], 100.0, SIGNAL),
        (SELL, DAYS[2], 104.0, SIGNAL),
        (BUY, DAYS[3], 110.0, SIGNAL),
        (SELL, DAYS[3], 120.0, FINAL_SALE),
    ]
    values = []
    for daily in result.daily_values:
        values.append(daily.value)
    assert values == pytest.approx([1020.0, 1040.0, 1134.545455], abs=0.000001)


# --- Strategy and buy-and-hold use the same code ---


def test_strategy_that_always_holds_equals_buy_and_hold() -> None:
    # Prices that rise every day are always above their average, so the real
    # strategy says hold from its first signal.
    days, _, _ = make_market(1, 300)
    opens = []
    closes = []
    for i in range(300):
        opens.append(100.0 + i)
        closes.append(100.5 + i)
    signals = calculate_signals(closes, 200)
    start = find_start_day(days, signals)
    assert start == days[200]

    strategy = run_backtest(days, opens, closes, signals, start, 1000.0, COSTS, 0.03)
    benchmark = run_backtest(
        days, opens, closes, buy_and_hold_signals(300), start, 1000.0, COSTS, 0.03
    )
    assert strategy == benchmark
    assert len(benchmark.portfolio.trades) == 2


def test_strategy_that_always_says_cash_keeps_its_starting_cash() -> None:
    result = run_small([CASH, CASH, CASH, CASH])
    for daily in result.daily_values:
        assert daily.value == 1000.0
    assert result.portfolio.cash == 1000.0
    assert result.portfolio.trades == []
    assert result.portfolio.skipped_orders == []


def test_always_cash_with_interest() -> None:
    # 0.01% per day. Friday to Monday is 3 days, Monday to Tuesday 1 day:
    # 1000 * 1.0003 * 1.0001 = 1000.40003
    result = run_small([CASH, CASH, CASH, CASH], rate=0.0365)
    assert result.portfolio.cash == pytest.approx(1000.40003)
    assert result.total_interest == pytest.approx(0.40003)
    assert result.daily_values[0].value == 1000.0


def test_interest_is_added_before_the_purchase() -> None:
    # Cash on Friday, buy on Monday: 1000.30 / 104 shares, sold at 120.
    result = run_small([CASH, HOLD, HOLD, HOLD], NO_COSTS, rate=0.0365)
    assert result.portfolio.trades[0].value == pytest.approx(1000.30)
    assert result.portfolio.cash == pytest.approx(1000.30 / 104 * 120)


# --- Account value ---


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_account_value_is_cash_plus_shares_times_close_every_day(seed: int) -> None:
    days, opens, closes = make_market(seed, 400)
    signals = calculate_signals(closes, 20)
    start = find_start_day(days, signals)
    result = run_backtest(days, opens, closes, signals, start, 1000.0, COSTS, 0.02)

    assert len(result.portfolio.trades) > 10
    first = days.index(start)
    assert len(result.daily_values) == len(days) - first
    for i in range(len(result.daily_values)):
        daily = result.daily_values[i]
        assert daily.day == days[first + i]
        assert daily.close == closes[first + i]
        assert daily.value == daily.cash + daily.shares * closes[first + i]
        assert daily.cash >= 0
        assert daily.shares >= 0


def simple_final_cash(
    days: list[date],
    opens: list[float],
    closes: list[float],
    signals: list[Signal | None],
    first: int,
    rate: float,
) -> float:
    """A separate, short calculation of the final cash for COSTS and $1000."""
    cash = 1000.0
    shares = 0.0
    for i in range(first, len(days)):
        if i > first:
            cash += cash * rate / 365 * (days[i] - days[i - 1]).days
        if signals[i - 1] == HOLD and shares == 0:
            fee = 1.0
            if cash > 1001.0:
                fee = cash - cash / 1.001
            shares = (cash - fee) / (opens[i] * 1.0001)
            cash = 0.0
        elif signals[i - 1] == CASH and shares > 0:
            received = shares * opens[i] * 0.9999
            cash = received - max(1.0, received / 1000)
            shares = 0.0
    if shares > 0:
        received = shares * closes[-1] * 0.9999
        cash = received - max(1.0, received / 1000)
    return cash


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_result_matches_a_separate_calculation(seed: int) -> None:
    days, opens, closes = make_market(seed, 400)
    signals = calculate_signals(closes, 20)
    start = find_start_day(days, signals)
    result = run_backtest(days, opens, closes, signals, start, 1000.0, COSTS, 0.02)
    expected = simple_final_cash(
        days, opens, closes, signals, days.index(start), 0.02
    )
    assert result.portfolio.cash == pytest.approx(expected, rel=1e-10)
    assert result.daily_values[-1].value == result.portfolio.cash


# --- Final sale ---


def test_final_sale_uses_the_last_close_and_costs_are_in_the_last_value() -> None:
    result = run_small(buy_and_hold_signals(4))
    sale = result.portfolio.trades[-1]
    assert (sale.side, sale.reason) == (SELL, FINAL_SALE)
    assert (sale.signal_day, sale.trade_day) == (None, DAYS[3])
    assert sale.market_price == 120.0
    assert result.daily_values[-1].value == sale.cash_after


def test_no_final_sale_when_already_in_cash() -> None:
    # Buy Friday, sell Monday, then stay in cash.
    result = run_small([HOLD, CASH, CASH, CASH])
    assert len(result.portfolio.trades) == 2
    for trade in result.portfolio.trades:
        assert trade.reason == SIGNAL
    assert result.portfolio.shares == 0.0
    assert result.daily_values[-1].value == result.portfolio.cash


def test_selling_on_the_last_open_leaves_nothing_for_the_final_sale() -> None:
    result = run_small([HOLD, HOLD, CASH, CASH])
    sale = result.portfolio.trades[-1]
    assert (sale.reason, sale.trade_day, sale.market_price) == (SIGNAL, DAYS[3], 110.0)
    assert len(result.portfolio.trades) == 2


def test_the_last_signal_changes_nothing() -> None:
    assert run_small([HOLD, HOLD, HOLD, CASH]) == run_small([HOLD, HOLD, HOLD, HOLD])


# --- Start day ---


def test_start_day_is_the_day_after_the_first_signal() -> None:
    assert find_start_day(DAYS, [None, CASH, HOLD, HOLD]) == DAYS[2]


def test_too_few_days_to_start_is_refused() -> None:
    with pytest.raises(ValueError, match="Too few days"):
        find_start_day(DAYS, [None, None, None, HOLD])


def test_start_without_an_earlier_signal_is_refused() -> None:
    with pytest.raises(ValueError, match="no signal"):
        run_backtest(
            DAYS, OPENS, CLOSES, [None, HOLD, HOLD, HOLD], DAYS[1], 1000.0, COSTS, 0.0
        )
    with pytest.raises(ValueError, match="no signal"):
        run_backtest(
            DAYS, OPENS, CLOSES, buy_and_hold_signals(4), DAYS[0], 1000.0, COSTS, 0.0
        )


def test_start_on_a_closed_day_is_refused() -> None:
    with pytest.raises(ValueError, match="not a trading day"):
        run_backtest(
            DAYS, OPENS, CLOSES, buy_and_hold_signals(4), date(2020, 1, 4), 1000.0, COSTS, 0.0
        )


def test_later_start_ignores_earlier_days_except_the_last_signal() -> None:
    # As in the locked test: the first trade uses the signal from the day before.
    result = run_backtest(
        DAYS, OPENS, CLOSES, [CASH, HOLD, HOLD, HOLD], DAYS[2], 1000.0, NO_COSTS, 0.0
    )
    assert result.daily_values[0].day == DAYS[2]
    assert result.portfolio.trades[0].signal_day == DAYS[1]
    assert result.portfolio.cash == pytest.approx(1000 / 104 * 120)


# --- No look-ahead, and repeatable ---


def test_changing_future_prices_never_changes_the_past() -> None:
    days, opens, closes = make_market(6, 120)
    signals = calculate_signals(closes, 20)
    start = find_start_day(days, signals)
    first = days.index(start)
    original = run_backtest(days, opens, closes, signals, start, 1000.0, COSTS, 0.02)

    for today in range(first, len(days) - 1):
        for factor in [0.5, 2.0]:
            new_opens = opens.copy()
            new_closes = closes.copy()
            for i in range(today + 1, len(days)):
                new_opens[i] = opens[i] * factor
                new_closes[i] = closes[i] * factor
            new_signals = calculate_signals(new_closes, 20)
            changed = run_backtest(
                days, new_opens, new_closes, new_signals, start, 1000.0, COSTS, 0.02
            )
            count = today - first + 1
            assert changed.daily_values[:count] == original.daily_values[:count]
            old_trades = []
            for trade in original.portfolio.trades:
                if trade.trade_day <= days[today]:
                    old_trades.append(trade)
            assert changed.portfolio.trades[: len(old_trades)] == old_trades


def test_same_input_gives_same_output_and_is_not_changed() -> None:
    days, opens, closes = make_market(7, 200)
    signals = calculate_signals(closes, 20)
    start = find_start_day(days, signals)
    before = (days.copy(), opens.copy(), closes.copy(), signals.copy())
    first = run_backtest(days, opens, closes, signals, start, 1000.0, COSTS, 0.02)
    second = run_backtest(days, opens, closes, signals, start, 1000.0, COSTS, 0.02)
    assert first == second
    assert (days, opens, closes, signals) == before


# --- Flagged trades ---


def test_trades_on_doubtful_days_are_flagged_and_still_count() -> None:
    result = run_small([HOLD, CASH, HOLD, HOLD])
    cash_before = result.portfolio.cash
    # Monday has a doubtful open. Thursday is doubtful but has no trade.
    doubtful = {DAYS[0]: ["large move"], DAYS[2]: ["open equals previous close"]}
    flagged = flag_trades(result.portfolio.trades, doubtful)

    assert len(flagged) == 1
    assert flagged[0].trade == result.portfolio.trades[1]
    assert flagged[0].trade.trade_day == DAYS[2]
    assert flagged[0].reasons == ["open equals previous close"]
    assert len(result.portfolio.trades) == 4
    assert result.portfolio.cash == cash_before


def test_two_trades_on_one_doubtful_day_are_both_flagged() -> None:
    # Buy at Tuesday's open and final sale at Tuesday's close.
    result = run_small([CASH, CASH, HOLD, HOLD])
    flagged = flag_trades(result.portfolio.trades, {DAYS[3]: ["large move"]})
    assert len(flagged) == 2


def test_no_doubtful_days_means_no_flags() -> None:
    result = run_small(buy_and_hold_signals(4))
    assert flag_trades(result.portfolio.trades, {}) == []


# --- Invalid input ---


def test_different_lengths_are_refused() -> None:
    with pytest.raises(ValueError, match="same length"):
        run_backtest(
            DAYS, OPENS[:3], CLOSES, buy_and_hold_signals(4), DAYS[1], 1000.0, COSTS, 0.0
        )


def test_unordered_days_are_refused() -> None:
    days = [DAYS[0], DAYS[2], DAYS[1], DAYS[3]]
    with pytest.raises(ValueError, match="not in order"):
        run_backtest(
            days, OPENS, CLOSES, buy_and_hold_signals(4), DAYS[1], 1000.0, COSTS, 0.0
        )


@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan")])
def test_bad_price_is_refused_even_without_a_trade(bad: float) -> None:
    closes = CLOSES.copy()
    closes[2] = bad
    with pytest.raises(ValueError, match="Bad price"):
        run_backtest(
            DAYS, OPENS, closes, [CASH, CASH, CASH, CASH], DAYS[1], 1000.0, COSTS, 0.0
        )
