"""Pick 3 pilot reports for the user to score, and make an empty file for the scores.

Run once from the project folder:
    .\\.venv\\Scripts\\python pick_own_reports.py
"""

import csv
import random
from pathlib import Path

FOLDER = Path("data_llm")
SEED = 20261223
NUMBER_OF_REPORTS = 3


def pick(folder: Path) -> list[dict[str, str]]:
    pilot = []
    with open(folder / "reports" / "reports.csv", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["group"] == "pilot":
                pilot.append(row)
    return random.Random(SEED).sample(pilot, NUMBER_OF_REPORTS)


def write_empty_file(path: Path, reports: list[dict[str, str]]) -> None:
    """Semicolons, because Excel expects them in many European countries.

    "x" refuses to replace a file that may already have scores in it.
    """
    with open(path, "x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["company", "link", "my_score", "my_reason"])
        for report in reports:
            writer.writerow([report["company"], report["url"], "", ""])


def main() -> None:
    reports = pick(FOLDER)
    write_empty_file(FOLDER / "my_scores.csv", reports)
    for report in reports:
        print(report["company"], report["accepted_at_utc"], report["url"])


if __name__ == "__main__":
    main()
