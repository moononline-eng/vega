"""The first batch of the real test: 20 reports, approved by the user on 2026-12-23.

    .\\.venv\\Scripts\\python run_first_batch.py            choose and check the reports, free
    .\\.venv\\Scripts\\python run_first_batch.py --paid     PAID, at most $0.75, sent only once

The rules are in docs/llm/real_test.md. No score, reason, price or return is ever shown.
Started again after a stop, it only collects what was already sent.
"""

import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from prepare_llm_reports import FOLDER, TEST_LISTS, load_companies
from run_real_test import APPROVED_MODEL, CALENDAR_START, LISTED_AT
from vega_llm import timing
from vega_llm.api_client import ApiClient, BatchClient
from vega_llm.batch import BatchReport, BatchScorer, Collected
from vega_llm.budget import DOLLAR, Budget, call_cost
from vega_llm.companies import Company
from vega_llm.filings import Filing
from vega_llm.locks import new_york_date
from vega_llm.real_test import TestReport, select_reports
from vega_llm.sampling import shuffled_companies
from vega_llm.scorer import Scorer, highest_cost, make_request
from vega_llm.sec_client import SecClient
from vega_llm.sentences import split_sentences
from vega_llm.timing import TradingDay

SEED = 20261225
SIZE = 20
# What the pilot cost, and the user's limit for this step on top of it, in nanodollars.
SPENT_BEFORE = 731_403_500
STEP_LIMIT = 750_000_000
TOKEN_MARGIN = 0.05


class FirstBatchError(Exception):
    """Something differs from the approved rules, so nothing is sent."""


class CountingClient(BatchClient, Protocol):
    def count_tokens(self, request: dict[str, Any]) -> int: ...


@dataclass(frozen=True)
class Choice:
    reports: list[TestReport]
    # Filings that should count but have no usable text. They stay missing in the test.
    problems: list[str]
    # Companies without any counted report, which were skipped.
    skipped: list[str]


def load_saved_filings(company: Company) -> list[Filing]:
    """Only the list saved on 2026-12-22 is used. It is never fetched again."""
    path = FOLDER / "listing" / f"{company.cik}.json"
    filings = []
    for form, accession, accepted in json.loads(path.read_text(encoding="utf-8")):
        accepted_at = datetime.fromisoformat(accepted)
        filings.append(Filing(company.cik, company.name, form, accession, accepted_at))
    return filings


def first_counted(
    client: SecClient,
    model_id: str,
    company: Company,
    filings: list[Filing],
    days: list[TradingDay],
    folder: Path,
) -> TestReport | None:
    """A company's first counted report. Later filings are not opened.

    Whether a filing counts depends only on itself and earlier ones, so adding one filing
    at a time gives the same answer as the full test.
    """
    ordered = sorted(filings, key=when)
    for number in range(1, len(ordered) + 1):
        found, _ = select_reports(
            client, model_id, [(company, ordered[:number])], days, LISTED_AT, folder,
            allow_locked_reports=True,
        )
        if len(found) > 0:
            return found[0]
    return None


def when(filing: Filing) -> datetime:
    return filing.accepted_at


def choose(
    client: SecClient,
    model_id: str,
    companies: list[Company],
    load: Callable[[Company], list[Filing]],
    days: list[TradingDay],
    folder: Path,
) -> Choice:
    """The first 20 usable reports in the drawn order of companies."""
    choice = Choice([], [], [])
    for company in shuffled_companies(companies, SEED):
        if len(choice.reports) == SIZE:
            break
        report = first_counted(client, model_id, company, load(company), days, folder)
        if report is None:
            choice.skipped.append(company.name)
        elif report.problem is not None:
            choice.problems.append(
                f"{company.name}, {report.filing.accession}: {report.problem}"
            )
        else:
            choice.reports.append(report)
    if len(choice.reports) < SIZE:
        raise FirstBatchError(f"Only {len(choice.reports)} reports were found")
    return choice


def show_choice(choice: Choice, model_id: str) -> None:
    print("company | accepted | characters | sentences | table rows")
    total = 0
    for report in choice.reports:
        rows = 0
        for line in report.text.splitlines():
            rows += "|" in line
        print(f"  {report.company.name} | {new_york_date(report.filing.accepted_at)} | "
              f"{len(report.text)} | {len(split_sentences(report.text))} | {rows}")
        total += highest_cost(make_request(model_id, report.text), batch=True)
    print(f"Problems: {choice.problems}")
    print(f"Skipped, no counted report: {choice.skipped}")
    print(f"Highest possible cost: ${total / DOLLAR:.4f} of ${STEP_LIMIT / DOLLAR:.2f}")


