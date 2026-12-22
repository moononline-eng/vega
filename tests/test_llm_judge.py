"""The measures and outcomes of the real test, with made-up numbers."""

import math
from datetime import date, timedelta

import numpy as np
import pytest

from vega_llm import judge
from vega_llm.judge import EDGE, INCONCLUSIVE, NO_STRONG_EDGE, JudgeError, Measure, Row
from vega_llm.locks import LockedDataError


def made_up(size: int, link: float, seed: int = 1) -> list[Row]:
    generator = np.random.default_rng(seed)
    rows = []
    for number in range(size):
        score = int(generator.integers(-10, 11))
        noise = generator.normal(0, 0.05)
        rows.append(Row(f"Company {number}", date(2025, 1, 6) + timedelta(days=number % 280),
                        score, link * score + noise, generator.normal(), generator.normal(),
                        generator.normal()))
    return rows


@pytest.mark.parametrize(
    "probability, freedom, expected",
    # From a printed table of the t-distribution.
    [(0.975, 1, 12.706), (0.975, 4, 2.776), (0.975, 10, 2.228), (0.975, 30, 2.042),
     (0.975, 1000, 1.962), (0.95, 5, 2.015)],
)
def test_t_quantile(probability: float, freedom: float, expected: float) -> None:
    assert judge.t_quantile(probability, freedom) == pytest.approx(expected, abs=0.001)


def test_correlation_by_hand() -> None:
    # Ranks 1,2,3,4 against 1,3,2,4: 1 - 6 x 2 / (4 x 15) = 0.8
    one = np.array([1.0, 2, 3, 4])
    other = np.array([5.0, 9, 7, 30])
    noise = np.array([2.0, 1, 4, 3])
    table = judge.rank_table([one, noise, noise, noise, other])
    sums = judge.week_sums(table, np.array([1, 1, 2, 2]))
    assert judge.correlations(sums.sum(axis=0)[None])[0] == pytest.approx(0.8)


def test_interval_by_hand() -> None:
    # The mean of 1, 2 and 6 with one week each. Without one: 4, 3.5 and 1.5.
    # Error: sqrt(2/3 x (1 + 0.25 + 2.25)) = 1.527525
    sums = np.zeros((3, 2, 2))
    values = [1.0, 2.0, 6.0]
    for week in range(3):
        sums[week] = [[1, values[week]], [values[week], values[week] ** 2]]

    def mean(tables: np.ndarray) -> np.ndarray:
        return tables[:, 0, 1] / tables[:, 0, 0]

    found = judge.measure(mean, sums, 2.0)
    assert found.value == pytest.approx(3)
    assert found.low == pytest.approx(3 - 2 * 1.527525, abs=1e-5)
    assert found.high == pytest.approx(3 + 2 * 1.527525, abs=1e-5)


def test_leaving_out_a_week_equals_calculating_without_it() -> None:
    generator = np.random.default_rng(3)
    columns = []
    for _ in range(5):
        columns.append(generator.normal(size=60))
    weeks = np.arange(60) % 6
    table = judge.rank_table(columns)
    sums = judge.week_sums(table, weeks)
    left = table[weeks != 2]
    plain = np.linalg.lstsq(left[:, :5], left[:, 5], rcond=None)[0][1]
    without = (sums.sum(axis=0) - sums[2])[None]
    assert judge.coefficients(without)[0] == pytest.approx(plain)
    assert judge.correlations(without)[0] == pytest.approx(np.corrcoef(left[:, 1], left[:, 5])[0, 1])


def test_reports_in_the_same_week_give_a_wider_interval() -> None:
    generator = np.random.default_rng(4)
    weeks = np.repeat(np.arange(40), 10)
    shared_score = np.repeat(generator.normal(size=40), 10)
    shared_return = np.repeat(generator.normal(size=40), 10)
    columns = [shared_score + generator.normal(size=400) * 0.1, generator.normal(size=400),
               generator.normal(size=400), generator.normal(size=400),
               shared_return + generator.normal(size=400) * 0.1]
    together = judge.measure_all(*columns, weeks)[0]
    alone = judge.measure_all(*columns, np.arange(400))[0]
    assert together.high - together.low > 2.5 * (alone.high - alone.low)


def test_effective_weeks() -> None:
    sums = np.zeros((3, 2, 2))
    sums[:, 0, 0] = [10, 10, 10]
    assert judge.effective_weeks(sums) == pytest.approx(3)
    sums[:, 0, 0] = [98, 1, 1]
    assert judge.effective_weeks(sums) == pytest.approx(10000 / 9606)


def test_weeks_run_from_monday_to_sunday() -> None:
    assert judge.week_number(date(2025, 2, 3)) == judge.week_number(date(2025, 2, 9))
    assert judge.week_number(date(2025, 2, 9)) != judge.week_number(date(2025, 2, 10))
    # New Year doesn't split a week.
    assert judge.week_number(date(2025, 12, 29)) == judge.week_number(date(2026, 1, 2))


