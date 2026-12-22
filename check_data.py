"""Validate the development snapshot and print a report.

Exit code 0 means usable, 1 means the data must not be used.
"""

import csv
import sys
from pathlib import Path

from vega.config import ConfigError, load_config
from vega.data import DataError, load_snapshot
from vega.validation import (
    Move,
    ValidationError,
    find_price_moves,
    find_rate_moves,
    nyse_sessions,
    open_quality_by_year,
    stop_if_unusable,
    validate_snapshot,
)

PROJECT = Path(__file__).parent


def print_moves(title: str, moves: list[Move]) -> None:
    print(f"\n{title}: {len(moves)}")
    for move in moves:
        print(f"  {move.day}  {move.measure:<24}{move.size:+8.2%}")


def save_moves(path: Path, moves: list[Move]) -> None:
    path.parent.mkdir(exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["date", "measure", "size"])
        for move in moves:
            writer.writerow([move.day, move.measure, f"{move.size:.6f}"])


def main() -> int:
    try:
        config = load_config(PROJECT / "config.toml")
        snapshot = load_snapshot(PROJECT / "data" / config.snapshot)
    except (ConfigError, DataError) as error:
        print(f"STOPPED: {error}")
        return 1

    prices = snapshot.prices
    rates = snapshot.rates
    sessions = nyse_sessions(snapshot.first_date, snapshot.last_date)
    print(f"Snapshot: {config.snapshot}")
    print(f"SPY: {len(prices)} rows, NYSE days expected: {len(sessions)}")
    print(f"  {prices['date'].min().date()} to {prices['date'].max().date()}")
    print(f"SPY dividends: {len(snapshot.dividends)}")
    print(f"USD/SEK: {len(rates)} rows")
    print(f"  {rates['date'].min().date()} to {rates['date'].max().date()}")

    problems = validate_snapshot(snapshot, config.stop_move, config.max_fx_age_days)
    print(f"\nProblems: {len(problems)}")
    for problem in problems:
        level = "STOP  " if problem.stops_run else "REPORT"
        print(f"  {level} {problem.day}  {problem.check}: {problem.detail}")

    price_moves = find_price_moves(prices, config.review_move)
    print_moves(f"SPY moves above {config.review_move:.0%}, for review", price_moves)
    save_moves(PROJECT / "output" / "spy_moves_to_review.csv", price_moves)
    rate_moves = find_rate_moves(rates, config.review_move)
    print_moves(f"USD/SEK moves above {config.review_move:.0%}, for review", rate_moves)

    print("\nOpening prices per year")
    print("        open = previous close   open = high   median overnight")
    print("year  days   count   share         or low         move")
    for row in open_quality_by_year(prices).to_dict("records"):
        print(
            f"{row['year']}  {row['days']:>4}{row['open_is_previous_close']:>8}"
            f"{row['open_is_previous_close_share']:>8.1%}"
            f"{row['open_is_high_or_low_share']:>15.1%}"
            f"{row['median_overnight_move']:>13.3%}"
        )

    try:
        stop_if_unusable(problems)
    except ValidationError as error:
        print(f"\nSTOPPED: {error}")
        return 1
    print("\nNo problem stops the run.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
