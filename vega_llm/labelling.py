"""Show sentences one at a time and save the user's label after each key press.

It never shows a suggestion, a score, or which report a sentence comes from.
"""

import csv
import os
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

NOT_UNDERSTOOD = "not understood"
# Sentences that the user did not understand are counted, but left out of the agreement.
LABELS = {"p": "positive", "n": "negative", "u": "neutral", "?": NOT_UNDERSTOOD}
BACK = "b"
# The last one is Ctrl+C.
QUIT = ("q", "\x03")
HELP = (
    "p = positive   n = negative   u = neutral   ? = do not understand\n"
    "b = go back    q = save and quit"
)


class LabelFileError(Exception):
    """A sentence or label file is damaged or doesn't fit the others."""


@dataclass(frozen=True)
class Part:
    """One file of sentences and the file its labels are saved in."""

    sentences: Path
    labels: Path


@dataclass
class Item:
    part: Part
    number: str
    sentence: str
    label: str


def load_items(parts: list[Part]) -> list[Item]:
    """All sentences in order, with the labels saved so far."""
    items = []
    for part in parts:
        saved = {}
        if part.labels.exists():
            with open(part.labels, encoding="utf-8", newline="") as file:
                for row in csv.DictReader(file):
                    if row["label"] not in LABELS.values():
                        raise LabelFileError(f"Unknown label for number {row['number']}")
                    saved[row["number"]] = row["label"]
        with open(part.sentences, encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                label = saved.pop(row["number"], "")
                items.append(Item(part, row["number"], row["sentence"], label))
        if len(saved) > 0:
            raise LabelFileError(f"{part.labels.name} has labels without a sentence")
    return items


def save_labels(items: list[Item], part: Part) -> None:
    """Write the labels of one part. A crash can't leave a half-written file."""
    temporary = part.labels.with_suffix(".tmp")
    with open(temporary, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["number", "label"])
        for item in items:
            if item.part == part and item.label != "":
                writer.writerow([item.number, item.label])
    os.replace(temporary, part.labels)


def next_unlabelled(items: list[Item]) -> int:
    """The place of the first sentence without a label, or the end."""
    for index in range(len(items)):
        if items[index].label == "":
            return index
    return len(items)


def screen(items: list[Item], index: int) -> str:
    """What the user sees for one sentence."""
    if index == len(items):
        return f"All {len(items)} sentences are labelled.\n\nb = go back   q = quit"
    item = items[index]
    lines = [f"Sentence {item.number}   ({index + 1} of {len(items)})", ""]
    lines.extend(textwrap.wrap(item.sentence, width=76))
    lines.append("")
    if item.label != "":
        lines.append(f"Your earlier answer: {item.label}")
    lines.append(HELP)
    return "\n".join(lines)


def run(parts: list[Part], read_key: Callable[[], str], show: Callable[[str], None]) -> int:
    """Label until the user quits. Returns how many sentences have a label."""
    items = load_items(parts)
    index = next_unlabelled(items)
    while True:
        show(screen(items, index))
        key = read_key().lower()
        if key in QUIT:
            break
        if key == BACK:
            index = max(index - 1, 0)
        elif key in LABELS and index < len(items):
            items[index].label = LABELS[key]
            save_labels(items, items[index].part)
            index = next_unlabelled(items)
    done = 0
    for item in items:
        if item.label != "":
            done += 1
    return done
