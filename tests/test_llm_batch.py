"""The batch service, with a fake API. Nothing here can cost money."""

import json
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx2
import pytest

from tests.test_llm_scorer import EARLY, GOOD, HAIKU_45, HAIKU_55, FakeClient, connect, message
from vega_llm import batch
from vega_llm.api_client import Answer, ApiCallError, BatchResult
from vega_llm.batch import BatchError, BatchReport, BatchScorer, Collected
from vega_llm.budget import Budget, BudgetError, call_cost
from vega_llm.locks import LockedDataError
from vega_llm.scorer import Scorer, highest_cost, make_request

LATE = datetime(2026, 7, 2, 12, tzinfo=timezone.utc)


class FakeBatches:
    """Remembers batches and answers them with prepared kinds of results."""

    def __init__(self, *kinds: Any) -> None:
        self.kinds = list(kinds)
        self.sent: list[list[tuple[str, dict[str, Any]]]] = []
        self.ended = True
        self.fail = False

    def create_batch(self, requests: list[tuple[str, dict[str, Any]]]) -> str:
        self.sent.append(requests)
        if self.fail:
            raise ApiCallError("APITimeoutError")
        return f"batch-{len(self.sent)}"

    def batch_has_ended(self, batch_id: str) -> bool:
        return self.ended

    def batch_results(self, batch_id: str) -> list[BatchResult]:
        results = []
        for index, (name, request) in enumerate(self.sent[int(batch_id[6:]) - 1]):
            kind = self.kinds[index] if index < len(self.kinds) else "succeeded"
            answer = None
            if kind == "missing":
                continue
            if kind not in ("errored", "expired", "canceled"):
                text = GOOD if kind == "succeeded" else kind
                answer = Answer(text, "end_turn", request["model"], 1000, 50)
                kind = "succeeded"
            results.append(BatchResult(name, kind, answer))
        return results[::-1]  # the service may use any order


@pytest.fixture
def budget(tmp_path: Path) -> Iterator[Budget]:
    costs = Budget(tmp_path / "costs.jsonl")
    yield costs
    costs.close()


def make(tmp_path: Path, budget: Budget, client: FakeBatches) -> BatchScorer:
    scorer = Scorer(FakeClient(GOOD), budget, tmp_path / "answers")
    return BatchScorer(client, scorer, tmp_path / "batch.json")


def reports(number: int, accepted_at: datetime = EARLY) -> list[BatchReport]:
    made = []
    for index in range(number):
        made.append(BatchReport(f"Lemonade report {index}.", accepted_at))
    return made


def test_the_batch_price_is_half() -> None:
    assert call_cost(HAIKU_45, 1000, 50, batch=True) * 2 == call_cost(HAIKU_45, 1000, 50)
    # Official batch prices: $0.05 and $0.25 per million, and above 100,000 tokens 5 times.
    assert call_cost(HAIKU_55, 100_000, 1_000_000, batch=True) == 5_000_000 + 250_000_000
    assert call_cost(HAIKU_55, 200_000, 0, batch=True) == 50_000_000


def test_answers_are_saved_and_paid_at_half_price(tmp_path: Path, budget: Budget) -> None:
    client = FakeBatches()
    work = make(tmp_path, budget, client)
    assert work.submit(HAIKU_45, reports(3)) == 3
    reserved = 0
    for name, request in client.sent[0]:
        reserved += highest_cost(request, batch=True)
        assert len(name) == 64
    assert budget.spent() == reserved
    assert work.collect() == Collected(3, {})
    assert budget.spent() == 3 * 625_000
    assert budget.open_calls == set()
    # A batch answer and a single answer are the same thing afterwards.
    assert work.scorer.score(HAIKU_45, "Lemonade report 1.", EARLY, 1).score == 4
    assert work.submit(HAIKU_45, reports(3)) == 0
    assert len(client.sent) == 1


def test_the_request_is_the_same_as_for_a_single_call(tmp_path: Path, budget: Budget) -> None:
    client = FakeBatches()
    make(tmp_path, budget, client).submit(HAIKU_55, reports(1))
    assert client.sent[0][0][1] == make_request(HAIKU_55, "Lemonade report 0.")


