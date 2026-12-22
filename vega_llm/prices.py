"""Fetch daily prices for one company, only as far as the lock allows.

Yahoo is a free but unofficial source. It drops companies that were bought or delisted,
so those must be listed as missing. See docs/llm/real_test.md.
"""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

from vega_llm.locks import NEW_YORK, check_may_fetch_prices
from vega_llm.returns import DayPrice, PriceHistory
from vega_llm.sec_client import SecClient

YAHOO_ADDRESS = "https://query1.finance.yahoo.com/v8/finance/chart/"
# (status, answer) for an address and its parameters.
Fetch = Callable[[str, dict[str, str]], tuple[int, bytes]]


class PriceError(Exception):
    """The source couldn't be reached, or its answer can't be trusted."""


class PriceDataError(PriceError):
    """The source answered, but the answer can't be used."""


@dataclass(frozen=True)
class Listing:
    """What SEC says today about a company number."""

    name: str
    ticker: str | None


def find_ticker(client: SecClient, cik: int, old_ticker: str) -> Listing:
    """The company's ticker today, from SEC, so that a reused ticker can't mislead.

    A company that no longer trades has none.
    """
    page = client.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    data = json.loads(page)
    tickers = []
    for ticker in data["tickers"]:
        tickers.append(ticker.replace(".", "-"))
    old = old_ticker.replace(".", "-")
    if len(tickers) == 0:
        return Listing(data["name"], None)
    return Listing(data["name"], old if old in tickers else tickers[0])


def fetch_yahoo(address: str, parameters: dict[str, str]) -> tuple[int, bytes]:
    try:
        response = requests.get(
            address, params=parameters, headers={"User-Agent": "Mozilla/5.0"}, timeout=60
        )
    except requests.RequestException as error:
        raise PriceError(f"No answer from Yahoo ({type(error).__name__})") from None
    return response.status_code, response.content


def new_york_day(timestamp: int) -> date:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).astimezone(NEW_YORK).date()


def as_number(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return float(value)


def parse_history(content: bytes, ticker: str, first: date, last: date) -> PriceHistory:
    """Read Yahoo's answer. Holes stay empty and are never filled in."""
    try:
        result = json.loads(content)["chart"]["result"][0]
        symbol = result["meta"]["symbol"]
        currency = result["meta"]["currency"]
        stamps = result.get("timestamp", [])
        quote = result["indicators"]["quote"][0]
        adjusted = result["indicators"]["adjclose"][0].get("adjclose", [])
        if symbol != ticker or currency != "USD":
            raise PriceDataError(f"Expected {ticker} in USD, got {symbol} in {currency}")
        prices: dict[date, DayPrice] = {}
        for index in range(len(stamps)):
            day = new_york_day(stamps[index])
            if day in prices:
                raise PriceDataError(f"{ticker} has {day} twice")
            prices[day] = DayPrice(
                day,
                as_number(quote["open"][index]),
                as_number(quote["high"][index]),
                as_number(quote["low"][index]),
                as_number(quote["close"][index]),
                as_number(adjusted[index]),
            )
        dividends: dict[date, float] = {}
        for event in result.get("events", {}).get("dividends", {}).values():
            day = new_york_day(event["date"])
            dividends[day] = dividends.get(day, 0.0) + float(event["amount"])
        splits: dict[date, str] = {}
        for event in result.get("events", {}).get("splits", {}).values():
            splits[new_york_day(event["date"])] = event["splitRatio"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise PriceDataError(f"Unexpected answer for {ticker} ({type(error).__name__})") from None
    for day in list(prices) + list(dividends) + list(splits):
        if not first <= day <= last:
            raise PriceDataError(f"{ticker} has data for {day}, outside the requested days")
    return PriceHistory(ticker, prices, dividends, splits)


def load_history(
    ticker: str,
    first: date,
    last: date,
    folder: Path,
    allow_locked_prices: bool = False,
    fetch: Fetch = fetch_yahoo,
) -> PriceHistory | None:
    """Daily prices between two days, from disk if fetched before. None if unknown."""
    check_may_fetch_prices(last, allow_locked_prices)
    path = folder / f"{ticker}_{first}_{last}.json"
    # An empty file remembers that the source didn't know the ticker.
    unknown = path.with_suffix(".unknown")
    if unknown.exists():
        return None
    if not path.exists():
        start = datetime(first.year, first.month, first.day, tzinfo=timezone.utc)
        after = last + timedelta(days=1)
        end = datetime(after.year, after.month, after.day, tzinfo=timezone.utc)
        parameters = {
            "period1": str(int(start.timestamp())),
            "period2": str(int(end.timestamp())),
            "interval": "1d",
            "events": "div,splits",
        }
        status, content = fetch(YAHOO_ADDRESS + ticker, parameters)
        if status == 404:
            folder.mkdir(parents=True, exist_ok=True)
            unknown.touch()
            return None
        if status != 200:
            raise PriceError(f"Yahoo answered {status} for {ticker}")
        # Checked before it is saved, so that nothing unusable is kept.
        parse_history(content, ticker, first, last)
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return parse_history(path.read_bytes(), ticker, first, last)
