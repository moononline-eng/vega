"""Compare our word list and VADER with the user's labels of sentences 51-100.

Run from the project folder:
    .\\.venv\\Scripts\\python check_agreement.py

It prints only counts and shares, never a sentence or the label of one sentence.
"""

import csv
from pathlib import Path

from vega_llm import agreement, vader, wordlist
from vega_llm.labelling import NOT_UNDERSTOOD

FOLDER = Path("data_llm") / "labelling"


def describe(share: agreement.Share) -> str:
    if share.low is None or share.high is None:
        return "no sentences"
    return (
        f"{share.agreed} of {share.total} = {share.agreed / share.total:.0%} "
        f"({share.low:.0%} to {share.high:.0%})"
    )


def main() -> None:
    labels = {}
    with open(FOLDER / "labels_51-100.csv", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            labels[row["number"]] = row["label"]
    sentences = {}
    with open(FOLDER / "sentences_51-100.csv", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            sentences[row["number"]] = row["sentence"]
    if labels.keys() != sentences.keys():
        raise ValueError("The labels and sentences don't belong together")

    wordlist.check_locked()
    word_list = wordlist.load_word_list()
    analyzer = vader.make_analyzer()
    user = []
    methods: dict[str, list[str]] = {"our list": [], "VADER": [], "always neutral": []}
    counts: dict[str, int] = {}
    for number in sentences:
        label = labels[number]
        counts[label] = counts.get(label, 0) + 1
        if label == NOT_UNDERSTOOD:
            continue
        sentence = sentences[number]
        user.append(label)
        methods["our list"].append(agreement.label_with_word_list(sentence, word_list))
        compound = vader.score_sentence(analyzer, sentence)
        methods["VADER"].append(agreement.label_from_vader(compound))
        methods["always neutral"].append(agreement.NEUTRAL)

    print("The user's labels:", counts)
    for name in methods:
        print(f"\n{name}")
        result = agreement.agreement(user, methods[name])
        for group in result:
            print(f"  {group:<9} {describe(result[group])}")
        given = {}
        for label in agreement.LABELS:
            given[label] = methods[name].count(label)
        print("  labels it gave:", given)
    print("\nDifference in total agreement, with 95% interval")
    for first, second in (
        ("our list", "always neutral"), ("VADER", "always neutral"), ("our list", "VADER")
    ):
        middle, low, high = agreement.difference_interval(user, methods[first], methods[second])
        print(f"  {first} minus {second}: {middle:+.0%} ({low:+.0%} to {high:+.0%})")


if __name__ == "__main__":
    main()
