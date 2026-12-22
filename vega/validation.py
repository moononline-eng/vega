"""Check downloaded data. Nothing here changes or repairs a value."""

import math
from dataclasses import dataclass
from datetime import date

import pandas as pd
import pandas_market_calendars

from vega.data import Snapshot

CLOSE_TO_CLOSE = "close to close"
CLOSE_TO_OPEN = "previous close to open"
OPEN_TO_CLOSE = "open to close"
RATE_TO_RATE = "rate to rate"
OPEN_IS_PREVIOUS_CLOSE = "open equals previous close"

# How far Yahoo's dividend adjustment may be from our own calculation.
# 0.0001 is 0.01%.
ADJUSTMENT_TOLERANCE = 0.0001


class ValidationError(Exception):
    """The data has a problem that must stop the run."""


@dataclass(frozen=True)
class Problem:
    day: date
    check: str
    detail: str
    stops_run: bool


@dataclass(frozen=True)
class Move:
    day: date
    measure: str
    size: float


def nyse_sessions(first_date: date, last_date: date) -> list[date]:
    """All days the New York Stock Exchange was open."""
    calendar = pandas_market_calendars.get_calendar("NYSE")
    sessions = []
    for day in calendar.valid_days(first_date.isoformat(), last_date.isoformat()):
        sessions.append(day.date())
    return sessions


def validate_snapshot(
    snapshot: Snapshot, stop_move: float, max_fx_age_days: int
) -> list[Problem]:
    """Run every check and return all problems found."""
    sessions = nyse_sessions(snapshot.first_date, snapshot.last_date)
    problems = []
    problems.extend(check_dates("SPY", _days(snapshot.prices)))
    problems.extend(check_sessions(_days(snapshot.prices), sessions))
    problems.extend(check_price_values(snapshot.prices))
    problems.extend(check_open_close_in_range(snapshot.prices))
    problems.extend(check_adjustment(snapshot.prices, snapshot.dividends))
    problems.extend(check_dates("USD/SEK", _days(snapshot.rates)))
    problems.extend(check_rate_values(snapshot.rates))
    problems.extend(check_rate_age(_days(snapshot.rates), sessions, max_fx_age_days))

    extreme_moves = find_price_moves(snapshot.prices, stop_move)
    extreme_moves.extend(find_rate_moves(snapshot.rates, stop_move))
    for move in extreme_moves:
        detail = f"{move.measure}: {move.size:+.2%}"
        problems.append(Problem(move.day, "extreme move", detail, True))
    return problems


def stop_if_unusable(problems: list[Problem]) -> None:
    """Raise an error if any problem is serious enough to stop the run."""
    count = 0
    first = None
    for problem in problems:
        if problem.stops_run:
            count += 1
            if first is None:
                first = problem
    if first is not None:
        raise ValidationError(
            f"{count} problem(s) stop the run. First: "
            f"{first.day} {first.check}: {first.detail}"
        )


def check_dates(name: str, days: list[date]) -> list[Problem]:
    """Find duplicate dates and dates in the wrong order."""
    problems = []
    seen = set()
    for i in range(len(days)):
        if days[i] in seen:
            problems.append(Problem(days[i], "duplicate day", name, True))
        elif i > 0 and days[i] < days[i - 1]:
            problems.append(Problem(days[i], "wrong order", name, True))
        seen.add(days[i])
    return problems


def check_sessions(days: list[date], sessions: list[date]) -> list[Problem]:
    """Compare the price dates with the days NYSE was open."""
    problems = []
    day_set = set(days)
    session_set = set(sessions)
    for session in sessions:
        if session not in day_set:
            problems.append(Problem(session, "missing day", "SPY has no row", True))
    for day in days:
        if day not in session_set:
            problems.append(Problem(day, "unexpected day", "NYSE was closed", True))
    return problems


