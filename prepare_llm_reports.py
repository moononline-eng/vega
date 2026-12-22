"""LLM research, stop 1: count filings, fetch the reports, make the sentence sheet.

Run from the project folder:  .\\.venv\\Scripts\\python prepare_llm_reports.py
Needs SEC_CONTACT in the .env file. Fetches no prices and costs nothing.
Finished parts are saved in data_llm/ and are not fetched again.
"""

import csv
import json
import random
from datetime import date, datetime, timezone
from pathlib import Path

from vega_llm import companies, sampling, timing
from vega_llm.extract import extract_text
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


# Electronic Arts, 2025-01-22: early figures, with the full report on 2025-02-04. The
# user decided to keep it in the pilot with this mark.
PRELIMINARY_NOTICES = {"0000712515-25-000007"}

# The first draw. The user never labelled it, and its sentences may not come back.
OLD_SENTENCES = FOLDER / "old_sentences.csv"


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


def print_follow_ups(model_id: str, listed: dict[int, list[Filing]]) -> None:
    """Show what the 45-day rule removes: company names and dates only."""
    start = MODEL_LOCKS[model_id].test_start()
    removed = []
    for company in load_companies(TEST_LISTS[model_id]):
        counted, set_aside = first_reports(listed[company.cik])
        for filing in set_aside:
            if filing.form != "8-K" or new_york_date(filing.accepted_at) < start:
                continue
            last_counted = None
            for report in counted:
                if report.accepted_at <= filing.accepted_at:
                    last_counted = report
            removed.append((company.name, last_counted, filing))
    print(f"\nThe 45-day rule removes {len(removed)} filings for {model_id}")
    for name, report, filing in random.Random(sampling.SEED).sample(removed, 5):
        print(f"  {name}: counted {new_york_date(report.accepted_at)}, "
              f"removed {new_york_date(filing.accepted_at)}")
    per_company: dict[str, int] = {}
    for name, _, _ in removed:
        per_company[name] = per_company.get(name, 0) + 1
    several = []
    for name in per_company:
        if per_company[name] >= 4:
            several.append(f"{name} ({per_company[name]})")
    print(f"  Companies with 4 or more removed: {', '.join(several)}")


def save_reports(reports: list[sampling.Report], skipped: list[sampling.Skipped]) -> None:
    folder = FOLDER / "reports"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "reports.csv", "x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["group", "company", "cik", "accession", "accepted_at_utc",
                         "url"])
        for report in reports:
            name = report.filing.accession
            (folder / f"{name}.htm").write_text(report.page, encoding="utf-8")
            writer.writerow([
                report.group, report.filing.company, report.filing.cik, name,
                report.filing.accepted_at.isoformat(),
                report.filing.document_url(report.filename),
            ])
    with open(folder / "skipped.csv", "x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["company", "accession", "reason"])
        for item in skipped:
            writer.writerow([item.company, item.accession, item.reason])


def save_kinds(reports: list[sampling.Report]) -> None:
    """List what kind of filing each report is."""
    with open(FOLDER / "reports" / "kinds.csv", "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["accession", "group", "company", "kind"])
        for report in reports:
            kind = "report"
            if report.filing.accession in PRELIMINARY_NOTICES:
                kind = "preliminary notice"
            name = report.filing.accession
            writer.writerow([name, report.group, report.filing.company, kind])


def load_reports() -> list[sampling.Report]:
    """Extract the text again from the saved pages, so SEC is only asked once."""
    folder = FOLDER / "reports"
    reports = []
    with open(folder / "reports.csv", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            accepted_at = datetime.fromisoformat(row["accepted_at_utc"])
            filing = Filing(int(row["cik"]), row["company"], "8-K", row["accession"], accepted_at)
            page = (folder / f"{row['accession']}.htm").read_text(encoding="utf-8")
            text = extract_text(page)
            (folder / f"{row['accession']}.txt").write_text(text, encoding="utf-8")
            filename = row["url"].split("/")[-1]
            reports.append(sampling.Report(row["group"], filing, filename, page, text))
    return reports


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
        print_follow_ups(model_id, listed)

    if not (FOLDER / "reports" / "reports.csv").exists():
        members = load_companies(PILOT_LIST)
        reports, skipped = sampling.select_reports(client, members, listed)
        save_reports(reports, skipped)
        print(f"\nSaved {len(reports)} reports, skipped {len(skipped)} companies")
    reports = load_reports()
    print(f"\nExtracted the text of {len(reports)} reports")

    save_kinds(reports)

    folder = FOLDER / "labelling"
    if (folder / "sentences_1-50.csv").exists():
        print("The sentences were already drawn and are left alone")
        return
    folder.mkdir(exist_ok=True)
    excluded = set()
    with open(OLD_SENTENCES, encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter=";"):
            excluded.add(row["sentence"])
    first, second = sampling.choose_sentences(reports, excluded)
    sampling.write_sentences(first, folder / "sentences_1-50.csv", 1)
    sampling.write_sentences(second, folder / "sentences_51-100.csv", 51)
    print(f"Drew {len(first)} + {len(second)} sentences, without {len(excluded)} old ones")


if __name__ == "__main__":
    main()
