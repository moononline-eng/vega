"""Label sentences 51-100, one key press at a time.

Run from the project folder:
    .\\.venv\\Scripts\\python label_sentences.py          the real sentences
    .\\.venv\\Scripts\\python label_sentences.py --demo   three made-up ones, to practise

It continues where you stopped.
"""

import csv
import msvcrt
import os
import sys
import tempfile
from pathlib import Path

from vega_llm.labelling import Part, run

FOLDER = Path("data_llm") / "labelling"
# Sentences 1-50 were meant for improving the word list. The user skipped that step.
PARTS = [Part(FOLDER / "sentences_51-100.csv", FOLDER / "labels_51-100.csv")]
DEMO = [
    "The lemonade stand sold twice as many cups as it did last summer.",
    "Rain closed the lemonade stand for most of the week in July.",
    "The lemonade stand is painted yellow and stands next to the library.",
]


def read_key() -> str:
    key = msvcrt.getwch()
    # Arrow and function keys send two characters. Both are thrown away.
    if key in ("\x00", "\xe0"):
        msvcrt.getwch()
        return ""
    return key


def show(text: str) -> None:
    os.system("cls")
    print(text, flush=True)


def main() -> None:
    if "--demo" in sys.argv:
        with tempfile.TemporaryDirectory() as folder:
            sentences = Path(folder) / "demo.csv"
            with open(sentences, "w", encoding="utf-8", newline="") as file:
                writer = csv.writer(file)
                writer.writerow(["number", "sentence"])
                for index in range(len(DEMO)):
                    writer.writerow([index + 1, DEMO[index]])
            run([Part(sentences, Path(folder) / "labels.csv")], read_key, show)
        print("\nThat was only practice. Nothing was saved.")
        return
    done = run(PARTS, read_key, show)
    print(f"\nSaved. {done} of 50 sentences are labelled.")


if __name__ == "__main__":
    main()
