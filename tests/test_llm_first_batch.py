"""The first batch, with made-up companies, a fake SEC and a fake batch service."""

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest

import run_first_batch as first
from tests.test_llm_batch import FakeBatches
from tests.test_llm_real_test import DAYS, STATEMENT, FakeSec, build, make_filing
from tests.test_llm_scorer import GOOD, HAIKU_45, connect, message
from vega_llm.api_client import Answer, ApiCallError, BatchResult
from vega_llm.budget import Budget
from vega_llm.companies import Company
from vega_llm.real_test import select_reports
from vega_llm.sampling import shuffled_companies
from vega_llm.scorer import make_request

SECRET = "The hidden reason"


class FakeService(FakeBatches):
    """Also counts tokens, and says which price level was used."""

    def __init__(self, *kinds: Any, tier: str = "batch", count: int = 1000) -> None:
        super().__init__(*kinds)
        self.tier = tier
        self.count = count

    def count_tokens(self, request: dict[str, Any]) -> int:
        return self.count

    def batch_results(self, batch_id: str) -> list[BatchResult]:
        results = []
        for result in super().batch_results(batch_id):
            if result.answer is not None:
                text = result.answer.text
                if "score" in text:
                    text = json.dumps({"reason": SECRET, "score": 7})
                answer = replace(result.answer, text=text, tier=self.tier)
                result = BatchResult(result.name, result.kind, answer)
            results.append(result)
        return results


@pytest.fixture
def budget(tmp_path: Path) -> Iterator[Budget]:
    """The cost list as it was after the pilot."""
    costs = Budget(tmp_path / "costs.jsonl", limit=first.SPENT_BEFORE + first.STEP_LIMIT)
    costs.settle(costs.reserve(first.SPENT_BEFORE, "pilot"), first.SPENT_BEFORE)
    yield costs
    costs.close()


def choose(tmp_path: Path, sec: FakeSec, listed) -> first.Choice:
    filings = {}
    companies = []
    for company, found in listed:
        companies.append(company)
        filings[company.cik] = found

    def load(company: Company):
        return filings[company.cik]

    return first.choose(sec, HAIKU_45, companies, load, DAYS, tmp_path / "filings")


def run(tmp_path: Path, client: FakeService, choice: first.Choice, budget: Budget) -> bool:
    def wait(seconds: float) -> None:
        client.ended = True

    return first.run(client, HAIKU_45, choice, budget, tmp_path / "answers", tmp_path, wait)


@pytest.fixture
def choice(tmp_path: Path) -> first.Choice:
    sec, listed = build(tmp_path)
    return choose(tmp_path, sec, listed)


def test_twenty_companies_in_the_fixed_order(tmp_path: Path) -> None:
    sec, listed = build(tmp_path)
    companies = []
    for company, _ in listed:
        companies.append(company)
    order = shuffled_companies(companies, first.SEED)
    # The first is unreadable, the second has only a notice.
    for company, filings in listed:
        if company == order[0]:
            sec.pages[filings[0].text_url()] = b"nothing useful"
        if company == order[1]:
            sec.add(filings[0], "<p>We expect a good quarter.</p>")
    found = choose(tmp_path, sec, listed)
    names = []
    for report in found.reports:
        names.append(report.company)
    assert names == order[2:22]
    assert len(found.problems) == 1 and order[0].name in found.problems[0]
    assert found.skipped == [order[1].name]
    # The filings of the last 8 companies were never opened.
    assert len(sec.opened) == 22


def test_only_the_filings_up_to_the_first_counted_report_are_opened(tmp_path: Path) -> None:
    company = Company(1, "T1", "Company 1")
    sec = FakeSec()
    text = STATEMENT.format(name="Company 1")
    june = text.replace("September 30", "June 30")
    filings = [
        make_filing(company, date(2025, 4, 1), 1),
        make_filing(company, date(2025, 7, 30), 2),
        make_filing(company, date(2025, 8, 5), 3),
        make_filing(company, date(2025, 10, 10), 4),
        make_filing(company, date(2025, 10, 21), 5),
        make_filing(company, date(2025, 11, 12), 6),
    ]
    for filing, page in zip(filings[1:], (june, june, "<p>Soon.</p>", text, text)):
        sec.add(filing, page)
    found = first.first_counted(
        sec, HAIKU_45, company, filings[::-1], DAYS, tmp_path / "one"
    )
    assert found.filing == filings[4]
    assert len(sec.opened) == 4  # not the old one, and not the last one
    # The full test gives the same first report.
    everything, _ = select_reports(
        sec, HAIKU_45, [(company, filings)], DAYS, first.LISTED_AT, tmp_path / "all", True
    )
    assert everything[0] == found


def test_too_few_reports_stop_everything(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 19)
    with pytest.raises(first.FirstBatchError, match="Only 19"):
        choose(tmp_path, sec, listed)


