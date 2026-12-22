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
  Claude also sees the tables, which the baselines don't, so a win could partly come
  from more information. The report must say so.

## Which filings count
**Proposed rule, waiting for the user's approval.** It replaces the 45-day rule, which
the user withdrew on 2026-12-22 because it counted short notices and removed the real
reports. Dropping both filings was rejected too: it uses knowledge of a later filing.

- Only full reports count. A full report has, in one of its documents, revenue, costs,
  net income and earnings per share within 6,000 characters, each with two amounts in a
  row (`vega_llm/report_type.py`). It uses only the filing's own content.
- The figures must be recent. If the quarter end is known, it is at most 75 days before
  the filing.
- If two full reports cover the same quarter, the first counts. If a quarter end is
  unknown, reports less than 45 days apart count as the same quarter.
- Amended filings (8-K/A) don't count, because the news was already public.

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
