"""The strategy: hold when the close is above its moving average.

This module only turns closing prices into decisions. It knows nothing about
dates, costs, shares, brokers or how a trade is made.
"""

import math
from enum import Enum

# Computers store most decimals with a tiny error, so a close that equals its
# average can look very slightly larger. "Above" must therefore be more than
# this share of the average: 0.0000001%, or 0.0000001 dollars at a price of
# 100. It only absorbs rounding errors. It is not a setting to tune.
ROUNDING_TOLERANCE = 1e-9


class Signal(Enum):
    HOLD = "hold"
    CASH = "cash"


def calculate_signals(
    closes: list[float], moving_average_days: int
) -> list[Signal | None]:
    """Return one decision per close, in the same order.

    The decision for a day uses that day's close and earlier closes only. It is
    None while there are too few closes for a full average.
    """
    if moving_average_days < 1:
        raise ValueError("moving_average_days must be at least 1")
    for i in range(len(closes)):
        if not math.isfinite(closes[i]) or closes[i] <= 0:
            raise ValueError(f"Close number {i + 1} is not a valid price: {closes[i]}")

    signals: list[Signal | None] = []
    for i in range(len(closes)):
        if i + 1 < moving_average_days:
            signals.append(None)
            continue
        # The last moving_average_days closes, including today's.
        window = closes[i + 1 - moving_average_days : i + 1]
        # fsum adds without building up rounding errors. Every day is summed
        # from scratch, so older prices cannot affect the result.
        average = math.fsum(window) / moving_average_days
        if closes[i] > average * (1 + ROUNDING_TOLERANCE):
            signals.append(Signal.HOLD)
        else:
            signals.append(Signal.CASH)
    return signals
