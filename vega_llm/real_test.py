"""The steps of the real test, from filings to the table that is judged.

Every function needs the user's flag before it touches locked data. Anything that goes
wrong for one report becomes a reason in the table, so no report can disappear.
"""

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from vega_llm import vader, wordlist
from vega_llm.api_client import ApiCallError
from vega_llm.batch import BatchReport, BatchScorer, Collected
from vega_llm.companies import Company
from vega_llm.extract import ExtractionError, extract_text, read_page
from vega_llm.filings import (
    Document,
    Filing,
    FilingError,
    find_press_release,
    open_filing,
    readable_documents,
    sort_by_time,
)
from vega_llm.judge import Row
from vega_llm.locks import LockedDataError, check_may_join_returns, get_lock, new_york_date
from vega_llm.prices import (
    Fetch,
    Listing,
    PriceDataError,
    fetch_yahoo,
    find_ticker,
    load_history,
)
from vega_llm.report_type import LONGEST_DELAY, Classification, classify, first_full_reports
from vega_llm.returns import PriceHistory, calculate, find_window
from vega_llm.scorer import Scorer
from vega_llm.sec_client import SecClient
from vega_llm.sentences import split_sentences
from vega_llm.timing import TradingDay, entry_index, is_complete

# A lost connection while waiting is free to try again, for about an hour in a row.
MOST_LOST = 60
# Days after the last exit day, to see whether a stock really stopped trading.
DAYS_AFTER = 10
DAYS_BEFORE = 10


@dataclass(frozen=True)
class TestReport:
    """A counted report. Without a text, `problem` says why."""

    __test__ = False  # pytest would otherwise take it for a test

    company: Company
    filing: Filing
    text: str | None
    problem: str | None


def load_documents(
    client: SecClient, filing: Filing, folder: Path, allow_locked_reports: bool
) -> list[Document]:
    """The readable parts of a filing, from disk if they were fetched before."""
    path = folder / f"{filing.accession}.json"
    if not path.exists():
        rows = []
        opened = open_filing(client, filing, allow_locked_reports)
        for document in readable_documents(opened):
            rows.append([document.kind, document.filename, document.content])
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rows), encoding="utf-8")
    documents = []
    for kind, filename, content in json.loads(path.read_text(encoding="utf-8")):
        documents.append(Document(kind, filename, content))
    return documents


def select_reports(
    client: SecClient,
    model_id: str,
    listed: list[tuple[Company, list[Filing]]],
    days: list[TradingDay],
    listed_at: datetime,
    folder: Path,
    allow_locked_reports: bool = False,
) -> tuple[list[TestReport], list[str]]:
    """The counted reports, and a line for each filing that was set aside."""
    start = get_lock(model_id).test_start()
    reports = []
    aside = []
    for company, filings in listed:
        classified: list[tuple[Filing, Classification]] = []
        texts: dict[str, str] = {}
        problems: dict[str, str] = {}
        for filing in sort_by_time(filings):
            filed_on = new_york_date(filing.accepted_at)
            # Slightly older filings show whether a quarter was already reported.
            if filed_on < start - LONGEST_DELAY or filing.accepted_at > listed_at:
                continue
            try:
                documents = load_documents(client, filing, folder, allow_locked_reports)
            except FilingError as error:
                if filed_on >= start:
                    problem = f"filing can't be read: {error}"
                    reports.append(TestReport(company, filing, None, problem))
                continue
            pages = []
            for document in documents:
                pages.append(read_page(document.content))
            classified.append((filing, classify(pages, filed_on)))
            try:
                texts[filing.accession] = extract_text(find_press_release(documents).content)
            except (FilingError, ExtractionError) as error:
                problems[filing.accession] = f"no usable press release: {error}"
        counted, set_aside = first_full_reports(classified)
        for filing in counted:
            if new_york_date(filing.accepted_at) < start:
                continue
            if not is_complete(entry_index(filing.accepted_at, days), days, listed_at):
                aside.append(f"{company.name}, {filing.accession}: 5 trading days had not passed")
                continue
            name = filing.accession
            reports.append(TestReport(company, filing, texts.get(name), problems.get(name)))
        for filing in set_aside:
            if new_york_date(filing.accepted_at) >= start:
                aside.append(f"{company.name}, {filing.accession}: not a first full report")
    return reports, aside


