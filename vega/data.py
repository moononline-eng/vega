"""Download, store and load price data, and enforce the 2022 lock.

One download is one snapshot: a folder with CSV files and a manifest.
A snapshot is never overwritten and never joined with another one.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

# Data from this date onward is the locked test set. This is a constant in
# the code on purpose: editing config.toml cannot unlock it.
LOCKED_FROM = date(2022, 1, 1)

YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/SPY"
RIKSBANK_URL = "https://api.riksbank.se/swea/v1/Observations/SEKUSDPMI"

PRICES_FILE = "spy.csv"
DIVIDENDS_FILE = "spy_dividends.csv"
RATES_FILE = "usdsek.csv"
MANIFEST_FILE = "manifest.json"
DATA_FILES = [PRICES_FILE, DIVIDENDS_FILE, RATES_FILE]


class DataError(Exception):
    """Data could not be downloaded, saved or loaded safely."""


class LockedDataError(DataError):
    """Something tried to use the locked test set without the flag."""


@dataclass(frozen=True)
class Snapshot:
    """One download. Prices also have a calculated adj_open column."""

    prices: pd.DataFrame
    dividends: pd.DataFrame
    rates: pd.DataFrame
    first_date: date
    last_date: date


def check_lock(last_date: date, allow_locked_test: bool) -> None:
    """Stop if last_date is in the locked test set and the flag is not set."""
    if last_date >= LOCKED_FROM and not allow_locked_test:
        raise LockedDataError(
            f"{last_date} is in the locked test set (from {LOCKED_FROM}). "
            "It may only be used with the explicit locked-test flag."
        )


def fetch_json(url: str, parameters: dict[str, str]) -> dict | list:
    """Download one JSON document, or stop with an error."""
    try:
        response = requests.get(
            url,
            params=parameters,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=60,
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        raise DataError(f"Download failed: {url}: {error}") from error


def parse_yahoo(payload: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Turn Yahoo's answer into a price table and a dividend table.

    Values Yahoo leaves out stay empty. They are reported by the validation,
    never filled in.
    """
    try:
        result = payload["chart"]["result"][0]
        symbol = result["meta"]["symbol"]
        currency = result["meta"]["currency"]
        timestamps = result["timestamp"]
        quote = result["indicators"]["quote"][0]
        adjusted = result["indicators"]["adjclose"][0]["adjclose"]
        columns = {
            "open": quote["open"],
            "high": quote["high"],
            "low": quote["low"],
            "close": quote["close"],
            "adj_close": adjusted,
            "volume": quote["volume"],
        }
    except (KeyError, IndexError, TypeError) as error:
        raise DataError(f"Yahoo's answer has an unexpected format: {error!r}") from error

    if symbol != "SPY" or currency != "USD":
        raise DataError(f"Expected SPY in USD, got {symbol} in {currency}")

    dates = []
    for timestamp in timestamps:
        dates.append(_new_york_date(timestamp))
    prices = pd.DataFrame({"date": pd.to_datetime(dates)})
    for name, values in columns.items():
        if len(values) != len(dates):
            raise DataError(f"Yahoo's {name} column has the wrong length")
        prices[name] = pd.Series(values, dtype="float64")

    dividend_rows = []
    for event in result.get("events", {}).get("dividends", {}).values():
        dividend_rows.append((_new_york_date(event["date"]), event["amount"]))
    dividend_rows.sort()
    dividend_dates = []
    amounts = []
    for dividend_date, amount in dividend_rows:
        dividend_dates.append(dividend_date)
        amounts.append(amount)
    dividends = pd.DataFrame(
        {
            "date": pd.to_datetime(dividend_dates),
            "amount": pd.Series(amounts, dtype="float64"),
        }
    )
    return prices, dividends


def parse_riksbank(payload: list) -> pd.DataFrame:
    """Turn the Riksbank's answer into a table: SEK per one USD, per day."""
    dates = []
    values = []
    try:
        for row in payload:
            dates.append(date.fromisoformat(row["date"]))
            values.append(row["value"])
    except (KeyError, TypeError, ValueError) as error:
        raise DataError(
            f"The Riksbank's answer has an unexpected format: {error!r}"
        ) from error
    return pd.DataFrame(
        {
            "date": pd.to_datetime(dates),
            "sek_per_usd": pd.Series(values, dtype="float64"),
        }
    )


