"""Check the method of the real test with made-up scores and returns.

Run from the project folder:
    .\\.venv\\Scripts\\python simulate_real_test.py            before step A, both models
    .\\.venv\\Scripts\\python simulate_real_test.py --exact    the exact reports from step A

Only dates and company names of locked filings are used, never a report or a price. The
made-up data goes through exactly the same code as the real test.
"""

import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timezone

import numpy as np

from prepare_llm_reports import FOLDER, TEST_LISTS, load_companies
from vega_llm import judge, timing
from vega_llm.companies import clean_cell
from vega_llm.filings import Filing, first_reports
from vega_llm.locks import MODEL_LOCKS, new_york_date
from vega_llm.real_test import TestReport, load_prices
from vega_llm.returns import find_missing, find_window

RUNS = 2000
SEED = 20261223
# The day the lists of filings were saved. Later filings are not in the real test.
LISTED_AT = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)

# How often each score came in the pilot, both models together, lowest first. Only the
# shape of the scores is used.
PILOT_COUNTS = {
    -7: 5, -6: 5, -5: 7, -4: 11, -3: 3, -2: 6, -1: 1, 0: 2, 1: 9, 2: 16, 3: 3, 4: 7, 5: 3,
    6: 19, 7: 20, 8: 3,
}
PILOT_SCORES: list[int] = []
for _score in PILOT_COUNTS:
    PILOT_SCORES.extend([_score] * PILOT_COUNTS[_score])


@dataclass(frozen=True)
class World:
    """Assumptions about how returns and scores hang together. All are guesses."""

    name: str
    # Daily movements in percent.
    own: float = 2.0
    sector: float = 0.8
    market: float = 1.0
    style: float = 0.3
    # The share of the score that is common to a sector during the same weeks.
    shared_score: float = 0.15
    # How much the first reaction predicts the next 5 days by itself.
    drift: float = 0.0


NORMAL = World("normal")
CALM = World("calm: smaller moves", own=1.5, sector=0.6)
WILD = World("wild: larger moves", own=2.8, sector=1.1)
CLUSTERED = World("strongly clustered", sector=1.6, shared_score=0.4)
DRIFT = World("only the first reaction works", drift=0.10)


@dataclass(frozen=True)
class Calendar:
    """Who reported when. No information about what was reported."""

    company: np.ndarray
    sector: np.ndarray
    entry: np.ndarray
    week: np.ndarray
    days: int


def load_sectors(list_date: str) -> dict[int, str]:
    """Each company's sector, from the saved list of members."""
    text = (FOLDER / "companies" / f"{list_date}.wiki.txt").read_text(encoding="utf-8")
    table = text[text.find('id="constituents"'):]
    table = table[:table.find("\n|}")]
    sectors = {}
    for row in table.split("\n|-")[1:]:
        cells = []
        for line in row.splitlines():
            if line.startswith("|"):
                for cell in line[1:].split("||"):
                    cells.append(clean_cell(cell))
        if len(cells) >= 7 and re.fullmatch(r"\d+", cells[6]):
            sectors[int(cells[6])] = cells[2]
    return sectors


def load_saved_filings(cik: int, name: str) -> list[Filing]:
    filings = []
    path = FOLDER / "listing" / f"{cik}.json"
    for form, accession, accepted in json.loads(path.read_text(encoding="utf-8")):
        filings.append(Filing(cik, name, form, accession, datetime.fromisoformat(accepted)))
    return filings


def load_calendar(model_id: str) -> Calendar:
    """The entry days of the approximate count, from the saved lists of filings."""
    start = MODEL_LOCKS[model_id].test_start()
    days = timing.load_trading_days(start, LISTED_AT.date())
    sector_of = load_sectors(TEST_LISTS[model_id])
    names = sorted(set(sector_of.values()))
    company = []
    sector = []
    entries = []
    weeks = []
    for number, member in enumerate(load_companies(TEST_LISTS[model_id])):
        counted, _ = first_reports(load_saved_filings(member.cik, member.name))
        for filing in counted:
            if new_york_date(filing.accepted_at) < start:
                continue
            entry = timing.entry_index(filing.accepted_at, days)
            if timing.is_complete(entry, days, LISTED_AT):
                company.append(number)
                sector.append(names.index(sector_of[member.cik]))
                entries.append(entry)
                weeks.append(judge.week_number(days[entry].day))
    return Calendar(np.array(company), np.array(sector), np.array(entries), np.array(weeks),
                    len(days))