def save_report_list(reports: list[TestReport], path: Path) -> None:
    """Fix which reports are in the test. An existing list must be the same."""
    if path.exists():
        check_report_list(reports, path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report_list(reports), indent=1), encoding="utf-8")
    temporary.replace(path)


def report_list(reports: list[TestReport]) -> list[list[str | None]]:
    rows: list[list[str | None]] = []
    for report in reports:
        text_hash = None
        if report.text is not None:
            text_hash = hashlib.sha256(report.text.encode("utf-8")).hexdigest()
        rows.append([report.filing.accession, text_hash, report.problem])
    return rows


def check_report_list(reports: list[TestReport], path: Path) -> None:
    """Stop if the reports are not exactly those fixed in step A."""
    if not path.exists():
        raise LockedDataError("Step A has not been done")
    if json.loads(path.read_text(encoding="utf-8")) != report_list(reports):
        raise LockedDataError("The reports are not the same as in step A")


def count_per_company(companies: list[Company], reports: list[TestReport]) -> list[str]:
    """Every company with fewer counted reports than is most common, so none disappears.

    Reasons can be the file format, a takeover, or a new company number at SEC.
    """
    counts: dict[int, int] = {}
    for company in companies:
        counts[company.cik] = 0
    for report in reports:
        counts[report.company.cik] += 1
    how_many: dict[int, int] = {}
    for number in counts.values():
        how_many[number] = how_many.get(number, 0) + 1
    usual = 0
    for number in sorted(how_many):
        if how_many[number] >= how_many.get(usual, 0):
            usual = number
    lines = []
    for company in companies:
        if counts[company.cik] < usual or counts[company.cik] == 0:
            lines.append(f"{company.name}: {counts[company.cik]} counted reports, usual {usual}")
    return lines


def keep_collecting(batches: BatchScorer, wait: Callable[[float], None]) -> Collected:
    """Wait for the batch under way. A lost connection never leads to a new batch."""
    lost = 0
    while True:
        try:
            collected = batches.collect()
            lost = 0
        except ApiCallError:
            lost += 1
            if lost > MOST_LOST:
                raise
            print("  no connection, trying to collect the same batch again", flush=True)
            collected = None
        if collected is not None:
            return collected
        wait(60)