def test_a_good_batch(tmp_path: Path, choice, budget: Budget, capsys) -> None:
    client = FakeService()
    client.ended = False
    first.show_choice(choice, HAIKU_45)
    assert run(tmp_path, client, choice, budget) is True
    assert len(client.sent) == 1 and len(client.sent[0]) == 20
    assert budget.spent() - first.SPENT_BEFORE == 20 * 625_000
    printed = capsys.readouterr().out
    assert "Valid: 20 of 20" in printed and "ALL CHECKS PASSED" in printed
    # Neither the reason nor anything that looks like a score is shown.
    assert SECRET not in printed
    assert "score" not in printed.lower() and "+7" not in printed


@pytest.mark.parametrize("kind", ["expired", "broken"])
def test_it_is_never_sent_again(tmp_path: Path, choice, budget: Budget, kind: str) -> None:
    client = FakeService(kind)
    assert run(tmp_path, client, choice, budget) is False
    assert run(tmp_path, client, choice, budget) is False
    assert len(client.sent) == 1


def test_after_a_lost_connection_nothing_is_sent_again(
    tmp_path: Path, choice, budget: Budget
) -> None:
    client = FakeService()
    client.fail = True
    with pytest.raises(ApiCallError):
        run(tmp_path, client, choice, budget)
    client.fail = False
    with pytest.raises(Exception, match="unknown whether"):
        run(tmp_path, client, choice, budget)
    assert len(client.sent) == 1


def test_a_stopped_program_collects_the_same_batch(
    tmp_path: Path, choice, budget: Budget
) -> None:
    client = FakeService()
    client.ended = False

    def stop(seconds: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        first.run(client, HAIKU_45, choice, budget, tmp_path / "answers", tmp_path, stop)
    assert run(tmp_path, client, choice, budget) is True
    assert len(client.sent) == 1


@pytest.mark.parametrize(
    "client, message_part",
    [
        (FakeService("broken"), "INVALID ANSWER"),
        (FakeService("expired"), "NO ANSWER"),
        (FakeService("missing"), "NO ANSWER"),
        (FakeService(count=1060), "TOKENS DIFFER"),
        (FakeService(count=940), "TOKENS DIFFER"),
        (FakeService(tier="standard"), "standard"),
    ],
)
def test_every_difference_is_reported(
    tmp_path: Path, choice, budget: Budget, capsys, client: FakeService, message_part: str
) -> None:
    assert run(tmp_path, client, choice, budget) is False
    printed = capsys.readouterr().out
    assert message_part in printed and "SOMETHING DIFFERS" in printed


def test_an_invalid_score_is_not_shown(tmp_path: Path, choice, budget: Budget, capsys) -> None:
    client = FakeService(json.dumps({"reason": SECRET, "sco": 99}))
    assert run(tmp_path, client, choice, budget) is False
    printed = capsys.readouterr().out
    assert "99" not in printed and SECRET not in printed


def test_the_limit_is_checked_before_anything_is_sent(
    tmp_path: Path, choice, budget: Budget
) -> None:
    client = FakeService()
    long = replace(choice.reports[0], text="word " * 400_000)
    with pytest.raises(first.FirstBatchError, match="above the limit"):
        run(tmp_path, client, replace(choice, reports=[long] + choice.reports[1:]), budget)
    with pytest.raises(first.FirstBatchError, match="must have 20"):
        run(tmp_path, client, replace(choice, reports=choice.reports[1:]), budget)
    budget.limit += 1
    with pytest.raises(first.FirstBatchError, match="cost list"):
        run(tmp_path, client, choice, budget)
    budget.limit -= 1
    budget.settle(budget.reserve(5, "something else"), 5)
    with pytest.raises(first.FirstBatchError, match="cost list"):
        run(tmp_path, client, choice, budget)
    assert client.sent == []


def test_the_users_limits() -> None:
    assert first.SIZE == 20
    assert first.STEP_LIMIT == 750_000_000
    assert first.APPROVED_MODEL == HAIKU_45


def test_the_free_count_and_the_price_level(monkeypatch: pytest.MonkeyPatch) -> None:
    client, seen = connect(monkeypatch, httpx2.Response(200, json={"input_tokens": 321}))
    request = make_request(HAIKU_45, "A report.")
    assert client.count_tokens(request) == 321
    assert str(seen[0].url) == "https://api.anthropic.com/v1/messages/count_tokens"
    sent = json.loads(seen[0].content)
    assert "max_tokens" not in sent
    assert set(sent) == set(request) - {"max_tokens"}

    for tier in ("batch", "standard"):
        usage = {"input_tokens": 9, "output_tokens": 4, "service_tier": tier}
        client, _ = connect(monkeypatch, httpx2.Response(200, json=message(usage=usage)))
        assert client.send(request) == Answer(GOOD, "end_turn", HAIKU_45, 9, 4, tier)
