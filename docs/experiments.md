# Experiments

Every strategy variant that is tried is logged here, including failures.

## Strategy variants

| # | Strategy | Data | Status |
|---|---|---|---|
| 1 | Hold when the close is above its 200-day average, otherwise cash | Development, through 2021 | Not run yet |

The main run uses 10,000 SEK, normal costs and 0% interest. Only this run, in
USD, is judged by the criterion in `evaluation.md`.

## Robustness checks

These are not tuning. They use the same strategy, are never used to change it,
and do not decide the outcome.

| Run | Capital | Costs | Question | Status |
|---|---|---|---|---|
| Small account | 1,000 SEK | Normal | How much is lost to costs at the planned size of the first live test? | Not run yet |
| Larger account | 100,000 SEK | Normal | How much does the minimum fee hurt a small account? | Not run yet |
| Double costs | 10,000 SEK | All four doubled | How sensitive is the result to costs? | Not run yet |
