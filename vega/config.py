"""Load config.toml and refuse to continue if anything in it is wrong."""

import math
import re
import tomllib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


class ConfigError(Exception):
    """The settings file is missing a value or contains a bad one."""


# frozen=True means the settings cannot be changed after loading.
@dataclass(frozen=True)
class Config:
    main_capital_sek: float
    small_capital_sek: float
    comparison_capital_sek: float
    brokerage_rate: float
    minimum_fee_usd: float
    spread_rate: float
    exchange_fee_rate: float
    cost_multiplier: float
    yearly_interest_rate: float
    moving_average_days: int
    first_date: date
    snapshot: str
    doubted_open_days: tuple[date, ...]
    stop_move: float
    review_move: float
    max_fx_age_days: int


# Every setting that must exist. Anything else in the file is an error,
# so a misspelled name can never be silently ignored.
EXPECTED_SETTINGS: dict[str, list[str]] = {
    "capital": ["main_sek", "small_sek", "comparison_sek"],
    "costs": [
        "brokerage_rate",
        "minimum_fee_usd",
        "spread_rate",
        "exchange_fee_rate",
    ],
    "robustness": ["cost_multiplier"],
    "cash": ["yearly_interest_rate"],
    "strategy": ["moving_average_days"],
    "data": ["first_date", "snapshot", "doubted_open_days"],
    "validation": ["stop_move", "review_move", "max_fx_age_days"],
}


def load_config(path: Path) -> Config:
    """Read the settings file, check every value, and return the settings."""
    try:
        with open(path, "rb") as file:
            raw = tomllib.load(file)
    except FileNotFoundError as error:
        raise ConfigError(f"Settings file not found: {path}") from error
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"Settings file is not valid TOML: {error}") from error

    _check_names(raw)

    config = Config(
        main_capital_sek=_read_number(raw, "capital", "main_sek"),
        small_capital_sek=_read_number(raw, "capital", "small_sek"),
        comparison_capital_sek=_read_number(raw, "capital", "comparison_sek"),
        brokerage_rate=_read_number(raw, "costs", "brokerage_rate"),
        minimum_fee_usd=_read_number(raw, "costs", "minimum_fee_usd"),
        spread_rate=_read_number(raw, "costs", "spread_rate"),
        exchange_fee_rate=_read_number(raw, "costs", "exchange_fee_rate"),
        cost_multiplier=_read_number(raw, "robustness", "cost_multiplier"),
        yearly_interest_rate=_read_number(raw, "cash", "yearly_interest_rate"),
        moving_average_days=_read_whole_number(
            raw, "strategy", "moving_average_days"
        ),
        first_date=_read_date(raw, "data", "first_date"),
        snapshot=_read_folder_name(raw, "data", "snapshot"),
        doubted_open_days=_read_dates(raw, "data", "doubted_open_days"),
        stop_move=_read_number(raw, "validation", "stop_move"),
        review_move=_read_number(raw, "validation", "review_move"),
        max_fx_age_days=_read_whole_number(raw, "validation", "max_fx_age_days"),
    )
    _check_values(config)
    return config


def _check_names(raw: dict) -> None:
    """Check that the file has exactly the expected sections and settings."""
    for section in raw:
        if section not in EXPECTED_SETTINGS:
            raise ConfigError(f"Unknown section or setting: {section}")

    for section, names in EXPECTED_SETTINGS.items():
        if section not in raw:
            raise ConfigError(f"Missing section: [{section}]")
        if not isinstance(raw[section], dict):
            raise ConfigError(f"{section} must be a section, not a value")
        for name in names:
            if name not in raw[section]:
                raise ConfigError(f"Missing setting: {section}.{name}")
        for name in raw[section]:
            if name not in names:
                raise ConfigError(f"Unknown setting: {section}.{name}")


def _read_number(raw: dict, section: str, name: str) -> float:
    value = raw[section][name]
    # Python counts True and False as integers, so reject them first.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{section}.{name} must be a number, got {value!r}")
    # TOML allows the special values nan and inf.
    if not math.isfinite(value):
        raise ConfigError(f"{section}.{name} must be finite, got {value!r}")
    return float(value)


def _read_whole_number(raw: dict, section: str, name: str) -> int:
    value = raw[section][name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{section}.{name} must be a whole number, got {value!r}")
    return value


def _read_date(raw: dict, section: str, name: str) -> date:
    value = raw[section][name]
    # A datetime also counts as a date in Python, so reject it first.
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ConfigError(f"{section}.{name} must be a date, got {value!r}")
    return value


def _read_dates(raw: dict, section: str, name: str) -> tuple[date, ...]:
    values = raw[section][name]
    if not isinstance(values, list):
        raise ConfigError(f"{section}.{name} must be a list of dates, got {values!r}")
    dates = []
    for value in values:
        if isinstance(value, datetime) or not isinstance(value, date):
            raise ConfigError(f"{section}.{name} must only have dates, got {value!r}")
        dates.append(value)
    return tuple(dates)


def _read_folder_name(raw: dict, section: str, name: str) -> str:
    value = raw[section][name]
    # Only simple names, so the path can never point outside the data folder.
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ConfigError(
            f"{section}.{name} may only use letters, digits, - and _, got {value!r}"
        )
    return value


def _check_values(config: Config) -> None:
    """Check that every value makes sense."""
    if config.main_capital_sek <= 0:
        raise ConfigError("capital.main_sek must be above 0")
    if config.small_capital_sek <= 0:
        raise ConfigError("capital.small_sek must be above 0")
    if config.comparison_capital_sek <= 0:
        raise ConfigError("capital.comparison_sek must be above 0")

    # A rate of 1 is 100%. This also catches 0.25 percent written as 25.
    rates = {
        "costs.brokerage_rate": config.brokerage_rate,
        "costs.spread_rate": config.spread_rate,
        "costs.exchange_fee_rate": config.exchange_fee_rate,
        "cash.yearly_interest_rate": config.yearly_interest_rate,
    }
    for name, value in rates.items():
        if value < 0 or value >= 1:
            raise ConfigError(f"{name} must be at least 0 and below 1, got {value}")

    if config.minimum_fee_usd < 0:
        raise ConfigError("costs.minimum_fee_usd cannot be negative")
    if config.cost_multiplier < 1:
        raise ConfigError("robustness.cost_multiplier must be at least 1")
    if config.moving_average_days < 1:
        raise ConfigError("strategy.moving_average_days must be at least 1")
    if config.max_fx_age_days < 0:
        raise ConfigError("validation.max_fx_age_days cannot be negative")
    if config.review_move <= 0:
        raise ConfigError("validation.review_move must be above 0")
    if config.stop_move <= config.review_move:
        raise ConfigError("validation.stop_move must be above review_move")
