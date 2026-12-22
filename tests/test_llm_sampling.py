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


def practice_reports(sentences_in_first: int = 60) -> list[sampling.Report]:
    reports = []
    for cik in range(1, 12):
        lines = []
        for number in range(sentences_in_first if cik == 1 else 60):
            lines.append(f"Sentence {number} of made-up company {cik} is about its new lemonade.")
        group = "pilot" if cik == 11 else "practice"
        reports.append(sampling.Report(group, make_filing(cik), "r.htm", "", "\n".join(lines)))
    return reports


def test_both_halves_have_five_sentences_from_each_practice_report() -> None:
    # The first draw found a report of 230,000 characters that filled half of the sheet.
    reports = practice_reports(sentences_in_first=2000)
    first, second = sampling.choose_sentences(reports, set())
    assert (first, second) == sampling.choose_sentences(reports, set())
    assert len(set(first + second)) == 100
    for half in (first, second):
        per_report: dict[str, int] = {}
        for accession, _ in half:
            per_report[accession] = per_report.get(accession, 0) + 1
        assert list(per_report.values()) == [5] * 10
        assert reports[10].filing.accession not in per_report


def test_old_sentences_never_come_back() -> None:
    reports = practice_reports()
    first, second = sampling.choose_sentences(reports, set())
    old = set()
    for _, sentence in first + second:
        old.add(sentence)
    new_first, new_second = sampling.choose_sentences(reports, old)
    for _, sentence in new_first + new_second:
        assert sentence not in old


def test_a_sentence_never_moves_to_the_other_half() -> None:
    first, second = sampling.choose_sentences(practice_reports(), set(), seed=1)
    other_first, other_second = sampling.choose_sentences(practice_reports(300), set(), seed=2)
    assert not set(first) & set(other_second)
    assert not set(second) & set(other_first)


def test_sentence_files_are_numbered_and_never_replaced(tmp_path: Path) -> None:
    path = tmp_path / "sentences.csv"
    sampling.write_sentences([("a", "One; two, three."), ("b", "Four.")], path, 51)
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.reader(file))
    assert rows == [
        ["number", "sentence", "accession"], ["51", "One; two, three.", "a"], ["52", "Four.", "b"]
    ]
    with pytest.raises(FileExistsError):
        sampling.write_sentences([], path, 1)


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