def run(
    client: CountingClient,
    model_id: str,
    choice: Choice,
    budget: Budget,
    answers: Path,
    folder: Path,
    wait: Callable[[float], None] = time.sleep,
) -> bool:
    """Send the batch once, collect it and check it. Returns whether all checks passed."""
    scorer = Scorer(client, budget, answers)
    batches = BatchScorer(client, scorer, folder / "batch.json")
    counted_path = folder / "first_batch_tokens.json"
    if batches.read_state() is None and not counted_path.exists():
        send_once(client, model_id, choice, budget, batches, counted_path)
    counts = json.loads(counted_path.read_text(encoding="utf-8"))

    collected = Collected(0, {})
    if batches.read_state() is not None:
        found = batches.collect()
        while found is None:
            wait(30)
            found = batches.collect()
        collected = found
        print(f"The API's price level for the answers: {collected.tiers}")
    return check(scorer, model_id, choice, counts, collected, budget)


def send_once(
    client: CountingClient,
    model_id: str,
    choice: Choice,
    budget: Budget,
    batches: BatchScorer,
    counted_path: Path,
) -> None:
    if budget.spent() != SPENT_BEFORE or budget.limit != SPENT_BEFORE + STEP_LIMIT:
        raise FirstBatchError("The cost list is not as it was after the pilot")
    if len(choice.reports) != SIZE:
        raise FirstBatchError(f"The batch must have {SIZE} reports")
    highest = 0
    counts = {}
    wanted = []
    for report in choice.reports:
        request = make_request(model_id, report.text)
        highest += highest_cost(request, batch=True)
        counts[report.filing.accession] = client.count_tokens(request)
        wanted.append(BatchReport(report.text, report.filing.accepted_at))
    if highest > STEP_LIMIT:
        raise FirstBatchError("The highest possible cost is above the limit")
    # Written before sending. From now on, the program never sends again.
    counted_path.parent.mkdir(parents=True, exist_ok=True)
    counted_path.write_text(json.dumps(counts), encoding="utf-8")
    sent = batches.submit(model_id, wanted, allow_locked_reports=True)
    print(f"Sent {sent} reports", flush=True)
    if sent != SIZE:
        raise FirstBatchError(f"Only {sent} reports were sent")


def check(
    scorer: Scorer,
    model_id: str,
    choice: Choice,
    counts: dict[str, int],
    collected: Collected,
    budget: Budget,
) -> bool:
    """Compare every answer with the expectations. Prints no score and no reason."""
    is_fine = collected.unanswered == {} and set(collected.tiers) <= {"batch"}
    valid = 0
    tokens_in = 0
    tokens_out = 0
    print("company | valid | input tokens | counted before | output tokens | cost")
    for report in choice.reports:
        question = scorer.prepare(
            model_id, report.text, report.filing.accepted_at, 1, allow_locked_reports=True
        )
        name = report.company.name
        if not question.path.exists():
            print(f"  {name} | NO ANSWER")
            is_fine = False
            continue
        result = scorer.load(question.path, question.identity)
        expected = counts[report.filing.accession]
        problem = ""
        if result.error is not None:
            # The full text of the error could reveal a score.
            problem += " INVALID ANSWER"
        else:
            valid += 1
        if abs(result.input_tokens - expected) > TOKEN_MARGIN * expected:
            problem += " TOKENS DIFFER"
        half = call_cost(model_id, result.input_tokens, result.output_tokens, batch=True)
        if result.cost_nanodollars != half:
            problem += " WRONG COST"
        if problem != "":
            is_fine = False
        tokens_in += result.input_tokens
        tokens_out += result.output_tokens
        print(f"  {name} | {result.error is None} | {result.input_tokens} | {expected} | "
              f"{result.output_tokens} | ${result.cost_nanodollars / DOLLAR:.6f}{problem}")
    print(f"Valid: {valid} of {len(choice.reports)}. Without answer: {collected.unanswered}. "
          f"Tokens: {tokens_in} in, {tokens_out} out")
    print(f"Cost of this step: ${(budget.spent() - SPENT_BEFORE) / DOLLAR:.6f}. "
          f"Total: ${budget.spent() / DOLLAR:.6f}. Open: {len(budget.open_calls)}")
    print("ALL CHECKS PASSED" if is_fine else "SOMETHING DIFFERS, see above")
    return is_fine


def main() -> None:
    if APPROVED_MODEL is None:
        raise FirstBatchError("No model is approved")
    folder = FOLDER / "real_test"
    days = timing.load_trading_days(CALENDAR_START, LISTED_AT.date())
    choice = choose(
        SecClient(), APPROVED_MODEL, load_companies(TEST_LISTS[APPROVED_MODEL]),
        load_saved_filings, days, folder / "filings",
    )
    show_choice(choice, APPROVED_MODEL)
    if "--paid" not in sys.argv:
        return
    budget = Budget(FOLDER / "costs.jsonl", limit=SPENT_BEFORE + STEP_LIMIT)
    try:
        run(ApiClient(paid_calls_approved=True), APPROVED_MODEL, choice, budget,
            FOLDER / "answers", folder)
    finally:
        budget.close()


if __name__ == "__main__":
    main()
