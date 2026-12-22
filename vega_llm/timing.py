"""When a report could first be traded. Uses only the trading calendar, no prices."""

from dataclasses import dataclass
from datetime import date, datetime

import pandas_market_calendars

HOLDING_DAYS = 5


@dataclass(frozen=True)
class TradingDay:
    day: date
    opens_at: datetime
    closes_at: datetime


def load_trading_days(start: date, end: date) -> list[TradingDay]:
    """NYSE trading days, including short days, with times in UTC."""
    schedule = pandas_market_calendars.get_calendar("NYSE").schedule(start, end)
    days = []
    for row in schedule.itertuples():
        days.append(
            TradingDay(
                row.Index.date(),
                row.market_open.to_pydatetime(),
                row.market_close.to_pydatetime(),
            )
        )
    return days


def entry_index(accepted_at: datetime, days: list[TradingDay]) -> int | None:
    """The position of the first day that opens after the report was public."""
    for index in range(len(days)):
        if days[index].opens_at > accepted_at:
            return index
    return None


def is_complete(entry: int | None, days: list[TradingDay], now: datetime) -> bool:
    """Whether the close of the 5th trading day has passed. The entry day is day 1."""
    if entry is None or entry + HOLDING_DAYS - 1 >= len(days):
        return False
    return days[entry + HOLDING_DAYS - 1].closes_at <= now