def test_only_real_answers_cost_money_and_invalid_ones_are_not_repeated(
    tmp_path: Path, budget: Budget
) -> None:
    client = FakeBatches("succeeded", "errored", "expired", "canceled", "nonsense")
    work = make(tmp_path, budget, client)
    work.submit(HAIKU_45, reports(5))
    assert work.collect() == Collected(2, {"errored": 1, "expired": 1, "canceled": 1})
    assert budget.spent() == 2 * 625_000
    # Only the three without an answer are sent again.
    client.kinds = []
    assert work.submit(HAIKU_45, reports(5)) == 3
    work.collect()
    assert "not valid JSON" in work.scorer.score(HAIKU_45, "Lemonade report 4.", EARLY, 1).error


def test_a_request_without_any_result_stays_counted(tmp_path: Path, budget: Budget) -> None:
    client = FakeBatches("missing")
    work = make(tmp_path, budget, client)
    work.submit(HAIKU_45, reports(1))
    before = budget.spent()
    assert work.collect() == Collected(0, {"no result": 1})
    assert budget.spent() == before > 0


def test_the_limit_makes_batches_smaller_and_then_stops(tmp_path: Path) -> None:
    one = highest_cost(make_request(HAIKU_45, "Lemonade report 0."), batch=True)
    small = Budget(tmp_path / "small.jsonl", limit=int(2.5 * one))
    client = FakeBatches()
    work = make(tmp_path, small, client)
    assert work.submit(HAIKU_45, reports(5)) == 2
    assert small.spent() <= small.limit
    work.collect()
    small.limit = small.spent() + one - 1
    with pytest.raises(BudgetError, match="is left"):
        work.submit(HAIKU_45, reports(5))
    assert len(client.sent) == 1
    small.close()