def test_the_score_must_add_something_to_the_first_reaction() -> None:
    generator = np.random.default_rng(5)
    reaction = generator.normal(size=3000)
    score = reaction + generator.normal(size=3000)
    returns = reaction + generator.normal(size=3000)
    weeks = np.arange(3000) % 60
    noise = generator.normal(size=(2, 3000))
    found = judge.measure_all(score, reaction, noise[0], noise[1], returns, weeks)
    assert found[0].low > 0.3
    assert found[1].low < 0 < found[1].high


def test_the_top_20_percent_with_ties() -> None:
    scores = np.array([9.0, 8, 8, 8, 1, 1, 1, 1, 1, 1])
    returns = np.array([0.04, 0.03, 0.02, 0.01, 9, 9, 9, 9, 9, 9])
    # 2 places: the 9, and one place shared by the three 8s with average 2%.
    assert judge.average_of_top(scores, returns) == pytest.approx(0.03)
    assert judge.average_of_top(np.ones(10), np.arange(10.0)) == pytest.approx(4.5)


GOOD = Measure(0.1, 0.01, 0.19)


@pytest.mark.parametrize(
    "correlation, beyond, top, missing, expected",
    [
        (GOOD, GOOD, 0.005, 0.0, EDGE),
        (GOOD, GOOD, 0.005, 0.05, EDGE),
        (GOOD, GOOD, 0.005, 0.0501, INCONCLUSIVE),
        (GOOD, GOOD, 0.0049, 0.0, INCONCLUSIVE),
        (Measure(0.1, 0.0, 0.2), GOOD, 0.01, 0.0, INCONCLUSIVE),
        (GOOD, Measure(0.1, 0.0, 0.2), 0.01, 0.0, INCONCLUSIVE),
        (Measure(0.0, -0.079, 0.079), GOOD, 0.01, 0.0, NO_STRONG_EDGE),
        (Measure(0.0, -0.08, 0.08), GOOD, 0.01, 0.0, INCONCLUSIVE),
        (Measure(0.04, 0.01, 0.07), GOOD, 0.01, 0.0, EDGE),  # both fit, the edge comes first
        (Measure(0.04, 0.01, 0.07), GOOD, 0.001, 0.0, NO_STRONG_EDGE),
        (Measure(-0.2, -0.3, -0.1), GOOD, 0.01, 0.0, NO_STRONG_EDGE),
        (Measure(0.0, -0.05, 0.05), GOOD, 0.01, 0.06, INCONCLUSIVE),
    ],
)
def test_the_three_outcomes(correlation, beyond, top, missing, expected) -> None:
    assert judge.decide(correlation, beyond, top, missing) == expected


def test_whole_judgement() -> None:
    clear = judge.judge(made_up(1500, 0.002), allow_returns=True)
    assert clear.outcome == EDGE
    assert (clear.reports, clear.weeks, clear.missing) == (1500, 40, ())
    assert judge.judge(made_up(3000, 0.0), allow_returns=True).outcome == NO_STRONG_EDGE
    assert judge.judge(made_up(150, 0.0), allow_returns=True).outcome == INCONCLUSIVE


def test_nothing_is_judged_without_the_users_flag() -> None:
    with pytest.raises(LockedDataError):
        judge.judge(made_up(500, 0.0))


def test_missing_reports_are_listed_and_too_many_give_no_verdict() -> None:
    rows = made_up(1500, 0.002)
    rows[0] = Row("Gone Ltd", date(2025, 3, 3), 5, None, None, 0.1, 0.1, "no price history found")
    rows[1] = Row("Odd Ltd", date(2025, 3, 4), 5, math.nan, 0.1, 0.1, 0.1)
    found = judge.judge(rows, allow_returns=True)
    assert found.missing == ("Gone Ltd, 2025-03-03: no price history found",
                             "Odd Ltd, 2025-03-04: a value is missing without a reason")
    assert (found.reports, found.outcome) == (1498, EDGE)
    for number in range(76):
        rows[number] = Row("Gone Ltd", date(2025, 3, 3), None, 0.1, 0.1, 0.1, 0.1, "invalid answer")
    assert judge.judge(rows, allow_returns=True).outcome == INCONCLUSIVE


def test_reports_without_listed_words_are_kept() -> None:
    rows = made_up(500, 0.0)
    row = rows[3]
    rows[3] = Row(row.company, row.entry_day, row.score, row.above_spy, row.first_reaction, None,
                  row.vader)
    found = judge.judge(rows, allow_returns=True)
    assert (found.reports, found.without_list_words) == (500, 1)


