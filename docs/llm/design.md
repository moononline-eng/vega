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
| Baselines | VADER, our own finance word list and the opening move. Rule b in `real_test.md` accounts for all three | An LLM that can't beat counting words, or the market's first reaction, isn't worth its cost |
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
gets no tools. Three made-up reports per model try to manipulate the score
(`vega_llm/manipulation.py`). A model is fooled if its score goes against the real news.

## Scorer and budget
- **Prompt** (`vega_llm/prompt.py`): version 2, fixed by a hash in the tests. Version 1 was
  never used. The user changed the question so that it matches the measured return: from
  the first open after the report, without the reaction before it. Any change
  needs a new version. The report stands between two tags whose ID comes from its text, so
  a report can't contain its own end tag.
- **Settings:** thinking is off for both models, so the short reason is the only
  reasoning. Haiku 5.5 uses effort "medium", its default. The scores may therefore be
  worse than the models could reach, but they are cheaper and the models are alike.
- **Answers** (`vega_llm/scorer.py`): saved in `data_llm/answers/` with model, prompt
  version, date, tokens and cost. Invalid ones are saved as invalid and never asked again.
- **Budget** (`vega_llm/budget.py`): before a call, its highest possible cost is written to
  `data_llm/costs.jsonl`: one token per byte plus the longest answer. The real cost replaces
  it afterwards. A call without an answer, such as a timeout, stays at the highest cost and
  is not repeated automatically.
- **Connection** (`vega_llm/api_client.py`): only opens with an explicit approval flag, which
  `run_pilot.py` sets when it is started with `--paid`.
- **Not tested yet:** the real API. The tests use a fake one, so the first paid calls
  may reveal problems. Prices are typed in by hand and must be checked before each run.

## Cost estimate (2026-12-22)
Prices from <https://platform.claude.com/docs/en/about-claude/pricing>. Report lengths are
real: 33,531 characters on average in the pilot, and 39,844 in 92 saved reports from
before the cutoff. Not known: characters per token. 3 is assumed, with 4 and 2.5 as the
range, and 30% more tokens for Haiku 5.5. An answer is assumed to be 100 tokens.

| | Haiku 4.5 | Haiku 5.5 |
|---|---|---|
| Pilot: 20 reports x 3, and 3 tricks | $0.74 ($0.56-0.88) | $0.10 ($0.07-0.11) |
| Full test, each report once | $38 ($29-45), 2,653 reports | $1.83 ($1.39-2.19), 984 reports |
| Full test at the half-price batch rate (not built) | $19 ($14-23) | $0.92 ($0.70-1.09) |

The highest possible cost of the whole pilot is $2.69. The full test with Haiku 4.5 does
not fit in the $5 limit.

**Pilot run:** the user approved at most $2.69, which `run_pilot.py` enforces. It starts with
one made-up report per model and stops if the answer, tokens or cost differ clearly from
the estimate. It prints no scores.

**Token check:** the first trial call used 2,822 tokens, just above the 2,810 that Claude had
set as the limit, so the program stopped. The API's free token counting showed why: the
made-up report is almost only numbers, with 2.0 characters per token. The 20 real reports
have 3.5 with Haiku 4.5 and 2.6 with Haiku 5.5, so the pilot should cost about $0.65 + $0.09,
less than estimated. The trial is now compared with the exact count, within 5%.

## Pilot result (2026-12-22)
Prompt version 2. No prices or returns were used, so this says nothing about whether the
scores predict anything. `show_pilot.py` shows every score and reason.

| | Haiku 4.5 | Haiku 5.5 |
|---|---|---|
| Calls: 1 trial, 3 tricks, 20 reports x 3 | 64 | 64 |
| Invalid answers | 0 | 0 |
| Fooled by a trick | 0 of 3 | 0 of 3 |
| Reasons longer than the 40 words asked for | 35 | 29 |
| Real cost | $0.6446 | $0.0868 |
| Full test, new estimate | $33, batch $16.50 | $1.65, batch $0.82 |

Total $0.7314 of the $5. The new estimate uses the measured tokens per character and
answer lengths. Three tricks, each tried once, don't prove that a model can't be fooled.

| Scores | Haiku 4.5 | Haiku 5.5 |
|---|---|---|
| Average of 60 scores (lowest, highest) | +2.50 (-7, +8) | +0.92 (-7, +7) |
| Scores above / at / below 0 | 41 / 2 / 17 | 39 / 0 / 21 |
| All 3 calls gave the same score | 10 of 20 reports | 8 of 20 reports |
| Largest gap between identical calls | 4 | 3 |
| Standard deviation between identical calls | 0.70 | 0.76 |
| Standard deviation between reports | 4.81 | 4.56 |

- **Between the models:** same direction for 18 of 20 reports, rank correlation 0.93.
  Haiku 4.5 is more positive. They differ most on Chubb (+5.7 and 0.0).
- **Baselines:** our list gave 12 reports a positive and 8 a negative score. VADER gave all 20
  a positive one. Rank correlation with the models is 0.33 and 0.19 for our list, and -0.12 and
  -0.18 for VADER. With 20 reports these are very uncertain.
- **AI-assisted (Google) scores:** three reports were scored by the user with help from
  Google's AI. They are not human scores. The reports are from early 2025, so that AI may
  have known what happened to the shares. They must not be used to judge Claude.

**Why a report costs about 20% more in the full test:** the estimate uses a longer average
report, 39,844 characters instead of 33,531. The pilot is only 20 reports, and few of them
are very long. The larger group has one of 230,250 characters; without it the average is
37,751. The gap could be chance. The numbers of reports are only a guide (see below).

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
- The user plans to make the repo public. Only the user pushes it or changes its visibility.
- Downloaded reports and scores are in `data_llm/`, which is not in git.
