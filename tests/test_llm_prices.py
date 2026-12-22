"""Fetching prices, with a fake SEC and a fake Yahoo."""

import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from vega_llm.locks import LockedDataError, check_may_fetch_prices
from vega_llm.prices import Listing, PriceError, find_ticker, load_history, parse_history

FIRST = date(2025, 2, 3)
LAST = date(2025, 2, 10)


def stamp(day: date) -> int:
    """The opening time in New York, in winter."""
    return int(datetime(day.year, day.month, day.day, 14, 30, tzinfo=timezone.utc).timestamp())


def yahoo(ticker: str, rows: dict[date, tuple], currency: str = "USD", events=None) -> bytes:
    columns: dict[str, list] = {"open": [], "high": [], "low": [], "close": []}
    adjusted = []
    stamps = []
    for day in rows:
        stamps.append(stamp(day))
        for name, value in zip(columns, rows[day]):
            columns[name].append(value)
        adjusted.append(rows[day][4])
    result = {
        "meta": {"symbol": ticker, "currency": currency}, "timestamp": stamps,
        "indicators": {"quote": [columns], "adjclose": [{"adjclose": adjusted}]},
    }
    if events is not None:
        result["events"] = events
    return json.dumps({"chart": {"result": [result], "error": None}}).encode()


ROWS = {FIRST: (10, 12, 9, 11, 10.5), date(2025, 2, 4): (11, 12, 10, None, None)}


def test_an_answer_is_read_and_holes_stay_empty() -> None:
    events = {
        "dividends": {"1": {"date": stamp(LAST), "amount": 0.5}},
        "splits": {"1": {"date": stamp(LAST), "splitRatio": "2:1"}},
    }
    found = parse_history(yahoo("AAA", ROWS, events=events), "AAA", FIRST, LAST)
    first = found.prices[FIRST]
    assert (first.open, first.high, first.low, first.close, first.adj_close) == (10, 12, 9, 11, 10.5)
    assert found.prices[date(2025, 2, 4)].close is None
    assert found.dividends == {LAST: 0.5}
    assert found.splits == {LAST: "2:1"}


@pytest.mark.parametrize(
    "content",
    [
        yahoo("BBB", ROWS),
        yahoo("AAA", ROWS, currency="EUR"),
        yahoo("AAA", {date(2025, 2, 11): (1, 1, 1, 1, 1)}),
        b"<html>",
        b'{"chart": {"result": null}}',
    ],
)
def test_strange_answers_are_refused(content: bytes) -> None:
    with pytest.raises(PriceError):
        parse_history(content, "AAA", FIRST, LAST)


def test_prices_are_fetched_once(tmp_path: Path) -> None:
    asked = []

    def fetch(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        asked.append((address, parameters))
        return 200, yahoo("AAA", ROWS)

    first = load_history("AAA", FIRST, LAST, tmp_path, fetch=fetch)
    assert load_history("AAA", FIRST, LAST, tmp_path, fetch=fetch) == first
    assert len(asked) == 1
    assert asked[0][0].endswith("/AAA")
    # Up to midnight after the last day.
    assert asked[0][1]["period2"] == str(
        int(datetime(2025, 2, 11, tzinfo=timezone.utc).timestamp())
    )


def test_unknown_tickers_and_errors_are_different_things(tmp_path: Path) -> None:
    def unknown(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        return 404, b""

    def broken(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        return 429, b""

    assert load_history("AAA", FIRST, LAST, tmp_path, fetch=unknown) is None
    # An unknown ticker is remembered, so nobody is asked again.
    assert load_history("AAA", FIRST, LAST, tmp_path, fetch=broken) is None
    with pytest.raises(PriceError, match="429"):
        load_history("BBB", FIRST, LAST, tmp_path, fetch=broken)


def test_locked_prices_are_refused_before_anyone_is_asked(tmp_path: Path) -> None:
    def never(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
        raise AssertionError("it asked")

    with pytest.raises(LockedDataError):
        load_history("AAA", FIRST, date(2025, 8, 1), tmp_path, fetch=never)
    check_may_fetch_prices(date(2025, 7, 31))
    check_may_fetch_prices(date(2026, 8, 1), allow_locked_prices=True)


class FakeSec:
    def __init__(self, tickers: list[str]) -> None:
        self.tickers = tickers

    def get(self, url: str) -> bytes:
        assert url == "https://data.sec.gov/submissions/CIK0000000007.json"
        return json.dumps({"name": "NEW NAME INC", "tickers": self.tickers}).encode()


@pytest.mark.parametrize(
    "today, old, expected",
    [
        (["AAA"], "AAA", "AAA"),
        (["BRK-A", "BRK-B"], "BRK.B", "BRK-B"),  # the same share class as before
        (["NEW", "NEW-P"], "OLD", "NEW"),  # a new ticker, found by company number
        ([], "OLD", None),  # no longer traded
    ],
)
def test_the_ticker_is_found_by_company_number(today, old, expected) -> None:
    assert find_ticker(FakeSec(today), 7, old) == Listing("NEW NAME INC", expected)
