"""Steps A, B and C with made-up companies, a fake SEC, a fake Yahoo and a fake API."""

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest

import plot_result
import run_real_test
import run_step_a as step
from tests.test_llm_batch import FakeBatches
from tests.test_llm_prices import yahoo
from tests.test_llm_real_test import DAYS, LISTED_AT, build, fake_yahoo, make_filing, select
from tests.test_llm_scorer import HAIKU_45
from vega_llm import api_client
from vega_llm.api_client import ApiCallError, TokenCounter
from vega_llm.batch import BatchScorer
from vega_llm.budget import Budget
from vega_llm.companies import Company
from vega_llm.locks import LockedDataError
from vega_llm.prices import PriceError
from vega_llm.real_test import (
    TestReport,
    check_copy,
    copy_answers,
    load_prices,
    save_report_list,
    score_reports,
)
from vega_llm.returns import find_missing, find_window
from vega_llm.scorer import Scorer, ScorerError, make_request


class FakeCounter:
    """Counts 1,000 tokens for every request. Fails the first `failures` times."""

    def __init__(self, failures: int = 0, tokens: int = 1000) -> None:
        self.failures = failures
        self.tokens = tokens
        self.asked = 0

    def count_tokens(self, request: dict[str, Any]) -> int:
        self.asked += 1
        if self.failures > 0:
            self.failures -= 1
            raise ApiCallError("RateLimitError, status 429")
        return self.tokens


def no_wait(seconds: float) -> None:
    pass


def run(tmp_path: Path, sec, listed, fetch=fake_yahoo, counter=None, done=frozenset()) -> bool:
    reports, aside = select(sec, listed, tmp_path)
    companies = []
    for company, _ in listed:
        companies.append(company)
    return step.run(sec, counter or FakeCounter(), HAIKU_45, companies, reports, aside, DAYS,
                    tmp_path, set(done), fetch, no_wait)


def test_everything_available_except_one_company(tmp_path: Path, capsys) -> None:
    sec, listed = build(tmp_path)  # SEC lists no ticker for company 5
    done = {listed[0][1][0].accession, listed[1][1][0].accession}
    assert run(tmp_path, sec, listed, done=done) is True
    printed = capsys.readouterr().out
    assert "Counted reports: 30" in printed
    assert "Reports left to score: 28" in printed
    # 28 x 1,000 tokens at $0.50 per million, and 28 x 500 tokens at $2.50.
    assert "Exact input cost $0.0140, highest output cost $0.0350, together $0.0490" in printed
    assert "MISSING: 1 of 30 = 3.33%. The limit is 5%: BELOW" in printed
    assert "Company 5, entry" in printed and "no price history found" in printed
    assert "SEC lists no ticker today" in printed
    assert (tmp_path / "reports.json").exists()


