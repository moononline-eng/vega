# Architecture and design decisions

These are the decisions approved for milestone 1. Settings, data, validation,
the strategy signal, execution, the backtest loop, currency, metrics and the
success check and the report exist. Update this file when a decision changes.

## Modules

| Module | Job |
|---|---|
| `config.py` | Load and check settings |
| `data.py` | Download, cache and load prices and rates; enforce the 2022 lock |
| `validation.py` | Find missing, duplicate, zero or extreme values |
| `strategy.py` | Turn closing prices into "hold" or "cash" |
| `costs.py` | Hold all four costs together, so they are always scaled together |
| `execution.py` | Turn a decision into a trade with price, spread and fee |
| `backtest.py` | Step through the days; same code for strategy and benchmark |
| `currency.py` | Convert between SEK and USD |
| `metrics.py` | Calculate return, Sharpe ratio and drawdown |
| `evaluation.py` | Check the user's success criterion |
| `runs.py` | Put the modules together for one run of strategy and benchmark |
| `report.py` | Write the summary, trade list and chart |

The strategy only sees prices and only returns a decision. It knows nothing
about brokers, fees or account size, so the same code can later run in paper and
live trading. A risk module will later sit between strategy and execution. It is
not built or stubbed now.

## Data

**Sources.** SPY comes from Yahoo and USD/SEK from the Riksbank
(`SEKUSDPMI`). Both are free and go back to 1993. Weaknesses:
- Yahoo is an unofficial source. It can change or stop without warning, and
  early opening prices may be of poor quality.
- The Riksbank gives one reference rate per day, not a price anyone can trade
  at, and has no rate on Swedish holidays.

**Adjusted open.** Yahoo adjusts only the close for dividends. We calculate
`adjusted open = open * adjusted close / close`. Without this, open and close
would be on different scales and every dividend would create a false return.

**One download is one snapshot; two are never joined.** When a dividend is paid,
Yahoo rescales *all* earlier adjusted prices. The same day therefore has
different adjusted prices in downloads made at different times.

Example: a price is 100 on every day, then a dividend of 1 is paid. A download
made before the dividend shows the earlier days as 100. A download made after
shows them as 99. Joining old rows from the first with new rows from the second
creates a step from 100 to 99 that never happened to an investor. It would give
a false return and distort the 200-day average on either side of the join.

So the locked test downloads the full history again as one new snapshot. Within
one snapshot, rescaling all earlier prices by the same factor changes neither
the returns nor whether a close is above its average.

**Reproducibility.** A snapshot is never silently overwritten, and its SHA-256
hash is recorded in `docs/data_snapshots.md`. The loader refuses a file that was
changed after the download. `config.toml` names the snapshot to use. Data files are not in git, because the prices are not ours to
publish.

**Bad data stops the run.** Missing NYSE days, duplicates and zero prices are
errors. Nothing is filled in, because an invented price gives an invented result.
- Daily moves above 15% stop the run. There is no way to approve one yet,
  because the development data has none. If one appears, the run stays stopped
  until the user has reviewed it and an approval list has been added.
- Daily moves above 7% are listed for review without stopping the run. Only the
  user reviews them.
- Moves are measured on adjusted prices in three ways: close to close, previous
  close to open, and open to close. The last two catch a single bad open.
- Open or close outside the day's low and high is reported, not fixed, and does
  not stop the run. So is a bad high, low or volume, which are never traded on.
- Yahoo's adjusted close is checked against its own dividend list. The
  adjustment should change only on dividend days, and by the right amount.

**NYSE days** come from `pandas_market_calendars`. A simple weekday check would
miss holidays and special closures such as 11 to 14 September 2001.

## Locked test set

Data from 2022 onward is locked, so there is one honest final test.
- The normal download stops at 2021-12-31, so locked prices are not on disk.
- `download_data.py` has no option for downloading locked data.
- The loader also refuses later dates unless an explicit flag is given. It checks
  the dates in the files, not only the snapshot's description.
- The lock date will be a constant in the code, not a setting, so editing
  `config.toml` cannot unlock the data.
- In the locked test, pre-2022 prices only warm up the 200-day average. Both
  portfolios start on the first trading day of 2022. The decision for that day's
  open uses the last close of 2021, so there is no look-ahead.
- The success criterion is in `docs/evaluation.md`, written down before any
  strategy result was seen. Choosing it afterwards would let the results influence it.

The test is not fully blind: the user and the coding agent both know roughly how
markets behaved after 2021.

## Strategy and timing

- Hold when the close is strictly above its 200-day average, otherwise cash.
  The average includes the current day's close.
- Before there are 200 closes there is no signal at all (`None`), which is not
  the same as a decision to be in cash.
- "Above" means more than 0.0000001% above. Computers store most decimals with a
  tiny error, so without this margin a close equal to its average could count as
  above. The margin is far smaller than one cent and is not a setting to tune.
- Each average is summed from scratch instead of with a running pandas average.
  A running average can carry small errors over from old prices. It is slower,
  but fast enough for daily data.
- An invalid close stops the calculation instead of giving a signal.
- A signal from day T's close trades at the open of day T+1. The close is not
  known until the market has shut, so trading at that close would be look-ahead.
- In development, the first signal uses the 200th close. Both portfolios start
  at the next open.

## Money

- **Fractional shares, all-in.** Adjusted prices are not the prices people paid,
  so a whole number of adjusted shares would have no real meaning.
