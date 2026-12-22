# LLM research, stage 2: does the method work?

Checked on 2026-12-23 with `simulate_real_test.py`, before the model was chosen and before
any locked report, price or return was seen. Full output: `data_llm/simulation.txt` (not in
git; the same command gives the same numbers).

## How
- 2,000 made-up tests for each line, judged by exactly the same code as the real test.
- Real: the dates and sectors of the filings, and how often each score came in the pilot.
- Made up: all returns, all links between scores and returns, and both word lists.
- Returns share sector and market moves day by day, so reports also overlap across two
  weeks. Single stocks have large jumps. Scores resemble each other within a sector.
- Haiku 4.5: 2,641 reports in 73 weeks, which count as 26.5 equal weeks. Haiku 5.5: 973
  reports in 25 weeks, which count as 8.9. (Counted with the old approximate rule.)

## Results, in percent of the made-up tests
"Range" covers three other worlds: smaller moves, larger moves, and stronger likeness
between companies.

| Model | True correlation | Edge found | Range | No strong edge | Inconclusive |
|---|---|---|---|---|---|
| Haiku 4.5 | 0 | 0.6 | 0.1-1.1 | 92.2 | 7.1 |
| Haiku 4.5 | 0.05 | 20.2 | 8.6-33.5 | 25.5 | 54.2 |
| Haiku 4.5 | 0.08 | 53.1 | 30.6-72.6 | 2.7 | 44.2 |
| Haiku 4.5 | 0.10 | 73.0 | 49.6-87.8 | 0.3 | 26.8 |
| Haiku 5.5 | 0 | 0.5 | 0.7-1.3 | 46.5 | 53.0 |
| Haiku 5.5 | 0.05 | 11.8 | 7.5-13.7 | 9.3 | 78.8 |
| Haiku 5.5 | 0.08 | 32.6 | 22.2-35.9 | 2.1 | 65.2 |
| Haiku 5.5 | 0.10 | 46.9 | 36.4-52.5 | 0.7 | 52.4 |

- **False alarms are rare.** If only the first reaction predicts returns and Claude merely
  follows it, "edge found" comes in 2.1% of the tests for both models.
- **The interval is about right.** It should hold the true value in 95% of the tests, and
  does in 92.5-95.5%. The lowest values come from the strongly clustered world. The method
  was not changed after the simulations.
- **Rule c is the hardest for Haiku 4.5.** At a true correlation of 0.08, rules a and b both
  hold in 92.5% of the tests, but all three in only 53.1%. A correlation of 0.08 gives the
  top 20% about 0.5% on average, exactly at the limit, so chance decides.
- **For Haiku 5.5** rules a and b hold in only 44.7%, because it has few weeks.

## Limits
- The size and likeness of the returns are guesses, not measured. That is why there is a
  range. Missing reports are not simulated.
- The word lists have no value of their own in the simulations, so rule b may be harder in
  reality than here.
