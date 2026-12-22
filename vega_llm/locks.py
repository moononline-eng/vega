"""The locks on test data.

A model may have seen what happened after an old report. The real test therefore
uses only reports published after the model's cutoffs, and the code refuses to
touch those reports, or to combine any score with returns, without an explicit flag.

Only the user decides when a flag is used. The dates are constants in the code, not
settings, so that nobody can unlock the data by editing a settings file.
"""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

# SEC publishes in New York time, and US trading days are New York days.
NEW_YORK = ZoneInfo("America/New_York")


class LockedDataError(Exception):
    """Locked data was requested without the flag that only the user may set."""


class UnknownModelError(Exception):
    """The model has no cutoff lock, so it must not be used."""


@dataclass(frozen=True)
class ModelLock:
    """The official cutoffs of one pinned model, as (year, month)."""

    model_id: str
    knowledge_cutoff: tuple[int, int]
    training_cutoff: tuple[int, int]

    def test_start(self) -> date:
        """The first day of the month after the later cutoff.

        The official cutoffs name only a month, so the whole month counts as known.
        """
        later = self.knowledge_cutoff
        if self.training_cutoff > later:
            later = self.training_cutoff
        year, month = later
        if month == 12:
            return date(year + 1, 1, 1)
        return date(year, month + 1, 1)


# Source, read 2026-12-22: https://platform.claude.com/docs/en/models/overview and
# the page of each model there.
MODEL_LOCKS = {
    "claude-haiku-4-5-20251001": ModelLock(
        model_id="claude-haiku-4-5-20251001",
        knowledge_cutoff=(2025, 2),
        training_cutoff=(2025, 7),
    ),
    "claude-haiku-5-5": ModelLock(
        model_id="claude-haiku-5-5",
        knowledge_cutoff=(2026, 6),
        training_cutoff=(2026, 6),
    ),
}


def get_lock(model_id: str) -> ModelLock:
    """The lock of a model. An unknown model is refused, never guessed."""
    if model_id not in MODEL_LOCKS:
        raise UnknownModelError(f"No cutoff lock for model '{model_id}'")
    return MODEL_LOCKS[model_id]


def new_york_date(accepted_at: datetime) -> date:
    """The New York date of an acceptance time. A time without a zone is refused."""
    if accepted_at.tzinfo is None:
        raise ValueError("The acceptance time has no time zone")
    return accepted_at.astimezone(NEW_YORK).date()


def earliest_test_start() -> date:
    """The first locked day of any model. Reports before it are safe to open."""
    earliest = None
    for lock in MODEL_LOCKS.values():
        if earliest is None or lock.test_start() < earliest:
            earliest = lock.test_start()
    return earliest


def check_may_open(accepted_at: datetime, allow_locked_reports: bool = False) -> None:
    """Refuse to open a report that is test data for any model."""
    if new_york_date(accepted_at) >= earliest_test_start() and not allow_locked_reports:
        raise LockedDataError(
            f"Reports from {earliest_test_start()} onward are locked test data"
        )


def check_may_score(
    model_id: str, accepted_at: datetime, allow_locked_reports: bool = False
) -> None:
    """Refuse to let a model score a report from after its own cutoffs."""
    lock = get_lock(model_id)
    if new_york_date(accepted_at) >= lock.test_start() and not allow_locked_reports:
        raise LockedDataError(
            f"{model_id} must not score reports from {lock.test_start()} onward: "
            "they are locked test data"
        )


def check_may_fetch_prices(last_day: date, allow_locked_prices: bool = False) -> None:
    """Refuse to fetch stock prices from the time that is test data for any model."""
    if last_day >= earliest_test_start() and not allow_locked_prices:
        raise LockedDataError(
            f"Prices from {earliest_test_start()} onward are locked test data"
        )


def check_may_join_returns(allow_returns: bool = False) -> None:
    """Refuse to combine any score, old or new, with stock returns."""
    if not allow_returns:
        raise LockedDataError("Scores must not be combined with returns yet")
