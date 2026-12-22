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

## Rules
- The pilot is only used to fix format, extraction and clarity. The prompt is never
  adjusted because of how a company performed.
- Words for our list are never chosen from pilot reports or stock returns.
- The repo is private. It is never made public or pushed unless the user asks.
- Downloaded reports and scores are in `data_llm/`, which is not in git.
