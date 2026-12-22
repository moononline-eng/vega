"""Tests for the sentence filter and the labelling program, with made-up sentences."""

import csv
from pathlib import Path

import pytest

import label_sentences
from vega_llm.label_filter import usable_sentences
from vega_llm.labelling import LabelFileError, Part, run

GOOD = "The lemonade stand sold twice as many cups as last year."


# --- The filter -----------------------------------------------------------------


@pytest.mark.parametrize(
    "sentence",
    [
        GOOD,
        "“We sold more lemonade than in any other summer,” said the owner of the stand.",
        "“The owner of the stand said that they sold more lemonade.”",
        "$5 was the price of a cup of lemonade during the whole summer.",
    ],
)
def test_whole_sentences_are_kept(sentence: str) -> None:
    assert usable_sentences(sentence) == [sentence]


@pytest.mark.parametrize(
    "line",
    [
        "The stand sold more cups this year.",  # seven words
        "The lemonade stand sold twice as many cups as last year",  # no full stop
        "The lemonade stand sold twice as many cups as last year;",
        "and the lemonade stand sold twice as many cups as last year.",
        "The lemonade stand sold twice as many | cups as last year.",  # a table row
        "The stand sold " + "many " * 130 + "cups of lemonade.",  # over 600 characters
        "These forward-looking statements are about how much lemonade we may sell.",
        "Bad weather could cause the results of the stand to become different.",
        "The stand files its reports with the SEC at the end of each year.",
        "We will hold a conference call about the lemonade stand on Monday morning.",
        "Read more about the lemonade stand and its owners on www.example.com today.",
        "Call the owner of the lemonade stand on (555) 555-0100 for more information.",
        f"{GOOD} Actual results may differ materially.",  # the whole paragraph goes
    ],
)
def test_everything_else_is_left_out(line: str) -> None:
    assert usable_sentences(line) == []


def test_sections_are_left_out_until_the_next_heading() -> None:
    other = "The owner bought a new table for the stand in the spring."
    text = f"Cautionary Statement\n{other}\nSummer Results\n{GOOD}\n• {GOOD}\nContacts\n{other}"
    assert usable_sentences(text) == [GOOD]


# --- The program ----------------------------------------------------------------


