"""Tests for the runs and the report, using made-up prices only."""

import csv
import random
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

import run_backtest
from vega.backtest import find_start_day
from vega.config import load_config
from vega.costs import Costs
from vega.data import Snapshot
from vega.evaluation import check_criterion
from vega.execution import BUY, FINAL_SALE, SELL
from vega.report import (
    chart_ticks,
    criterion_text,
    lost_to_costs,
    run_text,
    save_trades,
    three_round_trips_text,
    total_costs,
)
from vega.runs import (
    Market,
    build_market,
    doubted_trade_days,
    find_round_trips,
    simulate_run,
    use_close_on_days,
)
from vega.strategy import Signal, calculate_signals

HOLD = Signal.HOLD
CASH = Signal.CASH
COSTS = Costs(0.001, 1.0, 0.0002, 0.0025)
NO_COSTS = Costs(0.0, 0.0, 0.0, 0.0)
CONFIG = load_config(Path(__file__).parent.parent / "config.toml")

# Thursday, Friday, Monday, Tuesday, Wednesday
DAYS = [
    date(2020, 1, 2),
    date(2020, 1, 3),
    date(2020, 1, 6),
    date(2020, 1, 7),
    date(2020, 1, 8),
]


def small_market() -> Market:
    """Buy Friday at 100, sell Monday at 90, buy Tuesday at 80, final sale at 88."""
    return Market(
        days=DAYS,
        opens=[100.0, 100.0, 90.0, 80.0, 85.0],
        closes=[100.0, 95.0, 85.0, 84.0, 88.0],
        raw_opens=[200.0, 200.0, 180.0, 160.0, 170.0],
        signals=[HOLD, CASH, HOLD, HOLD, HOLD],
        start_day=DAYS[1],
        rate_days=DAYS,
        rates=[10.0, 10.0, 10.0, 10.0, 9.0],
        doubtful_days={DAYS[2]: ["large move"]},
        yearly_interest_rate=0.0,
        max_fx_age_days=5,
        moving_average_days=1,
    )


def random_market(seed: int, count: int) -> Market:
    generator = random.Random(seed)
    days = []
    opens = []
    closes = []
    day = date(2000, 1, 3)
    close = 100.0
    while len(days) < count:
        if day.weekday() < 5:
            open_price = close * generator.uniform(0.985, 1.015)
            close = open_price * generator.uniform(0.985, 1.016)
            days.append(day)
            opens.append(open_price)
            closes.append(close)
        day += timedelta(days=1)
    signals = calculate_signals(closes, 20)
    return replace(
        small_market(),
        days=days,
        opens=opens,
        closes=closes,
        raw_opens=opens.copy(),
        signals=signals,
        start_day=find_start_day(days, signals),
        rate_days=days,
        rates=[8.0] * count,
        doubtful_days={},
        moving_average_days=20,
    )


# --- Runs ---


def test_run_without_costs_by_hand() -> None:
    # 10,000 SEK = 1,000 USD. Buy 10 shares at 100, sell at 90: 900.
    # Buy 11.25 shares at 80, final sale at 88: 990 USD = 8,910 SEK.
    # Buy-and-hold: 10 shares, sold at 88: 880 USD = 7,920 SEK.
    run = simulate_run(small_market(), "test", 10000.0, NO_COSTS)
    assert run.starting_usd == 1000.0
    assert run.strategy.final_usd == pytest.approx(990.0)
    assert run.strategy.final_sek == pytest.approx(8910.0)
    assert run.benchmark.final_usd == pytest.approx(880.0)
    assert run.benchmark.final_sek == pytest.approx(7920.0)
    assert run.strategy.usd.total_return == pytest.approx(-0.01)
    assert run.strategy.sek.total_return == pytest.approx(-0.109)
    # Closing values: 950, 900, 945, 990. The peak is the start: 10%.
    assert run.strategy.usd.max_drawdown == pytest.approx(0.10)
    assert (run.strategy.trades.signal_trades, run.strategy.trades.final_sales) == (3, 1)


def test_exchange_fees_and_total_costs() -> None:
    run = simulate_run(small_market(), "test", 10000.0, COSTS)
    # First exchange: 0.25% of 1,000 USD = 2.50. Last: 0.25% of the final USD.
    assert run.starting_usd == pytest.approx(997.50)
    expected = 2.50 + run.strategy.final_usd * 0.0025
    assert run.strategy.exchange_fees_usd == pytest.approx(expected)
    fees = 0.0
    for trade in run.strategy.backtest.portfolio.trades:
        fees += trade.fee + trade.spread_cost
    assert total_costs(run.strategy) == pytest.approx(expected + fees)