def load_exact_calendar(model_id: str) -> Calendar:
    """The entry days of the reports with a text and prices, fixed in step A.

    Only dates, names and whether prices exist are used, never a price or a return.
    """
    fixed = {}
    path = FOLDER / "real_test" / "reports.json"
    for accession, _, problem in json.loads(path.read_text(encoding="utf-8")):
        fixed[accession] = problem
    start = MODEL_LOCKS[model_id].test_start()
    # The same calendar as in step A, so that the saved price files are found.
    days = timing.load_trading_days(date(2025, 1, 2), LISTED_AT.date())
    reports = []
    for member in load_companies(TEST_LISTS[model_id]):
        for filing in load_saved_filings(member.cik, member.name):
            if filing.accession in fixed:
                reports.append(TestReport(member, filing, None, fixed[filing.accession]))
    if len(reports) != len(fixed):
        raise ValueError("The reports don't match the list from step A")
    spy, histories, _ = load_prices(
        None, reports, days, FOLDER / "real_test" / "prices", allow_locked_prices=True,
        fetch=refuse_to_fetch,
    )
    test_days = timing.load_trading_days(start, LISTED_AT.date())
    sector_of = load_sectors(TEST_LISTS[model_id])
    names = sorted(set(sector_of.values()))
    numbers: dict[int, int] = {}
    company = []
    sector = []
    entries = []
    weeks = []
    for report in reports:
        cik = report.company.cik
        window = find_window(report.filing.accepted_at, days)
        if report.problem is not None or find_missing(histories[cik], spy, window)[1] is not None:
            continue
        numbers.setdefault(cik, len(numbers))
        company.append(numbers[cik])
        sector.append(names.index(sector_of[cik]))
        entries.append(timing.entry_index(report.filing.accepted_at, test_days))
        weeks.append(judge.week_number(window.days[0]))
    return Calendar(np.array(company), np.array(sector), np.array(entries), np.array(weeks),
                    len(test_days))


