"""LLM research: try the full-report rule on pre-cutoff filings.

Run from the project folder:
    .\\.venv\\Scripts\\python check_report_rule.py build    filings used to write the rule
    .\\.venv\\Scripts\\python check_report_rule.py show     also used, after a first version failed
    .\\.venv\\Scripts\\python check_report_rule.py final    also used, after a second version failed
    .\\.venv\\Scripts\\python check_report_rule.py last     20 new filings for the user

Each set has pairs of filings that a company made within 45 days, where one is often a
short notice, and other filings picked at random. Filings are fetched once and saved.
"""

import json
import random
import sys
from datetime import date
from pathlib import Path

from prepare_llm_reports import PILOT_LIST, load_companies, load_filings
from vega_llm.extract import read_page
from vega_llm.filings import Filing, first_reports, open_filing, readable_documents
from vega_llm.locks import new_york_date
from vega_llm.report_type import classify
from vega_llm.sec_client import SecClient

FOLDER = Path("data_llm") / "rule_check"
SEED = 45
PAIRS = {"build": 10, "show": 5, "final": 5, "last": 5}
SINGLES = {"build": 10, "show": 10, "final": 10, "last": 10}
LAST_DAY = date(2025, 7, 31)


def pick_sets(client: SecClient) -> dict[str, list[Filing]]:
    """Two sets without any company in common, and without the pilot and practice ones."""
    used = set()
    for path in (Path("data_llm") / "reports").glob("*.htm"):
        used.add(path.stem)
    pairs = []
    singles = []
    for company in load_companies(PILOT_LIST):
        filings = []
        is_used = False
        for filing in load_filings(client, company):
            if filing.accession in used:
                is_used = True
            if filing.form == "8-K" and new_york_date(filing.accepted_at) <= LAST_DAY:
                filings.append(filing)
        if is_used or len(filings) == 0:
            continue
        _, follow_ups = first_reports(filings)
        if len(follow_ups) > 0:
            position = filings.index(follow_ups[0])
            pairs.append([filings[position - 1], filings[position]])
        else:
            singles.append(filings)

    generator = random.Random(SEED)
    generator.shuffle(pairs)
    generator.shuffle(singles)
    sets: dict[str, list[Filing]] = {}
    for name in ("build", "show", "final", "last"):
        sets[name] = []
        for _ in range(PAIRS[name]):
            sets[name].extend(pairs.pop())
        for _ in range(SINGLES[name]):
            sets[name].append(generator.choice(singles.pop()))
    return sets


def load_texts(client: SecClient, filing: Filing, name: str) -> list[str]:
    """The text of the form and its exhibits, from disk if they were fetched before."""
    path = FOLDER / name / f"{filing.accession}.json"
    if not path.exists():
        pages = []
        for document in readable_documents(open_filing(client, filing)):
            pages.append(document.content)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(pages), encoding="utf-8")
    texts = []
    for page in json.loads(path.read_text(encoding="utf-8")):
        texts.append(read_page(page))
    return texts


def main() -> None:
    name = sys.argv[1]
    client = SecClient()
    for filing in pick_sets(client)[name]:
        result = classify(load_texts(client, filing, name), new_york_date(filing.accepted_at))
        kind = "FULL REPORT " if result.is_full_report else "short notice"
        print(f"{kind} | {filing.company} | {new_york_date(filing.accepted_at)} | "
              f"quarter end {result.period_end} | missing: {', '.join(result.missing) or '-'} | "
              f"{filing.folder_url()}/{filing.accession}-index.htm")


if __name__ == "__main__":
    main()
