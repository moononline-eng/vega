"""Write the results as text, CSV files and a chart. Calculates no results."""

import csv
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, NullFormatter, PercentFormatter

from vega.evaluation import criterion_passed
from vega.execution import Trade
from vega.metrics import number_text, percent_text
from vega.runs import Market, PortfolioResult, RoundTrip, RunResult, find_round_trips

NO_STOP_TEXT = (
    "The planned 40% stop is NOT included in this backtest. The strategy's own\n"
    "drawdown is shown without it."
)

STRATEGY_COLOR = "#257de0"
BENCHMARK_COLOR = "#f47230"
TEXT_COLOR = "#191919"
SECOND_TEXT_COLOR = "#666666"
GRID_COLOR = "#e4e4e4"


def run_text(run: RunResult, no_costs: RunResult) -> str:
    """One run: metrics in USD and SEK, trades and costs, side by side."""
    s = run.strategy
    b = run.benchmark
    days = s.backtest.daily_values
    lines = [
        f"=== {run.name} ===",
        f"{days[0].day} to {days[-1].day}",
        f"Start: {run.starting_sek:,.2f} SEK = {run.starting_usd:,.2f} USD "
        "after the exchange fee",
        "",
        _row("", "Strategy", "Buy-and-hold"),
        _row("USD total return", percent_text(s.usd.total_return), percent_text(b.usd.total_return)),
        _row("USD yearly return", percent_text(s.usd.yearly_return), percent_text(b.usd.yearly_return)),
        _row("USD Sharpe ratio", number_text(s.usd.sharpe), number_text(b.usd.sharpe)),
        _row("USD max drawdown", percent_text(s.usd.max_drawdown), percent_text(b.usd.max_drawdown)),
        _row("USD final value", f"{s.final_usd:,.2f}", f"{b.final_usd:,.2f}"),
        "",
        _row("SEK total return", percent_text(s.sek.total_return), percent_text(b.sek.total_return)),
        _row("SEK yearly return", percent_text(s.sek.yearly_return), percent_text(b.sek.yearly_return)),
        _row("SEK Sharpe ratio", number_text(s.sek.sharpe), number_text(b.sek.sharpe)),
        _row("SEK max drawdown", percent_text(s.sek.max_drawdown), percent_text(b.sek.max_drawdown)),
        _row("SEK final value", f"{s.final_sek:,.2f}", f"{b.final_sek:,.2f}"),
        "",
        _row("Trades from signals", str(s.trades.signal_trades), str(b.trades.signal_trades)),
        _row("Final sales", str(s.trades.final_sales), str(b.trades.final_sales)),
        _row("Skipped orders", str(len(s.backtest.portfolio.skipped_orders)),
             str(len(b.backtest.portfolio.skipped_orders))),
        _row("Flagged trades", str(len(s.flagged)), str(len(b.flagged))),
        _row("Brokerage fees, USD", f"{s.trades.fees:,.2f}", f"{b.trades.fees:,.2f}"),
        _row("Spread, USD", f"{s.trades.spread_costs:,.2f}", f"{b.trades.spread_costs:,.2f}"),
        _row("Exchange fees, USD", f"{s.exchange_fees_usd:,.2f}", f"{b.exchange_fees_usd:,.2f}"),
        _row("Total costs, USD", f"{total_costs(s):,.2f}", f"{total_costs(b):,.2f}"),
        _row("Total costs / starting money",
             percent_text(total_costs(s) / _money_before_costs(run)),
             percent_text(total_costs(b) / _money_before_costs(run))),
        _row("Final SEK lost to costs",
             percent_text(lost_to_costs(s, run, no_costs.strategy, no_costs)),
             percent_text(lost_to_costs(b, run, no_costs.benchmark, no_costs))),
    ]
    return "\n".join(lines)


def total_costs(result: PortfolioResult) -> float:
    return result.trades.total_costs + result.exchange_fees_usd


def lost_to_costs(
    result: PortfolioResult,
    run: RunResult,
    free_result: PortfolioResult,
    free_run: RunResult,
) -> float:
    """How much smaller the final SEK value is than in a run without costs."""
    growth = result.final_sek / run.starting_sek
    free_growth = free_result.final_sek / free_run.starting_sek
    return 1 - growth / free_growth


