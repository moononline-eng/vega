# LLM research, stage 2: rules of the real test

Decided by the user on 2026-12-22, before any locked report was opened and before any
price or return was downloaded. Written and committed before the code.

**Model, chosen by the user on 2026-12-23: `claude-haiku-4-5-20251001`.** Only the first batch
of 20 reports is approved (section below). The user still has to approve the cost of the
rest and start it.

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
Written by Claude, because the rules can't be calculated without them. All 12 were approved
by the user on 2026-12-23, before any post-cutoff report was opened.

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

## Two extra figures that never decide the outcome
Added by the user on 2026-12-23, before any post-cutoff report was opened. The final report
shows both, clearly marked as extra. The outcome is calculated without them.

1. **Interval for the average in rule c:** 95%, made like the main interval. The top 20% is
   chosen again each time a week is left out.
2. **Main correlation with weeks in pairs:** calendar weeks are joined two and two in a fixed
   pattern, and one pair is left out at a time. It shows whether returns that overlap into
   the next week matter. If there are too few pairs, the report says that it can't be
   calculated.

## First batch: 20 reports
Approved by the user on 2026-12-23. It is the first part of the same single run (definition
12), not a trial that can be repeated. Its purpose is to check format and cost with the real
batch service.

- **Choice:** the companies are drawn in a fixed order, seed 20261225. Each gives its first
  counted report. A company without one is skipped, and the next in the order is used.
- **Opened:** a company's filings are opened from the oldest, and only until its first
  counted report is found. Filings from the months just before the cutoff may be needed to see
  whether a quarter was already reported.
- **Problems:** a filing that should count but can't be read or has no usable press release
  is listed, and stays missing in the real test. The next company is used for the batch.
- **Cost:** at most $0.75 for this step, on top of what the pilot cost. The highest
  possible cost of all 20 must fit before anything is sent.
- **Checks:** one result per report, the right model, valid answers, input tokens within 5% of
  the API's free count made beforehand, and the batch price.
- **Hidden:** no scores, reasons, prices or returns are shown or downloaded.
- **The answers count in the real test.** They are never asked for again, even if invalid.
  A request that gets no answer at all may be sent again in the rest of the test.
- **If something fails,** only the code that sends and receives may be fixed. If the request
  itself would have to change, everything stops and the user decides.
- **Afterwards** everything stops, whatever the result, until the user approves the rest.

### Result of the first batch (2026-12-23)
- **Format and cost:** 20 of 20 answers were valid and at the batch price. Input tokens were
  exactly the API's free count: 269,964 in, 1,943 out. Cost $0.1398, total so far $0.8712.
  No score, reason, price or return was shown.
- **Opened:** 56 filings, 17 of them from before the cutoff. None was unreadable.
- **Skipped:** 2 of the 22 drawn companies, EOG Resources and Berkshire Hathaway, have no
  counted report at all. The locked rule doesn't recognise their income statements in any
  quarter. For CenterPoint Energy one quarter was missed in the same way.
- **Pages saved as pictures:** Prologis and CenterPoint Energy have the text behind pictures of
  the pages, so the words and numbers are there but the table rows are not. The word lists
  then also read table text as sentences.
- **Another document:** Prologis' Exhibit 99.1 is a long supplement, 114,493 characters.
- Nothing was changed because of this. The locked rule and the 20 reports stay as they are.
- **Estimate for the rest:** about $18, with a range of $14 to $23, for about 2,620 reports.
  The number of reports is probably lower, because of companies that are never counted.

## The rest in three steps
Decided by the user on 2026-12-23, before the remaining reports were opened. The first batch
and steps A, B and C are together the one single run in definition 12. Each step needs its own
approval, and everything stops after each step.

- **Step A, free checks:** open the remaining reports with the locked rules, count them,
  count their tokens with the API's free count, and check with code whether all prices exist.
  Prices are saved to disk, but only "available" or a reason for missing is shown. No price or
  return is shown, printed or summarised, and none is put together with a score. Paid calls:
  $0. The program for this step can't make any.
- **Step B, score:** send the reports to the batch service. Shows valid answers, tokens and
  cost only. No prices.
- **Step C, outcome:** calculate the outcome once, with the reports, answers and prices saved
  in steps A and B. Nothing is downloaded again, so the outcome can't depend on when it is
  calculated.
- The list of reports is saved in step A. Steps B and C refuse to run if it differs.
- An error in our own code, such as a wrong ticker, is reported to the user before it is fixed.
  No other rule changes.

