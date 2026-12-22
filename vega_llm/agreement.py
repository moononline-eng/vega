"""How often a method gives a sentence the same label as the user.

The rules were committed before any agreement was calculated (docs/llm/baselines.md).
"""

import math
import random
from dataclasses import dataclass

from vega_llm.wordlist import WordList, count_sentence

POSITIVE = "positive"
NEGATIVE = "negative"
NEUTRAL = "neutral"
LABELS = (POSITIVE, NEGATIVE, NEUTRAL)

# The limits that VADER's authors recommend.
VADER_LIMIT = 0.05

# For a 95% interval.
Z = 1.959964
RESAMPLES = 10_000
SEED = 20261222


@dataclass(frozen=True)
class Share:
    """How many of a group agreed, with a 95% interval. None if the group is empty."""

    agreed: int
    total: int
    low: float | None
    high: float | None


def label_from_counts(positive: int, negative: int) -> str:
    """Our list: more positive words, more negative words, or neither."""
    if positive > negative:
        return POSITIVE
    if negative > positive:
        return NEGATIVE
    return NEUTRAL


def label_with_word_list(sentence: str, word_list: WordList) -> str:
    counts = count_sentence(sentence, word_list)
    return label_from_counts(counts.positive, counts.negative)


def label_from_vader(compound: float) -> str:
    if compound >= VADER_LIMIT:
        return POSITIVE
    if compound <= -VADER_LIMIT:
        return NEGATIVE
    return NEUTRAL


def make_share(agreed: int, total: int) -> Share:
    """A share with its 95% Wilson interval, which also works for small groups."""
    if total == 0:
        return Share(0, 0, None, None)
    share = agreed / total
    bottom = 1 + Z**2 / total
    middle = (share + Z**2 / (2 * total)) / bottom
    reach = Z * math.sqrt(share * (1 - share) / total + Z**2 / (4 * total**2)) / bottom
    return Share(agreed, total, max(0.0, middle - reach), min(1.0, middle + reach))


def agreement(user: list[str], method: list[str]) -> dict[str, Share]:
    """Agreement in "total", and among the sentences that the user gave each label."""
    if len(user) != len(method):
        raise ValueError("The two lists have different lengths")
    result = {}
    for group in ("total",) + LABELS:
        agreed = 0
        total = 0
        for index in range(len(user)):
            if group in ("total", user[index]):
                total += 1
                if user[index] == method[index]:
                    agreed += 1
        result[group] = make_share(agreed, total)
    return result


def difference_interval(
    user: list[str], first: list[str], second: list[str]
) -> tuple[float, float, float]:
    """How much more often the first method agrees than the second, with a 95% interval.

    Both methods are compared on the same sentences, drawn again 10,000 times.
    """
    differences = []
    for index in range(len(user)):
        differences.append(int(first[index] == user[index]) - int(second[index] == user[index]))
    generator = random.Random(SEED)
    means = []
    for _ in range(RESAMPLES):
        means.append(sum(generator.choices(differences, k=len(differences))) / len(differences))
    means.sort()
    low = means[int(RESAMPLES * 0.025)]
    high = means[int(RESAMPLES * 0.975) - 1]
    return sum(differences) / len(differences), low, high
