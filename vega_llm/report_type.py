"""Is a filing a full earnings report, or only a short notice?

The answer uses only the filing's own content, never whether another filing came later.
A full report has an income statement for a quarter that has just ended: rows for
revenue, costs, net income and earnings per share, close together.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from vega_llm.filings import ORIGINAL_FORM, Filing
from vega_llm.sentences import CELL_SEPARATOR

# An income statement fits in this many table rows.
STATEMENT_ROWS = 80

# Results older than this are old figures shown again, not news.
LONGEST_DELAY = timedelta(days=75)
# Two reports whose quarters end this close together cover the same quarter.
SAME_QUARTER = timedelta(days=20)
# If a quarter end is unknown, reports this close together count as the same quarter.
SAME_QUARTER_FILINGS = timedelta(days=45)
# No company reports this soon after a quarter. Such dates are the day of the report.
SHORTEST_DELAY = timedelta(days=7)
# An old date must be named this often before the figures are judged to be old.
OLD_DATE_MENTIONS = 3
RECENT_QUARTER = "recent quarter"

# Each pattern is searched in the first cell of a table row, in small letters.
ROW_PATTERNS = {
    "revenue": re.compile(
        r"\b(revenues?|net sales|sales|net interest income|premiums)\b"
    ),
    "costs": re.compile(r"\b(costs?|expenses?|provision for|benefits and claims|losses)\b"),
    "net income": re.compile(r"\bnet (income|earnings|loss|\(loss\)|\(income\))|\bprofit\b"),
    "earnings per share": re.compile(
        r"\bper\b.{0,40}\b(share|unit)|^(basic|diluted|assuming dilution)\b|\beps\b"
    ),
}

# An amount, such as "$1,234" or "(0.35)". A cell like "(4.0)%" is a change, not an amount.
AMOUNT = re.compile(r"\d[^%]*$")

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# "March 31, 2025", "31 March 2025", and "ended March 31" with the year somewhere else.
MONTH_FIRST = re.compile(rf"\b({MONTHS})\s+(\d{{1,2}})\W{{1,5}}(20\d\d)\b", re.IGNORECASE)
DAY_FIRST = re.compile(rf"\b(\d{{1,2}})\s+({MONTHS})\s+(20\d\d)\b", re.IGNORECASE)
NO_YEAR = re.compile(
    rf"\bended\W{{1,5}}({MONTHS})\s+(\d{{1,2}})\b(?!\W{{1,5}}20\d\d)", re.IGNORECASE
)


@dataclass(frozen=True)
class Classification:
    is_full_report: bool
    missing: tuple[str, ...]
    period_end: date | None


def has_amount(cells: list[str]) -> bool:
    for cell in cells:
        if AMOUNT.search(cell) is not None:
            return True
    return False


def find_statement(text: str) -> tuple[str, ...]:
    """The parts missing from the most complete income statement. Empty if none."""
    rows = []
    for line in text.splitlines():
        if CELL_SEPARATOR in line:
            rows.append(line)
    # For each part, the latest row where it was found.
    last_seen: dict[str, int] = {}
    fewest = tuple(ROW_PATTERNS)
    for index in range(len(rows)):
        cells = rows[index].split(CELL_SEPARATOR)
        if not has_amount(cells[1:]):
            continue
        for part in ROW_PATTERNS:
            if ROW_PATTERNS[part].search(cells[0].lower()) is not None:
                last_seen[part] = index
        missing = []
        for part in ROW_PATTERNS:
            if part not in last_seen or index - last_seen[part] >= STATEMENT_ROWS:
                missing.append(part)
        if len(missing) < len(fewest):
            fewest = tuple(missing)
    return fewest


def make_date(month: str, day: str, year: int) -> date | None:
    try:
        return datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date()
    except ValueError:
        return None


def find_dates(text: str, filed_on: date) -> list[date]:
    """All dates that can be a quarter end: near the end of a month, before the filing."""
    found: list[date | None] = []
    for month, day, year in MONTH_FIRST.findall(text):
        found.append(make_date(month, day, int(year)))
    for day, month, year in DAY_FIRST.findall(text):
        found.append(make_date(month, day, int(year)))
    for month, day in NO_YEAR.findall(text):
        # Without a year, it is the last time that day passed before the filing.
        this_year = make_date(month, day, filed_on.year)
        if this_year is not None and this_year > filed_on:
            this_year = make_date(month, day, filed_on.year - 1)
        found.append(this_year)

    usable = []
    for day_found in found:
        if day_found is None or filed_on - day_found < SHORTEST_DELAY:
            continue
        if day_found.day <= 7 or day_found.day >= 24:
            usable.append(day_found)
    return usable


def find_period_end(text: str, filed_on: date) -> date | None:
    """The quarter end that the text names most often. None if it is unknown.

    A report names its own quarter in every table. If two dates are named equally
    often, the later one counts, because the other is an earlier period.
    """
    counts: dict[date, int] = {}
    for day_found in find_dates(text, filed_on):
        counts[day_found] = counts.get(day_found, 0) + 1
    best = None
    for day_found in sorted(counts):
        if best is None or counts[day_found] >= counts[best]:
            best = day_found
    if best is not None and is_old(best, filed_on) and counts[best] < OLD_DATE_MENTIONS:
        return None
    return best


def is_old(period_end: date, filed_on: date) -> bool:
    return filed_on - period_end > LONGEST_DELAY


def classify(texts: list[str], filed_on: date) -> Classification:
    """Classify a filing from the texts of its form and exhibits.

    The text with the most complete income statement decides.
    """
    fewest = tuple(ROW_PATTERNS)
    best_text = "\n".join(texts)
    for text in texts:
        missing = find_statement(text)
        if len(missing) < len(fewest):
            fewest = missing
            best_text = text
    period_end = find_period_end(best_text, filed_on)
    if period_end is not None and is_old(period_end, filed_on):
        fewest = fewest + (RECENT_QUARTER,)
    return Classification(len(fewest) == 0, fewest, period_end)


def first_full_reports(
    classified: list[tuple[Filing, Classification]],
) -> tuple[list[Filing], list[Filing]]:
    """Split one company's filings, oldest first, into counted and set-aside ones.

    Whether a filing counts depends only on itself and on earlier filings.
    """
    counted: list[Filing] = []
    set_aside = []
    quarters: list[date | None] = []
    for filing, result in classified:
        is_repeat = False
        for earlier, quarter in zip(counted, quarters):
            if result.period_end is not None and quarter is not None:
                if abs(result.period_end - quarter) <= SAME_QUARTER:
                    is_repeat = True
            elif filing.accepted_at - earlier.accepted_at < SAME_QUARTER_FILINGS:
                is_repeat = True
        if filing.form == ORIGINAL_FORM and result.is_full_report and not is_repeat:
            counted.append(filing)
            quarters.append(result.period_end)
        else:
            set_aside.append(filing)
    return counted, set_aside