def test_no_price_or_return_is_ever_shown(tmp_path: Path, capsys) -> None:
    def odd_prices(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        status, content = fake_yahoo(address, parameters)
        data = json.loads(content)
        quote = data["chart"]["result"][0]["indicators"]["quote"][0]
        adjusted = data["chart"]["result"][0]["indicators"]["adjclose"][0]["adjclose"]
        for index in range(len(adjusted)):
            # Grows from day to day, so the returns differ too.
            factor = 77.7777 + index * len(address.split("/")[-1])
            for name in quote:
                quote[name][index] *= factor
            adjusted[index] *= factor
        return status, json.dumps(data).encode()

    sec, listed = build(tmp_path)
    run(tmp_path, sec, listed)
    first = capsys.readouterr().out
    # Other prices and returns give exactly the same text.
    sec, listed = build(tmp_path / "other")
    run(tmp_path / "other", sec, listed, fetch=odd_prices)
    assert capsys.readouterr().out == first
    assert "7777" not in first


def test_more_than_5_percent_missing_is_said_clearly(tmp_path: Path, capsys) -> None:
    sec, listed = build(tmp_path)

    def some_unknown(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        if address.endswith("/T7"):
            return 404, b""
        if address.endswith("/T8"):
            return 200, yahoo("T9", {})
        return fake_yahoo(address, parameters)

    assert run(tmp_path, sec, listed, fetch=some_unknown) is False
    printed = capsys.readouterr().out
    assert "MISSING: 3 of 30 = 10.00%" in printed and "ABOVE" in printed
    assert "Company 7: no prices for T7" in printed
    assert "Company 8: unusable prices: Expected T8 in USD" in printed


def test_a_source_that_fails_stops_the_step(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 3)

    def broken(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        if address.endswith("/T2"):
            return 429, b""
        return fake_yahoo(address, parameters)

    with pytest.raises(PriceError, match="429"):
        run(tmp_path, sec, listed, fetch=broken)


def test_a_report_without_text_is_missing_and_not_counted_in_tokens(
    tmp_path: Path, capsys
) -> None:
    sec, listed = build(tmp_path)
    sec.pages[listed[6][1][0].text_url()] = b"nothing useful"
    counter = FakeCounter()
    assert run(tmp_path, sec, listed, counter=counter) is False
    assert counter.asked == 29
    assert "Company 7, entry" in capsys.readouterr().out


def test_a_stock_that_stops_trading_is_named_but_available(tmp_path: Path, capsys) -> None:
    sec, listed = build(tmp_path)
    window = find_window(listed[9][1][0].accepted_at, DAYS)

    def stops(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        status, content = fake_yahoo(address, parameters)
        if not address.endswith("/T10"):
            return status, content
        rows = {}
        for trading_day in DAYS:
            if date(2025, 10, 1) <= trading_day.day <= window.days[2]:
                rows[trading_day.day] = (50.0, 51.0, 49.0, 50.0, 50.0)
        return 200, yahoo("T10", rows)

    assert run(tmp_path, sec, listed, fetch=stops) is True
    printed = capsys.readouterr().out
    assert f"stopped trading, last price {window.days[2]}" in printed
    assert "MISSING: 1 of 30" in printed


def test_token_counts_are_saved_and_failures_are_tried_again(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 4)
    reports, _ = select(sec, listed, tmp_path)
    path = tmp_path / "tokens.jsonl"
    counter = FakeCounter(failures=3)
    counts = step.count_all_tokens(counter, HAIKU_45, reports[:2], path, no_wait)
    assert (len(counts), counter.asked) == (2, 5)
    counter = FakeCounter()
    counts = step.count_all_tokens(counter, HAIKU_45, reports, path, no_wait)
    assert (len(counts), counter.asked) == (4, 2)
    with pytest.raises(ApiCallError):
        step.count_all_tokens(
            FakeCounter(failures=99), HAIKU_45, reports, tmp_path / "x.jsonl", no_wait
        )


def test_reports_that_are_too_long_are_named(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 1)
    reports, _ = select(sec, listed, tmp_path)
    name = reports[0].filing.accession
    assert step.calculate_costs(HAIKU_45, reports, {name: 199_500}, set()).too_long == ()
    costs = step.calculate_costs(HAIKU_45, reports, {name: 199_501}, {name})
    assert len(costs.too_long) == 1
    assert (costs.to_send, costs.input, costs.highest_output) == (0, 0, 0)


def test_the_token_counter_cannot_pay(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    def handle(request: Any) -> Any:
        seen.append(str(request.url))
        return httpx2.Response(200, json={"input_tokens": 12})

    def fake_key(name: str) -> str:
        return "made-up-key"

    monkeypatch.setattr(api_client, "read_credential", fake_key)
    counter = TokenCounter(httpx2.Client(transport=httpx2.MockTransport(handle)))
    assert counter.count_tokens(make_request(HAIKU_45, "A report.")) == 12
    assert seen == ["https://api.anthropic.com/v1/messages/count_tokens"]
    for name in ("send", "create_batch", "client"):
        assert not hasattr(counter, name)


def test_the_reports_are_fixed_in_step_a(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 3)
    reports, _ = select(sec, listed, tmp_path)
    path = tmp_path / "list" / "reports.json"
    with pytest.raises(LockedDataError, match="has not been done"):
        run_real_test.check_report_list(reports, path)
    save_report_list(reports, path)
    save_report_list(reports, path)
    run_real_test.check_report_list(reports, path)
    changed = TestReport(reports[0].company, reports[0].filing, "Other text", None)
    for other in (reports[:2], reports[::-1], [changed] + reports[1:]):
        with pytest.raises(LockedDataError, match="not the same"):
            run_real_test.check_report_list(other, path)
        with pytest.raises(LockedDataError, match="not the same"):
            save_report_list(other, path)


def prepare_outcome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Steps A and B are done for 40 made-up companies. Step C is approved in the test."""
    sec, listed = build(tmp_path, 40)
    companies = []
    filings = {}
    for company, found in listed:
        companies.append(company)
        filings[company.cik] = found

    def saved(company: Company):
        return filings[company.cik]

    def get_sec():
        return sec

    def get_companies(list_date: str):
        return companies

    monkeypatch.setattr(run_real_test, "FOLDER", tmp_path)
    monkeypatch.setattr(run_real_test, "TEST_FOLDER", tmp_path)
    monkeypatch.setattr(run_real_test, "REPORT_LIST", tmp_path / "reports.json")
    monkeypatch.setattr(run_real_test, "RESULT", tmp_path / "result.txt")
    monkeypatch.setattr(run_real_test, "LISTED_AT", LISTED_AT)
    monkeypatch.setattr(run_real_test, "ANSWERS_COPY", tmp_path / "answers_copy")
    monkeypatch.setattr(run_real_test, "PRICES", tmp_path / "prices")
    monkeypatch.setattr(run_real_test, "PRICES_COPY", tmp_path / "prices_copy")
    monkeypatch.setattr(run_real_test, "PRICES_HASH", None)
    monkeypatch.setattr(run_real_test, "FIGURES", tmp_path / "result.json")
    monkeypatch.setattr(run_real_test, "OUTCOME_APPROVED", False)
    monkeypatch.setattr(run_real_test, "SecClient", get_sec)
    monkeypatch.setattr(run_real_test, "load_companies", get_companies)
    monkeypatch.setattr(run_real_test, "load_saved_filings", saved)
    run(tmp_path, sec, listed)
    reports, _ = select(sec, listed, tmp_path)
    budget = Budget(tmp_path / "costs.jsonl")
    answers = []
    for number in range(40):
        answers.append(json.dumps({"reason": "x", "score": number % 7 - 3}))
    batches = BatchScorer(
        FakeBatches(*answers), Scorer(None, budget, tmp_path / "answers"), tmp_path / "batch.json"
    )
    return sec, reports, budget, batches


def make_words_differ(monkeypatch: pytest.MonkeyPatch) -> None:
    """The made-up reports have the same words, but the baselines need differences."""
    numbers = iter(range(1000))

    def tone(positive: int, negative: int) -> float:
        return float(next(numbers) * 7 % 11)

    def sentences(analyzer: Any, found: list[str]) -> float:
        return float(next(numbers) * 5 % 13)

    monkeypatch.setattr("vega_llm.real_test.wordlist.tone", tone)
    monkeypatch.setattr("vega_llm.real_test.vader.score_sentences", sentences)


def test_step_c_uses_only_what_was_saved_and_runs_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    sec, reports, budget, batches = prepare_outcome(tmp_path, monkeypatch)
    score_reports(batches, HAIKU_45, reports, True, no_wait)
    budget.close()
    make_words_differ(monkeypatch)
    paths = list((tmp_path / "answers").glob("*.json"))
    good = copy_answers(paths, tmp_path / "answers_copy")
    with pytest.raises(LockedDataError, match="step C"):
        run_real_test.outcome()
    monkeypatch.setattr(run_real_test, "OUTCOME_APPROVED", True)
    fixed = (tmp_path / "reports.json").read_text(encoding="utf-8")
    (tmp_path / "reports.json").write_text("[]", encoding="utf-8")
    with pytest.raises(LockedDataError, match="not the same"):
        run_real_test.outcome()
    (tmp_path / "reports.json").write_text(fixed, encoding="utf-8")
    monkeypatch.setattr(run_real_test, "ANSWERS_HASH", None)
    with pytest.raises(LockedDataError, match="not been fixed"):
        run_real_test.outcome()
    monkeypatch.setattr(run_real_test, "ANSWERS_HASH", good)
    before = paths[0].read_bytes()
    paths[0].write_bytes(before + b" ")
    with pytest.raises(LockedDataError, match="have changed since answers_copy"):
        run_real_test.outcome()
    paths[0].write_bytes(before)
    with pytest.raises(LockedDataError, match="prices_copy has not been fixed"):
        run_real_test.outcome()
    prices = list((tmp_path / "prices").iterdir())
    fixed_prices = copy_answers(prices, tmp_path / "prices_copy")
    monkeypatch.setattr(run_real_test, "PRICES_HASH", fixed_prices)
    before = prices[0].read_bytes()
    prices[0].write_bytes(before + b" ")
    with pytest.raises(LockedDataError, match="have changed since prices_copy"):
        run_real_test.outcome()
    prices[0].write_bytes(before)
    # Too many missing reports stop everything before any figure is calculated.
    with monkeypatch.context() as changed:
        changed.setattr(run_real_test, "MOST_MISSING", 0.01)
        changed.setattr(run_real_test, "judge", never_judge)
        with pytest.raises(LockedDataError, match="1 of 36 reports are missing"):
            run_real_test.outcome()
    asked = len(sec.opened)
    capsys.readouterr()
    run_real_test.outcome()
    printed = capsys.readouterr().out
    # The last 4 of the 40 companies reported too late for 5 full trading days.
    assert "Reports: 35, missing: 1" in printed
    saved = (tmp_path / "result.txt").read_text(encoding="utf-8")
    assert printed.split("Correlation with")[0].strip() in saved
    assert "Our word list: " in printed and "Group 5, scores" in printed
    figures = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert len(figures["groups"]) == 5
    plot_result.draw(figures, tmp_path / "chart.png")
    assert (tmp_path / "chart.png").stat().st_size > 10_000
    assert len(sec.opened) == asked  # nothing was downloaded
    with pytest.raises(LockedDataError, match="only once"):
        run_real_test.outcome()


def test_step_c_refuses_when_step_b_is_not_finished_or_prices_are_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sec, reports, budget, batches = prepare_outcome(tmp_path, monkeypatch)
    monkeypatch.setattr(run_real_test, "OUTCOME_APPROVED", True)
    batches.submit(HAIKU_45, step_b_reports(reports), allow_locked_reports=True)
    budget.close()
    with pytest.raises(LockedDataError, match="still under way"):
        run_real_test.outcome()
    (tmp_path / "batch.json").unlink()
    with pytest.raises(LockedDataError, match="no answers"):
        run_real_test.outcome()
    for path in (tmp_path / "prices").glob("SPY*"):
        path.unlink()
    monkeypatch.setattr(run_real_test, "check_answers", ignore_answers)
    monkeypatch.setattr(run_real_test, "check_copy", ignore_answers)
    with pytest.raises(LockedDataError, match="saved in step A"):
        run_real_test.outcome()
    assert not (tmp_path / "result.txt").exists()


class FakeApi(FakeBatches):
    """Loses the connection a few times while the batch is under way."""

    lost = 0
    secret = "The hidden reason"

    def batch_has_ended(self, batch_id: str) -> bool:
        if self.lost > 0:
            self.lost -= 1
            raise ApiCallError("APIConnectionError")
        return True


def run_step_b(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, api: FakeApi) -> None:
    def get_api(paid_calls_approved: bool):
        assert paid_calls_approved
        return api

    monkeypatch.setattr(run_real_test, "ApiClient", get_api)
    monkeypatch.setattr("vega_llm.real_test.time.sleep", no_wait)
    # The default value of the waiting function was set when the module was loaded.
    monkeypatch.setattr(score_reports, "__defaults__", (False, no_wait))
    run_real_test.score()


def test_step_b_shows_counts_and_keeps_a_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    sec, _, budget, _ = prepare_outcome(tmp_path, monkeypatch)
    budget.close()
    api = FakeApi("not valid", json.dumps({"reason": FakeApi.secret, "score": 99}))
    api.lost = 5
    capsys.readouterr()
    asked = len(sec.opened)
    run_step_b(tmp_path, monkeypatch, api)
    printed = capsys.readouterr().out
    assert len(api.sent) == 1  # a lost connection never sends again
    assert "Valid answers: 34, invalid: 2, no answer: 0" in printed
    # Company 5 has no prices, and two answers are invalid.
    assert "MISSING in total: 3 of 36 = 8.33%" in printed
    # The hash is left out, because it can contain any digits.
    shown = printed.split("SHA-256: ")[0]
    assert FakeApi.secret not in printed and "99" not in shown and "score" not in shown
    assert "Copied 36 answers" in printed
    assert len(sec.opened) == asked
    digest = printed.split("SHA-256: ")[1].strip()
    paths = list((tmp_path / "answers").glob("*.json"))
    check_copy(paths, tmp_path / "answers_copy", digest)
    for path in paths:
        assert (tmp_path / "answers_copy" / path.name).read_bytes() == path.read_bytes()
    with pytest.raises(LockedDataError, match="Step B is finished"):
        run_step_b(tmp_path, monkeypatch, api)


def test_the_copy_reveals_every_change(tmp_path: Path) -> None:
    answers = tmp_path / "answers"
    answers.mkdir()
    for name in ("a.json", "b.json"):
        (answers / name).write_bytes(name.encode())
    paths = sorted(answers.glob("*.json"))
    copy = tmp_path / "copy"
    digest = copy_answers(paths, copy)
    check_copy(paths[::-1], copy, digest)
    with pytest.raises(LockedDataError, match="have changed"):
        check_copy(paths[:1], copy, digest)
    with pytest.raises(LockedDataError, match="not been fixed"):
        check_copy(paths, copy, None)
    with pytest.raises(FileExistsError):
        copy_answers(paths, copy)
    listed = (copy / "hashes.txt").read_text(encoding="utf-8")
    (copy / "hashes.txt").write_text(listed.replace("a", "c", 1), encoding="utf-8")
    with pytest.raises(LockedDataError, match="list of hashes"):
        check_copy(paths, copy, digest)


def test_the_connection_is_not_tried_forever(tmp_path: Path) -> None:
    sec, listed = build(tmp_path, 1)
    reports, _ = select(sec, listed, tmp_path)
    budget = Budget(tmp_path / "costs.jsonl")
    api = FakeApi()
    api.lost = 1000
    batches = BatchScorer(api, Scorer(None, budget, tmp_path / "answers"), tmp_path / "b.json")
    with pytest.raises(ApiCallError):
        score_reports(batches, HAIKU_45, reports, True, no_wait)
    api.lost = 0
    score_reports(batches, HAIKU_45, reports, True, no_wait)
    assert len(api.sent) == 1
    budget.close()


def never_judge(*_: object, **__: object) -> None:
    raise AssertionError("it was calculated")


def ignore_answers(*_: object) -> None:
    pass


def step_b_reports(reports: list[TestReport]):
    from vega_llm.batch import BatchReport

    found = []
    for report in reports:
        found.append(BatchReport(report.text, report.filing.accepted_at))
    return found


def test_step_c_cannot_ask_the_model(tmp_path: Path) -> None:
    budget = Budget(tmp_path / "costs.jsonl")
    scorer = Scorer(None, budget, tmp_path / "answers")
    early = make_filing(Company(1, "T1", "C"), date(2025, 2, 3)).accepted_at
    with pytest.raises(ScorerError, match="Only saved"):
        scorer.score(HAIKU_45, "A report.", early, 1)
    assert budget.spent() == 0
    budget.close()


def test_the_check_and_the_outcome_agree_about_what_is_missing(tmp_path: Path) -> None:
    from vega_llm.returns import calculate

    sec, listed = build(tmp_path, 8)
    reports, _ = select(sec, listed, tmp_path)
    spy, histories, _ = load_prices(sec, reports, DAYS, tmp_path / "prices", True, fake_yahoo)
    for report in reports:
        window = find_window(report.filing.accepted_at, DAYS)
        history = histories[report.company.cik]
        assert calculate(history, spy, window).missing == find_missing(history, spy, window)[1]


def test_step_b_refuses_another_list_of_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, budget, _ = prepare_outcome(tmp_path, monkeypatch)
    budget.close()
    (tmp_path / "reports.json").write_text("[]", encoding="utf-8")
    api = FakeApi()
    with pytest.raises(LockedDataError, match="not the same"):
        run_step_b(tmp_path, monkeypatch, api)
    assert api.sent == []
