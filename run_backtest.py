"""Run all backtests on the development snapshot and write the report.

This script has no option for using locked data.
"""

import sys
from pathlib import Path

from vega.config import Config, ConfigError, load_config
from vega.costs import Costs, costs_from_config, multiply_costs
from vega.currency import MissingRateError
from vega.data import DataError, load_snapshot
from vega.report import (
    NO_STOP_TEXT,
    criterion_text,
    flagged_text,
    run_text,
    save_chart,
    save_daily_values,
    save_trades,
    three_round_trips_text,
)
from vega.runs import (
    Market,
    build_market,
    doubted_trade_days,
    simulate_run,
    use_close_on_days,
)
from vega.validation import ValidationError, stop_if_unusable, validate_snapshot

PROJECT = Path(__file__).parent


def make_report(market: Market, config: Config, folder: Path) -> str:
    """Do all runs, save the files in the folder and return the report text."""
    costs = costs_from_config(config)
    doubled = multiply_costs(costs, config.cost_multiplier)
    main_run = simulate_run(market, "main", config.main_capital_sek, costs)
    # Only used to measure how much the costs reduce the other runs.
    no_costs = simulate_run(
        market, "no costs (reference)", config.main_capital_sek, Costs(0.0, 0.0, 0.0, 0.0)
    )
    checks = [
        simulate_run(market, "small account", config.small_capital_sek, costs),
        simulate_run(market, "larger account", config.comparison_capital_sek, costs),
        simulate_run(market, "doubled costs", config.main_capital_sek, doubled),
    ]
    doubted = doubted_trade_days(main_run, config.doubted_open_days)
    if len(doubted) > 0:
        changed = use_close_on_days(market, doubted)
        checks.append(
            simulate_run(changed, "close on doubted days", config.main_capital_sek, costs)
        )

    parts = [
        run_text(main_run, no_costs),
        criterion_text(main_run),
        NO_STOP_TEXT,
        flagged_text(main_run),
    ]
    days_text = "none"
    if len(doubted) > 0:
        days_text = ""
        for day in doubted:
            days_text += f"{day} "
    parts.append(f"Trades on days with a doubted opening price: {days_text.strip()}")
    parts.append("ROBUSTNESS CHECKS: these do not decide the outcome")
    for run in checks:
        parts.append(run_text(run, no_costs))
        parts.append(criterion_text(run) + "\n  (information only)")
    parts.append(run_text(no_costs, no_costs))
    parts.append("THREE TRADES TO CHECK BY HAND, main run")
    parts.append(three_round_trips_text(main_run, market))
    text = "\n\n".join(parts) + "\n"

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.txt").write_text(text, encoding="utf-8")
    save_chart(folder / "chart_main.png", main_run)
    save_daily_values(folder / "daily_values_main.csv", main_run)
    for run in [main_run] + checks:
        save_trades(folder / f"trades_{run.name.replace(' ', '_')}.csv", run)
    return text


def main() -> int:
    try:
        config = load_config(PROJECT / "config.toml")
        snapshot = load_snapshot(PROJECT / "data" / config.snapshot)
        problems = validate_snapshot(snapshot, config.stop_move, config.max_fx_age_days)
        stop_if_unusable(problems)
        market = build_market(snapshot, config)
        text = make_report(market, config, PROJECT / "output" / config.snapshot)
    except (ConfigError, DataError, ValidationError, MissingRateError) as error:
        print(f"STOPPED: {error}")
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
