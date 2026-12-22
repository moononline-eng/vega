"""Judge the real test: correlation, intervals and the three outcomes.

The rules are in docs/llm/real_test.md and were committed before this code.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from vega_llm.locks import check_may_join_returns

STRONG_EDGE = 0.08
TOP_SHARE = 0.20
TOP_RETURN = 0.005
MOST_MISSING = 0.05
CONFIDENCE = 0.95

EDGE = "EDGE FOUND"
NO_STRONG_EDGE = "NO STRONG EDGE"
INCONCLUSIVE = "INCONCLUSIVE"

# Positions of the columns in the table of ranks. The first column is all ones.
SCORE = 1
RETURN = 5


class JudgeError(Exception):
    """The numbers can't be judged, for example because all scores are the same."""


@dataclass(frozen=True)
class Row:
    """One counted report. `missing` says why it has no score or return."""

    company: str
    entry_day: date
    score: int | None
    above_spy: float | None
    first_reaction: float | None
    our_list: float | None
    vader: float | None
    missing: str | None = None


@dataclass(frozen=True)
class Measure:
    value: float
    low: float
    high: float


@dataclass(frozen=True)
class Verdict:
    outcome: str
    correlation: Measure
    beyond_baselines: Measure
    top_return: float
    reports: int
    weeks: int
    effective_weeks: float
    missing: tuple[str, ...]
    without_list_words: int
    # Extra figures from the user. They never decide the outcome.
    top_interval: Measure
    paired_weeks: Measure | None


def t_quantile(probability: float, freedom: float) -> float:
    """The limit that a t-distributed value stays below with this probability.

    Found by halving, with the area under the curve added up in small steps.
    """
    if freedom <= 0 or not 0.5 < probability < 1:
        raise ValueError("Needs a probability above one half and positive freedom")
    scale = math.exp(
        math.lgamma((freedom + 1) / 2) - math.lgamma(freedom / 2)
    ) / math.sqrt(freedom * math.pi)

    def area(limit: float) -> float:
        # The change of variable x = sqrt(freedom) * tan(angle) makes the curve finite.
        angles = np.linspace(0, math.atan(limit / math.sqrt(freedom)), 2001)
        heights = scale * math.sqrt(freedom) * np.cos(angles) ** (freedom - 1)
        return 0.5 + float(np.trapezoid(heights, angles))

    low = 0.0
    high = 1.0
    while area(high) < probability:
        high *= 2
        if high > 1e6:
            raise ValueError("Too little freedom")
    for _ in range(60):
        middle = (low + high) / 2
        if area(middle) < probability:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def rank_table(columns: list[np.ndarray]) -> np.ndarray:
    """A column of ones, then the ranks of each column, centred and scaled.

    Ties share a rank.
    """
    size = len(columns[0])
    table = np.ones((size, len(columns) + 1))
    for index in range(len(columns)):
        ranks = pd.Series(columns[index]).rank().to_numpy()
        spread = ranks.std()
        if spread == 0:
            raise JudgeError("All values in a column are the same")
        table[:, index + 1] = (ranks - ranks.mean()) / spread
    return table


def week_sums(table: np.ndarray, weeks: np.ndarray) -> np.ndarray:
    """For each week, the products of every pair of columns added up.

    Correlations and regressions need only these sums, so a week can be left out by
    subtracting it.
    """
    _, positions = np.unique(weeks, return_inverse=True)
    sums = np.zeros((positions.max() + 1, table.shape[1], table.shape[1]))
    for week in range(len(sums)):
        part = table[positions == week]
        sums[week] = part.T @ part
    return sums


def correlations(sums: np.ndarray) -> np.ndarray:
    """The correlation between score and return for each table of sums."""
    size = sums[:, 0, 0]
    mean_score = sums[:, 0, SCORE] / size
    mean_return = sums[:, 0, RETURN] / size
    together = sums[:, SCORE, RETURN] / size - mean_score * mean_return
    spread_score = sums[:, SCORE, SCORE] / size - mean_score**2
    spread_return = sums[:, RETURN, RETURN] / size - mean_return**2
    return together / np.sqrt(spread_score * spread_return)


def coefficients(sums: np.ndarray) -> np.ndarray:
    """The score's coefficient when the first reaction and both lists are included."""
    try:
        solved = np.linalg.solve(sums[:, :RETURN, :RETURN], sums[:, :RETURN, RETURN:])
    except np.linalg.LinAlgError:
        raise JudgeError("The columns can't be told apart") from None
    return solved[:, SCORE, 0]


def effective_weeks(sums: np.ndarray) -> float:
    """The number of equally large weeks that would give the same precision."""
    sizes = sums[:, 0, 0]
    return float(sizes.sum() ** 2 / (sizes**2).sum())


def measure(
    values_function: Callable[[np.ndarray], np.ndarray], sums: np.ndarray, limit: float
) -> Measure:
    """A value with its interval, from leaving out one week at a time."""
    total = sums.sum(axis=0)
    value = float(values_function(total[None])[0])
    without = values_function(total[None] - sums)
    weeks = len(sums)
    error = math.sqrt((weeks - 1) / weeks * float(((without - value) ** 2).sum()))
    return Measure(value, value - limit * error, value + limit * error)


