# Vega

Vega is a personal research project in Python. It asked two questions about US stocks,
and set the rules for judging each answer before seeing any result.

| Study | Question | Answer |
|---|---|---|
| 1 | Does a simple trading rule beat buying an index fund and keeping it? | **No.** It failed its success criterion |
| 2 | Can Claude, an AI model, read earnings reports and predict which shares beat the market? | **No strong edge found** |

Vega only studies the past, with simulated money. It can't place orders or connect to a
broker.

**This is not financial advice.** Don't use it to decide what to buy or sell.

**Who made it:** an AI agent, Claude Code, wrote the code. Johan Georgescu directed the
work, set the success criterion and approved each step, with help from an AI advisor.

# Study 1: a simple trading rule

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

## How it was kept honest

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

# Study 2: can Claude read earnings reports?

Companies publish a press release about their results every quarter. Claude Haiku 4.5
scored each release from -10 (very negative) to +10 (very positive), seeing only its text.
The question was whether the score predicted if the share would beat SPY over the next 5
trading days.

## The result: no strong edge

![Average return for five groups of scores](docs/llm/result.png)

- **The link was close to zero.** The correlation was +0.007, where 0 means no link and 1 a
  perfect one. The 95% interval was -0.065 to +0.080.
- **Low scores did as well as high ones.** The averages don't rise from left to right.
- **It was close to "inconclusive".** The interval had to end below 0.08, and it only just
  did. A small edge can't be ruled out.

2,454 reports from August 2025 to late 2026 were used, all published after the model's
training data ends, so it could not remember what happened.

Read more: [full result and weaknesses](docs/llm/result.md),
[rules set beforehand](docs/llm/real_test.md), [design](docs/llm/design.md).

# Run it yourself

## Study 1, free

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

## Study 2, some commands cost money

The tests need no account or key. Commands that fetch reports or call Claude read two
values from a file called `.env`:

1. Copy `.env.example` to `.env`.
2. `SEC_CONTACT`: your name and email. The US regulator SEC asks for this from programs
   that download reports. It is sent only to SEC.
3. `VEGA_ANTHROPIC_API_KEY`: your own key from Anthropic. Needed only to call Claude.

Git ignores `.env`. **Never commit it or share it.**

**These commands use your key and cost real money:**

| Command | What it cost here |
|---|---|
| `run_pilot.py --trial` or `--paid` | $0.73 for the whole pilot |
| `run_first_batch.py --paid` | $0.14 |
| `run_real_test.py --score` | $15.46 |

Without these options, the first two only prepare and estimate, and the third does nothing.
The approvals from the original run are still in the code, so **`--score` is not locked for
you**. The program has a spending limit, but set one in your Anthropic account too.

The downloaded reports, scores and prices are not included, so the exact result can't be
recreated from this repo alone.

# Where things are

| Path | Contents |
|---|---|
| `config.toml` | Money, costs and other settings |
| `vega/` | Code for study 1, one file per job |
| `vega_llm/` | Code for study 2: reports, scoring, spending limit and judging |
| `tests/` | The tests |
| `docs/evaluation.md` | Study 1: the success criterion and exact definitions |
| `docs/llm/` | Study 2: design, rules, result and weaknesses |
| `docs/architecture.md` | Design decisions and reasons |
| `docs/data_snapshots.md` | Study 1: the data used and its quality |
| `CLAUDE.md` | The rules the AI agent had to follow |

**Status:** both studies are finished. No further work has started.

# License

[MIT](LICENSE). Study 2 also uses VADER, a word list and program by C.J. Hutto, under its
[own MIT license](licenses/VADER.txt).
