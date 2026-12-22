"""Convert between SEK and USD. Rates are SEK per one USD."""

import math
from bisect import bisect_right
from datetime import date


class MissingRateError(Exception):
    """There is no recent enough USD/SEK rate for a day."""


def find_rate(
    rate_days: list[date], rates: list[float], day: date, max_age_days: int
) -> float:
    """Return the latest rate on or before a day. Never uses a later rate.

    rate_days must be in order, oldest first.
    """
    if len(rate_days) != len(rates):
        raise ValueError("There must be exactly one rate per day")
    # bisect_right counts how many rate days are on or before the given day.
    count = bisect_right(rate_days, day)
    if count == 0:
        raise MissingRateError(f"No USD/SEK rate on or before {day}")
    rate_day = rate_days[count - 1]
    if (day - rate_day).days > max_age_days:
        raise MissingRateError(f"The newest USD/SEK rate for {day} is from {rate_day}")
    rate = rates[count - 1]
    if not math.isfinite(rate) or rate <= 0:
        raise MissingRateError(f"The USD/SEK rate from {rate_day} is not valid: {rate}")
    return rate


def sek_to_usd(sek: float, rate: float, exchange_fee_rate: float) -> float:
    """Exchange SEK to USD and pay the fee."""
    return sek / rate * (1 - exchange_fee_rate)


def usd_to_sek(usd: float, rate: float, exchange_fee_rate: float) -> float:
    """Exchange USD to SEK and pay the fee."""
    return usd * rate * (1 - exchange_fee_rate)


def daily_values_in_sek(
    days: list[date],
    usd_values: list[float],
    rate_days: list[date],
    rates: list[float],
    exchange_fee_rate: float,
    max_age_days: int,
) -> list[float]:
    """Convert each day's USD value. Only the last day pays the exchange fee."""
    if len(days) != len(usd_values):
        raise ValueError("There must be exactly one value per day")
    sek_values = []
    for i in range(len(days)):
        rate = find_rate(rate_days, rates, days[i], max_age_days)
        fee_rate = 0.0
        if i == len(days) - 1:
            fee_rate = exchange_fee_rate
        sek_values.append(usd_to_sek(usd_values[i], rate, fee_rate))
    return sek_values
