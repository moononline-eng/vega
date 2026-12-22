"""Turn the web page of a press release into plain text.

Nothing is summarized or cut away. Each paragraph becomes a line, and each table row a
line with its cells separated by " | ".
"""

import re
from html.parser import HTMLParser

from vega_llm.sentences import CELL_SEPARATOR, split_sentences

# Less than this is not a whole press release, for example only a picture or a link.
MINIMUM_SENTENCES = 10

BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "hr",
    "table", "section", "article", "center", "title",
}
SKIPPED_TAGS = {"script", "style", "head"}
# These tags never have an end tag.
VOID_TAGS = {"br", "hr", "img", "meta", "link", "input", "col", "area", "base", "wbr"}

BULLETS = {"•", "·", "●", "▪", "■", "◦", "○", "–", "—", "-", "*", "o", "§", "➢", "✓"}
HAS_LETTERS = re.compile(r"[A-Za-z]{2,}")
# Some reports are page images with the text hidden behind them. There, a whole page is
# one line, with its bullet points in the middle.
INLINE_BULLET = re.compile(r"\s+(?=[•●▪■]\s)")
INVISIBLE = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u00ad]")


class ExtractionError(Exception):
    """The page holds too little text to be a press release."""


def clean_line(text: str) -> str:
    """Remove invisible characters and repeated spaces."""
    return " ".join(INVISIBLE.sub("", text).split())


def join_cells(cells: list[str]) -> str:
    """Join the filled cells of a row, keeping "$", "%" and brackets with their number."""
    parts: list[str] = []
    glue_next = ""
    for index in range(len(cells)):
        cell = cells[index]
        # A dash in front of text is a bullet. In front of a number it means zero.
        starts_text = index == 0 and len(cells) > 1 and HAS_LETTERS.search(cells[1])
        if cell in BULLETS and starts_text:
            glue_next = cell + " "
        elif cell in ("$", "($", "(", "€", "£"):
            glue_next += cell
        elif re.fullmatch(r"[)%]+|%\s*\)", cell) and len(parts) > 0 and glue_next == "":
            parts[-1] += cell
        else:
            parts.append(glue_next + cell)
            glue_next = ""
    if glue_next.strip() != "":
        parts.append(glue_next.strip())
    return CELL_SEPARATOR.join(parts)


class PageReader(HTMLParser):
    """Collects the visible text. Tables inside tables are handled with a stack."""

    def __init__(self) -> None:
        # convert_charrefs turns "&amp;" into "&" before the text arrives here.
        super().__init__(convert_charrefs=True)
        # The first buffer is the page. Every open table cell adds one more.
        self.buffers: list[list[str]] = [[]]
        # One entry per open table: the finished cells of its current row.
        self.rows: list[list[str]] = []
        # One entry per open table: whether one of its cells is open.
        self.cell_open: list[bool] = []
        self.hidden_depth = 0

    def write(self, text: str) -> None:
        self.buffers[-1].append(text)

    def close_cell(self) -> None:
        if len(self.cell_open) > 0 and self.cell_open[-1]:
            self.rows[-1].append("".join(self.buffers.pop()))
            self.cell_open[-1] = False

    def close_row(self) -> None:
        """Write the finished row to the surrounding page or cell."""
        if len(self.rows) == 0:
            return
        self.close_cell()
        cells = self.rows[-1]
        self.rows[-1] = []
        filled = []
        for cell in cells:
            if clean_line(cell) != "":
                filled.append(cell)
        if len(filled) == 1:
            # A single cell is only layout, so its paragraphs are kept apart.
            self.write("\n" + filled[0] + "\n")
        elif len(filled) > 1:
            cleaned = []
            for cell in filled:
                cleaned.append(clean_line(cell))
            self.write("\n" + join_cells(cleaned) + "\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        style = ""
        for name, value in attrs:
            if name == "style" and value is not None:
                style = value.replace(" ", "").lower()
        is_hidden = tag in SKIPPED_TAGS or "display:none" in style
        if self.hidden_depth > 0 or is_hidden:
            # Count open tags, so that the end of the hidden part is found.
            if tag not in VOID_TAGS:
                self.hidden_depth += 1
            return
        if tag == "table":
            self.write("\n")
            self.rows.append([])
            self.cell_open.append(False)
        elif tag == "tr":
            self.close_row()
        elif tag in ("td", "th") and len(self.rows) > 0:
            self.close_cell()
            self.buffers.append([])
            self.cell_open[-1] = True
        elif tag in BLOCK_TAGS:
            self.write("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.hidden_depth > 0:
            if tag not in VOID_TAGS:
                self.hidden_depth -= 1
            return
        if tag == "table" and len(self.rows) > 0:
            self.close_row()
            self.rows.pop()
            self.cell_open.pop()
            self.write("\n")
        elif tag == "tr":
            self.close_row()
        elif tag in ("td", "th"):
            self.close_cell()
        elif tag in BLOCK_TAGS:
            self.write("\n")

    def handle_data(self, data: str) -> None:
        if self.hidden_depth == 0:
            # A line break in the source is only a space on the page.
            self.write(data.replace("\r", " ").replace("\n", " "))

    def finish(self) -> str:
        """Close tables that the page forgot to close, and return all text."""
        self.close()
        while len(self.rows) > 0:
            self.close_row()
            self.rows.pop()
            self.cell_open.pop()
        return "".join(self.buffers[0])


def read_page(page: str) -> str:
    """The visible text of any page, one paragraph or table row per line."""
    reader = PageReader()
    reader.feed(page)
    lines = []
    for raw_line in reader.finish().splitlines():
        line = clean_line(raw_line)
        if line == "":
            continue
        if CELL_SEPARATOR in line:
            lines.append(line)
            continue
        for part in INLINE_BULLET.split(line):
            lines.append(part)
    return "\n".join(lines)


def extract_text(page: str) -> str:
    """The visible text of a press release. A nearly empty page is refused."""
    text = read_page(page)
    if len(split_sentences(text)) < MINIMUM_SENTENCES:
        raise ExtractionError(f"Fewer than {MINIMUM_SENTENCES} sentences of text")
    return text
