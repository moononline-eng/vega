"""Returns above SPY and the first market reaction. Rules in docs/llm/real_test.md.

A report without a usable price gets a reason instead of a return, so that no company
can disappear silently.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime

from vega_llm.timing import HOLDING_DAYS, TradingDay, entry_index

# The source's adjusted close and its own list of dividends may differ by rounding.
DIVIDEND_TOLERANCE = 0.002
# Larger moves are kept, but listed so that a person can check them.
LARGE_MOVE = 0.30


class ReturnError(Exception):
    """SPY's prices or the calendar are incomplete, so nothing can be calculated."""


@dataclass(frozen=True)
class DayPrice:
    """Open, high, low and close adjusted for splits. adj_close also for dividends."""

    day: date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    adj_close: float | None


@dataclass(frozen=True)
class PriceHistory:
    ticker: str
    prices: dict[date, DayPrice]
    dividends: dict[date, float]
    splits: dict[date, str]


@dataclass(frozen=True)
class Window:
    """The days used for one report. The entry day is the first of `days`."""

    close_before: date
    days: tuple[date, ...]


@dataclass(frozen=True)
class Outcome:
    """What happened after one report. Without a return, `missing` says why."""

    window: Window
    above_spy: float | None
    first_reaction: float | None
    missing: str | None
    notes: tuple[str, ...]


def find_window(accepted_at: datetime, days: list[TradingDay]) -> Window:
    """The last close before the report, and the 5 trading days after it."""
    entry = entry_index(accepted_at, days)
    if entry is None or entry + HOLDING_DAYS > len(days):
        raise ReturnError("The calendar doesn't cover all 5 trading days")
    before = None
    for trading_day in days:
        if trading_day.closes_at <= accepted_at:
            before = trading_day.day
    if before is None:
        raise ReturnError("The calendar doesn't cover the last close before the report")
    held = []
    for index in range(entry, entry + HOLDING_DAYS):
        held.append(days[index].day)
    return Window(before, tuple(held))


def is_usable(price: DayPrice | None) -> bool:
    """All values exist, are above zero, and open and close lie between low and high."""
    if price is None:
        return False
    for value in (price.open, price.high, price.low, price.close, price.adj_close):
        if value is None or not math.isfinite(value) or value <= 0:
            return False
    # A tiny margin, because the source rounds.
    lowest = price.low * 0.9999
    highest = price.high * 1.0001
    return lowest <= price.open <= highest and lowest <= price.close <= highest


def adjusted_open(price: DayPrice) -> float:
    """The open adjusted for dividends in the same way as the close."""
    return price.open * price.adj_close / price.close


def growth(history: PriceHistory, window: Window, last_day: date) -> tuple[float, float]:
    """The return from the first open to the last close, and the move before that open."""
    before = history.prices[window.close_before]
    first = history.prices[window.days[0]]
    last = history.prices[last_day]
    held = last.adj_close / adjusted_open(first) - 1
    reaction = adjusted_open(first) / before.adj_close - 1
    return held, reaction


def dividend_check(history: PriceHistory, window: Window, last_day: date) -> bool:
    """Whether the source's own list of dividends gives the same return.

    A buyer at the first open gets dividends from the second day on.
    """
    paid = 0.0
    for day in history.dividends:
        if window.days[0] < day <= last_day:
            paid += history.dividends[day]
    first = history.prices[window.days[0]].open
    simple = (history.prices[last_day].close + paid) / first - 1
    return abs(simple - growth(history, window, last_day)[0]) <= DIVIDEND_TOLERANCE


def find_last_day(history: PriceHistory, window: Window) -> tuple[date | None, str | None]:
    """The day the stock is sold, or the reason why there is no usable price."""
    if not is_usable(history.prices.get(window.close_before)):
        return None, f"no usable price on {window.close_before}, the day before"
    if not is_usable(history.prices.get(window.days[0])):
        return None, f"no usable price on {window.days[0]}, the entry day"
    if is_usable(history.prices.get(window.days[-1])):
        return window.days[-1], None
    # Without any later price the stock has stopped trading. Otherwise it is a hole in
    # the data, and guessing would be wrong.
    for day in history.prices:
        if day >= window.days[-1]:
            return None, f"no usable price on {window.days[-1]}, the exit day"
    last_day = None
    for day in window.days:
        if day in history.prices:
            last_day = day
    if not is_usable(history.prices[last_day]):
        return None, f"no usable price on {last_day}, the last trading day"
    return last_day, None


def find_missing(
    history: PriceHistory | None, spy: PriceHistory, window: Window
) -> tuple[date | None, str | None]:
    """The day the stock is sold, or the reason why no return can be calculated.

    Gives no price and no return, so it can be used before those may be seen.
    """
    if find_last_day(spy, window) != (window.days[-1], None):
        raise ReturnError(f"SPY has no usable prices for {window.days[0]}")
    if history is None:
        return None, "no price history found"
    last_day, missing = find_last_day(history, window)
    if last_day is None:
        return None, missing
    if not dividend_check(history, window, last_day):
        return None, "adjusted prices don't match the dividends"
    return last_day, None


def calculate(history: PriceHistory | None, spy: PriceHistory, window: Window) -> Outcome:
    """The return above SPY and the first reaction for one report."""
    last_day, missing = find_missing(history, spy, window)
    if last_day is None or history is None:
        return Outcome(window, None, None, missing, ())

    held, reaction = growth(history, window, last_day)
    spy_held, spy_reaction = growth(spy, window, window.days[-1])
    notes = []
    if last_day != window.days[-1]:
        notes.append(f"stopped trading, sold at the close on {last_day}")
    for day in history.splits:
        if window.close_before < day <= last_day:
            notes.append(f"split {history.splits[day]} on {day}")
    if abs(held) > LARGE_MOVE or abs(reaction) > LARGE_MOVE:
        notes.append(f"large move: {reaction:+.1%} at the open, {held:+.1%} afterwards")
    return Outcome(window, held - spy_held, reaction - spy_reaction, None, tuple(notes))