def refuse_to_fetch(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
    raise ValueError("Only saved prices may be used here")


def scaled(values: np.ndarray) -> np.ndarray:
    return (values - values.mean()) / values.std()


def make_scores(hidden: np.ndarray) -> np.ndarray:
    """Whole numbers with the same shape as the pilot's scores."""
    order = np.argsort(np.argsort(hidden))
    places = (order + 0.5) / len(hidden) * len(PILOT_SCORES)
    return np.array(PILOT_SCORES, dtype=float)[places.astype(int)]


def simulate(
    calendar: Calendar, world: World, link: float, generator: np.random.Generator
) -> tuple[np.ndarray, ...]:
    """One made-up test. `link` is the hidden connection between score and return."""
    size = len(calendar.entry)
    companies = calendar.company.max() + 1
    sectors = calendar.sector.max() + 1
    # Movements that many companies share, day by day, so that reports with overlapping
    # days resemble each other, also across two weeks.
    sector_moves = generator.normal(0, world.sector, (sectors, calendar.days))
    market_moves = generator.normal(0, world.market, calendar.days)
    style_moves = generator.normal(0, world.style, calendar.days)
    extra_market = generator.normal(0, 0.35, companies)[calendar.company]
    style = generator.normal(0, 1, companies)[calendar.company]

    returns = np.zeros(size)
    for step in range(timing.HOLDING_DAYS):
        day = calendar.entry + step
        returns += sector_moves[calendar.sector, day]
        returns += extra_market * market_moves[day] + style * style_moves[day]
    # Large single moves are common, so the tails are fatter than normal.
    tails = generator.standard_t(4, size) / np.sqrt(2)
    returns += tails * world.own * np.sqrt(timing.HOLDING_DAYS)

    # Scores resemble each other within a sector and a period of about 4 weeks.
    period = (calendar.week - calendar.week.min()) // 4
    common = generator.normal(size=(sectors, period.max() + 1))[calendar.sector, period]
    shared = world.shared_score
    quality = np.sqrt(shared) * common + np.sqrt(1 - shared) * generator.normal(size=size)
    quality = scaled(quality + 0.3 * style)
    # The first reaction follows the news to some extent, as in reality.
    reaction = scaled(0.5 * quality + np.sqrt(0.75) * generator.normal(size=size))
    spread = returns.std()
    returns = returns + world.drift * spread * reaction
    order = np.argsort(np.argsort(returns))
    hidden = link * scaled(order.astype(float)) + np.sqrt(1 - link**2) * quality
    our_list = 0.3 * quality + generator.normal(size=size)
    vader = generator.normal(size=size)
    return make_scores(hidden), reaction, our_list, vader, returns / 100, calendar.week


def find_link(calendar: Calendar, target: float) -> float:
    """The hidden connection that gives the wanted rank correlation on average."""
    if target == 0:
        return 0.0
    generator = np.random.default_rng(SEED)
    total = 0.0
    tries = 200
    for _ in range(tries):
        data = simulate(calendar, NORMAL, 0.1, generator)
        table = judge.rank_table([data[0], data[4]])
        total += float((table[:, 1] * table[:, 2]).mean())
    return target / (total / tries) * 0.1


def run_many(task: tuple[Calendar, World, float, int]) -> dict[str, float]:
    """The share of made-up tests with each outcome."""
    calendar, world, target, seed = task
    link = find_link(calendar, target)
    generator = np.random.default_rng([SEED, seed])
    names = ("edge", "no strong edge", "inconclusive", "a", "b", "c", "a and b",
             "inside", "value", "top", "spread")
    sums = dict.fromkeys(names, 0.0)
    for _ in range(RUNS):
        data = simulate(calendar, world, link, generator)
        correlation, beyond, top, _, _ = judge.measure_all(*data)
        outcome = judge.decide(correlation, beyond, top, 0.0)
        sums["edge"] += outcome == judge.EDGE
        sums["no strong edge"] += outcome == judge.NO_STRONG_EDGE
        sums["inconclusive"] += outcome == judge.INCONCLUSIVE
        sums["a"] += correlation.low > 0
        sums["b"] += beyond.low > 0
        sums["c"] += top >= judge.TOP_RETURN
        sums["a and b"] += correlation.low > 0 and beyond.low > 0
        sums["inside"] += correlation.low <= target <= correlation.high
        sums["value"] += correlation.value
        sums["top"] += top
        sums["spread"] += float(data[4].std())
    for name in names:
        sums[name] /= RUNS
    return sums


def main() -> None:
    tasks = []
    labels = []
    # --exact: the reports that were fixed in step A, for the chosen model only.
    is_exact = sys.argv[1:] == ["--exact"]
    models = list(MODEL_LOCKS)
    targets = (0.0, 0.05, 0.08, 0.10)
    if is_exact:
        models = ["claude-haiku-4-5-20251001"]
        targets = (0.0, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10)
    for model_id in models:
        calendar = load_exact_calendar(model_id) if is_exact else load_calendar(model_id)
        sizes = np.unique(calendar.week, return_counts=True)[1]
        print(f"{model_id}: {len(calendar.week)} reports in {len(sizes)} weeks, which count as "
              f"{sizes.sum() ** 2 / (sizes**2).sum():.1f} equal weeks")
        for world in (NORMAL, CALM, WILD, CLUSTERED):
            for target in targets:
                tasks.append((calendar, world, target, len(tasks)))
                labels.append(model_id)
        labels.append(model_id)
        tasks.append((calendar, DRIFT, 0.0, len(tasks)))
    with ProcessPoolExecutor(12) as pool:
        results = list(pool.map(run_many, tasks))
    print(f"{RUNS} made-up tests per line. Shares in percent.")
    print("model | world | true | EDGE | NO STRONG | INCONCL | a | b | c | a+b | true inside "
          "| mean corr | top 20% | 5-day spread")
    for label, task, found in zip(labels, tasks, results):
        line = f"{label[7:16]} | {task[1].name} | {task[2]:.2f}"
        for name in ("edge", "no strong edge", "inconclusive", "a", "b", "c", "a and b", "inside"):
            line += f" | {found[name] * 100:.1f}"
        line += f" | {found['value']:+.3f} | {found['top']:+.2%} | {found['spread']:.1%}"
        print(line)


if __name__ == "__main__":
    sys.exit(main())
