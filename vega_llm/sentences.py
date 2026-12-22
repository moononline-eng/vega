"""Split the text of a report into sentences.

Both baselines and the sentences the user labels use exactly this split. Table rows
are left out: a label such as "Net loss per share" is not a statement about the news.
"""

import re

# extract.py puts this between the cells of a table row.
CELL_SEPARATOR = " | "

# Shorter pieces are mostly headings, names and addresses.
MINIMUM_WORDS = 5

# A full stop after one of these does not end a sentence.
ABBREVIATIONS = {
    "inc", "corp", "co", "ltd", "llc", "plc", "no", "nos", "mr", "mrs", "ms", "dr",
    "jr", "sr", "st", "vs", "approx", "e.g", "i.e", "u.s", "u.k", "jan", "feb", "mar",
    "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "fig", "etc",
    "a.m", "p.m", "n.a", "n.v", "s.a", "l.p", "d.c", "n.y", "ph.d",
}

# A possible end: . ! or ?, perhaps a closing quote or bracket, then a space and
# something that can start a sentence.
POSSIBLE_END = re.compile(r"[.!?][\"'”’)\]]*\s+(?=[\"'“‘(\[]*[A-Z0-9$])")

# Such as "7", "- 7 -" or "Page 7 of 12".
PAGE_NUMBER = re.compile(r"[-–—\s]*(?:page\s+)?\d{1,3}(?:\s+of\s+\d+)?[-–—\s]*", re.IGNORECASE)

# A word has at least two letters, so numbers and single letters do not count.
WORD = re.compile(r"[A-Za-z]{2,}")


def ends_with_abbreviation(text: str) -> bool:
    """Whether the text before a full stop ends in an abbreviation or an initial."""
    last_word = text.split(" ")[-1].lower().lstrip("(\"'“‘[")
    if last_word in ABBREVIATIONS:
        return True
    # A single letter is an initial, as in "John D. Smith".
    return len(last_word) == 1 and last_word.isalpha()


def split_line(line: str) -> list[str]:
    """Split one line of prose into sentences."""
    sentences = []
    start = 0
    for match in POSSIBLE_END.finditer(line):
        is_full_stop = line[match.start()] == "."
        if is_full_stop and ends_with_abbreviation(line[start : match.start()]):
            continue
        sentences.append(line[start : match.end()].strip())
        start = match.end()
    rest = line[start:].strip()
    if rest:
        sentences.append(rest)
    return sentences


def join_broken_lines(lines: list[str]) -> list[str]:
    """Join a sentence that a page break has cut in two.

    A line continues the line before if it starts with a small letter and the line
    before has no end mark. A page number between them is left out.
    """
    joined: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if PAGE_NUMBER.fullmatch(line) is not None:
            continue
        if (
            len(joined) > 0
            and line[:1].islower()
            and CELL_SEPARATOR not in line
            and CELL_SEPARATOR not in joined[-1]
            and not joined[-1].endswith((".", "!", "?", ":"))
        ):
            joined[-1] += " " + line
        else:
            joined.append(line)
    return joined


def split_sentences(text: str) -> list[str]:
    """All sentences of a report with at least MINIMUM_WORDS words, in order."""
    sentences = []
    for line in join_broken_lines(text.splitlines()):
        if CELL_SEPARATOR in line:
            continue
        for sentence in split_line(line):
            if len(WORD.findall(sentence)) >= MINIMUM_WORDS:
                sentences.append(sentence)
    return sentences
