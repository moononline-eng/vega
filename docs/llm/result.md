# Result of the real test: NO STRONG EDGE

Run once on 2026-12-23 with `claude-haiku-4-5-20251001`, prompt version 2, and rules fixed before
any score was joined with a return (`real_test.md`). All intervals are 95%. Returns are over 5
trading days, minus SPY, before costs.

**What it means:** a correlation of 0.08 or more is unlikely. It does not prove that there is no
edge at all: a smaller one, up to just under 0.08, still fits the data.

**It was close.** The rule requires the whole interval to be below 0.08. The upper end is just
below it, and is shown as 0.080 when rounded. With weeks in pairs, a figure that was
decided beforehand never to count, the upper end is 0.093. By that measure alone, the
outcome would have been inconclusive.

## The three rules for "edge found"
| Rule | Number | Interval | Required | |
|---|---|---|---|---|
| a) Correlation between score and return | +0.007 | -0.065 to +0.080 | interval above 0 | FAIL |
| b) The same beyond the first reaction and both word lists | +0.013 | -0.066 to +0.092 | interval above 0 | FAIL |
| c) Average return of the top 20% | +0.67% | -0.24% to +1.58% (does not decide) | at least 0.5% | PASS |

Rule c passed, but means little here. The lowest 20% did just as well, and the average of all
reports was +0.42%.

## Each predictor by itself
| Predictor | Correlation | Interval |
|---|---|---|
| Claude | +0.007 | -0.065 to +0.080 |
| First market reaction | +0.003 | -0.057 to +0.062 |
| Our word list | -0.014 | -0.058 to +0.030 |
| VADER | -0.018 | -0.052 to +0.016 |

All four intervals include 0. The test does not show that Claude is better than the others.

## Five groups by score
![Average return of five groups](result.png)

| Group | Scores | Average | Interval |
|---|---|---|---|
| 1, lowest | -8 to +2 | +0.68% | -1.12% to +2.48% |
| 2 | +2 to +5 | +0.29% | -1.11% to +1.69% |
| 3 | +5 to +6 | -0.06% | -1.07% to +0.94% |
| 4 | +6 to +7 | +0.54% | -0.60% to +1.67% |
| 5, highest | +7 to +9 | +0.67% | -0.24% to +1.58% |

If the scores worked, the averages would rise from group 1 to group 5. They don't. Reports with the
same score at a border are shared between both groups. The chart is descriptive only.

## The guesses
`guesses.md` was committed before the test. Johan's small edge was not confirmed, but is not ruled
out either. The advisor chat guessed the outcome, "no strong edge". Its reason, that the news is
already in the price at the open, was not tested.

## Missing reports
39 of 2,493 (1.56%), below the 5% limit. 2,454 reports in 71 weeks were used.

- **No price history** (no ticker at SEC today, 17): ExxonMobil 4, AvalonBay Communities 4,
  Electronic Arts 3, Hologic 2, Dayforce 2, Kellanova 1, Coterra 1.
- **Prices missing on needed days** (17): MarketAxess 6, Kenvue 6, Bio-Techne 4, AES 1.
- **No usable text** (5): Warner Bros. Discovery 5.

If companies that are never or seldom counted are included, up to about 8% could be absent. The
known errors for ExxonMobil and Warner Bros. Discovery were left as they are, as the user decided.

## Known weaknesses
- **Few independent weeks.** Most reports come in a few busy weeks each quarter, so 71 weeks
  count as about 25 equal ones. That makes the intervals wide.
- **Small edges are easily missed.** In the simulations before the test, a true correlation of 0.05
  gave "no strong edge" in about 25% of the tests, and 0.08 in about 3%.
- **One period.** Reports from August 2025 to late 2026. Other markets may differ.
- **One model, one prompt, one call per report.** Larger models were not tested.
- **Missing companies are not random.** Many were bought or have an unusual file format.
- **The scores are bunched together.** Most are clearly positive, so many reports share a score.
- **SPY is a rough comparison.** It is dominated by the largest companies, while each report
  counts equally here. Sector and company size are not adjusted for.
- **Prices from one free source**, checked for errors but not against a second source.
- **Text quality.** A few reports lost their table layout, and the word lists see no tables.
- **Costs are not included.** They would only make trading results worse.

## Proof that nothing was changed
- Answers: `answers_copy`, SHA-256 in `real_test.md`. Prices: `prices_copy`, the same.
- Full output, `data_llm/real_test/result.txt`:
  `160428d5fe5b13009b95bae2465a5cea75331fa232ffc8b18f467a16ffb50438`.

No other periods, groups, models or rules are tested afterwards.