def test_batches_are_kept_small(
    tmp_path: Path, budget: Budget, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = make(tmp_path, budget, FakeBatches())
    monkeypatch.setattr(batch, "MOST_REQUESTS", 2)
    assert work.submit(HAIKU_45, reports(5)) == 2
    work.collect()
    monkeypatch.setattr(batch, "MOST_BYTES", 10)
    assert work.submit(HAIKU_45, reports(5)) == 1


def test_one_locked_report_stops_the_batch_before_any_money_is_reserved(
    tmp_path: Path, budget: Budget
) -> None:
    client = FakeBatches()
    work = make(tmp_path, budget, client)
    with pytest.raises(LockedDataError):
        work.submit(HAIKU_55, reports(2) + reports(1, LATE))
    assert (client.sent, budget.spent()) == ([], 0)
    assert work.submit(HAIKU_55, reports(1, LATE), allow_locked_reports=True) == 1


def test_only_one_batch_at_a_time_and_waiting_is_possible(tmp_path: Path, budget: Budget) -> None:
    client = FakeBatches()
    client.ended = False
    work = make(tmp_path, budget, client)
    with pytest.raises(BatchError, match="No batch"):
        work.collect()
    work.submit(HAIKU_45, reports(1))
    assert work.collect() is None
    with pytest.raises(BatchError, match="already"):
        work.submit(HAIKU_45, reports(2))


def test_a_new_program_continues_after_a_stop(
    tmp_path: Path, budget: Budget, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeBatches()
    work = make(tmp_path, budget, client)
    work.submit(HAIKU_45, reports(3))
    real_settle = budget.settle
    calls = []

    def stop_at_the_second(call: int, cost: int) -> None:
        calls.append(call)
        if len(calls) == 2:
            raise KeyboardInterrupt
        real_settle(call, cost)

    # The second answer is saved, but the program stops before its cost is settled.
    monkeypatch.setattr(budget, "settle", stop_at_the_second)
    with pytest.raises(KeyboardInterrupt):
        work.collect()
    monkeypatch.setattr(budget, "settle", real_settle)
    assert make(tmp_path, budget, client).collect() == Collected(3, {})
    assert budget.spent() == 3 * 625_000
    assert budget.open_calls == set()


def test_a_lost_connection_is_never_guessed_about(tmp_path: Path, budget: Budget) -> None:
    client = FakeBatches()
    client.fail = True
    work = make(tmp_path, budget, client)
    with pytest.raises(ApiCallError):
        work.submit(HAIKU_45, reports(2))
    reserved = budget.spent()
    assert reserved > 0
    for action in (work.collect, try_to_submit(work)):
        with pytest.raises(BatchError):
            action()
    assert len(client.sent) == 1
    # A person finds the batch in the Console.
    work.set_batch_id("batch-1")
    assert work.collect() == Collected(2, {})


def try_to_submit(work: BatchScorer):
    def submit() -> int:
        return work.submit(HAIKU_45, reports(2))

    return submit


def test_a_batch_that_was_never_created_gives_the_money_back(
    tmp_path: Path, budget: Budget
) -> None:
    client = FakeBatches()
    client.fail = True
    work = make(tmp_path, budget, client)
    with pytest.raises(ApiCallError):
        work.submit(HAIKU_45, reports(2))
    work.confirm_not_created()
    assert budget.spent() == 0
    client.fail = False
    assert work.submit(HAIKU_45, reports(2)) == 2
    with pytest.raises(BatchError):
        work.confirm_not_created()
    with pytest.raises(BatchError):
        work.set_batch_id("other")


def test_strange_results_and_damaged_files_stop_the_program(
    tmp_path: Path, budget: Budget
) -> None:
    client = FakeBatches()
    work = make(tmp_path, budget, client)
    work.submit(HAIKU_45, reports(1))
    client.sent[0].append(("stranger", make_request(HAIKU_45, "x")))
    with pytest.raises(BatchError, match="belong"):
        work.collect()
    (tmp_path / "batch.json").write_text('{"batch_id": 1}', encoding="utf-8")
    with pytest.raises(BatchError, match="damaged"):
        work.collect()


def test_the_real_connection_with_a_fake_server(monkeypatch: pytest.MonkeyPatch) -> None:
    status = {
        "id": "msgbatch_1", "type": "message_batch", "processing_status": "in_progress",
        "request_counts": {"processing": 1, "succeeded": 0, "errored": 0, "canceled": 0,
                           "expired": 0},
        "created_at": "2026-12-22T00:00:00Z", "expires_at": "2026-12-23T00:00:00Z",
        "ended_at": None, "archived_at": None, "cancel_initiated_at": None, "results_url": None,
    }
    client, seen = connect(monkeypatch, httpx2.Response(200, json=status))
    request = make_request(HAIKU_45, "A report.")
    assert client.create_batch([("name-1", request)]) == "msgbatch_1"
    assert str(seen[0].url) == "https://api.anthropic.com/v1/messages/batches"
    assert json.loads(seen[0].content) == {"requests": [{"custom_id": "name-1", "params": request}]}
    assert client.batch_has_ended("msgbatch_1") is False

    lines = [
        {"custom_id": "a", "result": {"type": "succeeded", "message": message()}},
        {"custom_id": "b", "result": {"type": "expired"}},
        {"custom_id": "c", "result": {"type": "errored", "error": {
            "type": "error", "request_id": None,
            "error": {"type": "invalid_request_error", "message": "secret"}}}},
    ]
    text = ""
    for line in lines:
        text += json.dumps(line) + "\n"
    ended = dict(status, processing_status="ended",
                 results_url="https://api.anthropic.com/v1/messages/batches/msgbatch_1/results")

    def reply(server_request: Any) -> httpx2.Response:
        if str(server_request.url).endswith("/results"):
            return httpx2.Response(200, text=text)
        return httpx2.Response(200, json=ended)

    client.client = client.client.copy(
        http_client=httpx2.Client(transport=httpx2.MockTransport(reply))
    )
    assert client.batch_has_ended("msgbatch_1") is True
    assert client.batch_results("msgbatch_1") == [
        BatchResult("a", "succeeded", Answer(GOOD, "end_turn", HAIKU_45, 900, 40)),
        BatchResult("b", "expired", None),
        BatchResult("c", "errored", None),
    ]


def test_batch_errors_reveal_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    body = {"type": "error", "error": {"type": "x", "message": "secret"}}
    client, seen = connect(monkeypatch, httpx2.Response(500, json=body))
    with pytest.raises(ApiCallError) as caught:
        client.create_batch([("a", make_request(HAIKU_45, "x"))])
    assert "secret" not in str(caught.value)
    assert len(seen) == 1


def test_each_request_has_its_own_three_tries(
    tmp_path: Path, budget: Budget, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeBatches("expired")  # the first request of every batch gets no answer
    monkeypatch.setattr(batch, "MOST_REQUESTS", 2)
    sizes = []
    for _ in range(20):
        # A new program each time: the number of tries is remembered on disk.
        work = make(tmp_path, budget, client)
        sent = work.submit(HAIKU_45, reports(6))
        if sent == 0:
            break
        sizes.append(sent)
        work.collect()
    tries: dict[str, int] = {}
    for requests in client.sent:
        for name, _ in requests:
            tries[name] = tries.get(name, 0) + 1
    assert max(tries.values()) == 3
    assert len(tries) == 6  # one unlucky request never stops the others
