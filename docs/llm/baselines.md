# LLM research: the three baselines

Claude must beat all three in the real test. The rules for the two word baselines were
written before any report was opened or scored. The third was added on 2026-12-22, before
any score or price existed.

## Shared rules
- Both word baselines read exactly the same sentences (`vega_llm/sentences.py`).
- Table rows are left out, and so are pieces with fewer than 5 words.

## Claude gets more information than the baselines
Claude reads the whole report, tables included. The baselines read only sentences. A
win for Claude could therefore partly come from having more information, not from
understanding the text better. The real test can't separate the two, so its report
must say this next to the comparison.

## A. VADER
A published word list and rule set by C.J. Hutto and Eric Gilbert (2014). Its word list
is used unchanged.

- **License:** MIT, checked on 2026-12-22 in the official repository,
  <https://github.com/cjhutto/vaderSentiment>. The notice is in `licenses/VADER.txt`.
- **Long reports:** VADER is made for short texts, and its score goes to -1 or +1 on
  long ones whatever they say. So each sentence is scored separately, and the report's
  score is the plain average of all sentence scores, neutral sentences included.

- **Package:** `vaderSentiment` 3.3.2. Its word list is the same as in the official
  repository, apart from one line break at the end, and a hash check refuses any other.
  The newest code in the repository has small rule changes that are not released yet, so
  the released version is used.

**Weaknesses**
- Made for social media, not finance. It can see "share" or "interest" as positive.
- A long report with much neutral text gets a score near 0.
- It doesn't know whether results were better or worse than expected.

## B. Our own finance word list
Words are in `vega_llm/words/`, one exact form per line.

- **Origin:** written by Claude from general finance knowledge, before any report was
  opened. It was not copied from or checked against any published list.
- **Score:** (positive - negative) / (positive + negative), counted over the whole
  report. If no listed word is found, there is no score. It is never shown as 0.
- **Negation:** "no", "not", "never", "without" and similar words, and words ending in
  "n't", reverse a listed word up to 3 words later in the same sentence.
- **Left out:** words that are usually neutral in reports, such as tax, cost, liability,
  debt, risk and short.
- **Lock:** version 1.0, locked by the user on 2026-12-22 with 164 positive and 318
  negative words, exactly as first written. SHA-256 of both files:
  `405f16e8dc11e5a614da958ed3c8beeeed3d4a1d032c9c6a5723b5cb72af6fb8`.
- **Skipped step:** the plan was to improve the list once with labelled sentences 1-50.
  The user decided to skip it before labelling anything. Nobody has labelled 1-50.
- **Check:** the user labels only sentences 51-100, and the list is measured on them.
  Sentences marked "not understood" are counted and reported, but left out of all
  agreement results, for our list, VADER and "always neutral" alike.
- **Results to report:** total agreement and agreement for each label, for our list and
  VADER, next to what "always neutral" would get. If most sentences are neutral, that
  simple answer scores high, so beating it is the real test.

## C. The opening move (documented now, built later)
The stock's move minus SPY's move, from the last close before the report was published to
the first open after it. No prices are downloaded yet.

- **Why:** it is the market's own judgement of the news. If it predicts the next 5 days as
  well as Claude does, reading the report adds nothing.
- **Weaknesses**
  - It ends at the same opening price where the measured return begins. An opening price
    that is wrong or unusually high makes the opening move too high and the return too
    low, which creates a false link between them.
  - It may work in either direction: the price can continue or turn back. The user must
    decide before any returns are calculated how that is judged.
  - It is only known at the open, so nobody could trade on it at exactly that price.

## How agreement is measured
Written and committed on 2026-12-22 before any agreement was calculated.

- **Our list:** more positive than negative words is positive, more negative is negative,
  and equally many or none is neutral.
- **VADER:** positive from +0.05, negative from -0.05, otherwise neutral. These are the
  limits its authors recommend.
- **Always neutral:** calls every sentence neutral.
- **Per label:** of the sentences the user gave a label, how many got the same one.
- **Uncertainty:** 95% Wilson interval for each share. The difference between two methods
  is measured on the same sentences, with 10,000 random redraws and a fixed seed.
- Five sentences come from each report and resemble each other, so the true uncertainty
  is somewhat larger than the intervals show.

### Result (2026-12-22, sentences 51-100)
The user marked 22 positive, 6 negative, 15 neutral and 7 "do not understand". The 7 are
left out, which leaves 43. Shares with 95% intervals:

| | Our list | VADER | Always neutral |
|---|---|---|---|
| **Total** | 23 of 43 = 53% (39-67%) | 20 of 43 = 47% (33-61%) | 15 of 43 = 35% (22-50%) |
| Positive | 11 of 22 = 50% (31-69%) | 16 of 22 = 73% (52-87%) | 0 of 22 |
| Negative | 2 of 6 = 33% (10-70%) | 0 of 6 = 0% (0-39%) | 0 of 6 |
| Neutral | 10 of 15 = 67% (42-85%) | 4 of 15 = 27% (11-52%) | 15 of 15 |

Difference in total: our list minus always neutral +19 points (0 to +37), VADER minus
always neutral +12 (-12 to +35), our list minus VADER +7 (-9 to +23).

- Both baselines are weak. VADER is not shown to be better than always neutral, and our
  list only barely.
- VADER called no sentence negative. Six negative sentences are too few to judge.
- "Always positive" would have agreed on 22 of 43 = 51%. This comparison was added
  afterwards, because positive turned out to be the most common label.
- Beating weak baselines is a low bar, so a win for Claude over them says little alone.
- Nothing was changed after this result.

**Weaknesses of our list**
- It counts words, not meaning. "Expenses declined" is good news but counts as negative.
- Words such as "record" and "raised" also have neutral uses ("record date").
- Legal text about risks is negative in almost every report.
- Companies choose their words, so reports sound better than the results are.
- Claude wrote the list, so it is not fully independent of the model being tested.
- It doesn't know whether results were better or worse than expected.
- It was never improved with labelled sentences, so it may be weaker than it could have
  been. Beating it is then easier for Claude, and the final report must say so.
- One person's labels on at most 50 sentences are a small and personal measure. Leaving
  out sentences that were not understood may leave out the harder ones.
