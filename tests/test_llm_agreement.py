"""Tests for VADER and the agreement results, with made-up sentences and labels."""

from pathlib import Path

import pytest

from vega_llm import agreement, vader
from vega_llm.agreement import NEGATIVE, NEUTRAL, POSITIVE
from vega_llm.wordlist import WordList

LIST = WordList(frozenset({"grew", "strong"}), frozenset({"loss", "weak"}))


@pytest.mark.parametrize(
    "sentence, expected",
    [
        ("Sales grew.", POSITIVE),
        ("A loss.", NEGATIVE),
        ("Sales did not grew.", NEGATIVE),
        ("A strong year with a loss.", NEUTRAL),  # one of each
        ("The stand is yellow.", NEUTRAL),  # no listed word
        ("A strong year that grew after a loss.", POSITIVE),
    ],
)
def test_label_with_our_list(sentence: str, expected: str) -> None:
    assert agreement.label_with_word_list(sentence, LIST) == expected


@pytest.mark.parametrize(
    "compound, expected",
    [(0.05, POSITIVE), (0.0499, NEUTRAL), (0.0, NEUTRAL), (-0.0499, NEUTRAL), (-0.05, NEGATIVE)],
)
def test_vader_uses_the_published_limits(compound: float, expected: str) -> None:
    assert agreement.label_from_vader(compound) == expected


def test_vader_gives_its_published_example_score() -> None:
    # From the README of the official repository.
    analyzer = vader.make_analyzer()
    assert vader.score_sentence(analyzer, "VADER is smart, handsome, and funny.") == 0.8316
    assert vader.score_sentence(analyzer, "The book was good.") == 0.4404


def test_a_report_is_the_average_of_all_sentences_neutral_ones_too() -> None:
    analyzer = vader.make_analyzer()
    sentences = ["The book was good.", "The stand is yellow."]
    assert vader.score_sentences(analyzer, sentences) == pytest.approx(0.2202)
    with pytest.raises(vader.VaderError, match="No sentences"):
        vader.score_sentences(analyzer, [])


def test_a_changed_vader_word_list_is_refused(tmp_path: Path) -> None:
    text = vader.LEXICON.read_text(encoding="utf-8")
    changed = tmp_path / "lexicon.txt"
    changed.write_text(text + "\n", encoding="utf-8")
    vader.make_analyzer(changed)  # only a line break more, like the official file
    changed.write_text(text.replace("good\t1.9", "good\t2.9"), encoding="utf-8")
    with pytest.raises(vader.VaderError, match="not the published"):
        vader.make_analyzer(changed)


def test_agreement_in_total_and_for_each_label() -> None:
    user = [POSITIVE, POSITIVE, POSITIVE, NEGATIVE, NEUTRAL]
    method = [POSITIVE, NEUTRAL, NEGATIVE, NEGATIVE, POSITIVE]
    result = agreement.agreement(user, method)
    found = {}
    for group in result:
        found[group] = (result[group].agreed, result[group].total)
    assert found == {"total": (2, 5), POSITIVE: (1, 3), NEGATIVE: (1, 1), NEUTRAL: (0, 1)}
    with pytest.raises(ValueError):
        agreement.agreement(user, method[:4])


def test_wilson_interval() -> None:
    # By hand for 8 of 10: middle (0.8 + 3.8415/20) / 1.38415 = 0.71674
    # reach 1.96 * sqrt(0.016 + 3.8415/400) / 1.38415 = 0.22659
    share = agreement.make_share(8, 10)
    assert share.low == pytest.approx(0.4902, abs=0.0001)
    assert share.high == pytest.approx(0.9433, abs=0.0001)
    assert agreement.make_share(0, 10).low == 0
    assert agreement.make_share(10, 10).high == pytest.approx(1)
    assert agreement.make_share(0, 0) == agreement.Share(0, 0, None, None)


def test_difference_compares_the_same_sentences() -> None:
    user = [POSITIVE] * 50 + [NEUTRAL] * 50
    good = [POSITIVE] * 50 + [NEUTRAL] * 50
    neutral = [NEUTRAL] * 100
    middle, low, high = agreement.difference_interval(user, good, neutral)
    assert middle == 0.5
    # By hand: 0.5 plus and minus 1.96 * sqrt(0.25 / 100) = 0.098
    assert low == pytest.approx(0.402, abs=0.015)
    assert high == pytest.approx(0.598, abs=0.015)
    assert agreement.difference_interval(user, neutral, good)[0] == -0.5
    assert agreement.difference_interval(user, good, good) == (0, 0, 0)
