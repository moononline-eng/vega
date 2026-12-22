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
- **If the locked test fails, we do not trade this strategy.**

## Exact reading of the limits

Written by the coding agent, to leave no room for interpretation later:

| Rule | Passes when |
|---|---|
| 1 | strategy drawdown <= 0.70 x buy-and-hold drawdown |
| 2 | strategy yearly return >= buy-and-hold yearly return - 0.020 |
| 3 | strategy Sharpe > buy-and-hold Sharpe (equal is a fail) |
| 4 | strategy drawdown <= 0.40 |

Unrounded numbers are compared. If a number cannot be calculated, the rule fails.

## Results

None yet.
