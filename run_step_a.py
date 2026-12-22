"""Step A of the real test: free checks before anything more is paid for.

Run from the project folder:
    .\\.venv\\Scripts\\python run_step_a.py

Opens the remaining reports, counts tokens with the API's free count, and checks that all
prices exist. It can't make paid calls, and it never shows a price, a return or a score.
Everything is saved, so a stopped run continues where it was.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from prepare_llm_reports import FOLDER, TEST_LISTS, load_companies
from run_real_test import (
    APPROVED_MODEL,
    CALENDAR_START,
    LISTED_AT,
    REPORT_LIST,
    TEST_FOLDER,
    load_reports,
)
from vega_llm import timing
from vega_llm.api_client import ApiCallError, TokenCounter
from vega_llm.budget import DOLLAR, call_cost
from vega_llm.companies import Company
from vega_llm.judge import MOST_MISSING
from vega_llm.locks import LockedDataError
from vega_llm.power import smallest_detectable_correlation
from vega_llm.prices import Fetch, fetch_yahoo
from vega_llm.real_test import TestReport, count_per_company, load_prices, save_report_list
from vega_llm.returns import PriceHistory, find_missing, find_window
from vega_llm.scorer import MAX_OUTPUT_TOKENS, highest_cost, make_request
from vega_llm.sec_client import SecClient
from vega_llm.timing import TradingDay

# Longer than this doesn't fit in Haiku 4.5's window together with the answer.
LONGEST_INPUT = 200_000 - MAX_OUTPUT_TOKENS
MOST_TRIES = 20
SECONDS_BETWEEN_PRICES = 0.5


class Counter(Protocol):
    def count_tokens(self, request: dict[str, Any]) -> int: ...


def count_all_tokens(
    counter: Counter,
    model_id: str,
    reports: list[TestReport],
    path: Path,
    wait: Callable[[float], None] = time.sleep,
) -> dict[str, int]:
    """The API's token count of every request, by accession number. Saved one by one."""
    counts: dict[str, int] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            accession, tokens = json.loads(line)
            counts[accession] = tokens
    with open(path, "a", encoding="utf-8") as file:
        for report in reports:
            accession = report.filing.accession
            if report.problem is not None or accession in counts:
                continue
            counts[accession] = count_one(counter, make_request(model_id, report.text), wait)
            file.write(json.dumps([accession, counts[accession]]) + "\n")
            file.flush()
            if len(counts) % 250 == 0:
                print(f"  {len(counts)} reports counted", flush=True)
    return counts


def count_one(
    counter: Counter, request: dict[str, Any], wait: Callable[[float], None]
) -> int:
    """One free count. Tried again after a pause, because it costs nothing."""
    for _ in range(MOST_TRIES - 1):
        try:
            return counter.count_tokens(request)
        except ApiCallError:
            wait(15)
    return counter.count_tokens(request)


@dataclass(frozen=True)
class Costs:
    """In nanodollars, at the batch price."""

    to_send: int
    input: int
    highest_output: int
    # The most that the budget guard sets aside for one report.
    largest_reservation: int
    too_long: tuple[str, ...]


def calculate_costs(
    model_id: str, reports: list[TestReport], counts: dict[str, int], done: set[str]
) -> Costs:
    """The cost of the reports that were not in the first batch."""
    number = 0
    total = 0
    largest = 0
    too_long = []
    for report in reports:
        accession = report.filing.accession
        if report.problem is not None:
            continue
        if counts[accession] > LONGEST_INPUT:
            too_long.append(f"{report.company.name}, {accession}: {counts[accession]} tokens")
        if accession in done:
            continue
        number += 1
        total += call_cost(model_id, counts[accession], 0, batch=True)
        request = make_request(model_id, report.text)
        largest = max(largest, highest_cost(request, batch=True))
    output = number * call_cost(model_id, 0, MAX_OUTPUT_TOKENS, batch=True)
    return Costs(number, total, output, largest, tuple(too_long))