def make_parts(folder: Path) -> list[Part]:
    parts = []
    for name, numbers in (("a", (1, 2)), ("b", (3, 4))):
        part = Part(folder / f"{name}.csv", folder / f"{name}_labels.csv")
        with open(part.sentences, "w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["number", "sentence", "accession"])
            for number in numbers:
                writer.writerow([number, f"Made-up sentence {number}.", "secret-source"])
        parts.append(part)
    return parts


def press(parts: list[Part], keys: list[str]) -> tuple[int, list[str]]:
    """Run the program with these keys. Returns the count and everything shown."""
    shown: list[str] = []
    waiting = list(keys)

    def read_key() -> str:
        return waiting.pop(0)

    return run(parts, read_key, shown.append), shown


def saved(part: Part) -> list[list[str]]:
    with open(part.labels, encoding="utf-8", newline="") as file:
        return list(csv.reader(file))[1:]


def test_keys_give_the_right_labels_in_the_right_files(tmp_path: Path) -> None:
    parts = make_parts(tmp_path)
    done, shown = press(parts, ["p", "N", "u", "p", "q"])
    assert done == 4
    assert saved(parts[0]) == [["1", "positive"], ["2", "negative"]]
    assert saved(parts[1]) == [["3", "neutral"], ["4", "positive"]]
    for number in range(4):
        assert f"Sentence {number + 1}   ({number + 1} of 4)\n\nMade-up sentence {number + 1}." in shown[number]
        for other in range(4):
            assert (f"Made-up sentence {other + 1}." in shown[number]) == (other == number)
    assert "All 4 sentences are labelled" in shown[4]


def test_question_mark_means_not_understood(tmp_path: Path) -> None:
    parts = make_parts(tmp_path)
    done, shown = press(parts, ["?", "p", "b", "b", "q"])
    assert done == 2
    assert saved(parts[0]) == [["1", "not understood"], ["2", "positive"]]
    assert "Your earlier answer: not understood" in shown[4]
    assert "Sentence 3   (3 of 4)" in press(parts, ["q"])[1][0]


def test_it_starts_at_51_and_leaves_other_labels_alone(tmp_path: Path) -> None:
    assert len(label_sentences.PARTS) == 1
    assert label_sentences.PARTS[0].sentences.name == "sentences_51-100.csv"
    assert label_sentences.PARTS[0].labels.name == "labels_51-100.csv"

    parts = make_parts(tmp_path)
    press(parts, ["p", "n", "u", "q"])
    # Only the second file, like the real program. It continues after the saved label.
    done, shown = press([parts[1]], ["n", "q"])
    assert "Sentence 4   (2 of 2)" in shown[0]
    assert done == 2
    assert saved(parts[0]) == [["1", "positive"], ["2", "negative"]]
    assert saved(parts[1]) == [["3", "neutral"], ["4", "negative"]]


def test_each_answer_is_saved_at_once(tmp_path: Path) -> None:
    parts = make_parts(tmp_path)
    # The keys run out, which stops the program like a crash would.
    with pytest.raises(IndexError):
        press(parts, ["p"])
    assert saved(parts[0]) == [["1", "positive"]]


@pytest.mark.parametrize("quit_key", ["q", "\x03"])
def test_it_continues_where_the_user_stopped(tmp_path: Path, quit_key: str) -> None:
    parts = make_parts(tmp_path)
    assert press(parts, ["p", "n", "u", quit_key])[0] == 3
    done, shown = press(parts, ["n", "q"])
    assert "Sentence 4   (4 of 4)" in shown[0]
    assert done == 4
    assert saved(parts[0]) == [["1", "positive"], ["2", "negative"]]


def test_going_back_changes_an_answer_and_keeps_the_others(tmp_path: Path) -> None:
    parts = make_parts(tmp_path)
    _, shown = press(parts, ["p", "n", "u", "b", "b", "u", "q"])
    assert "Sentence 2   (2 of 4)" in shown[5]
    assert "Your earlier answer: negative" in shown[5]
    assert "Sentence 4   (4 of 4)" in shown[6]
    assert saved(parts[0]) == [["1", "positive"], ["2", "neutral"]]
    assert saved(parts[1]) == [["3", "neutral"]]


def test_going_back_works_at_the_start_and_at_the_end(tmp_path: Path) -> None:
    parts = make_parts(tmp_path)
    _, shown = press(parts, ["b", "p", "p", "p", "p", "p", "b", "n", "q"])
    assert "Sentence 1   (1 of 4)" in shown[1]
    assert "Sentence 4   (4 of 4)" in shown[7]
    assert saved(parts[1]) == [["3", "positive"], ["4", "negative"]]


def test_other_keys_do_nothing(tmp_path: Path) -> None:
    parts = make_parts(tmp_path)
    done, shown = press(parts, ["x", "", "1", " ", "q"])
    assert done == 0
    assert shown == [shown[0]] * 5
    assert not parts[0].labels.exists()


def test_no_suggestion_or_source_is_shown(tmp_path: Path) -> None:
    _, shown = press(make_parts(tmp_path), ["q"])
    assert shown == [
        "Sentence 1   (1 of 4)\n\nMade-up sentence 1.\n\n"
        "p = positive   n = negative   u = neutral   ? = do not understand\n"
        "b = go back    q = save and quit"
    ]


@pytest.mark.parametrize("row", ["1,good", "9,positive"])
def test_a_damaged_label_file_stops_the_program(tmp_path: Path, row: str) -> None:
    parts = make_parts(tmp_path)
    parts[0].labels.write_text(f"number,label\n{row}\n", encoding="utf-8")
    with pytest.raises(LabelFileError):
        press(parts, ["p"])


def test_arrow_keys_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    # The second character of the up arrow is "H", of others it can be a real key.
    waiting = ["\xe0", "p", "n"]

    def fake_getwch() -> str:
        return waiting.pop(0)

    monkeypatch.setattr(label_sentences.msvcrt, "getwch", fake_getwch)
    assert label_sentences.read_key() == ""
    assert label_sentences.read_key() == "n"