def criterion_text(run: RunResult) -> str:
    lines = [f"Success criterion, judged in USD: {run.name}"]
    for i in range(len(run.conditions)):
        condition = run.conditions[i]
        answer = "PASS" if condition.passed else "FAIL"
        lines.append(f"  {i + 1}. {answer}  {condition.name}")
    answer = "PASS" if criterion_passed(run.conditions) else "FAIL"
    lines.append(f"  Overall: {answer}")
    return "\n".join(lines)


def flagged_text(run: RunResult) -> str:
    lines = [f"Flagged trades, {run.name} (they still count in the result)"]
    portfolios = [("strategy", run.strategy), ("buy-and-hold", run.benchmark)]
    for name, result in portfolios:
        lines.append(f"  {name}: {len(result.flagged)}")
        for flagged in result.flagged:
            trade = flagged.trade
            reasons = "; ".join(flagged.reasons)
            lines.append(f"    {trade.trade_day} {trade.side} ({trade.reason}): {reasons}")
    return "\n".join(lines)


def three_round_trips_text(run: RunResult, market: Market) -> str:
    """The first, the last, and the one with the largest loss in dollars."""
    round_trips = find_round_trips(run.strategy.backtest.portfolio.trades)
    if len(round_trips) == 0:
        return "The strategy made no completed trades."
    worst = round_trips[0]
    for round_trip in round_trips:
        if round_trip.profit < worst.profit:
            worst = round_trip
    parts = [
        round_trip_text("FIRST TRADE", round_trips[0], market),
        round_trip_text("LAST TRADE", round_trips[-1], market),
    ]
    if worst.profit < 0:
        parts.append(round_trip_text("LARGEST LOSS IN DOLLARS", worst, market))
    else:
        parts.append("No trade made a loss.")
    return "\n\n".join(parts)


def round_trip_text(title: str, round_trip: RoundTrip, market: Market) -> str:
    buy = round_trip.purchase
    sale = round_trip.sale
    cash_before = buy.value + buy.fee
    lines = [
        f"--- {title} ---",
        _signal_line(buy, market),
        f"Buy on {buy.trade_day} at the open",
        f"  Adjusted open       {buy.market_price:.6f}  (raw {_raw_open(buy, market):.4f})",
        f"  Price after spread  {buy.fill_price:.6f}",
        f"  Cash before         {cash_before:.4f}",
        f"  Fee                 {buy.fee:.4f}",
        f"  Shares              {buy.value:.4f} / {buy.fill_price:.6f} = {buy.shares:.6f}",
        f"  Cash after          {buy.cash_after:.4f}",
    ]
    if sale.signal_day is None:
        lines.append("No sell signal: final sale at the end of the period")
        lines.append(f"Sell on {sale.trade_day} at the close")
        lines.append(f"  Adjusted close      {sale.market_price:.6f}")
    else:
        lines.append(_signal_line(sale, market))
        lines.append(f"Sell on {sale.trade_day} at the open")
        lines.append(
            f"  Adjusted open       {sale.market_price:.6f}  (raw {_raw_open(sale, market):.4f})"
        )
    lines.extend(
        [
            f"  Price after spread  {sale.fill_price:.6f}",
            f"  Value               {sale.shares:.6f} x {sale.fill_price:.6f} = {sale.value:.4f}",
            f"  Fee                 {sale.fee:.4f}",
            f"  Cash after          {sale.cash_after:.4f}",
            f"Result: {round_trip.profit:+.4f} USD ({round_trip.profit_share:+.2%})",
        ]
    )
    return "\n".join(lines)


def save_trades(path: Path, run: RunResult) -> None:
    """All trades of the strategy and buy-and-hold in one CSV file."""
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(
            ["portfolio", "signal_day", "trade_day", "side", "reason", "market_price",
             "fill_price", "shares", "value", "fee", "spread_cost", "cash_after", "flags"]
        )
        portfolios = [("strategy", run.strategy), ("buy-and-hold", run.benchmark)]
        for name, result in portfolios:
            flags = {}
            for flagged in result.flagged:
                flags[flagged.trade.trade_day] = "; ".join(flagged.reasons)
            for trade in result.backtest.portfolio.trades:
                writer.writerow(
                    [name, trade.signal_day or "", trade.trade_day, trade.side, trade.reason,
                     trade.market_price, trade.fill_price, trade.shares, trade.value,
                     trade.fee, trade.spread_cost, trade.cash_after,
                     flags.get(trade.trade_day, "")]
                )