def download_snapshot(
    folder: Path, first_date: date, last_date: date, allow_locked_test: bool = False
) -> None:
    """Download everything once and save it as a new snapshot folder."""
    # Check before contacting anyone, so locked prices are never fetched.
    check_lock(last_date, allow_locked_test)
    if folder.exists():
        raise DataError(f"Snapshot already exists and is never overwritten: {folder}")

    start = datetime(first_date.year, first_date.month, first_date.day, tzinfo=timezone.utc)
    day_after_last = last_date + timedelta(days=1)
    end = datetime(
        day_after_last.year, day_after_last.month, day_after_last.day, tzinfo=timezone.utc
    )
    yahoo_payload = fetch_json(
        YAHOO_URL,
        {
            "period1": str(int(start.timestamp())),
            "period2": str(int(end.timestamp())),
            "interval": "1d",
            "events": "div",
        },
    )
    riksbank_payload = fetch_json(f"{RIKSBANK_URL}/{first_date}/{last_date}", {})

    prices, dividends = parse_yahoo(yahoo_payload)
    rates = parse_riksbank(riksbank_payload)
    tables = {PRICES_FILE: prices, DIVIDENDS_FILE: dividends, RATES_FILE: rates}
    for name, table in tables.items():
        _check_table_dates(name, table, last_date, allow_locked_test)

    folder.mkdir(parents=True)
    hashes = {}
    for name, table in tables.items():
        path = folder / name
        table.to_csv(path, index=False, date_format="%Y-%m-%d", lineterminator="\n")
        hashes[name] = file_hash(path)
    manifest = {
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_date": first_date.isoformat(),
        "last_date": last_date.isoformat(),
        "sources": {
            PRICES_FILE: YAHOO_URL,
            DIVIDENDS_FILE: YAHOO_URL,
            RATES_FILE: RIKSBANK_URL,
        },
        "sha256": hashes,
    }
    # Written last: a snapshot without a manifest is incomplete.
    (folder / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def load_snapshot(folder: Path, allow_locked_test: bool = False) -> Snapshot:
    """Load a snapshot. Stop if it was changed or contains locked data."""
    manifest = read_manifest(folder)
    first_date = date.fromisoformat(manifest["first_date"])
    last_date = date.fromisoformat(manifest["last_date"])
    check_lock(last_date, allow_locked_test)

    tables = {}
    for name in DATA_FILES:
        path = folder / name
        if not path.exists():
            raise DataError(f"Snapshot file is missing: {path}")
        if file_hash(path) != manifest["sha256"][name]:
            raise DataError(f"Snapshot file was changed after the download: {path}")
        table = pd.read_csv(path)
        table["date"] = pd.to_datetime(table["date"], format="%Y-%m-%d")
        # The manifest could be wrong, so check the actual dates too.
        _check_table_dates(name, table, last_date, allow_locked_test)
        tables[name] = table

    prices = tables[PRICES_FILE]
    # Yahoo adjusts only the close for dividends. The same factor puts the
    # open on the same scale.
    prices["adj_open"] = prices["open"] * prices["adj_close"] / prices["close"]
    return Snapshot(
        prices=prices,
        dividends=tables[DIVIDENDS_FILE],
        rates=tables[RATES_FILE],
        first_date=first_date,
        last_date=last_date,
    )


def read_manifest(folder: Path) -> dict:
    path = folder / MANIFEST_FILE
    if not path.exists():
        raise DataError(f"No complete snapshot found in {folder}")
    return json.loads(path.read_text(encoding="utf-8"))


def file_hash(path: Path) -> str:
    """A fingerprint of the file: any change gives a different value."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _new_york_date(timestamp: int) -> date:
    return datetime.fromtimestamp(timestamp, tz=ZoneInfo("America/New_York")).date()


def _check_table_dates(
    name: str, table: pd.DataFrame, last_date: date, allow_locked_test: bool
) -> None:
    """Stop if a table contains locked dates, or dates nobody asked for."""
    if len(table) == 0:
        return
    newest = table["date"].max().date()
    check_lock(newest, allow_locked_test)
    if newest > last_date:
        raise DataError(f"{name} contains {newest}, after the last date {last_date}")
