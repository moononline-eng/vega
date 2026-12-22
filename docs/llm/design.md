# LLM research: design

A separate research question, not milestone 2. The failed 200-day strategy stays
closed. Research only: no trading, broker connection or real orders.

**Question:** can Claude read a US company's earnings press release and give a score
that predicts whether the stock beats SPY over the next 5 trading days? The answer
is assumed to be no until the data shows otherwise.

Decided by the user on 2026-12-22. How the real test is judged is in `evaluation.md`.

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Reports | Earnings press releases filed with the SEC: form 8-K, Item 2.02, usually Exhibit 99.1 | Free, complete, and stamped with the exact time SEC accepted them |
| Companies | S&P 500 members on a date before the test period, including any later removed | Today's list contains only the survivors, which would flatter the result |
| Company list source | Fixed revisions of Wikipedia's "List of S&P 500 companies" | Free, dated, and includes SEC's company number (CIK). It is unofficial |
| Main model | `claude-haiku-4-5-20251001` | Its old cutoffs leave the most test data |
| Comparison and backup | `claude-haiku-5-5`, pilot only for now | Haiku 4.5 can be retired with 60 days' notice |
| Deciding model | Only ONE, chosen by the user before any returns are calculated | Picking the better of two after seeing results would be cherry-picking |
| Score | Whole number from -10 to +10 and a short reason, as checked JSON | An invalid answer is rejected and logged, never replaced with 0 |
| Baselines | VADER and our own finance word list. Claude must beat both | An LLM that can't beat counting words isn't worth its cost |
| Outside approval | Nothing may depend on other people's approval. Loughran-McDonald is not used | Its license only covers academic research |
| Cost limit | $5 in total for both models and all calls, checked before every call | |

## Locks (`vega_llm/locks.py`)

| Model | Knowledge cutoff | Training cutoff | Locked from |
|---|---|---|---|
| `claude-haiku-4-5-20251001` | Feb 2025 | Jul 2025 | 2025-08-01 |
| `claude-haiku-5-5` | Jun 2026 | Jun 2026 | 2026-07-01 |

Source, read 2026-12-22: <https://platform.claude.com/docs/en/models/overview>.

- The later cutoff counts. Only a month is given, so the whole month counts as known.
- No report from 2025-08-01 onward may be opened at all without the flag, because it
  is test data for Haiku 4.5.
- No score may be combined with returns without a second flag.
- Only the user decides when a flag is used.
- Counting locked reports is allowed, using only dates, company names and filing types.

## SEC access

SEC asks automated users for a name and email in every request. They are read from
`SEC_CONTACT` in the user's `.env` file. The value is never printed, logged, saved
elsewhere or committed. SEC allows 10 requests per second; Vega makes at
most 2, and stops at the first error instead of hammering the server.

## Credentials

`.env` in the project root holds `SEC_CONTACT` and `VEGA_ANTHROPIC_API_KEY`. Only the
user creates and edits it; `.env.example` shows the names. `vega_llm/credentials.py`
is the only code that reads it. A missing value stops the program with an error that
names it but never shows a value. Values are not copied to the environment, where other
programs could see them. The key has its own name so that other tools don't use it by
accident. Git ignores the file, and a test fails if git tracks it or ever has.

## Report text is data

Text inside a report is never an instruction. The scorer sees only the report text and
gets no tools. About 3 made-up reports per model try to manipulate the score.

## Text extraction: problems found in real reports (2026-12-22)

| Report | Problem | Fix |
|---|---|---|
| Corteva | Page images with hidden text behind them: each page was one line, with its bullet points run together | A bullet inside a line starts a new line |
| Evergy, Ralph Lauren | A page break cut sentences in half | The halves are joined before sentences are split |
| Evergy | Two dashes that mean zero were lost in a table | A dash only counts as a bullet in front of text |
| Alexandria | One 230,000-character exhibit would have filled about half of the sentences to label | Each practice report gives 5 sentences to each half |

