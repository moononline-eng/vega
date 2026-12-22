"""Tests for sentence splitting and our own word list, using made-up text only."""

from pathlib import Path

import pytest

from vega_llm import wordlist
from vega_llm.sentences import split_sentences
from vega_llm.wordlist import Counts, WordList, count_sentence

SMALL = WordList(
    positive=frozenset({"profitable", "growth", "improved"}),
    negative=frozenset({"loss", "declined", "writedowns"}),
)


# --- Sentences ---------------------------------------------------------------


def test_splits_sentences_but_not_abbreviations_numbers_or_initials() -> None:
    text = (
        "Example Inc. Reported revenue of $1.5 billion in the U.S. Market today. "
        "Mr. John D. Smith said the year was good! Was demand strong in every region?"
    )
    assert split_sentences(text) == [
        "Example Inc. Reported revenue of $1.5 billion in the U.S. Market today.",
        "Mr. John D. Smith said the year was good!",
        "Was demand strong in every region?",
    ]


def test_closing_quote_stays_with_its_sentence() -> None:
    text = "“We had a very good year.” Revenue grew in all four regions."
    assert split_sentences(text) == [
        "“We had a very good year.”",
        "Revenue grew in all four regions.",
    ]


def test_table_rows_and_short_pieces_are_left_out() -> None:
    text = (
        "Net loss per share for the period | (1.20) | (0.80)\n"
        "Four words are short\n"
        "Exactly five words are enough"
    )
    assert split_sentences(text) == ["Exactly five words are enough"]


@pytest.mark.parametrize("between", ["", "7\n", "- 7 -\n", "Page 7 of 12\n"])
def test_a_sentence_cut_by_a_page_break_is_joined(between: str) -> None:
    # Found in the reports of Evergy and Ralph Lauren.
    text = f"Results may differ because of the actions of\n{between}people who influence our plans."
    assert split_sentences(text) == [
        "Results may differ because of the actions of people who influence our plans."
    ]


def test_separate_lines_are_not_joined() -> None:
    text = (
        "Sales grew in all of our regions\n"
        "Costs fell in all of our regions.\n"
        "eBay sellers also reported higher sales\n"
        "Revenue in the last quarter | 10\n"
        "and a line after a table row"
    )
    assert split_sentences(text) == [
        "Sales grew in all of our regions",
        "Costs fell in all of our regions.",
        "eBay sellers also reported higher sales",
        "and a line after a table row",
    ]


# --- The list itself ---------------------------------------------------------


def test_the_real_list_has_the_agreed_size_and_no_neutral_words() -> None:
    word_list = wordlist.load_word_list()
    assert 140 <= len(word_list.positive) <= 170
    assert 280 <= len(word_list.negative) <= 330
    for word in ("tax", "taxes", "cost", "costs", "liability", "liabilities", "debt",
                 "expense", "expenses", "risk", "risks", "depreciation", "short"):
        assert word not in word_list.positive
        assert word not in word_list.negative
    for word in ("decline", "declined", "declining"):
        assert word in word_list.negative


def write_lists(folder: Path, positive: str, negative: str) -> None:
    (folder / "positive.txt").write_text(positive, encoding="utf-8")
    (folder / "negative.txt").write_text(negative, encoding="utf-8")


@pytest.mark.parametrize(
    "positive, negative",
    [("good\ngood\n", "bad\n"), ("good\n", "bad\ngood\n"), ("Good\n", "bad\n"),
     ("very good\n", "bad\n")],
)
def test_a_damaged_list_is_refused(tmp_path: Path, positive: str, negative: str) -> None:
    write_lists(tmp_path, positive, negative)
    with pytest.raises(wordlist.WordListError):
        wordlist.load_word_list(tmp_path)


def test_our_list_is_locked_as_version_1() -> None:
    assert wordlist.VERSION == "1.0"
    assert wordlist.LOCKED_HASH == (
        "405f16e8dc11e5a614da958ed3c8beeeed3d4a1d032c9c6a5723b5cb72af6fb8"
    )
    wordlist.check_locked()


def test_no_scoring_before_the_lock_or_after_a_change(tmp_path: Path) -> None:
    write_lists(tmp_path, "good\n", "bad\n")
    with pytest.raises(wordlist.WordListError, match="not locked"):
        wordlist.check_locked(tmp_path, None)
    locked = wordlist.list_hash(tmp_path)
    wordlist.check_locked(tmp_path, locked)
    write_lists(tmp_path, "good\nfine\n", "bad\n")
    with pytest.raises(wordlist.WordListError, match="changed"):
        wordlist.check_locked(tmp_path, locked)


# --- Counting ----------------------------------------------------------------


@pytest.mark.parametrize(
    "sentence, expected",
    [
        ("Growth improved and the loss declined", Counts(2, 2)),
        ("GROWTH was Profitable.", Counts(2, 0)),
        ("The unit was not profitable", Counts(0, 1)),
        ("The unit wasn’t profitable", Counts(0, 1)),
        ("There was no loss", Counts(1, 0)),
        # The third word after the negation is reversed, the fourth is not.
        ("not one two profitable", Counts(0, 1)),
        ("not one two three profitable", Counts(1, 0)),
        ("Write-downs and write-offs", Counts(0, 1)),
        # Only whole words count: "lossless" is not "loss".
        ("A lossless format", Counts(0, 0)),
    ],
)
def test_counts(sentence: str, expected: Counts) -> None:
    assert count_sentence(sentence, SMALL) == expected


def test_tone() -> None:
    assert wordlist.tone(3, 1) == 0.5
    assert wordlist.tone(0, 2) == -1.0
    assert wordlist.tone(2, 2) == 0.0
    assert wordlist.tone(0, 0) is None
