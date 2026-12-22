"""Check the user's success criterion from docs/evaluation.md.

The limits are constants in the code, not settings, because they must not
change after any strategy result is shown.
"""

from dataclasses import dataclass

from vega.metrics import Metrics

LARGEST_DRAWDOWN_SHARE = 0.70  # of buy-and-hold's drawdown
LARGEST_YEARLY_RETURN_GAP = 0.020
LARGEST_DRAWDOWN = 0.40

# Differences smaller than this are rounding errors and count as equal.
ROUNDING_TOLERANCE = 1e-12


@dataclass(frozen=True)
class Condition:
    name: str
    passed: bool


def check_criterion(strategy: Metrics, benchmark: Metrics) -> list[Condition]:
    """Check all four conditions. A missing number always means a fail."""
    smaller_drawdown = False
    if strategy.max_drawdown is not None and benchmark.max_drawdown is not None:
        limit = LARGEST_DRAWDOWN_SHARE * benchmark.max_drawdown
        smaller_drawdown = strategy.max_drawdown <= limit + ROUNDING_TOLERANCE

    enough_return = False
    if strategy.yearly_return is not None and benchmark.yearly_return is not None:
        limit = benchmark.yearly_return - LARGEST_YEARLY_RETURN_GAP
        enough_return = strategy.yearly_return >= limit - ROUNDING_TOLERANCE

    higher_sharpe = False
    if strategy.sharpe is not None and benchmark.sharpe is not None:
        higher_sharpe = strategy.sharpe > benchmark.sharpe + ROUNDING_TOLERANCE

    acceptable_drawdown = False
    if strategy.max_drawdown is not None:
        acceptable_drawdown = (
            strategy.max_drawdown <= LARGEST_DRAWDOWN + ROUNDING_TOLERANCE
        )

    return [
        Condition("Drawdown at least 30% smaller than buy-and-hold", smaller_drawdown),
        Condition("Yearly return at most 2.0 points lower", enough_return),
        Condition("Sharpe ratio higher than buy-and-hold", higher_sharpe),
        Condition("Drawdown at most 40%", acceptable_drawdown),
    ]


def criterion_passed(conditions: list[Condition]) -> bool:
    """True only if there are four conditions and every one passed."""
    if len(conditions) != 4:
        return False
    for condition in conditions:
        if not condition.passed:
            return False
    return True