def copy_answers(paths: list[Path], folder: Path) -> str:
    """Copy the files (answers or prices) byte for byte, and return one hash that covers them all.

    The hash is that of a list with every file's name and own hash.
    """
    hashes = {}
    folder.mkdir(parents=True, exist_ok=False)
    for path in sorted(paths):
        content = path.read_bytes()
        (folder / path.name).write_bytes(content)
        hashes[path.name] = hashlib.sha256(content).hexdigest()
    text = json.dumps(hashes, indent=1, sort_keys=True)
    (folder / "hashes.txt").write_bytes(text.encode("utf-8"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_copy(paths: list[Path], folder: Path, expected: str | None) -> None:
    """Stop unless the files are exactly those that were copied."""
    if expected is None or not (folder / "hashes.txt").exists():
        raise LockedDataError(f"{folder.name} has not been fixed with a hash")
    listed = (folder / "hashes.txt").read_bytes()
    if hashlib.sha256(listed).hexdigest() != expected:
        raise LockedDataError("The list of hashes has changed")
    found = {}
    for path in paths:
        found[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if found != json.loads(listed):
        raise LockedDataError(f"The files have changed since {folder.name} was made")


def score_reports(
    batches: BatchScorer,
    model_id: str,
    reports: list[TestReport],
    allow_locked_reports: bool = False,
    wait: Callable[[float], None] = time.sleep,
) -> None:
    """Send all reports in batches and save the answers. Continues a stopped run."""
    wanted = []
    for report in reports:
        if report.problem is None:
            wanted.append(BatchReport(report.text, report.filing.accepted_at))
    while True:
        if batches.read_state() is None:
            if batches.submit(model_id, wanted, allow_locked_reports) == 0:
                return
        collected = keep_collecting(batches, wait)
        print(f"  {collected.answers} answers, without answer: {collected.unanswered}", flush=True)


def load_listing(client: SecClient, company: Company, folder: Path) -> Listing:
    """What SEC says about a company's ticker, from disk if it was asked before."""
    path = folder / f"ticker_{company.cik}.json"
    if not path.exists():
        listing = find_ticker(client, company.cik, company.ticker)
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([listing.name, listing.ticker]), encoding="utf-8")
    name, ticker = json.loads(path.read_text(encoding="utf-8"))
    return Listing(name, ticker)


def load_prices(
    client: SecClient,
    reports: list[TestReport],
    days: list[TradingDay],
    folder: Path,
    allow_locked_prices: bool = False,
    fetch: Fetch = fetch_yahoo,
) -> tuple[PriceHistory, dict[int, PriceHistory | None], list[str]]:
    """SPY's prices, each company's prices, and notes about names and tickers."""
    first: date | None = None
    last: date | None = None
    for report in reports:
        window = find_window(report.filing.accepted_at, days)
        if first is None or window.close_before < first:
            first = window.close_before
        if last is None or window.days[-1] > last:
            last = window.days[-1]
    if first is None or last is None:
        raise ValueError("There are no reports")
    first -= timedelta(days=DAYS_BEFORE)
    last += timedelta(days=DAYS_AFTER)
    spy = load_history("SPY", first, last, folder, allow_locked_prices, fetch)
    if spy is None:
        raise ValueError("No prices for SPY")
    histories: dict[int, PriceHistory | None] = {}
    notes = []
    for report in reports:
        company = report.company
        if company.cik in histories:
            continue
        listing = load_listing(client, company, folder)
        if listing.ticker is None:
            histories[company.cik] = None
            notes.append(f"{company.name}: SEC lists no ticker today")
            continue
        if listing.ticker != company.ticker.replace(".", "-"):
            notes.append(f"{company.name}: ticker {company.ticker} is now {listing.ticker}")
        try:
            histories[company.cik] = load_history(
                listing.ticker, first, last, folder, allow_locked_prices, fetch
            )
        except PriceDataError as error:
            histories[company.cik] = None
            notes.append(f"{company.name}: unusable prices: {error}")
            continue
        if histories[company.cik] is None:
            notes.append(f"{company.name}: no prices for {listing.ticker}")
    return spy, histories, notes


def make_rows(
    scorer: Scorer,
    model_id: str,
    reports: list[TestReport],
    spy: PriceHistory,
    histories: dict[int, PriceHistory | None],
    days: list[TradingDay],
    allow_locked_reports: bool = False,
    allow_returns: bool = False,
) -> tuple[list[Row], list[str]]:
    """Join scores, baselines and returns. This is the most protected step."""
    check_may_join_returns(allow_returns)
    wordlist.check_locked()
    word_list = wordlist.load_word_list()
    analyzer = vader.make_analyzer()
    rows = []
    notes = []
    for report in reports:
        name = report.company.name
        window = find_window(report.filing.accepted_at, days)
        if report.problem is not None:
            rows.append(
                Row(name, window.days[0], None, None, None, None, None, report.problem)
            )
            continue
        question = scorer.prepare(
            model_id, report.text, report.filing.accepted_at, 1, allow_locked_reports
        )
        score = None
        missing = "no answer from the model"
        if question.path.exists():
            result = scorer.load(question.path, question.identity)
            score = result.score
            missing = None if result.error is None else f"invalid answer: {result.error}"

        sentences = split_sentences(report.text)
        positive = 0
        negative = 0
        for sentence in sentences:
            counts = wordlist.count_sentence(sentence, word_list)
            positive += counts.positive
            negative += counts.negative
        vader_score = None
        if len(sentences) > 0:
            vader_score = vader.score_sentences(analyzer, sentences)
        elif missing is None:
            missing = "no sentences for the word lists"

        outcome = calculate(histories[report.company.cik], spy, window)
        for note in outcome.notes:
            notes.append(f"{name}, {window.days[0]}: {note}")
        rows.append(
            Row(name, window.days[0], score, outcome.above_spy, outcome.first_reaction,
                wordlist.tone(positive, negative), vader_score, missing or outcome.missing)
        )
    return rows, notes
