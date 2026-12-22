"""Tests for the locks on the LLM test data."""

from datetime import date, datetime, timezone

import pytest

from vega_llm import locks

HAIKU_45 = "claude-haiku-4-5-20251001"
HAIKU_55 = "claude-haiku-5-5"


def new_york(year: int, month: int, day: int, hour: int = 12, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=locks.NEW_YORK)


def test_test_starts_the_month_after_the_later_cutoff() -> None:
    assert locks.get_lock(HAIKU_45).test_start() == date(2025, 8, 1)
    assert locks.get_lock(HAIKU_55).test_start() == date(2026, 7, 1)


def test_the_later_cutoff_counts_whichever_it_is_and_december_rolls_over() -> None:
    assert locks.ModelLock("a", (2025, 3), (2025, 9)).test_start() == date(2025, 10, 1)
    assert locks.ModelLock("b", (2025, 9), (2025, 3)).test_start() == date(2025, 10, 1)
    assert locks.ModelLock("c", (2025, 12), (2025, 6)).test_start() == date(2026, 1, 1)


@pytest.mark.parametrize(
    "model, last_allowed, first_locked",
    [
        (HAIKU_45, new_york(2025, 7, 31, 23, 59), new_york(2025, 8, 1, 0, 0)),
        (HAIKU_55, new_york(2026, 6, 30, 23, 59), new_york(2026, 7, 1, 0, 0)),
    ],
)
def test_scoring_is_locked_from_the_exact_minute(model, last_allowed, first_locked) -> None:
    locks.check_may_score(model, last_allowed)
    with pytest.raises(locks.LockedDataError):
        locks.check_may_score(model, first_locked)


def test_each_model_has_its_own_lock() -> None:
    accepted = new_york(2025, 10, 1)
    locks.check_may_score(HAIKU_55, accepted)
    with pytest.raises(locks.LockedDataError):
        locks.check_may_score(HAIKU_45, accepted)


def test_the_lock_uses_new_york_time() -> None:
    # 02:00 UTC on 1 August is still 22:00 on 31 July in New York.
    locks.check_may_score(HAIKU_45, datetime(2025, 8, 1, 2, 0, tzinfo=timezone.utc))
    with pytest.raises(locks.LockedDataError):
        locks.check_may_score(HAIKU_45, datetime(2025, 8, 1, 4, 0, tzinfo=timezone.utc))


def test_a_time_without_a_zone_is_refused() -> None:
    with pytest.raises(ValueError):
        locks.check_may_score(HAIKU_45, datetime(2025, 1, 1, 12, 0))


@pytest.mark.parametrize("model", ["claude-haiku-4-5", "claude-opus-5-6", ""])
def test_a_model_without_a_lock_is_refused(model: str) -> None:
    with pytest.raises(locks.UnknownModelError):
        locks.check_may_score(model, new_york(2020, 1, 1), allow_locked_reports=True)


def test_opening_is_locked_by_the_earliest_model() -> None:
    locks.check_may_open(new_york(2025, 7, 31, 23, 59))
    with pytest.raises(locks.LockedDataError):
        locks.check_may_open(new_york(2025, 8, 1, 0, 0))


def test_returns_are_locked_without_the_flag() -> None:
    with pytest.raises(locks.LockedDataError):
        locks.check_may_join_returns()


def test_only_the_explicit_flag_opens_a_lock() -> None:
    locks.check_may_score(HAIKU_45, new_york(2026, 1, 1), allow_locked_reports=True)
    locks.check_may_open(new_york(2026, 1, 1), allow_locked_reports=True)
    locks.check_may_join_returns(allow_returns=True)
