"""The whole real test from filings to outcome, with made-up companies and no network."""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import run_real_test
import simulate_real_test
from tests.test_llm_batch import FakeBatches
from tests.test_llm_prices import yahoo
from tests.test_llm_scorer import GOOD, HAIKU_45, FakeClient
from vega_llm import timing
from vega_llm.batch import BatchScorer
from vega_llm.budget import Budget
from vega_llm.companies import Company
from vega_llm.filings import Filing
from vega_llm.judge import judge
from vega_llm.locks import LockedDataError
from vega_llm.real_test import (
    TestReport, count_per_company, load_prices, make_rows, score_reports, select_reports,
)
from vega_llm.scorer import Scorer

DAYS = timing.load_trading_days(date(2025, 1, 2), date(2025, 12, 31))
LISTED_AT = datetime(2025, 12, 1, 21, 0, tzinfo=timezone.utc)
START = date(2025, 8, 1)

PROSE = "<p>{name} grew strongly with good demand again.</p>" + (
    "<p>The stores are open on all days of the week.</p>" * 10
)
STATEMENT = PROSE + """
<p>Three months ended September 30, 2025</p><table>
<tr><td>Net sales</td><td>120</td><td>100</td></tr>
<tr><td>Cost of sales</td><td>80</td><td>70</td></tr>
<tr><td>Net income</td><td>12</td><td>10</td></tr>
<tr><td>Diluted earnings per share</td><td>1.20</td><td>1.00</td></tr></table>"""


def make_filing(company: Company, day: date, number: int = 1, form: str = "8-K") -> Filing:
    accepted = datetime(day.year, day.month, day.day, 21, 5, tzinfo=timezone.utc)
    return Filing(company.cik, company.name, form, f"{company.cik:010d}-25-{number:06d}", accepted)


class FakeSec:
    """Serves filings and tickers. Remembers what was opened."""

    def __init__(self) -> None:
        self.pages: dict[str, bytes] = {}
        self.opened: list[str] = []

    def add(self, filing: Filing, text: str, kind: str = "EX-99.1") -> None:
        local = filing.accepted_at.astimezone(timing_zone()).strftime("%Y%m%d%H%M%S")
        page = (f"<ACCEPTANCE-DATETIME>{local}\n<DOCUMENT><TYPE>{kind}\n<FILENAME>a.htm\n"
                f"<TEXT><html><body>{text}</body></html></TEXT></DOCUMENT>")
        self.pages[filing.text_url()] = page.encode()

    def get(self, url: str) -> bytes:
        self.opened.append(url)
        if "submissions" in url:
            cik = int(url[-15:-5])
            tickers = [] if cik == 5 else [f"T{cik}"]
            return json.dumps({"name": f"Company {cik}", "tickers": tickers}).encode()
        return self.pages[url]


def timing_zone():
    from vega_llm.locks import NEW_YORK

    return NEW_YORK


