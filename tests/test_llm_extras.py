"""The descriptive figures of the final report, with made-up numbers."""

from dataclasses import replace

import numpy as np
import pytest

from tests.test_llm_judge import made_up
from vega_llm import extras, judge
from vega_llm.judge import JudgeError, Measure
from vega_llm.locks import LockedDataError


def test_five_groups_by_hand() -> None:
    scores = np.array([5.0, -3, 1, 9, -8, 2, 4, 7, -1, 0])
    returns = np.array([0.06, 0.02, 0.05, 0.10, 0.01, 0.07, 0.08, 0.09, 0.03, 0.04])
    averages, borders = extras.split_groups(scores, returns)
    # Lowest two: -8 and -3 with 1% and 2%, and so on.
    assert averages == pytest.approx([0.015, 0.035, 0.06, 0.07, 0.095])
    assert borders == [(-8, -3), (-1, 0), (1, 2), (4, 5), (7, 9)]


def test_reports_with_the_same_score_share_the_places() -> None:
    # Two places per group. The four reports with score 1 average 4%, and fill the last
    # place of group 1, all of group 2 and the first place of group 3.
    scores = np.array([0.0, 1, 1, 1, 1, 2, 3, 4, 5, 6])
    returns = np.array([0.0, 0.01, 0.03, 0.05, 0.07, 0.10, 0.02, 0.04, 0.06, 0.08])
    averages, borders = extras.split_groups(scores, returns)
    assert averages == pytest.approx([0.02, 0.04, 0.07, 0.03, 0.07])
    assert borders == [(0, 1), (1, 1), (1, 2), (3, 4), (5, 6)]


def test_the_figures_agree_with_the_judge() -> None:
    rows = made_up(601, 0.001)
    rows[3] = replace(rows[3], our_list=None)
    rows[4] = replace(rows[4], missing="no price history found", above_spy=None)
    verdict = judge.judge(rows, allow_returns=True)
    found = extras.calculate_extras(rows, verdict, allow_returns=True)
    assert found.correlations["Claude"].value == pytest.approx(verdict.correlation.value)
    assert found.groups[-1].high == pytest.approx(verdict.top_interval.high)
    total = 0.0
    for group in found.groups:
        total += group.value
    assert total / 5 == pytest.approx(found.average_of_all)
    wrong = replace(verdict, correlation=Measure(0.5, 0.4, 0.6))
    with pytest.raises(JudgeError, match="agree"):
        extras.calculate_extras(rows, wrong, allow_returns=True)
    with pytest.raises(LockedDataError):
        extras.calculate_extras(rows, verdict)


def test_each_predictor_has_its_own_correlation() -> None:
    rows = []
    for row in made_up(500, 0.0):
        # Not exact opposites, because those can't be told apart in rule b.
        opposite = -row.above_spy + 0.01 * row.vader
        rows.append(replace(row, first_reaction=row.above_spy, vader=opposite))
    verdict = judge.judge(rows, allow_returns=True)
    found = extras.calculate_extras(rows, verdict, allow_returns=True).correlations
    assert list(found) == ["Claude", "First reaction", "Our word list", "VADER"]
    assert found["First reaction"].value == pytest.approx(1)
    assert found["VADER"].value < -0.9
    assert abs(found["Our word list"].value) < 0.2


def test_a_report_without_listed_words_gets_the_middle_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = []
    for row in made_up(500, 0.0):
        rows.append(replace(row, our_list=row.our_list + 5))
    rows[3] = replace(rows[3], our_list=None)
    verdict = judge.judge(rows, allow_returns=True)
    seen = []
    original = judge.rank_table

    def remember(columns: list[np.ndarray]) -> np.ndarray:
        seen.append(columns[0])
        return original(columns)

    monkeypatch.setattr(judge, "rank_table", remember)
    extras.calculate_extras(rows, verdict, allow_returns=True)
    known = np.delete(seen[2], 3)  # the third table is our word list
    assert seen[2][3] == pytest.approx(np.median(known))
    assert seen[2][3] > 1
