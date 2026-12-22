# LLM research: how the real test is judged

**Status:** draft. Before the real test, the user approves a written success
criterion, the final prompt and ONE model. None of them may change after results.

## Measurements
- **Return:** buy at the first market open after SEC accepted the report. Sell at the
  close of the 5th trading day, counting the entry day as day 1. Subtract SPY's return
  over exactly the same period.
- **Main measure:** rank correlation between the score and that return, with a 95%
  interval that accounts for many reports sharing a date.
- **Baselines:** Claude must beat ALL THREE: VADER, our own word list and the opening
  move (see `baselines.md`).
  Claude also sees the tables, which the baselines don't, so a win could partly come
  from more information. The report must say so.

## Which filings count
**Rule version 1.0, approved by the user on 2026-12-22 and locked** before any locked
report was opened. SHA-256 of `vega_llm/report_type.py`:
`b5112080142602730bf527c360697abe78c3c54a0ba71844386eb5ac8031bd3a`.
A test fails if the file changes. The rule replaces the 45-day rule, which
the user withdrew on 2026-12-22 because it counted short notices and removed the real
reports. Dropping both filings was rejected too: it uses knowledge of a later filing.

- Only full reports count. A full report has, in one of its documents, revenue, costs,
  net income and earnings per share within 6,000 characters, each with two amounts in a
  row (`vega_llm/report_type.py`). It uses only the filing's own content.
- The figures must be recent. If the quarter end is known, it is at most 75 days before
  the filing.
- If two full reports cover the same quarter, the first counts. If a quarter end is
  unknown, reports less than 45 days apart count as the same quarter.
- A transcript of a conference call never counts, even if the real report was missed.
  It is recognised by its own words: the operator speaks at least twice and there are
  questions, or a spoken welcome and the call being opened for questions. A real report
  in the same filing still counts.
- Amended filings (8-K/A) don't count, because the news was already public.

**The sample is not perfectly random.** The rule misses some real reports because of
their file format or because they have no complete income statement. A company often uses
the same format every quarter, so the same companies may be missed again and again. The
result then says less about them. The final report must list how many filings were set
aside, for which companies, and which companies have no counted report at all.

The rule reads text from `vega_llm/extract.py`. If that file is changed after the lock,
the 90 saved filings must be classified again and any difference reported.

## Three possible outcomes

| Outcome | Meaning |
|---|---|
| **Edge found** | Every condition in the success criterion holds, including beating all three baselines |
| **No useful edge** | The whole 95% interval lies below the smallest correlation that would be useful |
| **Inconclusive** | Anything else: the data can't tell |

**"Not significant" must never be reported as "no edge".** With few reports, a real
edge can easily fail to show up. "No useful edge" needs evidence that any edge is too
small to matter.

## Still to be decided by the user, before any returns are calculated
- how "beat" is measured, including the direction of the opening move (see `baselines.md`)
- the success criterion
- the smallest correlation that would be useful
- the one model that decides
