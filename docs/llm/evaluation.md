# LLM research: how the real test is judged

**Status:** draft. Before the real test, the user approves a written success
criterion, the final prompt and ONE model. None of them may change after results.

## Measurements
- **Return:** buy at the first market open after SEC accepted the report. Sell at the
  close of the 5th trading day, counting the entry day as day 1. Subtract SPY's return
  over exactly the same period.
- **Main measure:** rank correlation between the score and that return, with a 95%
  interval that accounts for many reports sharing a date.
- **Baselines:** Claude must beat BOTH VADER and our own word list.

## Three possible outcomes

| Outcome | Meaning |
|---|---|
| **Edge found** | Every condition in the success criterion holds, including beating both baselines |
| **No useful edge** | The whole 95% interval lies below the smallest correlation that would be useful |
| **Inconclusive** | Anything else: the data can't tell |

**"Not significant" must never be reported as "no edge".** With few reports, a real
edge can easily fail to show up. "No useful edge" needs evidence that any edge is too
small to matter.

## Still to be decided by the user, before any returns are calculated
- the success criterion
- the smallest correlation that would be useful
- the one model that decides