## What the trial and the simulations showed (2026-12-23)
- **Simulations:** see `docs/llm/simulation.md`.
- **Trial:** prices and dates of the 20 pilot reports were checked with `check_prices.py`.
  19 had complete prices. Electronic Arts no longer has a ticker, so Yahoo has no prices.
  No correlation was calculated. No dividend or split fell inside a period, so those have
  only been tested with made-up prices.
- **Delisted companies are mostly missing, not "sold at the last close".** Rule 9 needs prices
  that Yahoo removes. By SEC's list of current tickers, 15 of 500 companies (39 of about 2,641
  reports, 1.5%) may be missing for Haiku 4.5, and 8 companies (7 of about 973, 0.7%) for
  Haiku 5.5. The list differs from SEC's page for some of them, so this is a guide. Many of
  these companies were probably bought, so the missing reports are not random.
- **New company numbers:** ExxonMobil and Sysco have new parent companies with new SEC
  numbers. Reports under a new number are not in the saved lists and are not looked up.
- The result names every company with fewer counted reports than is most common.
- **Tickers** come from SEC by company number, so a ticker that another company has taken over
  is not used by mistake.
- **Batches:** the test uses the batch service at half price. Requests that get no answer are
  sent at most 3 times. Invalid answers are never sent again.
- **Start:** steps B and C in `run_real_test.py` refuse to run until the user's approval of
  each is written in it, and step C refuses to run a second time.

## Result of step A (2026-12-23)
Run twice with the same answer. Paid calls: none. No price or return was shown.

- **Reports:** 2,493 counted, 319 filings set aside. 20 are already scored, 5 have no usable
  text, and 2,468 are left to score.
- **Cost of the rest:** exact input $14.8568, highest possible output $3.0850, together
  $17.9418. No report is too long for the model.
- **Missing:** 39 of 2,493, 1.56%, below the 5% limit. SPY has prices for every report.
- **Not part of that percentage:** 22 companies have no counted report at all, mostly because
  the locked rule doesn't recognise their files, and 27 have fewer than the usual 5. Together
  that is up to 171 reports. Some of these never existed, because companies were bought.
- **Possible errors in our own handling. The user decided on 2026-12-23 to leave both as they
  are. The final report also says that up to about 8% of the reports could be absent if
  companies that are never or seldom counted are included:** ExxonMobil (4 reports) has the same ticker
  as before, but under a new SEC number. Warner Bros. Discovery (5) saves each page as
  a picture with the text behind it, as one long line. The lines contain "|", which our code
  uses to recognise table rows, so it finds no sentences and refuses the report.
- **Gaps at the source:** Yahoo has only the last day or days of Bio-Techne, AES, Kenvue and
  MarketAxess.
- **Smallest detectable correlation** with 2,454 usable reports, 80% chance: 0.058 if all
  are independent and 0.082 if shared dates halve the information. The simulations with the
  exact dates (`simulate_real_test.py --exact`) give about 0.07 in the normal world and
  0.09-0.10 in the strongly clustered one, for an interval entirely above 0. "Edge found" needs
  more: at a true correlation of 0.10 it comes in 47-85% of the made-up tests.

## Result of step B (2026-12-23)
No score, reason, price or return was shown or opened.

- **Answers:** 2,488 valid (2,468 from this step and 20 from the first batch), 0 invalid, 0
  without an answer. Every request in this step was sent exactly once, in 13 batches.
- **Cost:** $15.4631 for this step, $16.3343 for the whole project. The limit was $19.
- **Missing, including invalid answers:** 39 of 2,493, 1.56%, below the 5% limit.
- **Fixed answers:** a copy of all 2,488 answers is in `data_llm/real_test/answers_copy/`, with a
  list of each file's SHA-256 in `hashes.txt`. The SHA-256 of that list is
  `c7f51d28234bee2750c182d8b22fb70ae71426492375b179b02cc3255fe45b6e`.
  Step C refuses to run if an answer or the list has changed.

## Before step C (2026-12-23)
- **Unchanged since step A** (commit `fab6ecd`): the prompt, model, scorer, text extraction, report
  selection, timing, returns and outcome rules are the same files, byte for byte. Only the
  handling around them has changed: lost connections, copies and hashes, and the report's text.
- **Price snapshot:** the 949 files downloaded in step A are copied to
  `data_llm/real_test/prices_copy/`. The SHA-256 of their list of hashes is
  `60e54bc8ca7c9e393629ee3d42ce94c783012602614c7ee2760d9fc623d6d984`.
- **Descriptive figures** the user asked for: the correlation of each predictor by itself, and the
  average return of five groups by score. They never decide the outcome. If they don't agree with
  the outcome's own figures, the program stops.
- If more than 5% are missing, the program stops before calculating anything.
