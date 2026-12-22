"""The S&P 500 members on a past date, from a fixed revision of a Wikipedia page.

A fixed revision never changes, so the list includes companies removed later. The
source is unofficial. Company numbers (CIK) identify a company even if its ticker
changes.
"""

import re
from dataclasses import dataclass

import requests

WIKIPEDIA_URL = "https://en.wikipedia.org/w/index.php"
# Wikipedia asks for a descriptive name. No personal details are sent.
WIKIPEDIA_AGENT = "sp500-list-research-script/1.0"

# The last revision before each date, looked up on 2026-12-22.
REVISIONS = {
    "2024-12-26": 1265285344,  # pilot and practice reports, January-June 2025
    "2025-07-23": 1302049498,  # test period of claude-haiku-4-5-20251001
    "2026-06-30": 1361794875,  # test period of claude-haiku-5-5
}


class CompanyListError(Exception):
    """The list could not be read, or does not look like the S&P 500."""


@dataclass(frozen=True)
class Company:
    cik: int
    ticker: str
    name: str


def download_list(list_date: str) -> str:
    """Download the wiki text of one fixed revision."""
    response = requests.get(
        WIKIPEDIA_URL,
        params={"oldid": REVISIONS[list_date], "action": "raw"},
        headers={"User-Agent": WIKIPEDIA_AGENT},
        timeout=60,
    )
    if response.status_code != 200:
        raise CompanyListError(f"Wikipedia answered {response.status_code}")
    return response.text


def clean_cell(cell: str) -> str:
    """The visible text of a table cell: [[Page|Shown]] and {{NyseSymbol|MMM}}."""
    text = re.sub(r"<ref.*?(</ref>|/>)", "", cell)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\{\{[^|}]*\|([^|}]*)[^}]*\}\}", r"\1", text)
    return text.strip()


def parse_companies(wiki_text: str) -> list[Company]:
    """Read the table of members, one entry per company, sorted by company number.

    Some companies have two share classes, such as GOOG and GOOGL. They file one
    report, so they count once.
    """
    start = wiki_text.find('id="constituents"')
    if start == -1:
        raise CompanyListError("The table of members was not found")
    end = wiki_text.find("\n|}", start)
    table = wiki_text[start:end]

    companies: dict[int, Company] = {}
    for row in table.split("\n|-")[1:]:
        # Cells are separated by "||" on one line, or each starts a line with "|".
        cells = []
        for line in row.splitlines():
            if line.startswith("|"):
                for cell in line[1:].split("||"):
                    cells.append(clean_cell(cell))
        if len(cells) == 0:
            continue
        if len(cells) < 7:
            raise CompanyListError(f"A row has only {len(cells)} cells: {cells}")
        if re.fullmatch(r"\d{4,10}", cells[6]) is None:
            raise CompanyListError(f"No company number in the row of {cells[0]}")
        cik = int(cells[6])
        if cik not in companies:
            # Some tickers are followed by a hidden comment in the page's source.
            ticker = cells[0].split("<!--")[0].strip()
            companies[cik] = Company(cik=cik, ticker=ticker, name=cells[1])

    ordered = []
    for cik in sorted(companies):
        ordered.append(companies[cik])
    return ordered


def check_list(companies: list[Company]) -> None:
    """Refuse a list that is clearly not the S&P 500."""
    if not 490 <= len(companies) <= 510:
        raise CompanyListError(f"Expected about 500 companies, found {len(companies)}")
