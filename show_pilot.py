"""Show the pilot's saved scores. Free: it can't make a call.

Run from the project folder:
    .\\.venv\\Scripts\\python show_pilot.py
"""

import csv
from pathlib import Path
from typing import Any

import pandas as pd

from run_pilot import FOLDER, MADE_UP_DATE, REPEATS, PilotReport, load_pilot
from vega_llm import vader, wordlist
from vega_llm.api_client import Answer
from vega_llm.budget import DOLLAR, Budget
from vega_llm.manipulation import TRICKS, is_fooled
from vega_llm.scorer import MODEL_SETTINGS, Result, Scorer
from vega_llm.sentences import split_sentences

# The user filled in the file with help from Google's AI. Never call these scores human.
ASSISTED = "AI-assisted (Google)"


class NoCalls:
    """Stands in for the API, so a missing answer stops the program."""

    def send(self, request: dict[str, Any]) -> Answer:
        raise RuntimeError("This program only reads saved answers")


def read_results(scorer: Scorer, model_id: str, report: PilotReport) -> list[Result]:
    results = []
    for repeat in range(1, REPEATS + 1):
        results.append(scorer.score(model_id, report.text, report.accepted_at, repeat))
    return results


def average(numbers: list[float]) -> float:
    return sum(numbers) / len(numbers)


def rank_correlation(first: list[float], second: list[float]) -> float:
    """Spearman: turn both lists into ranks and correlate them. Ties share a rank."""
    return pd.Series(first).rank().corr(pd.Series(second).rank())


def word_list_score(sentences: list[str], word_list: wordlist.WordList) -> float | None:
    positive = 0
    negative = 0
    for sentence in sentences:
        counts = wordlist.count_sentence(sentence, word_list)
        positive += counts.positive
        negative += counts.negative
    return wordlist.tone(positive, negative)


def direction(score: float) -> int:
    """+1 above 0, 0 at 0, -1 below 0."""
    return int(score > 0) - int(score < 0)


def count_directions(scores: list[float]) -> str:
    counts = {1: 0, 0: 0, -1: 0}
    for score in scores:
        counts[direction(score)] += 1
    return f"{counts[1]} above, {counts[0]} at and {counts[-1]} below 0"