def check_price_values(prices: pd.DataFrame) -> list[Problem]:
    """Find missing, zero, negative or infinite values."""
    problems = []
    days = _days(prices)
    for column in ["open", "high", "low", "close", "adj_close"]:
        values = prices[column].tolist()
        for i in range(len(values)):
            if not _is_valid_price(values[i]):
                detail = f"{column} is {values[i]}"
                # High and low are only used to check the data, not to trade.
                stops_run = column in ["open", "close", "adj_close"]
                problems.append(Problem(days[i], "bad price", detail, stops_run))

    volumes = prices["volume"].tolist()
    for i in range(len(volumes)):
        if not _is_valid_price(volumes[i]):
            detail = f"volume is {volumes[i]}"
            problems.append(Problem(days[i], "bad volume", detail, False))
    return problems


def check_open_close_in_range(prices: pd.DataFrame) -> list[Problem]:
    """Report days where open or close is outside that day's low and high.

    The raw prices are compared exactly, with no tolerance.
    """
    problems = []
    days = _days(prices)
    lows = prices["low"].tolist()
    highs = prices["high"].tolist()
    for column in ["open", "close"]:
        values = prices[column].tolist()
        for i in range(len(values)):
            # A missing value makes both comparisons False. It is already
            # reported by check_price_values.
            if values[i] < lows[i] or values[i] > highs[i]:
                detail = f"{column} {values[i]:.4f}, low {lows[i]:.4f}, high {highs[i]:.4f}"
                problems.append(Problem(days[i], "outside low-high", detail, False))
    return problems


def check_adjustment(prices: pd.DataFrame, dividends: pd.DataFrame) -> list[Problem]:
    """Check Yahoo's adjusted close against the dividends it reports.

    The factor adj_close / close should only change on a dividend day, and
    then grow by 1 / (1 - dividend / previous close).
    """
    problems = []
    amounts: dict[date, float] = {}
    dividend_days = _days(dividends)
    dividend_values = dividends["amount"].tolist()
    for i in range(len(dividend_days)):
        day = dividend_days[i]
        amounts[day] = amounts.get(day, 0.0) + dividend_values[i]

    days = _days(prices)
    for day in amounts:
        if day not in days:
            problems.append(Problem(day, "dividend", "no price on this day", False))

    closes = prices["close"].tolist()
    adjusted = prices["adj_close"].tolist()
    for i in range(1, len(days)):
        values = [closes[i - 1], closes[i], adjusted[i - 1], adjusted[i]]
        if not _all_valid(values):
            continue
        actual = (adjusted[i] / closes[i]) / (adjusted[i - 1] / closes[i - 1])
        dividend = amounts.get(days[i], 0.0)
        expected = 1.0 / (1.0 - dividend / closes[i - 1])
        if abs(actual / expected - 1.0) > ADJUSTMENT_TOLERANCE:
            detail = (
                f"factor changed by {actual:.6f}, expected {expected:.6f} "
                f"(dividend {dividend})"
            )
            problems.append(Problem(days[i], "adjustment", detail, False))
    return problems


def check_rate_values(rates: pd.DataFrame) -> list[Problem]:
    problems = []
    days = _days(rates)
    values = rates["sek_per_usd"].tolist()
    for i in range(len(values)):
        if not _is_valid_price(values[i]):
            problems.append(Problem(days[i], "bad rate", f"rate is {values[i]}", True))
    return problems


def check_rate_age(
    rate_days: list[date], sessions: list[date], max_age_days: int
) -> list[Problem]:
    """Check that every NYSE day has a recent enough USD/SEK rate."""
    problems = []
    ordered_days = sorted(rate_days)
    position = 0
    latest = None
    for session in sessions:
        # Move forward to the newest rate on or before this session.
        while position < len(ordered_days) and ordered_days[position] <= session:
            latest = ordered_days[position]
            position += 1
        if latest is None:
            problems.append(Problem(session, "old rate", "no earlier rate", True))
        elif (session - latest).days > max_age_days:
            detail = f"newest rate is from {latest}"
            problems.append(Problem(session, "old rate", detail, True))
    return problems


