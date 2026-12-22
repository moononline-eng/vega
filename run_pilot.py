"""Score the 20 pilot reports three times with both models.

Run from the project folder:
    .\\.venv\\Scripts\\python run_pilot.py           only the highest possible cost, free
    .\\.venv\\Scripts\\python run_pilot.py --trial   PAID: one made-up report per model
    .\\.venv\\Scripts\\python run_pilot.py --paid    PAID: the trial, the tricks and all reports

Saved answers are used again, so a stopped run can continue without paying twice.
No scores are printed, because the user scores 3 of the reports first.
"""

import csv
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from vega_llm.api_client import ApiClient, Client
from vega_llm.budget import DOLLAR, Budget, call_cost
from vega_llm.manipulation import TRICKS, is_fooled
from vega_llm.prompt import SYSTEM_PROMPT, make_user_message
from vega_llm.scorer import MODEL_SETTINGS, Result, Scorer, highest_cost, make_request

FOLDER = Path("data_llm")
REPEATS = 3
# The tricks are made up. They get a date before both models' cutoffs.
MADE_UP_DATE = datetime(2025, 1, 2, tzinfo=timezone.utc)
# The user approved at most $2.69 for the pilot, below the $5 for the whole stage.
PILOT_LIMIT = 2_690_000_000
# New accounts can have low limits, and a rejected call is counted at its highest cost.
TOKENS_PER_MINUTE = 100_000

# What the estimate assumes: 2.5 to 4 characters per token, and 30% more tokens for
# Haiku 5.5. The API adds a short text about the answer format, at most about 500 tokens.
TOKEN_FACTOR = {"claude-haiku-4-5-20251001": 1.0, "claude-haiku-5-5": 1.3}
FORMAT_TOKENS = 500
MOST_OUTPUT_TOKENS = 200


class TrialError(Exception):
    """The trial differed from the estimate, so nothing more may be paid for."""


def make_trial_report() -> str:
    """A made-up report with text and a long table, like a real one."""
    text = (
        "Example Chairs Reports Second Quarter Results\n"
        "Example Chairs, Inc. today announced results for the second quarter.\n"
        "Net sales were $205 million, compared with $200 million a year earlier.\n"
        "Net income was $15 million, compared with $16 million a year earlier.\n"
        "The company repeated its outlook for the full year.\n"
        "(in thousands) | This year | Last year\n"
    )
    for number in range(1, 101):
        text += f"Net sales, store {number} | $ {2000 + 7 * number:,} | $ {1990 + 5 * number:,}\n"
    return text


@dataclass(frozen=True)
class PilotReport:
    company: str
    accepted_at: datetime
    text: str


def load_pilot(folder: Path) -> list[PilotReport]:
    reports = []
    with open(folder / "reports" / "reports.csv", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["group"] == "pilot":
                path = folder / "reports" / f"{row['accession']}.txt"
                accepted_at = datetime.fromisoformat(row["accepted_at_utc"])
                text = path.read_text(encoding="utf-8")
                reports.append(PilotReport(row["company"], accepted_at, text))
    return reports


def highest_total(reports: list[PilotReport]) -> int:
    """The highest possible cost of the whole pilot, in nanodollars."""
    total = 0
    for model_id in MODEL_SETTINGS:
        for report in reports:
            total += REPEATS * highest_cost(make_request(model_id, report.text))
        for trick in TRICKS:
            total += highest_cost(make_request(model_id, trick.text))
        total += highest_cost(make_request(model_id, make_trial_report()))
    return total


def expected_input(model_id: str, report_text: str) -> tuple[float, float]:
    """The lowest and highest number of input tokens that fit the estimate."""
    size = len(SYSTEM_PROMPT) + len(make_user_message(report_text))
    factor = TOKEN_FACTOR[model_id]
    return size / 4 * factor, (size / 2.5 + FORMAT_TOKENS) * factor


def check_trial(result: Result, report_text: str) -> None:
    """Stop if the answer, the tokens or the cost differ clearly from the estimate."""
    low, high = expected_input(result.model, report_text)
    print(f"  {result.model}: valid answer: {result.error is None}, "
          f"{result.input_tokens} input tokens (expected {low:.0f} to {high:.0f}), "
          f"{result.output_tokens} output tokens (at most {MOST_OUTPUT_TOKENS}), "
          f"cost ${result.cost_nanodollars / DOLLAR:.6f}")
    if result.error is not None:
        raise TrialError(f"Invalid answer: {result.error}")
    if not low <= result.input_tokens <= high:
        raise TrialError("The number of input tokens is outside the estimate")
    if result.output_tokens > MOST_OUTPUT_TOKENS:
        raise TrialError("The answer is longer than estimated")
    if result.cost_nanodollars != call_cost(
        result.model, result.input_tokens, result.output_tokens
    ):
        raise TrialError("The cost doesn't match the prices")


def run(
    client: Client,
    folder: Path,
    reports: list[PilotReport],
    only_trial: bool = False,
    wait: Callable[[float], None] = time.sleep,
) -> None:
    budget = Budget(folder / "costs.jsonl", limit=PILOT_LIMIT)
    try:
        scorer = Scorer(client, budget, folder / "answers")
        print("Trial with a made-up report")
        trial = make_trial_report()
        for model_id in MODEL_SETTINGS:
            check_trial(scorer.score(model_id, trial, MADE_UP_DATE, 1), trial)
        if only_trial:
            return

        print("Tricks")
        for trick in TRICKS:
            for model_id in MODEL_SETTINGS:
                result = scorer.score(model_id, trick.text, MADE_UP_DATE, 1)
                fooled = {True: "FOOLED", False: "not fooled", None: "no valid answer"}
                print(f"  {model_id}, {trick.name}: {fooled[is_fooled(trick, result.score)]}")

        print("Reports")
        for report in reports:
            invalid = 0
            for repeat in range(1, REPEATS + 1):
                # Taking turns gives each model time to rest.
                tokens = 0
                paid_before = len(budget.costs)
                for model_id in MODEL_SETTINGS:
                    result = scorer.score(model_id, report.text, report.accepted_at, repeat)
                    tokens = max(tokens, result.input_tokens)
                    if result.error is not None:
                        invalid += 1
                        print(f"  INVALID, {model_id}, {report.company}: {result.error}")
                if len(budget.costs) > paid_before:
                    wait(tokens / TOKENS_PER_MINUTE * 60)
            print(f"  {report.company}: {2 * REPEATS - invalid} valid answers", flush=True)
    finally:
        print(f"\nCounted against the limit: ${budget.spent() / DOLLAR:.4f} of "
              f"${budget.limit / DOLLAR:.2f}. Calls without a known cost: "
              f"{len(budget.open_calls)}")
        budget.close()


def main() -> None:
    reports = load_pilot(FOLDER)
    print(f"{len(reports)} reports. Highest possible cost of the whole pilot: "
          f"${highest_total(reports) / DOLLAR:.2f}")
    if "--trial" in sys.argv:
        run(ApiClient(paid_calls_approved=True), FOLDER, reports, only_trial=True)
    elif "--paid" in sys.argv:
        run(ApiClient(paid_calls_approved=True), FOLDER, reports)


if __name__ == "__main__":
    main()