def save_daily_values(path: Path, run: RunResult) -> None:
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["date", "strategy_usd", "buy_and_hold_usd"])
        strategy = run.strategy.backtest.daily_values
        benchmark = run.benchmark.backtest.daily_values
        for i in range(len(strategy)):
            writer.writerow([strategy[i].day, strategy[i].value, benchmark[i].value])


def save_chart(path: Path, run: RunResult) -> None:
    """Account value on top, fall from the highest value so far below."""
    figure = Figure(figsize=(11, 7.5), dpi=130, facecolor="white")
    FigureCanvasAgg(figure)
    top, bottom = figure.subplots(
        2, 1, sharex=True, gridspec_kw={"height_ratios": [2.2, 1], "hspace": 0.12}
    )
    portfolios = [
        ("Buy-and-hold", run.benchmark, BENCHMARK_COLOR),
        ("Strategy", run.strategy, STRATEGY_COLOR),
    ]
    for name, result, color in portfolios:
        days = []
        values = []
        falls = []
        peak = run.starting_usd
        for daily in result.backtest.daily_values:
            peak = max(peak, daily.value)
            days.append(daily.day)
            values.append(daily.value)
            falls.append(daily.value / peak - 1)
        label = f"{name}, ends at ${result.final_usd:,.0f}"
        top.plot(days, values, color=color, linewidth=1.5, label=label)
        bottom.plot(days, falls, color=color, linewidth=1.2, label=name)

    # On a log scale the same percentage change has the same height everywhere.
    top.set_yscale("log")
    # FuncFormatter calls this function for every number on the axis.
    top.yaxis.set_major_formatter(FuncFormatter(_dollar_label))
    top.yaxis.set_minor_formatter(NullFormatter())
    low, high = top.get_ylim()
    top.set_yticks(chart_ticks(low, high))
    # A new list of ticks can stretch the axis, so set the limits again.
    top.set_ylim(low, high)
    bottom.yaxis.set_major_formatter(PercentFormatter(xmax=1, decimals=0))
    top.set_ylabel("Account value, USD (log scale)", color=SECOND_TEXT_COLOR)
    bottom.set_ylabel("Fall from peak", color=SECOND_TEXT_COLOR)
    top.legend(loc="upper left", frameon=False, labelcolor=TEXT_COLOR)
    for axes in [top, bottom]:
        axes.grid(True, color=GRID_COLOR, linewidth=0.8)
        axes.set_axisbelow(True)
        axes.tick_params(colors=SECOND_TEXT_COLOR, length=0, which="both")
        for spine in axes.spines.values():
            spine.set_visible(False)
    figure.suptitle(
        f"200-day strategy vs buy-and-hold of SPY: {run.name} run, {run.starting_sek:,.0f} SEK",
        x=0.125, y=0.95, ha="left", color=TEXT_COLOR, fontsize=14,
    )
    figure.text(
        0.125, 0.90,
        "After costs, dividends reinvested. The planned 40% stop is not included.",
        color=SECOND_TEXT_COLOR, fontsize=10,
    )
    figure.savefig(path, metadata={"Software": None})


def chart_ticks(low: float, high: float) -> list[float]:
    """Round numbers for a log axis, closer together when the range is small."""
    ticks: list[float] = []
    for steps in [[1, 2, 5], [1, 1.5, 2, 3, 4, 5, 7], [1, 1.2, 1.4, 1.6, 1.8, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 9]]:
        ticks = []
        for power in range(0, 9):
            for step in steps:
                tick = step * 10**power
                if low <= tick <= high:
                    ticks.append(tick)
        if len(ticks) >= 4:
            break
    return ticks


def _dollar_label(value: float, position: int) -> str:
    return f"${value:,.0f}"


def _row(name: str, strategy: str, benchmark: str) -> str:
    return f"{name:<30}{strategy:>22}{benchmark:>22}"


def _money_before_costs(run: RunResult) -> float:
    return run.starting_usd / (1 - run.costs.exchange_fee_rate)


def _raw_open(trade: Trade, market: Market) -> float:
    return market.raw_opens[market.days.index(trade.trade_day)]


def _signal_line(trade: Trade, market: Market) -> str:
    i = market.days.index(trade.signal_day)
    count = market.moving_average_days
    window = market.closes[i + 1 - count : i + 1]
    average = sum(window) / count
    word = "above" if market.closes[i] > average else "not above"
    return (
        f"Signal on {trade.signal_day}: adjusted close {market.closes[i]:.6f} is {word} "
        f"the {count}-day average {average:.6f}"
    )