def fake_yahoo(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
    """SPY stands still. Every company rises by its number in tenths of a percent."""
    ticker = address.split("/")[-1]
    first = datetime.fromtimestamp(int(parameters["period1"]), tz=timezone.utc).date()
    last = datetime.fromtimestamp(int(parameters["period2"]), tz=timezone.utc).date()
    step = 0.0 if ticker == "SPY" else int(ticker[1:]) / 1000
    rows = {}
    price = 100.0
    for trading_day in DAYS:
        if first <= trading_day.day < last:
            rows[trading_day.day] = (price, price * 1.1, price * 0.9, price, price)
            price *= 1 + step
    return 200, yahoo(ticker, rows)


def build(tmp_path: Path, size: int = 30):
    """Companies that report on different days in the autumn of 2025."""
    sec = FakeSec()
    listed = []
    for cik in range(1, size + 1):
        company = Company(cik, f"T{cik}", f"Company {cik}")
        filing = make_filing(company, date(2025, 10, 6) + timedelta(days=cik + cik // 6 * 2))
        sec.add(filing, STATEMENT.format(name=company.name))
        listed.append((company, [filing]))
    return sec, listed


def select(sec: FakeSec, listed, tmp_path: Path, allow: bool = True):
    return select_reports(sec, HAIKU_45, listed, DAYS, LISTED_AT, tmp_path / "filings", allow)


def test_from_filings_to_outcome(tmp_path: Path) -> None:
    sec, listed = build(tmp_path)
    # Company 7's filing is damaged.
    sec.pages[listed[6][1][0].text_url()] = b"nothing useful"
    reports, _ = select(sec, listed, tmp_path)
    assert len(reports) == 30

    budget = Budget(tmp_path / "costs.jsonl")
    scorer = Scorer(FakeClient(GOOD), budget, tmp_path / "answers")
    answers = []
    for report in reports:
        if report.problem is None:
            number = report.company.cik
            text = json.dumps({"reason": "x", "score": number // 3})
            answers.append("broken" if number == 9 else text)
    client = FakeBatches(*answers)
    score_reports(BatchScorer(client, scorer, tmp_path / "batch.json"), HAIKU_45, reports, True)
    assert len(client.sent) == 1

    spy, histories, notes = load_prices(sec, reports, DAYS, tmp_path / "prices", True, fake_yahoo)
    assert notes == ["Company 5: SEC lists no ticker today"]
    rows, _ = make_rows(scorer, HAIKU_45, reports, spy, histories, DAYS, True, True)
    assert len(rows) == 30
    missing = {}
    for row in rows:
        if row.missing is not None:
            missing[row.company] = row.missing
    assert set(missing) == {"Company 5", "Company 7", "Company 9"}
    assert "no price history" in missing["Company 5"]
    assert "can't be read" in missing["Company 7"]
    assert "invalid answer" in missing["Company 9"]
    # Company 10 rises 1% a day: 4 steps from the first open to the fifth close.
    assert rows[9].above_spy == pytest.approx(1.01**4 - 1)
    assert rows[9].first_reaction == pytest.approx(0.01)
    assert rows[9].score == 3
    assert rows[9].our_list == 1.0
    budget.close()


def test_every_step_needs_the_users_flag(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 3)
    with pytest.raises(LockedDataError):
        select(sec, listed, tmp_path, allow=False)
    assert sec.opened == []
    reports, _ = select(sec, listed, tmp_path)
    budget = Budget(tmp_path / "costs.jsonl")
    scorer = Scorer(FakeClient(GOOD), budget, tmp_path / "answers")
    client = FakeBatches()
    with pytest.raises(LockedDataError):
        score_reports(BatchScorer(client, scorer, tmp_path / "b.json"), HAIKU_45, reports)
    assert client.sent == []
    with pytest.raises(LockedDataError):
        load_prices(sec, reports, DAYS, tmp_path / "prices", fetch=fake_yahoo)
    spy, histories, _ = load_prices(sec, reports, DAYS, tmp_path / "prices", True, fake_yahoo)
    with pytest.raises(LockedDataError):
        make_rows(scorer, HAIKU_45, reports, spy, histories, DAYS, True)
    with pytest.raises(LockedDataError):
        make_rows(scorer, HAIKU_45, reports, spy, histories, DAYS, False, True)
    budget.close()


def test_only_first_full_and_finished_reports_are_counted(tmp_path: Path) -> None:
    company = Company(1, "T1", "Company 1")
    sec = FakeSec()
    text = STATEMENT.format(name="Company 1")
    old = make_filing(company, date(2025, 4, 1), 1)
    summer = make_filing(company, date(2025, 7, 30), 2)
    repeat = make_filing(company, date(2025, 8, 5), 3)
    notice = make_filing(company, date(2025, 10, 10), 4)
    full = make_filing(company, date(2025, 10, 21), 5)
    amended = make_filing(company, date(2025, 10, 22), 6, "8-K/A")
    late = make_filing(company, date(2025, 12, 2), 7)
    june = text.replace("September 30", "June 30")
    sec.add(summer, june)
    sec.add(repeat, june)
    sec.add(notice, "<p>We expect a good quarter.</p>")
    sec.add(full, text)
    sec.add(amended, text)
    filings = [late, amended, full, notice, repeat, summer, old]
    reports, aside = select(sec, [(company, filings)], tmp_path)
    found = []
    for report in reports:
        found.append(report.filing.accession)
    assert found == [full.accession]
    # The quarter was already reported in July, before the test started.
    assert len(aside) == 3
    # The old and the late filing were never opened.
    assert len(sec.opened) == 5


def test_a_report_whose_5_days_have_not_passed_is_set_aside(tmp_path: Path) -> None:
    company = Company(1, "T1", "Company 1")
    sec = FakeSec()
    filing = make_filing(company, date(2025, 11, 25))
    sec.add(filing, STATEMENT.format(name="Company 1"))
    reports, aside = select(sec, [(company, [filing])], tmp_path)
    assert reports == []
    assert "had not passed" in aside[0]


def test_a_full_report_without_a_press_release_is_listed(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 1)
    sec.add(listed[0][1][0], STATEMENT.format(name="Company 1"), kind="8-K")
    reports, _ = select(sec, listed, tmp_path)
    assert "No press release exhibit" in reports[0].problem
    assert reports[0].text is None


def test_a_nearly_empty_press_release_is_listed(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 1)
    sec.add(listed[0][1][0], STATEMENT.replace(PROSE, "<p>See below.</p>").format(name="x"))
    reports, _ = select(sec, listed, tmp_path)
    assert "sentences" in reports[0].problem


def test_requests_without_an_answer_are_sent_again_but_not_forever(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 2)
    reports, _ = select(sec, listed, tmp_path)
    budget = Budget(tmp_path / "costs.jsonl")
    scorer = Scorer(FakeClient(GOOD), budget, tmp_path / "answers")
    client = FakeBatches("expired", "succeeded")
    score_reports(BatchScorer(client, scorer, tmp_path / "b.json"), HAIKU_45, reports, True)
    sizes = []
    for sent in client.sent:
        sizes.append(len(sent))
    assert sizes == [2, 1, 1]
    spy, histories, _ = load_prices(sec, reports, DAYS, tmp_path / "prices", True, fake_yahoo)
    rows, _ = make_rows(scorer, HAIKU_45, reports, spy, histories, DAYS, True, True)
    assert rows[0].missing == "no answer from the model"
    budget.close()


def test_companies_with_few_reports_are_named() -> None:
    companies = []
    reports = []
    for cik, number in ((1, 2), (2, 2), (3, 1), (4, 0), (5, 3)):
        company = Company(cik, f"T{cik}", f"Company {cik}")
        companies.append(company)
        for _ in range(number):
            filing = make_filing(company, date(2025, 10, 6))
            reports.append(TestReport(company, filing, "x", None))
    assert count_per_company(companies, reports) == [
        "Company 3: 1 counted reports, usual 2",
        "Company 4: 0 counted reports, usual 2",
    ]
    assert len(count_per_company(companies, [])) == 5


def test_the_program_waits_for_a_slow_batch(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 1)
    reports, _ = select(sec, listed, tmp_path)
    budget = Budget(tmp_path / "costs.jsonl")
    scorer = Scorer(FakeClient(GOOD), budget, tmp_path / "answers")
    client = FakeBatches()
    client.ended = False
    waits = []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        client.ended = len(waits) == 3

    score_reports(BatchScorer(client, scorer, tmp_path / "b.json"), HAIKU_45, reports, True, wait)
    assert waits == [60, 60, 60]
    budget.close()


def test_steps_b_and_c_need_their_own_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    # The user approved the model, step B with $19 and step C on 2026-12-23.
    assert run_real_test.APPROVED_MODEL == HAIKU_45
    assert run_real_test.APPROVED_LIMIT == 19_000_000_000
    monkeypatch.setattr(run_real_test, "APPROVED_LIMIT", None)
    assert run_real_test.OUTCOME_APPROVED is True
    monkeypatch.setattr(run_real_test, "OUTCOME_APPROVED", False)
    for option, step in (("--score", "step B"), ("--outcome", "step C")):
        monkeypatch.setattr("sys.argv", ["run_real_test.py", option])
        with pytest.raises(LockedDataError, match=f"not approved {step}"):
            run_real_test.main()
    # Without a choice nothing happens, and both at once is no choice.
    for arguments in ([], ["--score", "--outcome"]):
        monkeypatch.setattr("sys.argv", ["run_real_test.py"] + arguments)
        run_real_test.main()
        assert "Choose" in capsys.readouterr().out


def test_the_outcome_is_calculated_only_once(tmp_path: Path) -> None:
    result = tmp_path / "result.txt"
    assert run_real_test.check_score_approved(HAIKU_45, 5) == (HAIKU_45, 5)
    assert run_real_test.check_outcome_approved(HAIKU_45, True, result) == HAIKU_45
    result.write_text("done", encoding="utf-8")
    with pytest.raises(LockedDataError, match="only once"):
        run_real_test.check_outcome_approved(HAIKU_45, True, result)


def test_the_result_names_every_missing_report() -> None:
    from tests.test_llm_judge import made_up
    from vega_llm.judge import Row

    rows = made_up(600, 0.0)
    rows[0] = Row("Gone Ltd", date(2025, 3, 3), 1, None, None, 0.1, 0.1, "no price history found")
    text = run_real_test.describe(judge(rows, allow_returns=True), ["a note"])
    assert "Gone Ltd, 2025-03-03: no price history found" in text
    assert "missing: 1" in text
    assert "a note" in text
    assert "up to about 8% of the reports could be absent" in text


def test_a_weak_edge_is_called_weak() -> None:
    from vega_llm.judge import EDGE, Measure, Verdict

    for high, expected in ((0.07, True), (0.09, False)):
        found = Measure(0.04, 0.01, high)
        verdict = Verdict(EDGE, found, found, 0.01, 10, 5, 4.0, (), 0, found, None)
        assert "in pairs: can't be calculated" in run_real_test.describe(verdict, [])
        assert "Interval for c: +1.00% to" in run_real_test.describe(verdict, [])
        assert ("edge is weak" in run_real_test.describe(verdict, [])) is expected


def test_the_simulation_makes_the_pilots_kind_of_scores() -> None:
    import numpy as np

    assert len(simulate_real_test.PILOT_SCORES) == 120
    generator = np.random.default_rng(1)
    hidden = generator.normal(size=1200)
    scores = simulate_real_test.make_scores(hidden)
    assert (scores == 8).sum() == 30  # 3 of 120 in the pilot
    assert (scores == -7).sum() == 50
    assert np.corrcoef(scores, hidden)[0, 1] > 0.9


def test_the_simulation_gives_the_wanted_correlation() -> None:
    import numpy as np

    size = 2000
    calendar = simulate_real_test.Calendar(
        np.arange(size) % 500, np.arange(size) % 11, np.arange(size) % 200,
        np.arange(size) % 200 // 5, 205,
    )
    link = simulate_real_test.find_link(calendar, 0.10)
    generator = np.random.default_rng(2)
    values = []
    for _ in range(100):
        data = simulate_real_test.simulate(calendar, simulate_real_test.NORMAL, link, generator)
        table = simulate_real_test.judge.rank_table([data[0], data[4]])
        values.append(float((table[:, 1] * table[:, 2]).mean()))
    assert np.mean(values) == pytest.approx(0.10, abs=0.01)
    assert simulate_real_test.find_link(calendar, 0.0) == 0.0
