"""Which sentences are worth labelling.

Left out: forward-looking statements, legal notices, contact information, headings,
and pieces that are not whole sentences. The filter never looks at whether a sentence
is good or bad news.
"""

import re

from vega_llm.sentences import CELL_SEPARATOR, WORD, join_broken_lines, split_line

MINIMUM_WORDS = 8
# Longer ones are legal lists that can fill a page.
LONGEST_SENTENCE = 600
LONGEST_HEADING = 15

# Everything under such a heading is left out, until the next heading.
SKIPPED_HEADING = re.compile(
    r"forward[- ]looking|safe harbor|cautionary|disclaimer|legal|risk factors|notice|"
    r"trademark|contact|conference call|webcast|additional information",
    re.IGNORECASE,
)
# A paragraph with one of these is left out completely.
SKIPPED_PARAGRAPH = re.compile(
    r"forward[- ]looking|safe harbor|private securities litigation|could cause|"
    r"differ materially|risks and uncertainties|risk factors|undertakes? no|"
    r"no obligation|disclaims?\b|no assurance|not guarantee|"
    r"securities and exchange commission|\bSEC\b|form (?:10|8)-|offer to (?:sell|buy)|"
    r"solicitation|trademark|should not be considered|not a substitute|"
    r"webcast|conference call|\bdial|replay|www\.|https?:|\.com\b|@|"
    r"investor relations|please visit|facebook|linkedin|"
    r"\(?\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b",
    re.IGNORECASE,
)
WHOLE_SENTENCE = re.compile(r"[\"“‘'(\[]*[A-Z0-9$].*\.[\"”’')\]]*", re.DOTALL)
# Excel would read a cell that starts with one of these as a formula.
LEADING_MARKS = "•·●▪■◦○–—-*+=@ "


def is_heading(line: str) -> bool:
    """A short line without an end mark that is not a bullet point."""
    if line[:1] in LEADING_MARKS or line[:1].islower():
        return False
    # A quote can end with a full stop and then a quotation mark.
    end = line.rstrip("\"”’')] ")
    return len(line.split()) <= LONGEST_HEADING and not end.endswith((".", ";", ","))


def is_usable(sentence: str) -> bool:
    if len(WORD.findall(sentence)) < MINIMUM_WORDS or len(sentence) > LONGEST_SENTENCE:
        return False
    return WHOLE_SENTENCE.fullmatch(sentence) is not None


def usable_sentences(text: str) -> list[str]:
    """The sentences of a report that can be labelled, in order, without repeats."""
    usable = []
    in_skipped_section = False
    for line in join_broken_lines(text.splitlines()):
        if line == "" or CELL_SEPARATOR in line:
            continue
        if is_heading(line):
            in_skipped_section = SKIPPED_HEADING.search(line) is not None
            continue
        if in_skipped_section or SKIPPED_PARAGRAPH.search(line) is not None:
            continue
        for sentence in split_line(line):
            shown = sentence.lstrip(LEADING_MARKS)
            if is_usable(shown) and shown not in usable:
                usable.append(shown)
    return usable
