# Vega

Vega is a personal research project in Python. It tests whether a simple trading
rule would have done better than just buying a US stock index fund and keeping it.

**The answer for the first rule was no.** It failed the success criterion that was
set before the test, so it is not traded.

Vega is a backtester: it replays history with simulated money. It cannot place
orders or connect to a broker. Nothing here is investment advice.

## What was tested

The fund is SPY, which follows the S&P 500 index of large US companies.

- **Strategy:** own SPY when its closing price is above its average over the last
  200 trading days. Otherwise hold US dollars.
- **Comparison:** buy SPY once and keep it ("buy-and-hold").

Both started with 10,000 SEK on 1993-11-12 and ended on 2021-12-31. Both paid
simulated brokerage fees, spread and currency exchange fees.

## The result: failed

![Strategy vs buy-and-hold, 1993 to 2021](docs/development_chart.png)

| In USD, after costs | Strategy | Buy-and-hold |
|---|---|---|
| Final value of $1,207 | $9,248 | $20,733 |
| Yearly return | 7.51% | 10.63% |
| Largest fall from a peak | 30.26% | 55.19% |
| Sharpe ratio (return compared with how much it varies) | 0.651 | 0.629 |

All four conditions had to pass:

| Condition | Result |
|---|---|
| Largest fall at least 30% smaller than buy-and-hold's | PASS |
| Yearly return at most 2 percentage points lower | **FAIL** (3.13 points lower) |
| Higher Sharpe ratio | PASS |
| Largest fall at most 40% | PASS |

The strategy fell less in the big crashes but gave up too much return. Costs were
not the only reason: without any costs it would still have failed.

Data from 2022 onward was set aside for one final test. Since the strategy failed
the first test, that data was not used.

Read more: [conclusion](docs/conclusion.md), [all results](docs/experiments.md),
[known weaknesses](docs/weaknesses.md).

## A second question: can Claude read earnings reports?

This was separate research, without any trading. Claude Haiku 4.5 read 2,454 earnings press
releases and scored each from -10 to +10. The question was whether the score predicted if
the share would beat SPY over the next 5 trading days.

**The answer was "no strong edge".** The correlation was +0.007, where 0 means no link. A small
edge can't be ruled out. See [the full result](docs/llm/result.md).

## How the first test was kept honest

- The success criterion was written down before any result was seen.
- A decision made after the market closes is traded at the next day's opening price.
  Tests check that changing future prices never changes past decisions.
- Nothing was tuned afterwards, and failures stay in the log.
- The code refuses data from 2022 onward unless a flag is set.
- The tests use made-up prices and hand-calculated examples. The code was also broken
  on purpose to check that the tests notice.
- The final numbers were recalculated with separate code.

The results still have limits. For example, taxes are ignored, the fees are
placeholders and the prices come from one free source.

## Run it yourself

Windows PowerShell with Python 3.13:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-lock.txt
.\.venv\Scripts\python -m pytest             # run the tests
.\.venv\Scripts\python download_data.py      # download prices through 2021
.\.venv\Scripts\python check_data.py         # check the data
.\.venv\Scripts\python run_backtest.py       # run the backtests
```

The reports are saved in `output/`. Price data is not included in this project. A new
download can differ very slightly from the one used here, because the source rescales
old prices after each dividend.

## Where things are

| Path | Contents |
|---|---|
| `config.toml` | Money, costs and other settings |
| `vega/` | The code, one file per job |
| `tests/` | The tests |
| `docs/evaluation.md` | The success criterion and exact definitions |
| `docs/architecture.md` | Design decisions and reasons |
| `docs/data_snapshots.md` | The data used and its quality |

**Status:** the first milestone, a backtester that can be trusted, is finished,
and so is the research on earnings reports. No further work has started.
