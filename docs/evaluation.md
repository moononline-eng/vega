# Success criterion

Set by the user on 2026-12-22, before any strategy result on real data existed.
It must not change after any strategy result is shown.

Vega succeeds only if ALL of these hold:

1. **Drawdown compared with buy-and-hold:** max drawdown is at least 30% smaller
   than buy-and-hold's. This is relative, so a 50% fall becomes at most 35%.
2. **Yearly return:** at most 2.0 percentage points lower than buy-and-hold's.
3. **Sharpe ratio:** higher than buy-and-hold's.
4. **Absolute drawdown:** max drawdown is at most 40%. Reason: the user accepts
   losing at most 20% of their total money, and at most half of it will ever be
   given to Vega.

## How it is judged

- In USD, after costs, with 10,000 SEK starting capital and 0% cash interest.
- SEK results and all other runs are reported but do not decide the outcome.
- The same criterion is used for the development data and the locked test.
- **If the development data fails any condition:** log the failure, do not run
  the locked test, and do not trade the strategy.
- **If the development data passes:** the locked test is run once, and only when
  the user says so.
- **If the locked test fails, we do not trade this strategy.**

## Exact reading of the limits

Written by the coding agent and approved by the user:

| Rule | Passes when |
|---|---|
| 1 | strategy drawdown <= 0.70 x buy-and-hold drawdown |
| 2 | strategy yearly return >= buy-and-hold yearly return - 0.020 |
| 3 | strategy Sharpe > buy-and-hold Sharpe (equal is a fail) |
| 4 | strategy drawdown <= 0.40 |

Unrounded numbers are compared. If a number cannot be calculated, the rule fails.
Differences below 0.000000000001 count as equal, because computers store most
decimals with a tiny error. Without this, a result exactly at a limit could fail.

## Definitions

Written before the metrics were coded. Strategy and buy-and-hold use the same
definitions.

**Values.** The first value is the starting cash, so the first day's costs and
price moves count. Then comes one value per trading day: cash + shares x close.
The last day's value is the value after the final sale.

**Total return.** Last value / first value - 1.

**Yearly return.** (last value / first value) ^ (1 / years) - 1, where years is
the number of calendar days from the first to the last trading day of the
period, divided by 365.25.

**Max drawdown.** The largest fall from an earlier peak: the maximum of
1 - value / highest value so far. The starting cash can be the peak. It is shown
as a positive number. Falls during a day are not seen, only closing values.

**Sharpe ratio.** For each day: value / previous value - 1, minus what cash earned
since the previous value (yearly cash rate x calendar days / 365, the same as the
interest in the backtest). The first day runs from its open to its close, so cash
earns nothing. Then: average / sample standard deviation x square root of 252.
"Sample" means dividing by the number of returns minus one.

**USD results** start from the dollars left after the first exchange, so they do
not include exchange fees.

**SEK results** start from the SEK amount before the first exchange. Each daily
value is the USD value times the latest USD/SEK rate on or before that day. The
last value is after the second exchange fee. Both exchange fees are therefore
included. The same cash rate is used for the Sharpe ratio as in USD.

**When a metric cannot be calculated** it is reported as "cannot be calculated",
never as 0:
- All metrics need at least two values, counting the starting cash.
- Yearly return also needs at least one calendar day between first and last day.
- Sharpe also needs at least two daily returns that are not all the same.
- With constant values, return and drawdown really are 0, but Sharpe cannot be
  calculated.
- If a USD/SEK rate is missing or too old, the run stops with an error.

## Results

**Development data, 2026-12-22: FAILED condition 2.** The yearly return was 7.51%,
and at least 8.63% was needed. Conditions 1, 3 and 4 passed. Details are in
`experiments.md`.

By the rule above, the locked test is not run and the strategy is not traded.

## Future strategies

Decided by the user on 2026-12-22, after the result above. It does not change that
result or the criterion used for it.

- Judge the criterion in SEK as well as USD. Reason: the user's money is in SEK, and
  the failed strategy's max drawdown was 30.26% in USD but 40.69% in SEK.
- The user decides the exact criterion for each new strategy, in both currencies,
  before any of its results are seen.
