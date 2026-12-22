"""Baseline A: VADER, with its published word list and rules unchanged."""

import hashlib
from pathlib import Path

import vaderSentiment
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# The word list in the official repository on 2026-12-22, without the last line break,
# which the installed package leaves out.
LEXICON_HASH = "aa8fa9d086ba912d99d03a320c4fe379992cd07313ed2ed6be10d5b09fb7bef4"
LEXICON = Path(vaderSentiment.__file__).parent / "vader_lexicon.txt"


class VaderError(Exception):
    """The installed word list is not the published one, or there is nothing to score."""


def lexicon_hash(path: Path = LEXICON) -> str:
    text = path.read_text(encoding="utf-8").rstrip("\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def make_analyzer(path: Path = LEXICON) -> SentimentIntensityAnalyzer:
    if lexicon_hash(path) != LEXICON_HASH:
        raise VaderError("VADER's word list is not the published one")
    return SentimentIntensityAnalyzer()


def score_sentence(analyzer: SentimentIntensityAnalyzer, sentence: str) -> float:
    """VADER's own combined score, from -1 to +1."""
    return analyzer.polarity_scores(sentence)["compound"]


def score_sentences(analyzer: SentimentIntensityAnalyzer, sentences: list[str]) -> float:
    """The score of a report: the plain average of all its sentences."""
    if len(sentences) == 0:
        raise VaderError("No sentences to score")
    total = 0.0
    for sentence in sentences:
        total += score_sentence(analyzer, sentence)
    return total / len(sentences)
