"""All trading costs in one place, so that they are always scaled together."""

import math
from dataclasses import dataclass

from vega.config import Config


@dataclass(frozen=True)
class Costs:
    """Rates are fractions: 0.001 means 0.10%."""

    brokerage_rate: float
    minimum_fee_usd: float
    spread_rate: float
    exchange_fee_rate: float

    def __post_init__(self) -> None:
        """Runs automatically when a Costs object is created."""
        for rate in [self.brokerage_rate, self.spread_rate, self.exchange_fee_rate]:
            if not math.isfinite(rate) or rate < 0 or rate >= 1:
                raise ValueError(f"A cost rate must be at least 0 and below 1: {rate}")
        if not math.isfinite(self.minimum_fee_usd) or self.minimum_fee_usd < 0:
            raise ValueError(f"Bad minimum fee: {self.minimum_fee_usd}")


def costs_from_config(config: Config) -> Costs:
    return Costs(
        brokerage_rate=config.brokerage_rate,
        minimum_fee_usd=config.minimum_fee_usd,
        spread_rate=config.spread_rate,
        exchange_fee_rate=config.exchange_fee_rate,
    )


def multiply_costs(costs: Costs, multiplier: float) -> Costs:
    """Return new costs where all four are multiplied by the same number."""
    return Costs(
        brokerage_rate=costs.brokerage_rate * multiplier,
        minimum_fee_usd=costs.minimum_fee_usd * multiplier,
        spread_rate=costs.spread_rate * multiplier,
        exchange_fee_rate=costs.exchange_fee_rate * multiplier,
    )


def brokerage_fee(trade_value: float, costs: Costs) -> float:
    """The fee for one trade: a share of its value, but at least the minimum."""
    return max(trade_value * costs.brokerage_rate, costs.minimum_fee_usd)
