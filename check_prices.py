"""Trial of prices and dates on the 20 pilot reports, all from before the cutoffs.

Run from the project folder:
    .\\.venv\\Scripts\\python check_prices.py

It never loads a score and calculates no correlation. Returns are shown for only 3
reports, picked with a fixed seed, so that they can be checked by hand.
"""

import csv
import random
from datetime import date, datetime

from prepare_llm_reports import FOLDER, PILOT_LIST, load_companies
from vega_llm import timing
from vega_llm.filings import Filing
from vega_llm.locks import NEW_YORK, check_may_open
from vega_llm.real_test import TestReport, load_prices
from vega_llm.returns import calculate, find_window
from vega_llm.sec_client import SecClient

SEED = 20261224
SHOWN = 3


def load_pilot_filings() -> list[TestReport]:
    members = {}
    for company in load_companies(PILOT_LIST):
        members[company.cik] = company
    reports = []
    with open(FOLDER / "reports" / "reports.csv", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row["group"] != "pilot":
                continue
            accepted_at = datetime.fromisoformat(row["accepted_at_utc"])
            check_may_open(accepted_at)
            company = members[int(row["cik"])]
            filing = Filing(company.cik, company.name, "8-K", row["accession"], accepted_at)
            reports.append(TestReport(company, filing, None, None))
    return reports


def main() -> None:
    reports = load_pilot_filings()
    days = timing.load_trading_days(date(2025, 1, 2), date(2025, 7, 31))
    spy, histories, notes = load_prices(SecClient(), reports, days, FOLDER / "pilot_prices")
    print(f"{len(reports)} reports, notes about tickers: {notes}")
    print("company | accepted (New York) | last close before | entry | exit | result")
    outcomes = []
    for report in reports:
        window = find_window(report.filing.accepted_at, days)
        outcome = calculate(histories[report.company.cik], spy, window)
        outcomes.append(outcome)
        local = report.filing.accepted_at.astimezone(NEW_YORK)
        result = outcome.missing or "ok"
        # The size of a large move is a return, so only the kind of note is shown.
        for note in outcome.notes:
            result += "; " + note.split(":")[0]
        print(f"{report.company.name} | {local:%a %Y-%m-%d %H:%M} | {window.close_before} | "
              f"{window.days[0]} | {window.days[-1]} | {result}")

    dividends = 0
    splits = 0
    usable = []
    for index in range(len(reports)):
        history = histories[reports[index].company.cik]
        if outcomes[index].missing is not None or history is None:
            continue
        usable.append(index)
        window = outcomes[index].window
        for day in history.dividends:
            dividends += window.close_before < day <= window.days[-1]
        for day in history.splits:
            splits += window.close_before < day <= window.days[-1]
    print(f"\nWith returns: {len(usable)} of {len(reports)}. Dividends inside the periods: "
          f"{dividends}, splits: {splits}")

    print(f"\n{SHOWN} reports to check by hand, seed {SEED}")
    for index in sorted(random.Random(SEED).sample(usable, SHOWN)):
        report = reports[index]
        outcome = outcomes[index]
        window = outcome.window
        history = histories[report.company.cik]
        print(f"\n{report.company.name} ({history.ticker}), accepted "
              f"{report.filing.accepted_at.astimezone(NEW_YORK):%Y-%m-%d %H:%M}")
        for name, prices in ((history.ticker, history), ("SPY", spy)):
            before = prices.prices[window.close_before]
            first = prices.prices[window.days[0]]
            last = prices.prices[window.days[-1]]
            paid = []
            for day in prices.dividends:
                if window.close_before < day <= window.days[-1]:
                    paid.append(f"{prices.dividends[day]} on {day}")
            print(f"  {name}: close {before.day} {before.close:.4f} | open {first.day} "
                  f"{first.open:.4f} | close {last.day} {last.close:.4f} | dividends: "
                  f"{', '.join(paid) or 'none'}")
        print(f"  first reaction minus SPY {outcome.first_reaction:+.3%}, "
              f"5 days minus SPY {outcome.above_spy:+.3%}")


if __name__ == "__main__":
    main()
