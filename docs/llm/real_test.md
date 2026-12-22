# LLM research, stage 2: rules of the real test

Decided by the user on 2026-12-22, before any locked report was opened and before any
price or return was downloaded. Written and committed before the code. The test is built
but not run. The user still has to choose the model, approve the cost and start it.

## The user's rules
- **Main measure:** rank correlation between Claude's score and the return above SPY. One
  call per report. The 95% interval handles reports from the same week together, because
  their returns overlap.
- **EDGE FOUND** requires all three:
  - a) the interval for Claude's correlation is entirely above 0
  - b) Claude's score still predicts returns, with an interval entirely above 0, after
    accounting for the first market reaction and both word lists
  - c) the 20% of reports with the highest scores beat SPY by at least 0.5% on average,
    before costs
- **NO STRONG EDGE:** the correlation interval is entirely below 0.08.
- **INCONCLUSIVE:** everything else.
- If an edge is found, the only next step is paper trading.
- "Not significant" is never reported as "no edge".

These rules replace the earlier drafts "Claude must beat all three baselines" and "no
useful edge".

## Definitions that the rules need
Written by Claude, because the rules can't be calculated without them. The user approves
or changes them before the test is run.

1. **Overlap between outcomes:** an interval such as 0.01 to 0.07 fits both "edge found" and
   "no strong edge". If a, b and c hold, the outcome is "edge found", and the report must
   say that the edge is weak. Otherwise it is "no strong edge".
2. **Return:** from the first market open after SEC accepted the report to the close of
   the 5th trading day, the entry day being day 1. Dividends and splits are included.
   SPY's return over the same times is subtracted.
3. **First reaction:** from the last close before the report was accepted to that first
   open, minus SPY's move. Dividends and splits are included.
4. **Week:** the calendar week of the entry day.
5. **Interval:** the measure is calculated again with one week left out at a time, and the
   variation gives the uncertainty (a jackknife). Weeks with many reports count for more, so
   the number of weeks is replaced by a smaller "effective" number in the t-distribution.
6. **Rule b:** all values are turned into ranks. A linear regression explains the rank of
   the return by the ranks of the score, the first reaction and both word lists. The interval
   is for the score's coefficient. The direction of the first reaction doesn't matter.
7. **Rule c:** scores are whole numbers, so many reports tie at the 20% limit. Tied reports
   share the remaining places equally. The average is a plain average, without an interval.
8. **Our word list finds no word:** the report gets the middle rank in rule b, and is counted.
9. **The stock stops trading during the 5 days:** it is sold at its last close, and SPY is
   still measured over all 5 days. The company is listed.
10. **Missing:** a counted report without a valid score or return is listed by company and
    reason, never dropped silently. If more than 5% are missing, the outcome is INCONCLUSIVE.
11. **Which reports:** filings in the lists saved on 2026-12-22 whose 5 trading days had
    passed by then, chosen by the locked full-report rule. Later filings are not added.
12. **One run:** the test is run once, with one model.