def find_unavailable(
    reports: list[TestReport],
    spy: PriceHistory,
    histories: dict[int, PriceHistory | None],
    days: list[TradingDay],
) -> tuple[list[str], list[str]]:
    """The reports without a text or prices, and those whose stock stopped trading.

    Only names, dates and reasons. Prices and returns stay inside the checks.
    """
    missing = []
    stopped = []
    for report in reports:
        window = find_window(report.filing.accepted_at, days)
        name = f"{report.company.name}, entry {window.days[0]}"
        last_day, reason = find_missing(histories[report.company.cik], spy, window)
        if report.problem is not None:
            reason = report.problem
        if reason is not None:
            missing.append(f"{name}: {reason}")
        elif last_day != window.days[-1]:
            stopped.append(f"{name}: stopped trading, last price {last_day}")
    return missing, stopped


def slow_fetch(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
    time.sleep(SECONDS_BETWEEN_PRICES)
    return fetch_yahoo(address, parameters)


def show(title: str, lines: list[str]) -> None:
    print(f"\n{title}: {len(lines)}")
    for line in lines:
        print(f"  {line}")


def run(
    client: SecClient,
    counter: Counter,
    model_id: str,
    companies: list[Company],
    reports: list[TestReport],
    aside: list[str],
    days: list[TradingDay],
    folder: Path,
    done: set[str],
    fetch: Fetch = slow_fetch,
    wait: Callable[[float], None] = time.sleep,
) -> bool:
    """All checks after the reports were opened. Returns whether enough is available."""
    save_report_list(reports, folder / "reports.json")
    print(f"Counted reports: {len(reports)}. Filings set aside: {len(aside)}")
    counts = count_all_tokens(counter, model_id, reports, folder / "tokens.jsonl", wait)
    costs = calculate_costs(model_id, reports, counts, done)
    print(f"Reports left to score: {costs.to_send}")
    print(f"Exact input cost ${costs.input / DOLLAR:.4f}, highest output cost "
          f"${costs.highest_output / DOLLAR:.4f}, together "
          f"${(costs.input + costs.highest_output) / DOLLAR:.4f}")
    print(f"Most set aside for one report: ${costs.largest_reservation / DOLLAR:.4f}")
    show("Too long for the model", list(costs.too_long))

    spy, histories, notes = load_prices(
        client, reports, days, folder / "prices", allow_locked_prices=True, fetch=fetch
    )
    missing, stopped = find_unavailable(reports, spy, histories, days)
    print("\nSPY: available for every report")
    show("Missing", missing)
    show("Available, but the stock stopped trading during the 5 days", stopped)
    show("Notes about tickers", notes)
    share = len(missing) / len(reports)
    is_below = share <= MOST_MISSING
    print(f"\nMISSING: {len(missing)} of {len(reports)} = {share:.2%}. The limit is "
          f"{MOST_MISSING:.0%}: {'BELOW' if is_below else 'ABOVE'}")
    show("Companies with fewer counted reports than usual", count_per_company(companies, reports))

    usable = len(reports) - len(missing)
    print(f"\nSmallest detectable correlation with {usable} reports: "
          f"{smallest_detectable_correlation(usable):.3f} if independent, "
          f"{smallest_detectable_correlation(usable, 0.5):.3f} if shared dates halve it")
    return is_below


def main() -> None:
    if APPROVED_MODEL is None:
        raise LockedDataError("No model is approved")
    before = (FOLDER / "costs.jsonl").read_bytes()
    client = SecClient()
    days = timing.load_trading_days(CALENDAR_START, LISTED_AT.date())
    companies = load_companies(TEST_LISTS[APPROVED_MODEL])
    reports, aside = load_reports(client, APPROVED_MODEL, companies, days)
    first_batch = TEST_FOLDER / "first_batch_tokens.json"
    done = set(json.loads(first_batch.read_text(encoding="utf-8")))
    run(client, TokenCounter(), APPROVED_MODEL, companies, reports, aside, days,
        REPORT_LIST.parent, done)
    unchanged = (FOLDER / "costs.jsonl").read_bytes() == before
    print(f"\nPaid calls in this step: {'none' if unchanged else 'THE COST LIST HAS CHANGED'}")


if __name__ == "__main__":
    main()
