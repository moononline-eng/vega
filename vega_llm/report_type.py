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

NUMBER = re.compile(r"\d")
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
PERIOD_END = re.compile(
    rf"\bended\W{{1,5}}({MONTHS})\s+(\d{{1,2}})\W{{1,5}}(20\d\d)", re.IGNORECASE
)


@dataclass(frozen=True)
class Classification:
    is_full_report: bool
    missing: tuple[str, ...]
    period_end: date | None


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
        if NUMBER.search(" ".join(cells[1:])) is None:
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


def find_period_end(text: str, filed_on: date) -> date | None:
    """The date named most often as "ended March 31, 2025", if not after the filing.

    A report names its own quarter in every table. If two dates are named equally
    often, the later one counts, because the other is last year's.
    """
    counts: dict[date, int] = {}
    for month, day, year in PERIOD_END.findall(text):
        try:
            found = datetime.strptime(f"{month} {day} {year}", "%B %d %Y").date()
        except ValueError:
            continue
        if found <= filed_on:
            counts[found] = counts.get(found, 0) + 1
    best = None
    for found in sorted(counts):
        if best is None or counts[found] >= counts[best]:
            best = found
    return best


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
    if period_end is None or filed_on - period_end > LONGEST_DELAY:
        fewest = fewest + (RECENT_QUARTER,)
    return Classification(len(fewest) == 0, fewest, period_end)


def first_full_reports(
    classified: list[tuple[Filing, Classification]],
) -> tuple[list[Filing], list[Filing]]:
    """Split one company's filings, oldest first, into counted and set-aside ones.

    Whether a filing counts depends only on itself and on earlier filings.
    """
    counted = []
    set_aside = []
    quarters: list[date] = []
    for filing, result in classified:
        is_repeat = False
        for quarter in quarters:
            if result.period_end is not None:
                if abs(result.period_end - quarter) <= SAME_QUARTER:
                    is_repeat = True
        if filing.form == ORIGINAL_FORM and result.is_full_report and not is_repeat:
            counted.append(filing)
            quarters.append(result.period_end)
        else:
            set_aside.append(filing)
    return counted, set_aside
