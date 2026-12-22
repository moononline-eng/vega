"""Is a filing a full earnings report, or only a short notice?

The answer uses only the filing's own content, never whether another filing came later.
A full report has an income statement for a quarter that has just ended: rows for
revenue, costs, net income and earnings per share, close together. A transcript of a
conference call never counts.

LOCKED: the user approved this rule on 2026-12-22, before any locked report was opened.
A test fails if this file changes.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from vega_llm.filings import ORIGINAL_FORM, Filing

VERSION = "1.0"

# An income statement fits in this many characters.
STATEMENT_LENGTH = 6000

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

# An amount, such as "$1,234", "(0.35)" or "—". Not "4.0%", which is a change.
AMOUNT = r"[$( ]*(?:\d[\d,]*(?:\.\d+)?(?![\d,.]*\s*\)?\s*%)|—|–)\)?"
# A label, at most 120 more characters without digits, and then two amounts in a row:
# this period and an earlier one. It works in tables and in page images, where the
# text has no rows. Sentences don't have two amounts in a row.
TWO_AMOUNTS = rf"[^\d%\n]{{0,120}}?[ |]{AMOUNT}[ |]+{AMOUNT}"
PARTS = {
    "revenue": r"\b(?:revenues?|sales|net interest income|premiums)\b",
    "costs": r"\b(?:costs?|expenses?|provision for|benefits|claims|losses)\b",
    "net income": r"\b(?:net (?:income|earnings|loss|\(loss\)|\(income\))|profit)",
    "earnings per share": r"\b(?:per (?:\w+ ){0,3}(?:share|unit)|basic|diluted|dilution|eps)\b",
}


# A transcript of a call: the operator speaks several times and there are questions.
OPERATOR_TURN = re.compile(r"\bOperator\s*(?::|\n|$)")
OPERATOR_TURNS = 2
QUESTIONS = re.compile(
    r"questions?[- ]and[- ]answers?|\bQ\s?&\s?A\b|\b(?:first|next|last|final) question",
    re.IGNORECASE,
)
# Or only the prepared speech: a spoken welcome, and later the call is opened for questions.
WELCOME = re.compile(r"\bwelcome to\b[^.\n]{0,150}\b(?:call|webcast)\b", re.IGNORECASE)
OPEN_FOR_QUESTIONS = re.compile(
    r"\bopen (?:up )?(?:the |it )?(?:call |lines? |floor )?(?:up )?(?:for|to) (?:your )?questions",
    re.IGNORECASE,
)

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


def is_transcript(text: str) -> bool:
    """Whether a document is a transcript of a conference call, judged by its words."""
    turns = len(OPERATOR_TURN.findall(text))
    if turns >= OPERATOR_TURNS and QUESTIONS.search(text) is not None:
        return True
    return WELCOME.search(text) is not None and OPEN_FOR_QUESTIONS.search(text) is not None


def find_statement(text: str) -> tuple[str, ...]:
    """The parts missing from the most complete income statement. Empty if none."""
    found = []
    for part in PARTS:
        for match in re.finditer(PARTS[part] + TWO_AMOUNTS, text, re.IGNORECASE):
            found.append((match.start(), part))
    found.sort()

    # For each part, the latest place where it was found.
    last_seen: dict[str, int] = {}
    fewest = tuple(PARTS)
    for position, part in found:
        last_seen[part] = position
        missing = []
        for name in PARTS:
            if name not in last_seen or position - last_seen[name] > STATEMENT_LENGTH:
                missing.append(name)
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
    """The quarter end that the text is about. None if it is unknown.

    A report names its own quarter and earlier ones in every table, about equally
    often. So it is the latest date that is named at least half as often as the most
    common one. A later date in a footnote is named much less.
    """
    counts: dict[date, int] = {}
    for day_found in find_dates(text, filed_on):
        counts[day_found] = counts.get(day_found, 0) + 1
    if len(counts) == 0:
        return None
    most = max(counts.values())
    best = None
    for day_found in sorted(counts):
        if counts[day_found] * 2 >= most:
            best = day_found
    if best is not None and is_old(best, filed_on) and counts[best] < OLD_DATE_MENTIONS:
        return None
    return best


def is_old(period_end: date, filed_on: date) -> bool:
    return filed_on - period_end > LONGEST_DELAY


def classify(texts: list[str], filed_on: date) -> Classification:
    """Classify a filing from the texts of its form and exhibits.

    Transcripts are ignored, whatever tables they have. Of the other texts, the one
    with the most complete income statement decides.
    """
    readable = []
    for text in texts:
        if not is_transcript(text):
            readable.append(text)
    fewest = tuple(PARTS)
    best_text = "\n".join(readable)
    for text in readable:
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