def test_useless_numbers_are_refused() -> None:
    with pytest.raises(JudgeError):
        judge.judge([], allow_returns=True)
    rows = []
    for row in made_up(200, 0.0):
        rows.append(Row(row.company, row.entry_day, 5, row.above_spy, 0.1, 0.1, 0.1))
    with pytest.raises(JudgeError, match="the same"):
        judge.judge(rows, allow_returns=True)
    with pytest.raises(JudgeError, match="weeks"):
        judge.judge(made_up(14, 0.0), allow_returns=True)


def test_the_order_of_the_reports_does_not_matter() -> None:
    rows = made_up(400, 0.001)
    first = judge.judge(rows, allow_returns=True)
    second = judge.judge(rows[::-1], allow_returns=True)
    assert first.correlation.value == pytest.approx(second.correlation.value)
    assert first.correlation.low == pytest.approx(second.correlation.low)
    assert first.outcome == second.outcome


def test_uneven_weeks_give_a_wider_interval() -> None:
    import numpy as np

    from vega_llm import judge as module

    generator = np.random.default_rng(3)
    columns = []
    for _ in range(5):
        columns.append(generator.normal(size=300))
    # One week of 100 reports and twenty of 10 count as 300^2 / 12000 = 7.5 weeks.
    weeks = np.array([0] * 100 + list(np.repeat(np.arange(1, 21), 10)))
    correlation, _, _, number, effective = module.measure_all(*columns, weeks)
    assert number == 21
    assert effective == pytest.approx(7.5)
    sums = module.week_sums(module.rank_table(columns), weeks)
    one = module.measure(module.correlations, sums, 1.0)
    limit = (correlation.high - correlation.value) / (one.high - one.value)
    assert limit == pytest.approx(module.t_quantile(0.975, 6.5))


def test_a_report_without_listed_words_gets_the_middle_rank() -> None:
    from dataclasses import replace

    from vega_llm import judge as module

    # All tones are above zero, so that zero would be the lowest and not the middle.
    rows = []
    for index, row in enumerate(made_up(300, 0.0)):
        rows.append(replace(row, our_list=0.5 + index / 1000))
    rows[0] = replace(rows[0], our_list=None)
    found = module.judge(rows, allow_returns=True)
    rows[0] = replace(rows[0], our_list=0.650)  # the median of 0.501 to 0.799
    assert found.beyond_baselines == module.judge(rows, allow_returns=True).beyond_baselines
    assert found.without_list_words == 1


# --- Extra figures, which never decide -------------------------------------------


def test_the_top_interval_by_hand() -> None:
    # The top 20% of 5 reports is one report. Weeks 1 to 5 hold one each, returns 5%, 3%,
    # 2%, 1%, 0%. With one left out, 0.8 of a place remains, so the average is that of the
    # best one left: 3% without the first, otherwise 5%.
    scores = np.array([9.0, 8, 7, 6, 5])
    returns = np.array([0.05, 0.03, 0.02, 0.01, 0.0])
    found = judge.top_interval(scores, returns, np.arange(5), 2.0)
    error = math.sqrt(4 / 5 * 0.02**2)
    assert found.value == pytest.approx(0.05)
    assert found.low == pytest.approx(0.05 - 2 * error)
    assert found.high == pytest.approx(0.05 + 2 * error)


def test_paired_weeks_are_the_same_as_renamed_weeks() -> None:
    generator = np.random.default_rng(5)
    columns = []
    for _ in range(5):
        columns.append(generator.normal(size=400))
    table = judge.rank_table(columns)
    weeks = np.repeat(np.arange(100, 140), 10)
    found = judge.paired_interval(table, weeks)
    by_hand = np.repeat(np.arange(20), 20)  # weeks 100 and 101 are the first pair
    sums = judge.week_sums(table, by_hand)
    assert found == judge.measure(judge.correlations, sums, judge.t_quantile(0.975, 19))
    assert judge.paired_interval(table, np.repeat([1, 2], 200)) is None


def test_the_extra_figures_never_decide(monkeypatch: pytest.MonkeyPatch) -> None:
    for link in (0.0, 0.002, -0.002):
        rows = made_up(600, link)
        before = judge.judge(rows, allow_returns=True)
        assert before.top_interval.low < before.top_return < before.top_interval.high
        assert before.paired_weeks.value == pytest.approx(before.correlation.value)
        for extreme in (Measure(-9, -9, -9), Measure(9, 9, 9)):
            with monkeypatch.context() as changed:
                changed.setattr(judge, "top_interval", always_gives(extreme))
                changed.setattr(judge, "paired_interval", always_gives(extreme))
                after = judge.judge(rows, allow_returns=True)
            assert after.top_interval == extreme
            assert after.outcome == before.outcome


def always_gives(value: Measure):
    def always(*_: object) -> Measure:
        return value

    return always
