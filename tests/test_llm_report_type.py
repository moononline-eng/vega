"""Tests for telling full reports from short notices, with made-up filings only."""

import hashlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from vega_llm import report_type
from vega_llm.filings import Filing
from vega_llm.report_type import (
    Classification,
    classify,
    find_period_end,
    first_full_reports,
    is_transcript,
)

# Version 1.0, approved by the user on 2026-12-22.
LOCKED_RULE_HASH = (
    "b5112080142602730bf527c360697abe78c3c54a0ba71844386eb5ac8031bd3a"
)

FILED = date(2025, 4, 24)
HEADING = "Three Months Ended | March 31, 2025 | March 31, 2024"
STATEMENT = {
    "revenue": "Total net revenues | $100 | $90",
    "costs": "Cost of goods sold | 60 | 50",
    "net income": "Net income | 40 | 40",
    "earnings per share": "Diluted earnings per share | $1.10 | $1.00",
}


def report(without: str = "", heading: str = HEADING) -> str:
    lines = [heading]
    for part in STATEMENT:
        if part != without:
            lines.append(STATEMENT[part])
    return "\n".join(lines)


def test_an_income_statement_for_a_recent_quarter_is_a_full_report() -> None:
    assert classify(["cover", report()], FILED) == Classification(True, (), date(2025, 3, 31))


@pytest.mark.parametrize("part", list(STATEMENT))
def test_each_part_is_needed(part: str) -> None:
    result = classify([report(without=part)], FILED)
    assert not result.is_full_report
    assert result.missing == (part,)


def test_the_same_words_in_sentences_are_not_enough() -> None:
    text = (
        "Results for the quarter ended March 31, 2025.\n"
        "Total net revenues were 100 and cost of goods sold was 60.\n"
        "Net income was 40 and diluted earnings per share were $1.10."
    )
    assert not classify([text], FILED).is_full_report


def test_row_labels_without_numbers_are_not_enough() -> None:
    text = report().replace("$1.10 | $1.00", "n/a | n/a")
    assert classify([text], FILED).missing == ("earnings per share",)


def test_the_parts_must_be_close_together_and_in_one_document() -> None:
    filler = "Other row | 1\n" * 500
    text = report(without="revenue")
    assert not classify([STATEMENT["revenue"] + "\n" + filler + text], FILED).is_full_report
    assert not classify([HEADING + "\n" + STATEMENT["revenue"], text], FILED).is_full_report


@pytest.mark.parametrize("cells", ["(4.0)% | 3.1 %", "$100 | 4.0%", "$100 | (4.0)%"])
def test_percentage_changes_are_not_amounts(cells: str) -> None:
    # Found in Kenvue's preliminary figures of 2025-07-14.
    changed = report().replace("$100 | $90", cells)
    assert classify([changed], FILED).missing == ("revenue",)


@pytest.mark.parametrize("days, expected", [(75, True), (76, False)])
def test_old_figures_shown_again_are_not_a_report(days: int, expected: bool) -> None:
    # Found in Prudential's filing of 2025-01-15 with third-quarter figures.
    text = report() + "\nAs of March 31, 2025 and as of March 31, 2025"
    result = classify([text], date(2025, 3, 31) + timedelta(days=days))
    assert result.is_full_report is expected
    assert result.missing == (() if expected else ("recent quarter",))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Three Months Ended | March 31, | 2025", date(2025, 3, 31)),
        ("Three Months Ended 31 March 2025", date(2025, 3, 31)),
        ("Three Months Ended March 31,\n($ in millions) | 2024 | 2025", date(2025, 3, 31)),
        ("quarter ended February 28, and", date(2025, 2, 28)),
        ("named once and long ago: ended December 31, 2024", None),
        ("ended March 31, 2025 and ended March 31, 2024", date(2025, 3, 31)),
        ("at April 20, 2025, ended March 29, 2025", date(2025, 3, 29)),
        ("April 24, 2025 - April 24, 2025 - ended March 31, 2025", date(2025, 3, 31)),
        ("ended March 31, 2025, dividend for owners on April 15, 2025", date(2025, 3, 31)),
        ("ended February 30, 2025", None),
        ("ending June 30, 2025", None),
        ("First Quarter of 2025. See the annual report of January 3, 2025", None),
    ],
)
def test_quarter_end_in_every_way_it_is_written(text: str, expected: date | None) -> None:
    assert find_period_end(text, FILED) == expected


def test_a_date_without_a_year_can_be_last_year() -> None:
    text = "Three Months Ended December 31,"
    assert find_period_end(text, date(2025, 1, 23)) == date(2024, 12, 31)


def test_quarter_end_is_the_date_named_most_often() -> None:
    # Found in Amcor's report: a footnote named a later date once.
    text = (
        "quarter ended December 31, 2024\nended December 31, 2023\n"
        "Six Months Ended | December 31, | 2024\n"
    ) * 6 + "five trading days ended January 28, 2025"
    assert find_period_end(text, date(2025, 2, 4)) == date(2024, 12, 31)


def test_two_dates_named_about_equally_often_give_the_later_one() -> None:
    # Found in Target's report: last year's date was named 32 times, its own 31 times.
    text = "ended February 3, 2024\n" * 32 + "ended February 1, 2025\n" * 31
    assert find_period_end(text, date(2025, 3, 4)) == date(2025, 2, 1)
    few = "ended March 31, 2025\n" * 3 + "ended April 4, 2025\n"
    assert find_period_end(few, FILED) == date(2025, 3, 31)


def test_page_images_without_table_rows_are_read_too() -> None:
    # Found in the reports of Ford, Apollo and Corteva: each page is one line of text.
    text = (
        "Three Months Ended March 31, 2025 2024 Total revenues 158,057 176,191 Costs and "
        "expenses Cost of sales 134,397 150,550 Net income/(loss) (2,152) 4,329 "
        "Diluted income/(loss) $ (0.49) $ 1.08"
    )
    assert classify([text], FILED).is_full_report