def find_price_moves(prices: pd.DataFrame, limit: float) -> list[Move]:
    """Find moves larger than the limit, up or down, in three measures.

    Adjusted prices are used, because the backtest will use them.
    """
    moves = []
    days = _days(prices)
    opens = prices["adj_open"].tolist()
    closes = prices["adj_close"].tolist()
    for i in range(len(days)):
        if i > 0:
            _add_move(moves, days[i], CLOSE_TO_CLOSE, closes[i - 1], closes[i], limit)
            _add_move(moves, days[i], CLOSE_TO_OPEN, closes[i - 1], opens[i], limit)
        _add_move(moves, days[i], OPEN_TO_CLOSE, opens[i], closes[i], limit)
    return moves


def find_rate_moves(rates: pd.DataFrame, limit: float) -> list[Move]:
    """Find USD/SEK moves larger than the limit, up or down."""
    moves = []
    days = _days(rates)
    values = rates["sek_per_usd"].tolist()
    for i in range(1, len(days)):
        _add_move(moves, days[i], RATE_TO_RATE, values[i - 1], values[i], limit)
    return moves


def find_doubtful_days(prices: pd.DataFrame, move_limit: float) -> dict[date, list[str]]:
    """Find days whose prices look doubtful, with the reasons for each day.

    A day is doubtful if its raw open equals the previous raw close, or if it is
    on the list of moves larger than move_limit.
    """
    doubtful: dict[date, list[str]] = {}
    days = _days(prices)
    opens = prices["open"].tolist()
    closes = prices["close"].tolist()
    for i in range(1, len(days)):
        if opens[i] == closes[i - 1]:
            doubtful[days[i]] = [OPEN_IS_PREVIOUS_CLOSE]
    for move in find_price_moves(prices, move_limit):
        if move.day not in doubtful:
            doubtful[move.day] = []
        doubtful[move.day].append(f"large move, {move.measure}: {move.size:+.2%}")
    return doubtful


def open_quality_by_year(prices: pd.DataFrame) -> pd.DataFrame:
    """Per year, count signs that the open is not a real opening price.

    Raw prices are compared exactly. The very first day is left out because
    it has no previous close.
    """
    days = _days(prices)
    opens = prices["open"].tolist()
    highs = prices["high"].tolist()
    lows = prices["low"].tolist()
    closes = prices["close"].tolist()

    counts: dict[int, dict[str, int]] = {}
    gaps: dict[int, list[float]] = {}
    for i in range(1, len(days)):
        year = days[i].year
        if year not in counts:
            counts[year] = {"days": 0, "same": 0, "extreme": 0}
            gaps[year] = []
        if not _all_valid([opens[i], closes[i - 1]]):
            continue
        counts[year]["days"] += 1
        if opens[i] == closes[i - 1]:
            counts[year]["same"] += 1
        if opens[i] == highs[i] or opens[i] == lows[i]:
            counts[year]["extreme"] += 1
        gaps[year].append(abs(opens[i] / closes[i - 1] - 1.0))

    rows = []
    for year in counts:
        day_count = counts[year]["days"]
        if day_count == 0:
            continue
        rows.append(
            {
                "year": year,
                "days": day_count,
                "open_is_previous_close": counts[year]["same"],
                "open_is_previous_close_share": counts[year]["same"] / day_count,
                "open_is_high_or_low_share": counts[year]["extreme"] / day_count,
                "median_overnight_move": float(pd.Series(gaps[year]).median()),
            }
        )
    return pd.DataFrame(rows)


def _add_move(
    moves: list[Move], day: date, measure: str, before: float, after: float, limit: float
) -> None:
    if not _all_valid([before, after]):
        return
    size = after / before - 1.0
    if abs(size) > limit:
        moves.append(Move(day, measure, size))


def _is_valid_price(value: float) -> bool:
    return math.isfinite(value) and value > 0


def _all_valid(values: list[float]) -> bool:
    for value in values:
        if not _is_valid_price(value):
            return False
    return True


def _days(table: pd.DataFrame) -> list[date]:
    days = []
    for value in table["date"]:
        days.append(value.date())
    return days
