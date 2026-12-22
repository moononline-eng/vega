"""LLM research, stop 1: count filings, fetch the reports, make the sentence sheet.

Run from the project folder:  .\\.venv\\Scripts\\python prepare_llm_reports.py
Needs the environment variable SEC_CONTACT. Fetches no prices and costs nothing.
Finished parts are saved in data_llm/ and are not fetched again.
"""

import csv
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

from vega_llm import companies, sampling, timing
from vega_llm.filings import Filing, first_reports, list_earnings_filings
from vega_llm.locks import MODEL_LOCKS, new_york_date
from vega_llm.power import smallest_detectable_correlation
from vega_llm.sec_client import SecClient

FOLDER = Path("data_llm")
LISTING_START = date(2025, 1, 1)
PILOT_LIST = "2024-12-26"
# The last company list before each model's test period starts.
TEST_LISTS = {
    "claude-haiku-4-5-20251001": "2025-07-23",
    "claude-haiku-5-5": "2026-06-30",
}


def load_companies(list_date: str) -> list[companies.Company]:
    path = FOLDER / "companies" / f"{list_date}.wiki.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(companies.download_list(list_date), encoding="utf-8")
    members = companies.parse_companies(path.read_text(encoding="utf-8"))
    companies.check_list(members)
    return members


def load_filings(client: SecClient, company: companies.Company) -> list[Filing]:
    """List a company's earnings filings, from disk if they were listed before."""
    path = FOLDER / "listing" / f"{company.cik}.json"
    if not path.exists():
        rows = []
        for filing in list_earnings_filings(client, company, LISTING_START):
            rows.append([filing.form, filing.accession, filing.accepted_at.isoformat()])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows), encoding="utf-8")
    filings = []
    for form, accession, accepted in json.loads(path.read_text(encoding="utf-8")):
        accepted_at = datetime.fromisoformat(accepted)
        filings.append(Filing(company.cik, company.name, form, accession, accepted_at))
    return filings


def print_count(model_id: str, listed: dict[int, list[Filing]]) -> None:
    """Count one model's locked filings, using dates and types only."""
    start = MODEL_LOCKS[model_id].test_start()
    now = datetime.now(timezone.utc)
    days = timing.load_trading_days(start, now.date())
    all_filings = 0
    amended = 0
    counted_reports = 0
    complete = 0
    entry_days = set()
    without_reports = []
    for company in load_companies(TEST_LISTS[model_id]):
        for filing in listed[company.cik]:
            if new_york_date(filing.accepted_at) >= start:
                all_filings += 1
                if filing.form != "8-K":
                    amended += 1
        company_reports = 0
        # Follow-ups are judged against all filings since January 2025.
        counted, _ = first_reports(listed[company.cik])
        for filing in counted:
            if new_york_date(filing.accepted_at) < start:
                continue
            company_reports += 1
            entry = timing.entry_index(filing.accepted_at, days)
            if timing.is_complete(entry, days, now):
                complete += 1
                entry_days.add(days[entry].day)
        counted_reports += company_reports
        if company_reports == 0:
            without_reports.append(company.name)
    print(f"\n{model_id}, from {start}, company list {TEST_LISTS[model_id]}")
    print(f"  Earnings filings in SEC's list:       {all_filings} ({amended} amended)")
    print(f"  Counted, without amended/follow-ups:  {counted_reports}")
    print(f"  Of these, 5 trading days have passed: {complete}")
    print(f"  Different entry days:                 {len(entry_days)}")
    print(f"  Companies without any: {len(without_reports)} {without_reports}")
    independent = smallest_detectable_correlation(complete)
    halved = smallest_detectable_correlation(complete, 0.5)
    print(f"  Smallest detectable correlation: {independent:.3f} if independent, "
          f"{halved:.3f} if shared dates halve the information")


def save_reports(reports: list[sampling.Report], skipped: list[sampling.Skipped]) -> None:
    folder = FOLDER / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "reports.csv", "x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["group", "company", "cik", "accession", "accepted_at_utc",
                         "url", "characters", "text_sha256"])
        for report in reports:
            name = report.filing.accession
            (folder / f"{name}.htm").write_text(report.page, encoding="utf-8")
            (folder / f"{name}.txt").write_text(report.text, encoding="utf-8")
            writer.writerow([
                report.group, report.filing.company, report.filing.cik, name,
                report.filing.accepted_at.isoformat(),
                report.filing.document_url(report.filename), len(report.text),
                hashlib.sha256(report.text.encode("utf-8")).hexdigest(),
            ])
    with open(folder / "skipped.csv", "x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["company", "accession", "reason"])
        for item in skipped:
            writer.writerow([item.company, item.accession, item.reason])


def main() -> None:
    client = SecClient()
    listed: dict[int, list[Filing]] = {}
    for list_date in companies.REVISIONS:
        for company in load_companies(list_date):
            if company.cik not in listed:
                listed[company.cik] = load_filings(client, company)
    print(f"Listed the earnings filings of {len(listed)} companies")
    for model_id in TEST_LISTS:
        print_count(model_id, listed)

    if (FOLDER / "reports" / "reports.csv").exists():
        print("\nThe reports were already fetched")
        return
    reports, skipped = sampling.select_reports(client, load_companies(PILOT_LIST), listed)
    save_reports(reports, skipped)
    print(f"\nSaved {len(reports)} reports, skipped {len(skipped)} companies")
    sheet = FOLDER / "sentences_to_label.csv"
    chosen = sampling.choose_sentences(reports)
    sampling.write_sentence_sheet(chosen, sheet, FOLDER / "sentences_key.csv")
    print(f"Sentences to label: {sheet}")


if __name__ == "__main__":
    main()