def test_share_lost_to_costs() -> None:
    free = simulate_run(small_market(), "free", 10000.0, NO_COSTS)
    run = simulate_run(small_market(), "test", 10000.0, COSTS)
    lost = lost_to_costs(run.strategy, run, free.strategy, free)
    assert lost == pytest.approx(1 - run.strategy.final_sek / 8910.0)
    assert lost > 0
    assert lost_to_costs(free.strategy, free, free.strategy, free) == 0.0


def test_too_small_account_trades_nothing_and_the_report_says_so() -> None:
    # 5 SEK is less than one dollar, so the minimum fee cannot be paid.
    free = simulate_run(small_market(), "free", 10000.0, NO_COSTS)
    run = simulate_run(small_market(), "tiny", 5.0, COSTS)
    assert run.strategy.backtest.portfolio.trades == []
    assert len(run.strategy.backtest.portfolio.skipped_orders) > 0
    assert "cannot be calculated" in run_text(run, free)
    assert "no completed trades" in three_round_trips_text(run, small_market())


def test_market_uses_adjusted_prices_and_marks_doubted_days() -> None:
    prices = pd.DataFrame(
        {
            "date": pd.to_datetime(DAYS),
            "open": [200.0, 201.0, 202.0, 203.0, 204.0],
            "close": [200.0, 202.0, 203.0, 204.0, 205.0],
            "adj_open": [100.0, 100.5, 101.0, 101.5, 102.0],
            "adj_close": [100.0, 101.0, 101.5, 102.0, 102.5],
        }
    )
    rates = pd.DataFrame({"date": pd.to_datetime(DAYS), "sek_per_usd": [9.0] * 5})
    snapshot = Snapshot(prices, pd.DataFrame(), rates, DAYS[0], DAYS[4])
    config = replace(CONFIG, moving_average_days=3, doubted_open_days=(DAYS[1],))
    market = build_market(snapshot, config)

    assert market.closes == [100.0, 101.0, 101.5, 102.0, 102.5]
    assert market.opens == [100.0, 100.5, 101.0, 101.5, 102.0]
    assert market.signals == [None, None, HOLD, HOLD, HOLD]
    assert market.start_day == DAYS[3]
    assert market.doubtful_days[DAYS[1]] == ["opening price doubted by the user"]
    # Raw open 202 equals the raw previous close of 202.
    assert market.doubtful_days[DAYS[2]] == ["open equals previous close"]


# --- Doubted opening prices ---


def test_doubted_day_run_changes_only_that_trade() -> None:
    market = small_market()
    run = simulate_run(market, "test", 10000.0, NO_COSTS)
    # Monday has a trade. Thursday has none.
    assert doubted_trade_days(run, (DAYS[0], DAYS[2])) == [DAYS[2]]

    changed_market = use_close_on_days(market, [DAYS[2]])
    changed = simulate_run(changed_market, "test", 10000.0, NO_COSTS)
    old = run.strategy.backtest.portfolio.trades
    new = changed.strategy.backtest.portfolio.trades
    assert new[0] == old[0]
    assert (old[1].market_price, new[1].market_price) == (90.0, 85.0)
    assert new[2].market_price == old[2].market_price == 80.0
    # 10 shares * 85 = 850, / 80 * 88 = 935
    assert changed.strategy.final_usd == pytest.approx(935.0)
    assert changed.benchmark == run.benchmark
    # The original market is not changed.
    assert market.opens[2] == 90.0


# --- Round trips and hand check ---


def test_round_trips_by_hand() -> None:
    run = simulate_run(small_market(), "test", 10000.0, NO_COSTS)
    round_trips = find_round_trips(run.strategy.backtest.portfolio.trades)
    assert len(round_trips) == 2
    assert round_trips[0].profit == pytest.approx(-100.0)
    assert round_trips[0].profit_share == pytest.approx(-0.10)
    # 11.25 shares * (88 - 80) = 90
    assert round_trips[1].profit == pytest.approx(90.0)
    assert (round_trips[1].purchase.side, round_trips[1].sale.side) == (BUY, SELL)
    assert round_trips[1].sale.reason == FINAL_SALE


def test_round_trip_profit_includes_all_costs() -> None:
    run = simulate_run(small_market(), "test", 10000.0, COSTS)
    trips = find_round_trips(run.strategy.backtest.portfolio.trades)
    total = 0.0
    for trip in trips:
        total += trip.profit
    assert total == pytest.approx(run.strategy.final_usd - run.starting_usd)


