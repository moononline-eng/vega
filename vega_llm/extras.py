"""Extra figures for the final report. They only describe, and never decide the outcome.

judge.py decides and is not changed by this. Figures that both calculate must be the same,
otherwise the program stops.
"""

import math
from dataclasses import dataclass

import numpy as np

from vega_llm import judge
from vega_llm.judge import CONFIDENCE, JudgeError, Measure, Row, Verdict
from vega_llm.locks import check_may_join_returns

GROUPS = 5


@dataclass(frozen=True)
class Extras:
    # The rank correlation of each predictor with the return above SPY.
    correlations: dict[str, Measure]
    # The average return above SPY, from the lowest to the highest scores.
    groups: tuple[Measure, ...]
    # The lowest and highest score in each group. Neighbours can share a score.
    group_scores: tuple[tuple[int, int], ...]
    average_of_all: float


def split_groups(
    scores: np.ndarray, returns: np.ndarray
) -> tuple[list[float], list[tuple[int, int]]]:
    """Average returns of five equally large groups, lowest scores first.

    Reports with the same score on both sides of a border share the places equally, just
    as in rule c, so parts of a report can be in two groups.
    """
    places = len(scores) / GROUPS
    totals = [0.0] * GROUPS
    limits: list[list[int]] = []
    for _ in range(GROUPS):
        limits.append([])
    position = 0.0
    for score in np.unique(scores):
        same = returns[scores == score]
        end = position + len(same)
        for group in range(GROUPS):
            shared = min(end, (group + 1) * places) - max(position, group * places)
            if shared > 1e-9:
                totals[group] += shared * float(same.mean())
                limits[group].append(int(score))
        position = end
    averages = []
    borders = []
    for group in range(GROUPS):
        averages.append(totals[group] / places)
        borders.append((limits[group][0], limits[group][-1]))
    return averages, borders


def calculate_extras(rows: list[Row], verdict: Verdict, allow_returns: bool = False) -> Extras:
    """All descriptive figures, from the same reports as the outcome."""
    check_may_join_returns(allow_returns)
    complete = []
    known = []
    for row in rows:
        if row.missing is None:
            complete.append(row)
            if row.our_list is not None:
                known.append(row.our_list)
    # The same middle value as in judge.py.
    middle = float(np.median(known))
    columns: dict[str, list[float]] = {
        "Claude": [], "First reaction": [], "Our word list": [], "VADER": []
    }
    returns_list = []
    weeks_list = []
    for row in complete:
        columns["Claude"].append(row.score)
        columns["First reaction"].append(row.first_reaction)
        columns["Our word list"].append(middle if row.our_list is None else row.our_list)
        columns["VADER"].append(row.vader)
        returns_list.append(row.above_spy)
        weeks_list.append(judge.week_number(row.entry_day))
    returns = np.array(returns_list, dtype=float)
    weeks = np.array(weeks_list)
    limit = judge.t_quantile(0.5 + CONFIDENCE / 2, verdict.effective_weeks - 1)

    correlations = {}
    for name in columns:
        values = np.array(columns[name], dtype=float)
        # judge.py expects 5 columns, and its correlation uses only the first and the last.
        table = judge.rank_table([values, values, values, values, returns])
        correlations[name] = judge.measure(
            judge.correlations, judge.week_sums(table, weeks), limit
        )

    scores = np.array(columns["Claude"], dtype=float)
    averages, borders = split_groups(scores, returns)
    squares = [0.0] * GROUPS
    names = np.unique(weeks)
    for week in names:
        kept = weeks != week
        without, _ = split_groups(scores[kept], returns[kept])
        for group in range(GROUPS):
            squares[group] += (without[group] - averages[group]) ** 2
    groups = []
    for group in range(GROUPS):
        error = math.sqrt((len(names) - 1) / len(names) * squares[group])
        value = averages[group]
        groups.append(Measure(value, value - limit * error, value + limit * error))

    for one, other in (
        (correlations["Claude"], verdict.correlation), (groups[-1], verdict.top_interval)
    ):
        for name in ("value", "low", "high"):
            if not math.isclose(getattr(one, name), getattr(other, name), abs_tol=1e-9):
                raise JudgeError("The extra figures don't agree with the outcome")
    return Extras(correlations, tuple(groups), tuple(borders), float(returns.mean()))