def average_of_top(scores: np.ndarray, returns: np.ndarray) -> float:
    """The average return of the 20% with the highest scores.

    Reports that tie at the limit share the remaining places equally.
    """
    places = TOP_SHARE * len(scores)
    total = 0.0
    left = places
    for score in np.unique(scores)[::-1]:
        group = returns[scores == score]
        used = min(left, len(group))
        total += used * float(group.mean())
        left -= used
        if left <= 0:
            break
    return total / places


def top_interval(
    scores: np.ndarray, returns: np.ndarray, weeks: np.ndarray, limit: float
) -> Measure:
    """The average of the top 20% with an interval, from leaving out one week at a time."""
    value = average_of_top(scores, returns)
    names = np.unique(weeks)
    squares = 0.0
    for week in names:
        kept = weeks != week
        squares += (average_of_top(scores[kept], returns[kept]) - value) ** 2
    error = math.sqrt((len(names) - 1) / len(names) * squares)
    return Measure(value, value - limit * error, value + limit * error)


def paired_interval(table: np.ndarray, weeks: np.ndarray) -> Measure | None:
    """The main correlation with calendar weeks joined two and two. None if too few."""
    sums = week_sums(table, weeks // 2)
    effective = effective_weeks(sums)
    if effective < 3:
        return None
    return measure(correlations, sums, t_quantile(0.5 + CONFIDENCE / 2, effective - 1))


def decide(correlation: Measure, beyond: Measure, top_return: float, missing: float) -> str:
    """The user's rules. An edge that meets all three conditions comes first."""
    if missing > MOST_MISSING:
        return INCONCLUSIVE
    if correlation.low > 0 and beyond.low > 0 and top_return >= TOP_RETURN:
        return EDGE
    if correlation.high < STRONG_EDGE:
        return NO_STRONG_EDGE
    return INCONCLUSIVE


def measure_all(
    scores: np.ndarray,
    reactions: np.ndarray,
    our_list: np.ndarray,
    vader: np.ndarray,
    returns: np.ndarray,
    weeks: np.ndarray,
) -> tuple[Measure, Measure, float, int, float]:
    """Everything that is calculated. The simulations use exactly this code too."""
    sums = week_sums(rank_table([scores, reactions, our_list, vader, returns]), weeks)
    effective = effective_weeks(sums)
    if effective < 3:
        raise JudgeError("Too few weeks for an interval")
    limit = t_quantile(0.5 + CONFIDENCE / 2, effective - 1)
    return (
        measure(correlations, sums, limit),
        measure(coefficients, sums, limit),
        average_of_top(scores, returns),
        len(sums),
        effective,
    )


def week_number(day: date) -> int:
    """A number that is the same from Monday to Sunday."""
    return (day.toordinal() - 1) // 7


def judge(rows: list[Row], allow_returns: bool = False) -> Verdict:
    """The outcome of the real test. Only the user decides when the flag is used."""
    check_may_join_returns(allow_returns)
    if len(rows) == 0:
        raise JudgeError("There are no reports")
    complete = []
    missing = []
    for row in rows:
        reason = row.missing
        for value in (row.score, row.above_spy, row.first_reaction, row.vader):
            if value is None or not math.isfinite(value):
                reason = reason or "a value is missing without a reason"
        if reason is None:
            complete.append(row)
        else:
            missing.append(f"{row.company}, {row.entry_day}: {reason}")

    known = []
    for row in complete:
        if row.our_list is not None:
            known.append(row.our_list)
    if len(known) == 0:
        raise JudgeError("There is nothing to judge")
    # Reports without any listed word get the middle value, which has the middle rank.
    middle = float(np.median(known))
    table = []
    for row in complete:
        our_list = middle if row.our_list is None else row.our_list
        table.append(
            (row.score, row.first_reaction, our_list, row.vader, row.above_spy,
             week_number(row.entry_day))
        )
    data = np.array(table, dtype=float)
    correlation, beyond, top, weeks, effective = measure_all(
        data[:, 0], data[:, 1], data[:, 2], data[:, 3], data[:, 4], data[:, 5]
    )
    # Calculated after everything that decides, and never given to decide().
    limit = t_quantile(0.5 + CONFIDENCE / 2, effective - 1)
    extra_top = top_interval(data[:, 0], data[:, 4], data[:, 5], limit)
    ranks = rank_table([data[:, 0], data[:, 1], data[:, 2], data[:, 3], data[:, 4]])
    return Verdict(
        outcome=decide(correlation, beyond, top, len(missing) / len(rows)),
        correlation=correlation,
        beyond_baselines=beyond,
        top_return=top,
        reports=len(complete),
        weeks=weeks,
        effective_weeks=effective,
        missing=tuple(missing),
        without_list_words=len(complete) - len(known),
        top_interval=extra_top,
        paired_weeks=paired_interval(ranks, data[:, 5]),
    )
