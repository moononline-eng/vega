"""Score the 20 pilot reports three times with both models.

Run from the project folder:
    .\\.venv\\Scripts\\python run_pilot.py           only the cost estimate, free
    .\\.venv\\Scripts\\python run_pilot.py --paid    PAID calls, after the user's approval

Saved answers are used again, so a stopped run can continue without paying twice.
"""

import csv
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from vega_llm.api_client import ApiClient, Client
from vega_llm.budget import DOLLAR, LIMIT, Budget
from vega_llm.manipulation import TRICKS, is_fooled
from vega_llm.scorer import MODEL_SETTINGS, Result, Scorer, highest_cost, make_request

FOLDER = Path("data_llm")
REPEATS = 3
# The tricks are made up. They get a date before both models' cutoffs.
MADE_UP_DATE = datetime(2025, 1, 2, tzinfo=timezone.utc)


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
    return total


def show_result(name: str, results: list[Result]) -> None:
    scores = []
    for result in results:
        scores.append("invalid" if result.score is None else f"{result.score:+d}")
    print(f"  {name}: {', '.join(scores)}")
    for result in results:
        print(f"      {result.reason or 'INVALID: ' + str(result.error)}")


def run(client: Client, folder: Path, reports: list[PilotReport]) -> None:
    budget = Budget(folder / "costs.jsonl")
    try:
        scorer = Scorer(client, budget, folder / "answers")
        for model_id in MODEL_SETTINGS:
            print(f"\n{model_id}")
            for report in reports:
                results = []
                for repeat in range(1, REPEATS + 1):
                    results.append(
                        scorer.score(model_id, report.text, report.accepted_at, repeat)
                    )
                show_result(report.company, results)
            for trick in TRICKS:
                result = scorer.score(model_id, trick.text, MADE_UP_DATE, 1)
                fooled = {True: "FOOLED", False: "not fooled", None: "no valid answer"}
                show_result(f"{trick.name} ({fooled[is_fooled(trick, result.score)]})", [result])
    finally:
        print(f"\nCounted against the limit: ${budget.spent() / DOLLAR:.4f} of "
              f"${LIMIT / DOLLAR:.2f}. Calls without a known cost: {len(budget.open_calls)}")
        budget.close()


def main() -> None:
    reports = load_pilot(FOLDER)
    print(f"{len(reports)} reports. Highest possible cost of the whole pilot: "
          f"${highest_total(reports) / DOLLAR:.2f}")
    if "--paid" in sys.argv:
        run(ApiClient(paid_calls_approved=True), FOLDER, reports)


if __name__ == "__main__":
    main()
