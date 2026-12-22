"""Baseline B: count words from our own finance word list.

The words are in `words/positive.txt` and `words/negative.txt`. They were written from
general finance knowledge before any report was opened, and were not copied from any
published list.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

WORDS_FOLDER = Path(__file__).parent / "words"

VERSION = "1.0"
# Locked by the user on 2026-12-22, exactly as it was first written. The planned
# improvement with labelled sentences was skipped. No word may be changed after this.
LOCKED_HASH: str | None = "405f16e8dc11e5a614da958ed3c8beeeed3d4a1d032c9c6a5723b5cb72af6fb8"

# A negation reverses a listed word up to this many words later in the sentence.
NEGATION_REACH = 3
NEGATIONS = {"no", "not", "never", "without", "neither", "nor", "none", "cannot"}

# A word may contain apostrophes and hyphens, as in "wasn't" and "write-downs".
TOKEN = re.compile(r"[a-z]+(?:['-][a-z]+)*")


class WordListError(Exception):
    """The word list is damaged, or is not locked yet."""


@dataclass(frozen=True)
class WordList:
    positive: frozenset[str]
    negative: frozenset[str]


@dataclass(frozen=True)
class Counts:
    positive: int
    negative: int


def read_words(path: Path) -> list[str]:
    """Read one word per line. Lines that start with # are comments."""
    words = []
    for line in path.read_text(encoding="utf-8").splitlines():
        word = line.strip()
        if word == "" or word.startswith("#"):
            continue
        if re.fullmatch(r"[a-z]+", word) is None:
            raise WordListError(f"{path.name}: '{word}' is not one lowercase word")
        if word in words:
            raise WordListError(f"{path.name}: '{word}' is listed twice")
        words.append(word)
    return words


def list_hash(folder: Path = WORDS_FOLDER) -> str:
    """A fingerprint of both files. Changing one letter changes it."""
    digest = hashlib.sha256()
    for name in ("positive.txt", "negative.txt"):
        text = (folder / name).read_text(encoding="utf-8")
        digest.update(f"{name}\n{text}".encode("utf-8"))
    return digest.hexdigest()


def load_word_list(folder: Path = WORDS_FOLDER) -> WordList:
    """Load the list and refuse one that contradicts itself."""
    positive = read_words(folder / "positive.txt")
    negative = read_words(folder / "negative.txt")
    for word in positive:
        if word in negative:
            raise WordListError(f"'{word}' is both positive and negative")
    return WordList(frozenset(positive), frozenset(negative))


def check_locked(folder: Path = WORDS_FOLDER, locked_hash: str | None = LOCKED_HASH) -> None:
    """Refuse to go on unless the list is locked and unchanged since."""
    if locked_hash is None:
        raise WordListError("The word list is not locked, so no report may be scored")
    if list_hash(folder) != locked_hash:
        raise WordListError("The word list has changed since it was locked")


def split_words(sentence: str) -> list[str]:
    """Lowercase words. "Write-downs" becomes "writedowns", "short-term" two words."""
    text = sentence.lower().replace("’", "'").replace("‑", "-")
    words = []
    for token in TOKEN.findall(text):
        joined = token.replace("-", "")
        if joined in ("writedown", "writedowns", "writeoff", "writeoffs"):
            words.append(joined)
            continue
        for part in token.split("-"):
            words.append(part)
    return words


def is_negation(word: str) -> bool:
    return word in NEGATIONS or word.endswith("n't")


def count_sentence(sentence: str, word_list: WordList) -> Counts:
    """Count positive and negative words in one sentence, reversing negated ones."""
    positive = 0
    negative = 0
    words_since_negation = NEGATION_REACH + 1
    for word in split_words(sentence):
        if is_negation(word):
            words_since_negation = 0
            continue
        words_since_negation += 1
        negated = words_since_negation <= NEGATION_REACH

        is_positive = word in word_list.positive
        is_negative = word in word_list.negative
        if (is_positive and not negated) or (is_negative and negated):
            positive += 1
        elif is_positive or is_negative:
            negative += 1
    return Counts(positive, negative)


def tone(positive: int, negative: int) -> float | None:
    """From -1 (only negative words) to +1 (only positive words).

    None means that no listed word was found, which is not the same as balanced news.
    """
    total = positive + negative
    if total == 0:
        return None
    return (positive - negative) / total
