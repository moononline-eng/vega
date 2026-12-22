"""Pick the pilot reports, the practice reports, and the sentences to label.

Everything is random with a fixed seed, so nobody can pick convenient examples. No
company is in both the pilot and the practice set.
"""

import csv
import hashlib
import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from vega_llm.companies import Company
from vega_llm.extract import ExtractionError, extract_text
from vega_llm.filings import Filing, FilingError, first_reports, open_press_release
from vega_llm.locks import new_york_date
from vega_llm.sec_client import SecClient
from vega_llm.sentences import split_sentences

SEED = 20261222
PILOT_REPORTS = 20
PRACTICE_REPORTS = 10
SENTENCES_PER_REPORT = 10
# Longer ones are legal lists that can fill a page. They are too long to label.
LONGEST_SENTENCE = 600

# Before the cutoff locks of both models.
FIRST_DAY = date(2025, 1, 1)
LAST_DAY = date(2025, 6, 30)

# Excel would read a cell that starts with one of these as a formula.
LEADING_MARKS = "•·●▪■◦○–—-*+=@ "


@dataclass(frozen=True)
class Report:
    group: str
    filing: Filing
    filename: str
    page: str
    text: str


@dataclass(frozen=True)
class Skipped:
    company: str
    accession: str
    reason: str


def shuffled_companies(companies: list[Company], seed: int = SEED) -> list[Company]:
    """The same list and seed always give the same order."""
    order = list(companies)
    random.Random(seed).shuffle(order)
    return order


def pick_filing(filings: list[Filing], cik: int, seed: int = SEED) -> Filing | None:
    """One random original earnings filing from the pilot period, or None."""
    counted, _ = first_reports(filings)
    candidates = []
    for filing in counted:
        if FIRST_DAY <= new_york_date(filing.accepted_at) <= LAST_DAY:
            candidates.append(filing)
    if len(candidates) == 0:
        return None
    return random.Random(f"{seed}-{cik}").choice(candidates)


def select_reports(
    client: SecClient, companies: list[Company], filings: dict[int, list[Filing]]
) -> tuple[list[Report], list[Skipped]]:
    """Go through the shuffled companies until both groups are full.

    The first 20 usable reports are the pilot and the next 10 the practice set. A
    company without a usable report is logged and the next one takes its place. A
    connection error is not a reason to skip, so it stops the run.
    """
    reports: list[Report] = []
    skipped: list[Skipped] = []
    seen_texts = set()
    for company in shuffled_companies(companies):
        if len(reports) == PILOT_REPORTS + PRACTICE_REPORTS:
            return reports, skipped
        filing = pick_filing(filings[company.cik], company.cik)
        if filing is None:
            skipped.append(Skipped(company.name, "", "no earnings filing in the period"))
            continue
        try:
            document = open_press_release(client, filing)
            text = extract_text(document.content)
        except (FilingError, ExtractionError) as error:
            skipped.append(Skipped(company.name, filing.accession, str(error)))
            continue
        if text in seen_texts:
            skipped.append(Skipped(company.name, filing.accession, "same text as another"))
            continue
        seen_texts.add(text)
        group = "pilot" if len(reports) < PILOT_REPORTS else "practice"
        reports.append(Report(group, filing, document.filename, document.content, text))
    raise FilingError(f"Only {len(reports)} usable reports were found")


def choose_sentences(reports: list[Report], seed: int = SEED) -> list[tuple[str, str]]:
    """Random sentences from the practice reports, as (filing number, sentence).

    Every report gives equally many, because one very long report would otherwise fill
    half of the sheet. The final order is random, so both halves mix all reports.
    """
    generator = random.Random(seed)
    chosen = []
    seen = set()
    for report in reports:
        if report.group != "practice":
            continue
        pool = []
        for sentence in split_sentences(report.text):
            shown = sentence.lstrip(LEADING_MARKS)
            if shown not in seen and len(shown) <= LONGEST_SENTENCE:
                seen.add(shown)
                pool.append((report.filing.accession, shown))
        chosen.extend(generator.sample(pool, SENTENCES_PER_REPORT))
    generator.shuffle(chosen)
    return chosen


def write_sentence_sheet(
    chosen: list[tuple[str, str]], sheet: Path, key: Path
) -> None:
    """Write the sheet to label, and a key with sources and fingerprints.

    Mode "x" refuses to replace an existing sheet, so labels can never be lost.
    """
    with open(sheet, "x", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.writer(sheet_file, delimiter=";")
        writer.writerow(["number", "label", "sentence"])
        for index in range(len(chosen)):
            writer.writerow([index + 1, "", chosen[index][1]])
    with open(key, "x", encoding="utf-8", newline="") as key_file:
        writer = csv.writer(key_file)
        writer.writerow(["number", "accession", "sentence_sha256"])
        for index in range(len(chosen)):
            accession, sentence = chosen[index]
            fingerprint = hashlib.sha256(sentence.encode("utf-8")).hexdigest()
            writer.writerow([index + 1, accession, fingerprint])
