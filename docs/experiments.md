# Experiments

Every strategy variant that is tried is logged here, including failures. Entries
are never removed or replaced.

## Strategy variants

| # | Strategy | Data | Date | Result |
|---|---|---|---|---|
| 1 | Hold when the close is above its 200-day average, otherwise cash | Development, 1993-11-12 to 2021-12-31 | 2026-12-22 | **FAILED** condition 2 |

## Variant 1: 200-day average, FAILED

Code: commit `2850580`. Data: snapshot `development-2026-12-22`. This was the first
and only strategy run on real data. Neither the strategy, the settings nor the
criterion was changed afterwards.

### Main run: 10,000 SEK, judged in USD

| | Strategy | Buy-and-hold |
|---|---|---|
| Total return | 666.06% | 1,617.36% |
| Yearly return | 7.51% | 10.63% |
| Sharpe ratio | 0.651 | 0.629 |
| Max drawdown | 30.26% | 55.19% |
| Start, after exchange fee | $1,207.26 | $1,207.26 |
| Final value | $9,248.31 | $20,733.02 |
| Trades from signals + final sale | 185 + 1 | 1 + 1 |
| Total costs, including exchange fees | $688.03 | $79.01 |
| Flagged trades | 1 | 0 |

| Condition | Limit | Strategy | Result |
|---|---|---|---|
| 1. Drawdown vs buy-and-hold | at most 38.63% | 30.26% | PASS |
| 2. Yearly return | at least 8.63% | 7.51% | **FAIL** |
| 3. Sharpe ratio | above 0.629 | 0.651 | PASS |
| 4. Absolute drawdown | at most 40% | 30.26% | PASS |

**Consequence, by the rule in `evaluation.md`:** the locked test is not run and the
strategy is not traded.

![Strategy vs buy-and-hold](development_chart.png)

The planned 40% stop is not included.

### Robustness checks

These are not tuning and do not decide the outcome. Strategy results, with
buy-and-hold in brackets. The last column is how much smaller the final SEK value
is than without any costs.

| Run | USD yearly return | USD Sharpe | USD max drawdown | Strategy costs | Lost to costs |
|---|---|---|---|---|---|
| Main, 10,000 SEK | 7.51% (10.63%) | 0.651 (0.629) | 30.26% (55.19%) | $688.03 | 18.91% (0.72%) |
| Small account, 1,000 SEK | 4.41% (10.61%) | 0.410 (0.628) | 46.16% (55.19%) | $190.95 | 64.40% (1.44%) |
| Larger account, 100,000 SEK | 7.51% (10.63%) | 0.651 (0.629) | 30.26% (55.19%) | $6,880.30 | 18.91% (0.72%) |
| Doubled costs, 10,000 SEK | 6.73% (10.63%) | 0.591 (0.629) | 33.26% (55.19%) | $1,213.58 | 34.24% (1.43%) |
| No costs (reference) | 8.29% (10.64%) | 0.710 (0.630) | 27.12% (55.19%) | $0.00 | 0% |

| Run | SEK yearly return | SEK Sharpe | SEK max drawdown | Final SEK |
|---|---|---|---|---|
| Main, 10,000 SEK | 7.83% (10.97%) | 0.545 (0.592) | 40.69% (52.23%) | 83,430 (187,034) |
| Small account, 1,000 SEK | 4.72% (10.94%) | 0.364 (0.591) | 59.27% (52.23%) | 3,663 (18,567) |
| Larger account, 100,000 SEK | 7.83% (10.97%) | 0.545 (0.592) | 40.69% (52.23%) | 834,298 (1,870,344) |
| Doubled costs, 10,000 SEK | 7.03% (10.94%) | 0.498 (0.591) | 45.38% (52.23%) | 67,653 (185,689) |
| No costs (reference) | 8.64% (11.00%) | 0.591 (0.593) | 35.66% (52.23%) | 102,885 (188,387) |

"Close on doubted days" was not run, because no trade happened on 1997-10-28 or
2001-09-17.

### Observations

- Costs are not the only reason for the failure. Even without any costs the yearly
  return is 2.35 points below buy-and-hold's, which is more than 2.0.
- 71 of 93 completed trades lost money. The gains come from a few long trades.
- The strategy was in cash on 22.6% of the days.
- The minimum fee never applied with 10,000 SEK, because the smallest trade was
  $1,123. That is why the 100,000 SEK run has the same percentages. With 1,000 SEK
  it applied to every trade.
- The one flagged trade is the sale on 2000-05-24 (open equals previous close).

### Checks

All results were recalculated with separate code that uses no Vega modules, and
matched. A second run gave identical files.