def test_a_label_does_not_take_the_amounts_of_the_next_row() -> None:
    text = "(In millions, except per share amounts)\n" + report(without="earnings per share")
    text += "\nper share data\nOther row | 1 | 2"
    assert classify([text], FILED).missing == ("earnings per share",)


def test_a_company_name_with_a_full_stop_is_allowed_in_a_label() -> None:
    # Found in Biogen's report.
    text = report().replace("Net income |", "Net income attributable to Biogen Inc. |")
    assert classify([text], FILED).is_full_report


def test_a_single_amount_is_not_a_statement() -> None:
    text = report().replace(" | $90", "")
    assert classify([text], FILED).missing == ("revenue",)


def test_a_report_without_dates_still_counts() -> None:
    # Found in Trimble's report, which only says "First Quarter of 2025".
    result = classify([report(heading="First Quarter of | 2025 | 2024")], FILED)
    assert result == Classification(True, (), None)


def filing(number: int, form: str = "8-K") -> Filing:
    accepted = datetime(2025, 1, number, tzinfo=timezone.utc)
    return Filing(1, "Example", form, str(number), accepted)


def test_first_full_report_of_each_quarter_counts() -> None:
    first_quarter = Classification(True, (), date(2025, 3, 31))
    notice = Classification(False, ("revenue",), date(2025, 3, 31))
    near = Classification(True, (), date(2025, 4, 20))
    next_quarter = Classification(True, (), date(2025, 4, 21))
    classified = [
        (filing(1), notice),
        (filing(2, "8-K/A"), first_quarter),
        (filing(3), first_quarter),
        (filing(4), first_quarter),
        (filing(5), near),
        (filing(6), next_quarter),
    ]
    counted, set_aside = first_full_reports(classified)
    assert counted == [filing(3), filing(6)]
    assert set_aside == [filing(1), filing(2, "8-K/A"), filing(4), filing(5)]


def test_reports_without_a_known_quarter_use_the_time_between_them() -> None:
    known = Classification(True, (), date(2025, 3, 31))
    unknown = Classification(True, (), None)
    start = datetime(2025, 5, 1, tzinfo=timezone.utc)
    filings = []
    for days in (0, 44, 45):
        filings.append(Filing(1, "Example", "8-K", str(days), start + timedelta(days=days)))
    classified = [(filings[0], known), (filings[1], unknown), (filings[2], unknown)]
    counted, _ = first_full_reports(classified)
    assert counted == [filings[0], filings[2]]


def test_later_filings_never_change_earlier_decisions() -> None:
    notice = Classification(False, ("revenue",), None)
    full = Classification(True, (), date(2025, 3, 31))
    classified = [(filing(1), notice), (filing(2), full), (filing(3), full), (filing(4), notice)]
    final, _ = first_full_reports(classified)
    for length in range(len(classified) + 1):
        counted, _ = first_full_reports(classified[:length])
        assert counted == final[: len(counted)]
        expected = []
        for item in final:
            if int(item.accession) <= length:
                expected.append(item)
        assert counted == expected


# --- Transcripts ----------------------------------------------------------------

CALL = (
    "Operator: Good morning, and welcome to the Example conference call.\n"
    "Owner: We sold more lemonade.\n"
    "QUESTIONS AND ANSWERS\n"
    "Operator: Our first question is from a neighbour."
)
SPEECH = (
    "Hello, everyone, and welcome to today's call. We sold more lemonade.\n"
    "Operator, let's open the call up for questions."
)


@pytest.mark.parametrize(
    "transcript",
    [
        CALL,
        CALL.replace("\n", " "),  # a page image, all on one line
        CALL.replace("Operator: ", "Operator\n"),  # the speaker on a line of its own
        SPEECH,
    ],
)
def test_a_transcript_never_counts_even_with_a_full_income_statement(transcript: str) -> None:
    assert is_transcript(transcript)
    for text in (transcript + "\n" + report(), report() + "\n" + transcript):
        result = classify(["cover", text], FILED)
        assert not result.is_full_report
        assert result.missing == tuple(STATEMENT)


def test_a_transcript_next_to_a_real_report_does_not_hide_it() -> None:
    for texts in ([CALL + "\n" + report(), report()], [report(), SPEECH]):
        assert classify(texts, FILED).is_full_report


def test_a_transcript_does_not_block_a_later_report_for_the_same_quarter() -> None:
    transcript = classify([CALL + "\n" + report()], FILED)
    full = classify([report()], FILED)
    counted, set_aside = first_full_reports([(filing(1), transcript), (filing(2), full)])
    assert counted == [filing(2)]
    assert set_aside == [filing(1)]


@pytest.mark.parametrize(
    "text",
    [
        "A conference call with a question-and-answer session will be held. Ask the operator.",
        "Operator: dial 0.\nThe call has a question and answer session.",  # one turn only
        "Operator: Lemonade Ltd\nOperator: Juice Ltd",  # no questions
        "The owner will welcome you.\nWelcome to the call.",  # never opened for questions
        "After the speech we will open the call for questions.",  # no spoken welcome
    ],
)
def test_a_report_that_only_mentions_its_call_still_counts(text: str) -> None:
    assert not is_transcript(text)
    assert classify([report() + "\n" + text], FILED).is_full_report


# --- The lock -------------------------------------------------------------------


def test_the_rule_is_locked() -> None:
    """The rule may not change without a new version that the user has approved."""
    text = Path(report_type.__file__).read_text(encoding="utf-8")
    assert report_type.VERSION == "1.0"
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == LOCKED_RULE_HASH
