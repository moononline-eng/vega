"""Tests for loading and checking the settings file."""

from dataclasses import FrozenInstanceError
from datetime import date
from pathlib import Path

import pytest

from vega.config import ConfigError, load_config

PROJECT_CONFIG = Path(__file__).parent.parent / "config.toml"


def write_changed_config(folder: Path, old: str, new: str) -> Path:
    """Copy the real settings file with one piece of text replaced."""
    text = PROJECT_CONFIG.read_text(encoding="utf-8")
    # Without this check a test could pass without changing anything.
    assert text.count(old) == 1
    path = folder / "config.toml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path


def test_project_config_has_the_approved_values() -> None:
    config = load_config(PROJECT_CONFIG)

    assert config.main_capital_sek == 10000.0
    assert config.small_capital_sek == 1000.0
    assert config.comparison_capital_sek == 100000.0
    assert config.brokerage_rate == 0.001
    assert config.minimum_fee_usd == 1.0
    assert config.spread_rate == 0.0002
    assert config.exchange_fee_rate == 0.0025
    assert config.cost_multiplier == 2.0
    assert config.yearly_interest_rate == 0.0
    assert config.moving_average_days == 200
    assert config.first_date == date(1993, 1, 29)
    assert config.snapshot == "development-2026-12-22"
    assert config.doubted_open_days == (date(1997, 10, 28), date(2001, 9, 17))
    assert config.stop_move == 0.15
    assert config.review_move == 0.07
    assert config.max_fx_age_days == 5


def test_changed_value_is_read_from_the_file(tmp_path: Path) -> None:
    path = write_changed_config(
        tmp_path, "brokerage_rate = 0.001", "brokerage_rate = 0.003"
    )
    assert load_config(path).brokerage_rate == 0.003


def test_loading_twice_gives_the_same_settings() -> None:
    assert load_config(PROJECT_CONFIG) == load_config(PROJECT_CONFIG)


def test_settings_cannot_be_changed_after_loading() -> None:
    config = load_config(PROJECT_CONFIG)
    with pytest.raises(FrozenInstanceError):
        config.brokerage_rate = 0.0


def test_missing_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nothing.toml")


# Each row runs the test below once: text to replace, new text, expected error.
@pytest.mark.parametrize(
    "old, new, message",
    [
        ("main_sek = 10000.0", "main_sek = ", "not valid TOML"),
        ("main_sek = 10000.0", "", "Missing setting: capital.main_sek"),
        ("[cash]\nyearly_interest_rate = 0.0", "", r"Missing section: \[cash\]"),
        ("spread_rate =", "spred_rate =", "Missing setting: costs.spread_rate"),
        ("[cash]", "[cash]\nextra = 1", "Unknown setting: cash.extra"),
        ("[cash]", "[broker]\n[cash]", "Unknown section or setting: broker"),
        ("main_sek = 10000.0", 'main_sek = "10000"', "must be a number"),
        ("main_sek = 10000.0", "main_sek = true", "must be a number"),
        ("main_sek = 10000.0", "main_sek = nan", "must be finite"),
        ("main_sek = 10000.0", "main_sek = inf", "must be finite"),
        ("main_sek = 10000.0", "main_sek = 0.0", "must be above 0"),
        ("small_sek = 1000.0", "small_sek = 0.0", "must be above 0"),
        ("comparison_sek = 100000.0", "comparison_sek = -1.0", "must be above 0"),
        ("brokerage_rate = 0.001", "brokerage_rate = -0.001", "at least 0"),
        ("spread_rate = 0.0002", "spread_rate = 1.0", "below 1"),
        ("exchange_fee_rate = 0.0025", "exchange_fee_rate = 25", "below 1"),
        ("yearly_interest_rate = 0.0", "yearly_interest_rate = -0.1", "at least 0"),
        ("minimum_fee_usd = 1.0", "minimum_fee_usd = -1.0", "cannot be negative"),
        ("cost_multiplier = 2.0", "cost_multiplier = 0.5", "at least 1"),
        ("average_days = 200", "average_days = 200.5", "whole number"),
        ("average_days = 200", "average_days = true", "whole number"),
        ("average_days = 200", "average_days = 0", "at least 1"),
        ("max_fx_age_days = 5", "max_fx_age_days = -1", "cannot be negative"),
        ("first_date = 1993-01-29", 'first_date = "1993-01-29"', "must be a date"),
        ("first_date = 1993-01-29", "first_date = 1993-01-29T00:00:00", "must be a date"),
        ('"development-2026-12-22"', '"../other"', "may only use letters"),
        ('"development-2026-12-22"', "5", "may only use letters"),
        ("[1997-10-28, 2001-09-17]", "1997-10-28", "must be a list of dates"),
        ("[1997-10-28, 2001-09-17]", '["1997-10-28"]', "must only have dates"),
        ("review_move = 0.07", "review_move = 0.0", "must be above 0"),
        ("stop_move = 0.15", "stop_move = 0.07", "must be above review_move"),
    ],
)
def test_bad_settings_are_rejected(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    path = write_changed_config(tmp_path, old, new)
    with pytest.raises(ConfigError, match=message):
        load_config(path)