Afterwards, separate code compared every visible character of all 30 pages with the
extracted text, and found no difference.

**Known limits**
- Text inside pictures is lost. In Corteva's summary table, the arrows for up and down
  are pictures, so "7%" there has no direction. The sentences below it do say so.
- A heading over several lines, or a sentence broken before a capital letter, is split.
- The comparison shows that no text is missing, not that every line is in the best order.

## Filing count (2026-12-22)

| | Haiku 4.5 | Haiku 5.5 |
|---|---|---|
| Counted from | 2025-08-01 | 2026-07-01 |
| Earnings filings in SEC's list | 2,813 | 1,042 |
| Amended filings, not counted | 6 | 4 |
| Removed by the 45-day rule | 154 | 54 |
| **Counted reports** | **2,653** | **984** |
| Of these, 5 trading days have passed | 2,641 | 973 |
| Different entry days | 279 | 99 |
| Smallest detectable correlation, independent | 0.056 | 0.092 |
| The same if shared dates halve the information | 0.079 | 0.130 |

"Detectable" means an 80% chance at the 95% level. The count is an upper limit: some
filings may have no usable press release, which can't be seen without opening them.

**The 45-day rule has been withdrawn**, so the counts above are only a guide: some
companies file a short notice under Item 2.02 weeks before the real report, and then the
notice was counted. The new rule reads the filing, so its exact count is only known when
the locked reports are opened.

## Full report or short notice (2026-12-22)
`check_report_rule.py` tries the rule on filings from before 2025-08-01, without the
pilot and practice companies. Each group has pairs of close filings and random ones.

| Version | Tried on | Wrong | Cause |
|---|---|---|---|
| 1 | 20 new filings | 4: Air Products, Kroger, AIG, Kenvue | Dates written in other ways; percentages counted as amounts |
| 2 | 20 new filings | 4: Ford, Target, Apollo, Prologis | Page images without table rows; last year's date named most |
| 3 | 20 new filings | 2: Henry Schein, Atmos Energy | See below |

Version 3 plus the transcript check is the locked rule, version 1.0. The groups of versions 1 and 2 were used to improve it,
so only its own 20 filings are a fair check. "Wrong" is Claude's judgement from the
headlines, and the user checks it.

**Known misses of version 3:** all of them are real reports called short notices.
- Henry Schein: every table cell is on its own line in the file.
- Kroger: a column of percentages stands between the amounts.
- Atmos Energy and DTE Energy: the press release has no complete income statement.
- The same companies may be missed every quarter, so the sample is not perfectly random.

**Transcripts:** the check recognised the two known ones, from Interpublic and Seagate,
and nothing else among 229 saved documents. It was written after seeing those two, so
transcripts that look different may get through.

## Sentences to label (second draw, 2026-12-22)
- The first draw was thrown away before any labelling, because too many were headings or
  legal text and Claude had seen all of them. None of its sentences may come back.
- `vega_llm/label_filter.py`: whole sentences of at least 8 words that end with a full
  stop, without forward-looking statements, legal notices and contact information.
- Each sentence's own fingerprint decides its half, so it can never move from the half
  that Claude has read (1-50) to the hidden half (51-100).
- **Claude never opens or prints sentences or labels 51-100.** They are only checked
  with code that reports counts.
- The user labels only 51-100. Sentences 1-50 are not used (see `baselines.md`).
- `label_sentences.py` shows one sentence at a time, without suggestions or sources.

## Pilot
Electronic Arts (2025-01-22) stays in the pilot, marked as a preliminary notice in
`data_llm/reports/kinds.csv`.

## Rules
- The pilot is only used to fix format, extraction and clarity. The prompt is never
  adjusted because of how a company performed.
- Words for our list are never chosen from pilot reports or stock returns.
- The repo is private. It is never made public or pushed unless the user asks.
- Downloaded reports and scores are in `data_llm/`, which is not in git.
