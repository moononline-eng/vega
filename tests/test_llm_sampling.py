"""Tests for choosing reports and sentences, and for entry days. Made-up data only."""

import csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from vega_llm import sampling, timing
from vega_llm.companies import Company
from vega_llm.filings import Filing, FilingError
from vega_llm.locks import NEW_YORK
from vega_llm.sec_client import SecAccessError


def make_companies(count: int) -> list[Company]:
    result = []
    for number in range(1, count + 1):
        result.append(Company(number, f"T{number}", f"Company {number}"))
    return result


def make_filing(cik: int, day: int = 30, month: int = 1, form: str = "8-K") -> Filing:
    accepted = datetime(2025, month, day, 16, 5, tzinfo=NEW_YORK)
    return Filing(cik, f"Company {cik}", form, f"{cik}-{month}-{day}", accepted)


class FakeSec:
    """Makes a report for every filing. Some companies can be broken on purpose."""

    def __init__(self, broken: set[int], offline: bool = False, same: bool = False) -> None:
        self.broken = broken
        self.offline = offline
        self.same = same

    def get(self, url: str) -> bytes:
        if self.offline:
            raise SecAccessError("SEC answered 503")
        cik = int(url.split("/data/")[1].split("/")[0])
        page = ""
        for number in range(20):
            name = "one" if self.same else str(cik)
            page += f"<p>- Sentence {number} of company {name} was made up here.</p>"
        kind = "EX-10.1" if cik in self.broken else "EX-99.1"
        text = (
            "<ACCEPTANCE-DATETIME>20250130160500\n<DOCUMENT>\n"
            f"<TYPE>{kind}\n<FILENAME>r.htm\n<TEXT>{page}</TEXT>\n</DOCUMENT>"
        )
        return text.encode()


def filings_for(companies: list[Company]) -> dict[int, list[Filing]]:
    result = {}
    for company in companies:
        result[company.cik] = [make_filing(company.cik)]
    return result


def test_the_choice_is_repeatable_and_groups_share_no_company() -> None:
    companies = make_companies(40)
    first, _ = sampling.select_reports(FakeSec(set()), companies, filings_for(companies))
    second, _ = sampling.select_reports(FakeSec(set()), companies, filings_for(companies))
    assert first == second
    pilot = set()
    practice = set()
    for report in first:
        if report.group == "pilot":
            pilot.add(report.filing.cik)
        else:
            practice.add(report.filing.cik)
    assert len(pilot) == 20 and len(practice) == 10
    assert pilot.isdisjoint(practice)
    assert pilot != set(range(1, 21))


def test_unusable_companies_are_logged_and_replaced() -> None:
    companies = make_companies(40)
    order = sampling.shuffled_companies(companies)
    listed = filings_for(companies)
    listed[order[0].cik] = []
    client = FakeSec({order[1].cik})
    reports, skipped = sampling.select_reports(client, companies, listed)
    assert len(reports) == 30
    assert reports[0].filing.cik == order[2].cik
    assert skipped[0].company == order[0].name
    assert skipped[1].company == order[1].name
    assert "No press release" in skipped[1].reason


def test_repeated_texts_and_connection_errors() -> None:
    companies = make_companies(40)
    with pytest.raises(FilingError, match="Only 1 usable"):
        sampling.select_reports(FakeSec(set(), same=True), companies, filings_for(companies))
    with pytest.raises(SecAccessError):
        sampling.select_reports(FakeSec(set(), offline=True), companies, filings_for(companies))


def test_only_original_filings_from_the_pilot_period_are_picked() -> None:
    late = make_filing(1, month=7, day=1)
    amended = make_filing(1, month=2, day=1, form="8-K/A")
    good = make_filing(1, month=6, day=30)
    before = Filing(1, "x", "8-K", "old", datetime(2024, 12, 31, 16, tzinfo=NEW_YORK))
    assert sampling.pick_filing([late, amended, before], 1) is None
    assert sampling.pick_filing([amended, good, before], 1) == good


def test_a_very_long_report_does_not_fill_the_sheet_and_long_lists_are_left_out() -> None:
    # Found in Alexandria's report: 230,000 characters in one exhibit.
    reports = []
    for cik in range(1, 11):
        lines = []
        for number in range(1000 if cik == 1 else 12):
            lines.append(f"Sentence {number} of company {cik} was made up here.")
        lines.append(f"Legal list {cik} is far too long to label: " + "one more risk; " * 60)
        filing = make_filing(cik)
        reports.append(sampling.Report("practice", filing, "r.htm", "", "\n".join(lines)))
    chosen = sampling.choose_sentences(reports)
    from_first = 0
    for accession, sentence in chosen:
        assert len(sentence) <= 600
        if accession == reports[0].filing.accession:
            from_first += 1
    assert from_first == 10


def test_sentences_come_only_from_practice_reports_and_have_no_labels(tmp_path: Path) -> None:
    companies = make_companies(40)
    reports, _ = sampling.select_reports(FakeSec(set()), companies, filings_for(companies))
    practice = set()
    for report in reports:
        if report.group == "practice":
            practice.add(report.filing.accession)
    chosen = sampling.choose_sentences(reports)
    assert chosen == sampling.choose_sentences(reports)
    assert len(set(chosen)) == 100
    per_report: dict[str, int] = {}
    for accession, sentence in chosen:
        assert accession in practice
        per_report[accession] = per_report.get(accession, 0) + 1
        assert sentence.startswith("Sentence")

    assert list(per_report.values()) == [10] * 10

    sheet = tmp_path / "sheet.csv"
    sampling.write_sentence_sheet(chosen, sheet, tmp_path / "key.csv")
    with open(sheet, encoding="utf-8-sig", newline="") as file:
        rows = list(csv.reader(file, delimiter=";"))
    assert rows[0] == ["number", "label", "sentence"]
    assert len(rows) == 101
    for index in range(1, 101):
        assert rows[index] == [str(index), "", chosen[index - 1][1]]
    with pytest.raises(FileExistsError):
        sampling.write_sentence_sheet(chosen, sheet, tmp_path / "key2.csv")


# --- Entry days ----------------------------------------------------------------


@pytest.mark.parametrize(
    "accepted, expected",
    [
        (datetime(2025, 7, 2, 9, 29, 59), date(2025, 7, 2)),  # just before the open
        (datetime(2025, 7, 2, 9, 30), date(2025, 7, 3)),  # at the open is too late
        (datetime(2025, 7, 3, 16, 5), date(2025, 7, 7)),  # over 4 July and a weekend
    ],
)
def test_entry_day(accepted: datetime, expected: date) -> None:
    days = timing.load_trading_days(date(2025, 7, 1), date(2025, 7, 31))
    index = timing.entry_index(accepted.replace(tzinfo=NEW_YORK), days)
    assert days[index].day == expected


def test_five_trading_days_must_have_passed() -> None:
    days = timing.load_trading_days(date(2025, 7, 7), date(2025, 7, 31))
    friday_close = datetime(2025, 7, 11, 16, 0, tzinfo=NEW_YORK)
    assert timing.is_complete(0, days, friday_close)
    assert not timing.is_complete(0, days, friday_close - timedelta(seconds=1))
    assert not timing.is_complete(None, days, datetime.now(timezone.utc))
    assert not timing.is_complete(len(days) - 1, days, datetime.now(timezone.utc))
