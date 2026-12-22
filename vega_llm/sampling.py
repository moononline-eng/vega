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
from vega_llm.label_filter import usable_sentences
from vega_llm.locks import new_york_date
from vega_llm.sec_client import SecClient

SEED = 20261222
PILOT_REPORTS = 20
PRACTICE_REPORTS = 10
SENTENCES_PER_HALF = 5
# New seed for the second draw. The first draw was thrown away: too many headings.
SENTENCE_SEED = 20261223

# Before the cutoff locks of both models.
FIRST_DAY = date(2025, 1, 1)
LAST_DAY = date(2025, 6, 30)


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


def in_first_half(sentence: str) -> bool:
    """Which half a sentence belongs to, decided by its own fingerprint.

    So a sentence can never move from the half that may be read to the hidden half,
    even if the filter is changed and the sentences are drawn again.
    """
    fingerprint = hashlib.sha256(sentence.lower().encode("utf-8")).hexdigest()
    return int(fingerprint, 16) % 2 == 0


def choose_sentences(
    reports: list[Report], excluded: set[str], seed: int = SENTENCE_SEED
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Two random halves of 50 sentences, each as (filing number, sentence).

    Every practice report gives 5 sentences to each half.
    """
    generator = random.Random(seed)
    first = []
    second = []
    seen = set(excluded)
    for report in reports:
        if report.group != "practice":
            continue
        first_pool = []
        second_pool = []
        for sentence in usable_sentences(report.text):
            if sentence in seen:
                continue
            seen.add(sentence)
            if in_first_half(sentence):
                first_pool.append((report.filing.accession, sentence))
            else:
                second_pool.append((report.filing.accession, sentence))
        first.extend(generator.sample(first_pool, SENTENCES_PER_HALF))
        second.extend(generator.sample(second_pool, SENTENCES_PER_HALF))
    generator.shuffle(first)
    generator.shuffle(second)
    return first, second


def write_sentences(chosen: list[tuple[str, str]], path: Path, first_number: int) -> None:
    """Mode "x" refuses to replace an existing file, so labels always fit the sentences."""
    with open(path, "x", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["number", "sentence", "accession"])
        for index in range(len(chosen)):
            accession, sentence = chosen[index]
            writer.writerow([first_number + index, sentence, accession])
