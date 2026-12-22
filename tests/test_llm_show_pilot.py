"""Tests for the pilot's figures, with made-up numbers."""

import pytest

import show_pilot
from vega_llm.wordlist import WordList


def test_rank_correlation() -> None:
    assert show_pilot.rank_correlation([1, 2, 3], [10, 20, 90]) == pytest.approx(1)
    assert show_pilot.rank_correlation([1, 2, 3], [5, 4, -7]) == pytest.approx(-1)
    # By hand: 1 - 6 * (0 + 1 + 1 + 0) / (4 * 15) = 0.8
    assert show_pilot.rank_correlation([1, 2, 3, 4], [1, 3, 2, 4]) == pytest.approx(0.8)


def test_directions() -> None:
    assert show_pilot.count_directions([3, 0.1, 0, -2]) == "2 above, 1 at and 1 below 0"


def test_the_word_list_counts_the_whole_report() -> None:
    words = WordList(frozenset({"grew"}), frozenset({"loss"}))
    sentences = ["Sales grew and profit grew.", "Orders grew.", "A loss."]
    assert show_pilot.word_list_score(sentences, words) == 0.5
    assert show_pilot.word_list_score(["Nothing here."], words) is None


def test_it_can_never_make_a_call() -> None:
    with pytest.raises(RuntimeError):
        show_pilot.NoCalls().send({})


def test_the_users_scores_are_labelled_as_ai_assisted() -> None:
    assert show_pilot.ASSISTED == "AI-assisted (Google)"