- **Spread.** Half the spread is paid when buying and half when selling.
- **Fee.** The brokerage rate times the trade value, but at least the minimum
  fee. The amounts are placeholders, not quotes from a real broker. An all-in
  purchase includes the fee, so cash reaches exactly zero and never goes below.
- **Too little money.** If the fee cannot be paid, the order is skipped and
  recorded with its reason. If the signal stays the same, it is tried again the
  next day, and recorded again if it fails.
- **No change, no trade.** Hold while holding, or cash while in cash, costs
  nothing.
- **Order timing.** Every order carries its signal day and trade day. Execution
  refuses an order whose trade day is not after its signal day. The last day's
  signal has no next open, so it gives no order.
- **Final sale.** Both portfolios sell at the last close and pay costs, because
  converting back to SEK implies selling. It is labelled separately, since the
  strategy did not decide it.
- **Cash interest.** Default 0%, the yearly rate divided by 365 for each calendar
  day, so a normal weekend counts as three days. It is added each trading day,
  before that day's trade, and later earns interest itself. This probably
  understates the strategy in years when interest rates were higher.
- **Dividends** are reinvested without cost or tax. All taxes are ignored.
- **SEK.** The exchange fee is paid once at the start and once at the end. Daily
  SEK values use the latest rate on or before that date, at most 5 days old, so
  a later rate is never used.
- **Metrics** are defined exactly in `docs/evaluation.md`. A metric that cannot be
  calculated is `None` in the code and "cannot be calculated" in text, never 0,
  because a false 0 looks like a real result.
- **Success limits** are constants in `evaluation.py`, not settings, because they
  must not change after any strategy result is shown.

## The backtest loop

Buy-and-hold is a strategy that always says hold, run through the same code as
the real strategy. Any difference between them therefore comes from the signals.

Each day, in this order:
1. Add interest on cash held since the previous trading day.
2. At the open, trade on the previous day's signal.
3. On the last day only, sell everything at the close.
4. Record cash, shares, close and account value.

The first day starts with the full starting cash, so its result already includes
the purchase cost. The last day's value is recorded after the final sale, so it
includes the sale cost.

## Doubtful trading days

Some opening prices look unreliable (see `docs/data_snapshots.md`). The backtest
will flag every trade made on a day where the raw open equals the previous raw
close, or that is on the list of moves above 7%, and report how many there were.
Flagged trades are still made: removing them afterwards would change the strategy
using knowledge it did not have.

The user has reviewed all large moves in the development data and doubts two
opening prices (see `docs/data_snapshots.md`). They are listed in `config.toml`.
The prices stay unchanged. If a trade happens on such a day, an extra run uses the
day's close for that trade. The signals only use closes, so they stay the same.

## Safety

### Permanent rules
- Only use money that is in the account. No margin, loans or credit, in any
  currency. Cash never goes below zero, including all costs.
- No short selling, options, futures, certificates or leveraged ETFs.
- Vega never deposits or transfers money. Only the user does that.

Reason: without borrowing or short selling, Vega cannot lose more than the money
in its account.

`execution.py` enforces the first two in the backtest. A purchase that costs more
than the cash, fees included, or a sale larger than the holding is refused with a
`SafetyError` that stops the run. The checks are in the only two functions that
change the holdings, so no order can go around them.

### Planned for live trading (not built)
- Require a cash account. Refuse to start if borrowing is possible or cannot be
  ruled out.
- Buy only with limit orders that fit within settled cash, fees included.
- At most 50% of the user's total money goes to Vega. The rest stays outside its
  account and never tops it up after losses.
- Alert the user if the account falls 20% from its starting value. At 40%, sell
  everything, stop trading and wait for the user's decision.
- **The 40% stop is not a guarantee.** Prices can drop overnight, when no sale is
  possible, so the real loss can be larger than 40%.
- Live trading may require whole shares. A 1,000 SEK account might then be unable
  to buy even one share, or have to leave much of its money in cash.

**The backtest does not include the 40% stop.** The report will say so. The stop
measures the fall from the starting value, while max drawdown measures the fall
from the highest value so far, so the two are not the same number.

## Runs

| Run | Capital | Costs | Purpose |
|---|---|---|---|
| Main | 10,000 SEK | Normal | The result |
| Small account | 1,000 SEK | Normal | How much is lost to costs at the planned size of the first live test |
| Larger account | 100,000 SEK | Normal | How much the minimum fee hurts a small account |
| Double costs | 10,000 SEK | All four doubled | How sensitive the result is to costs |

The first live test uses 1,000 SEK to test the software, not profitability. The
minimum fee weighs heavily there: $1 on a trade of about $100 is about 1%.

One reference run without any costs is only used to measure how much the costs
reduce the final value in the other runs.

The last three are robustness checks, not tuning. They are logged in
`docs/experiments.md` and never used to change the strategy.

## Environment

`requirements.txt` lists the packages Vega uses directly.
`requirements-lock.txt` pins every installed package, including indirect ones.
Install from the lock file to recreate the environment. It was made on Windows
with Python 3.13.

## Settings

Settings are in `config.toml`, which Python can read without an extra package.
Missing, misspelled, unknown or unreasonable settings stop the program. A
misspelled fee that was silently ignored would make every result wrong.

## The git history was rewritten once
On 2026-12-23 the user rewrote the first 50 commits, only to replace their email address
with GitHub's no-reply address. Every commit number changed. The files, dates, names and
messages did not: all 50 were compared with the originals. Two references to old commit
numbers, in `experiments.md` and `llm/real_test.md`, were corrected afterwards.
