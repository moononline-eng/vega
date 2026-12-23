# Conclusion: the 200-day strategy failed

2026-12-22

## What was tested

Hold SPY when its close is above its 200-day average, otherwise hold US dollars.
Trades are made at the next day's open. The strategy was compared with buying SPY
once and keeping it, from 1993-11-12 to 2021-12-31, with 10,000 SEK, after costs.

The success criterion was written down before any result was seen.

## The result

| USD, after costs | Strategy | Buy-and-hold | Needed | |
|---|---|---|---|---|
| Max drawdown, relative | 30.26% | 55.19% | at most 38.63% | PASS |
| Yearly return | 7.51% | 10.63% | at least 8.63% | **FAIL** |
| Sharpe ratio | 0.651 | 0.629 | above 0.629 | PASS |
| Max drawdown, absolute | 30.26% | | at most 40% | PASS |

All four were required, so the strategy failed. It is not traded, and the locked
data from 2022 onward was not used.

## Why it failed

The strategy earned 3.13 percentage points less per year than buy-and-hold.
- **Most of the gap is the strategy itself.** Without any costs it was still 2.35
  points behind. It avoided much of the large falls, but was also in cash, earning
  0%, during parts of the recoveries.
- **Costs added the rest.** It made 185 trades from signals, against one for
  buy-and-hold. Many were short: 71 of 93 completed trades lost money.

## What we learned

- Lower risk had a price. The largest fall was much smaller, but the final value was
  less than half of buy-and-hold's.
- A small account suffers most from the minimum fee. With 1,000 SEK, costs reduced
  the final value by 64%.
- Currency matters. The largest fall was 30.26% in USD but 40.69% in SEK, above the
  40% limit. Future strategies will be judged in both currencies.
- Setting the criterion first made the decision clear. A higher Sharpe ratio and a
  smaller fall could otherwise have been presented as a success.

This is one rule on one fund over one period. It does not show that every similar
strategy fails. See [weaknesses](weaknesses.md) and
[all results](experiments.md).

## Johan's conclusion
- Vega tried to avoid big crashes. It owned the ETF while the price was above its 200-day average and held cash when it wasn't
- It avoided much of the crashes. Its worst fall was 30%, against 55% for buy-and-hold, but it made less money (7.5% a year instead of 10.6%)
- It made less because Vega always reacts late. If the price falls from 110 to 95, below the average of 100, Vega sells at about 95. The price recovers to 105, above the average, and Vega buys back at about 105.
- I believe the results because the code was heavily tested, and a separate calculation gave the same answer.
- I did not expect agents in agentic software engineering to handle so much research and work for you. 

Johan's guess, 2026-12-23, before step C:
Claude has a small edge, because it may notice details that some
analysts miss. The edge is not strong, because markets are hard to
predict. The test may be unable to confirm it.