def test_hand_check_text_shows_first_last_and_largest_loss() -> None:
    run = simulate_run(small_market(), "test", 10000.0, NO_COSTS)
    text = three_round_trips_text(run, small_market())
    first, last, worst = text.split("\n\n")
    assert "FIRST TRADE" in first and "Buy on 2020-01-03" in first
    assert "Signal on 2020-01-02" in first
    assert "(raw 200.0000)" in first
    assert "LAST TRADE" in last and "final sale" in last
    assert "LARGEST LOSS" in worst and "-100.0000 USD (-10.00%)" in worst


# --- Report files ---


def test_criterion_text_shows_every_condition() -> None:
    # Drawdown is 10% against 15%, and the strategy also ends higher.
    run = simulate_run(small_market(), "test", 10000.0, NO_COSTS)
    text = criterion_text(run)
    for condition in run.conditions:
        assert condition.name in text
    assert text.count("PASS") == 5
    assert "Overall: PASS" in text


def test_criterion_text_with_a_mixed_result_fails_overall() -> None:
    # Strategy and buy-and-hold swapped: only "drawdown at most 40%" passes.
    run = simulate_run(small_market(), "test", 10000.0, NO_COSTS)
    swapped = replace(
        run, conditions=check_criterion(run.benchmark.usd, run.strategy.usd)
    )
    text = criterion_text(swapped)
    assert "1. FAIL" in text
    assert "2. FAIL" in text
    assert "3. FAIL" in text
    assert "4. PASS" in text
    assert "Overall: FAIL" in text


def test_chart_axis_always_has_dollar_values() -> None:
    assert chart_ticks(900, 21000) == [1000, 2000, 5000, 10000, 20000]
    assert chart_ticks(1100, 2600) == [1200, 1400, 1600, 1800, 2000, 2500]
    assert len(chart_ticks(50, 260)) >= 2


def test_trade_csv_has_every_trade_and_the_flags(tmp_path: Path) -> None:
    run = simulate_run(small_market(), "test", 10000.0, COSTS)
    save_trades(tmp_path / "t.csv", run)
    with open(tmp_path / "t.csv", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 6
    assert rows[1]["trade_day"] == "2020-01-06"
    assert rows[1]["flags"] == "large move"
    assert rows[0]["flags"] == ""
    assert float(rows[0]["fee"]) == run.strategy.backtest.portfolio.trades[0].fee
    assert rows[3]["reason"] == FINAL_SALE
    assert rows[3]["signal_day"] == ""


def test_whole_report_on_made_up_prices(tmp_path: Path) -> None:
    market = random_market(1, 400)
    traded = simulate_run(market, "x", 10000.0, COSTS).strategy.backtest.portfolio.trades
    config = replace(CONFIG, doubted_open_days=(traded[1].trade_day,))
    text = run_backtest.make_report(market, config, tmp_path)

    assert text.index("=== main ===") < text.index("=== small account ===")
    assert text.index("=== small account ===") < text.index("=== larger account ===")
    assert text.index("=== larger account ===") < text.index("=== doubled costs ===")
    assert "=== close on doubted days ===" in text
    assert "40% stop is NOT included" in text
    assert "Start: 10,000.00 SEK = 1,246.88 USD" in text
    assert "Start: 1,000.00 SEK = 124.69 USD" in text
    assert (tmp_path / "report.txt").read_text(encoding="utf-8") == text
    assert (tmp_path / "chart_main.png").stat().st_size > 10000
    assert (tmp_path / "trades_main.csv").exists()
    assert (tmp_path / "daily_values_main.csv").exists()


def test_no_extra_run_without_a_trade_on_a_doubted_day(tmp_path: Path) -> None:
    config = replace(CONFIG, doubted_open_days=())
    text = run_backtest.make_report(random_market(1, 400), config, tmp_path)
    assert "close on doubted days" not in text
    assert "doubted opening price: none" in text


def test_same_input_gives_identical_files(tmp_path: Path) -> None:
    run_backtest.make_report(random_market(2, 300), CONFIG, tmp_path / "a")
    run_backtest.make_report(random_market(2, 300), CONFIG, tmp_path / "b")
    names = []
    for path in (tmp_path / "a").iterdir():
        names.append(path.name)
        assert path.read_bytes() == (tmp_path / "b" / path.name).read_bytes()
    assert len(names) >= 6


def test_script_never_asks_for_locked_data() -> None:
    source = Path(run_backtest.__file__).read_text(encoding="utf-8")
    assert "allow_locked_test" not in source
