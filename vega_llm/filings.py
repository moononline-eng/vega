"""Find earnings filings at SEC and read their parts.

An earnings release is a form 8-K with Item 2.02 ("Results of Operations"). SEC's own
list of a company's filings gives dates, form types and item numbers, so filings can
be counted without opening any report.
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from vega_llm.companies import Company
from vega_llm.locks import NEW_YORK, check_may_open, new_york_date
from vega_llm.sec_client import SecClient

EARNINGS_ITEM = "2.02"
ORIGINAL_FORM = "8-K"
AMENDED_FORM = "8-K/A"

# Quarters are about 90 days apart. An earnings filing sooner than this after the
# last counted one is a follow-up, such as final figures after preliminary ones.
MINIMUM_DAYS_BETWEEN_REPORTS = 45


class FilingError(Exception):
    """A filing is damaged, contradicts itself, or has no usable press release."""


@dataclass(frozen=True)
class Filing:
    cik: int
    company: str
    form: str
    accession: str
    accepted_at: datetime

    def folder_url(self) -> str:
        number = self.accession.replace("-", "")
        return f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{number}"

    def text_url(self) -> str:
        """The complete filing in one file."""
        return f"{self.folder_url()}/{self.accession}.txt"

    def document_url(self, filename: str) -> str:
        """The page a person can open to compare with the extracted text."""
        return f"{self.folder_url()}/{filename}"


@dataclass(frozen=True)
class Document:
    kind: str
    filename: str
    content: str


# --- Listing filings, without opening them -------------------------------------


def parse_accepted_at(text: str) -> datetime:
    """SEC's list gives the time in UTC, such as 2025-01-30T21:30:21.000Z."""
    moment = datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ")
    return moment.replace(tzinfo=timezone.utc)


def parse_rows(rows: dict, company: Company) -> list[Filing]:
    """Keep the earnings filings, original and amended, from one page of SEC's list."""
    filings = []
    for index in range(len(rows["accessionNumber"])):
        form = rows["form"][index]
        items = rows["items"][index].split(",")
        if form not in (ORIGINAL_FORM, AMENDED_FORM) or EARNINGS_ITEM not in items:
            continue
        filing = Filing(
            cik=company.cik,
            company=company.name,
            form=form,
            accession=rows["accessionNumber"][index],
            accepted_at=parse_accepted_at(rows["acceptanceDateTime"][index]),
        )
        filings.append(filing)
    return filings


def list_earnings_filings(client: SecClient, company: Company, start: date) -> list[Filing]:
    """All earnings filings of a company accepted on or after a date, oldest first."""
    base = "https://data.sec.gov/submissions"
    listing = json.loads(client.get(f"{base}/CIK{company.cik:010d}.json"))
    filings = parse_rows(listing["filings"]["recent"], company)
    # Companies that file a lot, such as banks, have older filings on extra pages.
    for page in listing["filings"]["files"]:
        if date.fromisoformat(page["filingTo"]) >= start:
            rows = json.loads(client.get(f"{base}/{page['name']}"))
            filings.extend(parse_rows(rows, company))

    kept: dict[str, Filing] = {}
    for filing in filings:
        if new_york_date(filing.accepted_at) >= start:
            kept[filing.accession] = filing
    return sort_by_time(list(kept.values()))


def sort_by_time(filings: list[Filing]) -> list[Filing]:
    keyed = []
    for filing in filings:
        keyed.append((filing.accepted_at, filing.accession, filing))
    keyed.sort(key=first_two)
    ordered = []
    for _, _, filing in keyed:
        ordered.append(filing)
    return ordered


def first_two(entry: tuple[datetime, str, Filing]) -> tuple[datetime, str]:
    """The sorting key: time first, then SEC's filing number."""
    return (entry[0], entry[1])


def first_reports(filings: list[Filing]) -> tuple[list[Filing], list[Filing]]:
    """Split one company's filings into counted reports and set-aside ones.

    Amended filings and follow-ups are set aside, because the news was already public.
    """
    counted = []
    set_aside = []
    for filing in sort_by_time(filings):
        if filing.form != ORIGINAL_FORM:
            set_aside.append(filing)
            continue
        if len(counted) > 0:
            gap = filing.accepted_at - counted[-1].accepted_at
            if gap < timedelta(days=MINIMUM_DAYS_BETWEEN_REPORTS):
                set_aside.append(filing)
                continue
        counted.append(filing)
    return counted, set_aside


# --- Opening one filing --------------------------------------------------------


def parse_filing_text(text: str) -> tuple[datetime, list[Document]]:
    """Read the acceptance time and the documents from a complete filing."""
    stamp = re.search(r"<ACCEPTANCE-DATETIME>(\d{14})", text)
    if stamp is None:
        raise FilingError("The filing has no acceptance time")
    # The time in the filing itself is New York time.
    accepted = datetime.strptime(stamp.group(1), "%Y%m%d%H%M%S").replace(tzinfo=NEW_YORK)

    documents = []
    for block in text.split("<DOCUMENT>")[1:]:
        kind = re.search(r"<TYPE>([^\r\n<]+)", block)
        filename = re.search(r"<FILENAME>([^\r\n<]+)", block)
        content = re.search(r"<TEXT>(.*)</TEXT>", block, re.DOTALL)
        if kind is None or filename is None or content is None:
            raise FilingError("A document in the filing is damaged")
        documents.append(
            Document(kind.group(1).strip(), filename.group(1).strip(), content.group(1))
        )
    return accepted, documents


def find_press_release(documents: list[Document]) -> Document:
    """The web page exhibit with the lowest number: 99.1 before 99.2.

    Exhibit 99 without a decimal counts as 99.0. Later exhibits are usually slides or
    extra tables.
    """
    best = None
    best_number = None
    for document in documents:
        match = re.fullmatch(r"EX-99(?:\.(\d+))?", document.kind)
        if match is None or not document.filename.lower().endswith((".htm", ".html")):
            continue
        number = int(match.group(1) or 0)
        if best_number is None or number < best_number:
            best = document
            best_number = number
    if best is None:
        raise FilingError("No press release exhibit (99.x) as a web page")
    return best


def open_filing(
    client: SecClient, filing: Filing, allow_locked_reports: bool = False
) -> list[Document]:
    """Download a filing and return its documents. Locked reports are refused."""
    check_may_open(filing.accepted_at, allow_locked_reports)
    text = client.get(filing.text_url()).decode("utf-8", errors="replace")
    accepted, documents = parse_filing_text(text)
    if accepted != filing.accepted_at:
        raise FilingError(
            f"SEC gives two acceptance times: {filing.accepted_at} and {accepted}"
        )
    return documents


def open_press_release(
    client: SecClient, filing: Filing, allow_locked_reports: bool = False
) -> Document:
    """Download a filing and return its press release. Locked reports are refused."""
    return find_press_release(open_filing(client, filing, allow_locked_reports))


def readable_documents(documents: list[Document]) -> list[Document]:
    """The form itself and all its 99.x exhibits that are web pages."""
    readable = []
    for document in documents:
        is_wanted = document.kind == ORIGINAL_FORM or document.kind.startswith("EX-99")
        if is_wanted and document.filename.lower().endswith((".htm", ".html")):
            readable.append(document)
    return readable
