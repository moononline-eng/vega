"""Put all modules together: simulate the strategy and buy-and-hold for one run."""

from dataclasses import dataclass, replace
from datetime import date

from vega.backtest import (
    BacktestResult,
    FlaggedTrade,
    buy_and_hold_signals,
    find_start_day,
    flag_trades,
    run_backtest,
)
from vega.config import Config
from vega.costs import Costs
from vega.currency import daily_values_in_sek, find_rate, sek_to_usd
from vega.data import Snapshot
from vega.evaluation import Condition, check_criterion
from vega.execution import BUY, Trade
from vega.metrics import Metrics, TradeSummary, calculate_metrics, summarize_trades
from vega.strategy import Signal, calculate_signals
from vega.validation import find_doubtful_days


@dataclass(frozen=True)
class Market:
    """Everything a run needs to know about prices, signals and rates."""

    days: list[date]
    opens: list[float]  # adjusted
    closes: list[float]  # adjusted
    raw_opens: list[float]  # only shown in the report
    signals: list[Signal | None]
    start_day: date
    rate_days: list[date]
    rates: list[float]
    doubtful_days: dict[date, list[str]]
    yearly_interest_rate: float
    max_fx_age_days: int
    moving_average_days: int


@dataclass(frozen=True)
class PortfolioResult:
    backtest: BacktestResult
    usd: Metrics
    sek: Metrics
    final_usd: float  # before the last exchange
    final_sek: float
    trades: TradeSummary
    exchange_fees_usd: float
    flagged: list[FlaggedTrade]


@dataclass(frozen=True)
class RunResult:
    name: str
    starting_sek: float
    starting_usd: float
    costs: Costs
    strategy: PortfolioResult
    benchmark: PortfolioResult
    conditions: list[Condition]


@dataclass(frozen=True)
class RoundTrip:
    """One purchase and the sale that ended it."""

    purchase: Trade
    sale: Trade
    profit: float  # USD, after all costs
    profit_share: float


def build_market(snapshot: Snapshot, config: Config) -> Market:
    """Calculate the signals and collect everything needed for the runs."""
    prices = snapshot.prices
    days = []
    for value in prices["date"]:
        days.append(value.date())
    rate_days = []
    for value in snapshot.rates["date"]:
        rate_days.append(value.date())

    closes = prices["adj_close"].tolist()
    signals = calculate_signals(closes, config.moving_average_days)
    doubtful_days = find_doubtful_days(prices, config.review_move)
    for day in config.doubted_open_days:
        reasons = doubtful_days.get(day, [])
        doubtful_days[day] = reasons + ["opening price doubted by the user"]

    return Market(
        days=days,
        opens=prices["adj_open"].tolist(),
        closes=closes,
        raw_opens=prices["open"].tolist(),
        signals=signals,
        start_day=find_start_day(days, signals),
        rate_days=rate_days,
        rates=snapshot.rates["sek_per_usd"].tolist(),
        doubtful_days=doubtful_days,
        yearly_interest_rate=config.yearly_interest_rate,
        max_fx_age_days=config.max_fx_age_days,
        moving_average_days=config.moving_average_days,
    )


def simulate_run(
    market: Market, name: str, starting_sek: float, costs: Costs
) -> RunResult:
    """Run the strategy and buy-and-hold with the same money and costs."""
    first_rate = find_rate(
        market.rate_days, market.rates, market.start_day, market.max_fx_age_days
    )
    starting_usd = sek_to_usd(starting_sek, first_rate, costs.exchange_fee_rate)
    first_fee = starting_sek / first_rate * costs.exchange_fee_rate

    strategy = _simulate_portfolio(
        market, market.signals, starting_sek, starting_usd, first_fee, costs
    )
    benchmark = _simulate_portfolio(
        market,
        buy_and_hold_signals(len(market.days)),
        starting_sek,
        starting_usd,
        first_fee,
        costs,
    )
    return RunResult(
        name=name,
        starting_sek=starting_sek,
        starting_usd=starting_usd,
        costs=costs,
        strategy=strategy,
        benchmark=benchmark,
        conditions=check_criterion(strategy.usd, benchmark.usd),
    )


def _simulate_portfolio(
    market: Market,
    signals: list[Signal | None],
    starting_sek: float,
    starting_usd: float,
    first_exchange_fee: float,
    costs: Costs,
) -> PortfolioResult:
    backtest = run_backtest(
        market.days,
        market.opens,
        market.closes,
        signals,
        market.start_day,
        starting_usd,
        costs,
        market.yearly_interest_rate,
    )
    days = []
    usd_values = []
    for daily in backtest.daily_values:
        days.append(daily.day)
        usd_values.append(daily.value)
    sek_values = daily_values_in_sek(
        days,
        usd_values,
        market.rate_days,
        market.rates,
        costs.exchange_fee_rate,
        market.max_fx_age_days,
    )
    rate = market.yearly_interest_rate
    return PortfolioResult(
        backtest=backtest,
        usd=calculate_metrics(starting_usd, days, usd_values, rate),
        sek=calculate_metrics(starting_sek, days, sek_values, rate),
        final_usd=usd_values[-1],
        final_sek=sek_values[-1],
        trades=summarize_trades(backtest.portfolio.trades),
        exchange_fees_usd=first_exchange_fee + usd_values[-1] * costs.exchange_fee_rate,
        flagged=flag_trades(backtest.portfolio.trades, market.doubtful_days),
    )


def doubted_trade_days(run: RunResult, doubted_days: tuple[date, ...]) -> list[date]:
    """Days in the list on which the strategy or buy-and-hold traded."""
    found = []
    for day in doubted_days:
        traded = False
        for result in [run.strategy, run.benchmark]:
            for trade in result.backtest.portfolio.trades:
                if trade.trade_day == day:
                    traded = True
        if traded:
            found.append(day)
    return found


def use_close_on_days(market: Market, days: list[date]) -> Market:
    """A copy of the market where trades on these days use the close."""
    opens = market.opens.copy()
    raw_opens = market.raw_opens.copy()
    for day in days:
        i = market.days.index(day)
        # Keep the same raw/adjusted ratio for the shown raw price.
        raw_opens[i] = raw_opens[i] * market.closes[i] / opens[i]
        opens[i] = market.closes[i]
    return replace(market, opens=opens, raw_opens=raw_opens)


def find_round_trips(trades: list[Trade]) -> list[RoundTrip]:
    """Pair each purchase with the sale that follows it."""
    round_trips = []
    purchase = None
    for trade in trades:
        if trade.side == BUY:
            purchase = trade
        elif purchase is not None:
            paid = purchase.value + purchase.fee
            profit = trade.value - trade.fee - paid
            round_trips.append(RoundTrip(purchase, trade, profit, profit / paid))
            purchase = None
    return round_trips