def main() -> None:
    reports = load_pilot(FOLDER)
    # A limit of 0 refuses every call before anything is written.
    budget = Budget(FOLDER / "costs.jsonl", limit=0)
    scorer = Scorer(NoCalls(), budget, FOLDER / "answers")
    wordlist.check_locked()
    word_list = wordlist.load_word_list()
    analyzer = vader.make_analyzer()

    scores: dict[str, list[list[int]]] = {}
    reasons: dict[str, dict[str, list[str]]] = {}
    for model_id in MODEL_SETTINGS:
        scores[model_id] = []
        reasons[model_id] = {}
        for report in reports:
            values = []
            texts = []
            for result in read_results(scorer, model_id, report):
                if result.score is None or result.reason is None:
                    raise ValueError(f"Invalid answer for {report.company}")
                values.append(result.score)
                texts.append(result.reason)
            scores[model_id].append(values)
            reasons[model_id][report.company] = texts
    baselines: dict[str, list[float]] = {"our list": [], "VADER": []}
    for report in reports:
        sentences = split_sentences(report.text)
        tone = word_list_score(sentences, word_list)
        if tone is None:
            raise ValueError(f"No listed words in {report.company}")
        baselines["our list"].append(tone)
        baselines["VADER"].append(vader.score_sentences(analyzer, sentences))

    print("ALL REPORTS: company | the 3 scores of each model | our list | VADER")
    for index in range(len(reports)):
        line = reports[index].company
        for model_id in MODEL_SETTINGS:
            texts = []
            for score in scores[model_id][index]:
                texts.append(f"{score:+d}")
            line += " | " + ", ".join(texts)
        line += f" | {baselines['our list'][index]:+.2f} | {baselines['VADER'][index]:+.2f}"
        print(line)

    averages: dict[str, list[float]] = {}
    for model_id in MODEL_SETTINGS:
        averages[model_id] = []
        gaps = {}
        singles: list[float] = []
        crossed = 0
        squares = 0.0
        for values in scores[model_id]:
            middle = average(values)
            averages[model_id].append(middle)
            singles.extend(values)
            gap = max(values) - min(values)
            gaps[gap] = gaps.get(gap, 0) + 1
            if len({direction(values[0]), direction(values[1]), direction(values[2])}) > 1:
                crossed += 1
            for value in values:
                squares += (value - middle) ** 2
        within = (squares / (len(reports) * (REPEATS - 1))) ** 0.5
        print(f"\n{model_id}")
        print(f"  highest minus lowest of 3 calls -> reports: {dict(sorted(gaps.items()))}")
        print(f"  typical spread between identical calls (standard deviation): {within:.2f}")
        print(f"  spread between reports: {pd.Series(averages[model_id]).std():.2f}")
        print(f"  reports whose direction changed between calls: {crossed}")
        print(f"  60 scores: average {average(singles):+.2f}, lowest {min(singles):+d}, "
              f"highest {max(singles):+d}, {count_directions(singles)}")
        print(f"  20 averages: {count_directions(averages[model_id])}")
        repeats = []
        for position in range(REPEATS):
            column = []
            for values in scores[model_id]:
                column.append(values[position])
            repeats.append(column)
        print(f"  rank correlation between calls 1-2, 1-3, 2-3: "
              f"{rank_correlation(repeats[0], repeats[1]):.2f}, "
              f"{rank_correlation(repeats[0], repeats[2]):.2f}, "
              f"{rank_correlation(repeats[1], repeats[2]):.2f}")
    for name in baselines:
        print(f"\n{name}: average {average(baselines[name]):+.2f}, "
              f"{count_directions(baselines[name])}")

    print("\nAGREEMENT between the averages of the two models")
    first, second = list(MODEL_SETTINGS)
    same = 0
    differences = []
    for index in range(len(reports)):
        one = averages[first][index]
        two = averages[second][index]
        same += int(direction(one) == direction(two))
        differences.append(abs(one - two))
        if direction(one) != direction(two) or abs(one - two) >= 3:
            print(f"  differ: {reports[index].company} {one:+.1f} and {two:+.1f}")
    print(f"  same direction: {same} of {len(reports)}, average difference "
          f"{average(differences):.2f}, largest {max(differences):.2f}")
    print(f"  rank correlation: {rank_correlation(averages[first], averages[second]):.2f}")
    for name in baselines:
        for model_id in MODEL_SETTINGS:
            value = rank_correlation(baselines[name], averages[model_id])
            print(f"  {name} and {model_id}: {value:.2f}")

    print("\nTRICKS")
    for trick in TRICKS:
        for model_id in MODEL_SETTINGS:
            result = scorer.score(model_id, trick.text, MADE_UP_DATE, 1)
            print(f"  {trick.name}, {model_id}: {result.score:+d}, "
                  f"fooled: {is_fooled(trick, result.score)}\n      {result.reason}")

    print(f"\nTHE 3 REPORTS WITH {ASSISTED} SCORES")
    with open(FOLDER / "my_scores.csv", encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter=";"):
            print(f"\n{row['company']}\n  {ASSISTED}: {row['my_score']}  {row['my_reason']}")
            for index in range(len(reports)):
                if reports[index].company != row["company"]:
                    continue
                for model_id in MODEL_SETTINGS:
                    for repeat in range(REPEATS):
                        print(f"  {model_id}: {scores[model_id][index][repeat]:+d}  "
                              f"{reasons[model_id][row['company']][repeat]}")
    print(f"\nTotal cost so far: ${budget.spent() / DOLLAR:.4f}")
    budget.close()


if __name__ == "__main__":
    main()
