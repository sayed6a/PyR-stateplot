"""Places the parts of a report on pages (M8, ADR-027).

The parts become chunks that are never split: a line of text, a table row, a picture with
the first line of its caption. Pages are filled from the top; a heading stays with what
follows it, and a table that continues on the next page repeats its header.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

from matplotlib.font_manager import FontProperties, findfont, get_font
from matplotlib.ft2font import LoadFlags

from pyr_stateplot.application.ports import (
    PicturePart,
    PlacedRule,
    PlacedText,
    RenderItem,
    ReportPage,
    ReportPart,
    TablePart,
    TextPart,
    TextStyle,
)
from pyr_stateplot.domain.errors import RenderError
from pyr_stateplot.domain.graphics import MM_PER_INCH, POINTS_PER_INCH

FONT = "DejaVu Sans"
MM_PER_PT = MM_PER_INCH / POINTS_PER_INCH
SIDE_MM = 25.0
TOP_MM = 22.0
BOTTOM_MM = 22.0
FOOTER_MM = 12.0  # from the bottom edge to the footer's baseline
PICTURE_EDGE_MM = 5.0  # a wide picture may use the side margins up to here
TABLE_PT = 8.0
FOOTER_PT = 7.5
CELL_MM = 1.4  # kept clear at each side of a cell
ROW_MM = 1.0  # added to the height of each table row
INDENT_MM = 5.0
MIN_COLUMN_MM = 9.0  # narrower columns would break every word
LEADING = 1.35
TOLERANCE_MM = 0.01
_NUMBER = re.compile(r"[<>=p ]*[−+-]?\d[\d,]*(\.\d+)?(e[−+-]?\d+)?%?")


@dataclass(frozen=True)
class _Look:
    size_pt: float
    bold: bool = False
    grey: bool = False
    before_mm: float = 0.0
    after_mm: float = 0.0


LOOKS = {
    TextStyle.TITLE: _Look(17, bold=True, after_mm=2),
    TextStyle.AUTHORS: _Look(10.5, after_mm=1),
    TextStyle.HEADING: _Look(13, bold=True, before_mm=6, after_mm=2),
    TextStyle.SUBHEADING: _Look(9.5, bold=True, before_mm=3, after_mm=1),
    TextStyle.BODY: _Look(9.5, after_mm=3),
    TextStyle.LIST: _Look(9, after_mm=3),
    TextStyle.NOTE: _Look(7.5, grey=True, after_mm=1.2),
    TextStyle.CAPTION: _Look(8.5, after_mm=4),
}


@dataclass
class _Chunk:
    """Something that stays in one piece; places are relative to its top."""

    height_mm: float
    texts: list[PlacedText] = field(default_factory=list)
    rules: list[PlacedRule] = field(default_factory=list)
    items: list[RenderItem] = field(default_factory=list)
    before_mm: float = 0.0  # left out at the top of a page
    after_mm: float = 0.0  # may run off the bottom of a page
    keep_with_next: bool = False
    name: str = "A part of the report"
    header: _Chunk | None = None  # placed first when this chunk starts a page


# ---------------------------------------------------------------------- measuring
@lru_cache(maxsize=4)
def _font(bold: bool):
    return get_font(findfont(FontProperties(family=FONT, weight="bold" if bold else "normal")))


@lru_cache(maxsize=20_000)
def _advance(char: str, bold: bool) -> float:
    """Width of a character at a size of 1 pt."""
    font = _font(bold)
    glyph = font.load_char(ord(char), flags=LoadFlags.NO_SCALE)
    return glyph.horiAdvance / font.units_per_EM


def text_width_mm(text: str, size_pt: float, bold: bool = False) -> float:
    """The sum of the character widths; kerning only ever makes the drawn line narrower."""
    return sum(_advance(c, bold) for c in text) * size_pt * MM_PER_PT


def unprintable(text: str) -> str:
    """Characters the font does not have, each once; they would print as empty boxes."""
    known = _font(False)
    return "".join(
        dict.fromkeys(c for c in text if not c.isspace() and not known.get_char_index(ord(c)))
    )


def wrap(text: str, width_mm: float, size_pt: float, bold: bool = False) -> list[str]:
    """Lines no wider than ``width_mm``. Only a word that is wider by itself is broken."""
    lines = []
    for paragraph in text.split("\n"):
        line, used = "", 0.0
        space = text_width_mm(" ", size_pt, bold)
        for word in paragraph.split():
            wide = text_width_mm(word, size_pt, bold)
            if line and used + space + wide <= width_mm:
                line, used = f"{line} {word}", used + space + wide
                continue
            if line:
                lines.append(line)
            while wide > width_mm and len(word) > 1:
                fits = _fitting(word, width_mm, size_pt, bold)
                lines.append(word[:fits])
                word = word[fits:]
                wide = text_width_mm(word, size_pt, bold)
            line, used = word, wide
        lines.append(line)
    return lines


def _fitting(word: str, width_mm: float, size_pt: float, bold: bool) -> int:
    used = 0.0
    for count, char in enumerate(word):
        used += text_width_mm(char, size_pt, bold)
        if used > width_mm:
            return max(1, count)
    return len(word)


# --------------------------------------------------------------------------- parts
def _line(text: str, x: float, width: float, look: _Look) -> _Chunk:
    height = look.size_pt * LEADING * MM_PER_PT
    placed = PlacedText(x, look.size_pt * MM_PER_PT, text, look.size_pt, look.bold, look.grey)
    return _Chunk(height, texts=[placed] if text else [])


def _text(part: TextPart, width: float) -> list[_Chunk]:
    look = LOOKS[part.style]
    chunks: list[_Chunk] = []
    if part.style is TextStyle.LIST:
        for entry in part.text.split("\n"):
            lines = wrap(entry, width - INDENT_MM, look.size_pt)
            made = [_line(text, INDENT_MM, width, look) for text in lines]
            made[0].texts.insert(0, dataclasses.replace(made[0].texts[0], x_mm=1.0, text="•"))
            chunks += made
    else:
        chunks = [_line(t, 0, width, look) for t in wrap(part.text, width, look.size_pt, look.bold)]
    if len(chunks) > 1:  # no single first or last line of a paragraph on a page of its own
        chunks[0].keep_with_next = chunks[-2].keep_with_next = True
    chunks[0].before_mm = look.before_mm
    chunks[-1].after_mm = look.after_mm
    whole = part.keep_with_next or part.style in (TextStyle.HEADING, TextStyle.SUBHEADING)
    if whole:
        for chunk in chunks:
            chunk.keep_with_next = True
    return chunks


def column_widths(
    headers: Sequence[str], rows: Sequence[Sequence[str]], width_mm: float
) -> list[float]:
    """Natural widths if they fit; otherwise the widest columns share what is left."""
    lines = [(headers, True)] if headers else []
    lines += [(row, False) for row in rows]
    count = len(lines[0][0])
    natural = [2 * CELL_MM] * count
    for cells, bold in lines:
        for i, cell in enumerate(cells):
            for text in cell.split("\n"):
                wide = text_width_mm(text, TABLE_PT, bold) + 2 * CELL_MM
                natural[i] = max(natural[i], wide)
    if sum(natural) <= width_mm:
        return natural
    widths = list(natural)
    open_columns = set(range(count))
    left = width_mm
    if width_mm / count < MIN_COLUMN_MM:
        raise RenderError(
            f"A table with {count} columns does not fit on the page",
            user_action="Leave this table out of the report.",
        )
    while open_columns:
        share = left / len(open_columns)
        small = {i for i in open_columns if natural[i] <= share}
        if not small:
            for i in open_columns:
                widths[i] = share
            break
        left -= sum(natural[i] for i in small)
        open_columns -= small
    return widths


def is_number(text: str) -> bool:
    return text in ("", "—") or _NUMBER.fullmatch(text) is not None


def _row(
    cells: Sequence[str], widths: Sequence[float], right: Sequence[bool], bold: bool
) -> _Chunk:
    step = TABLE_PT * LEADING * MM_PER_PT
    texts: list[PlacedText] = []
    tallest, x = 1, 0.0
    for cell, width, numeric in zip(cells, widths, right, strict=True):
        lines = wrap(cell, width - 2 * CELL_MM + TOLERANCE_MM, TABLE_PT, bold)
        tallest = max(tallest, len(lines))
        for number, text in enumerate(lines):
            if text:
                at = x + CELL_MM
                if numeric:
                    at = x + width - CELL_MM - text_width_mm(text, TABLE_PT, bold)
                y = ROW_MM / 2 + TABLE_PT * MM_PER_PT + number * step
                texts.append(PlacedText(at, y, text, TABLE_PT, bold))
        x += width
    return _Chunk(tallest * step + ROW_MM, texts=texts)


def _table(part: TablePart, width: float) -> list[_Chunk]:
    if not part.rows:
        return []
    widths = column_widths(part.headers, part.rows, width)
    total = sum(widths)
    right = [
        bool(part.headers) and all(is_number(row[i]) for row in part.rows)
        for i in range(len(widths))
    ]
    title = LOOKS[TextStyle.SUBHEADING]

    def head(text: str) -> _Chunk:
        """The title and the column names between two lines, as one piece."""
        chunk = _Chunk(0, before_mm=title.before_mm, keep_with_next=True, name=part.title)
        for line in wrap(text, width, title.size_pt, bold=True) if text else []:
            made = _line(line, 0, width, title)
            chunk.texts += [dataclasses.replace(t, y_mm=t.y_mm + chunk.height_mm)
                            for t in made.texts]  # fmt: skip
            chunk.height_mm += made.height_mm
        chunk.height_mm += title.after_mm
        chunk.rules.append(PlacedRule(0, chunk.height_mm, total, 0.8))
        if part.headers:
            names = _row(part.headers, widths, right, bold=True)
            chunk.texts += [dataclasses.replace(t, y_mm=t.y_mm + chunk.height_mm)
                            for t in names.texts]  # fmt: skip
            chunk.height_mm += names.height_mm
            chunk.rules.append(PlacedRule(0, chunk.height_mm, total, 0.5))
        return chunk

    again = head(f"{part.title} (continued)" if part.title else "")
    rows = [_row(row, widths, right, bold=False) for row in part.rows]
    for row in rows[1:]:
        row.header = again
    for row in rows:
        row.name = f"A row of the table “{part.title}”"
    rows[-1].rules.append(PlacedRule(0, rows[-1].height_mm, total, 0.8))
    rows[-1].after_mm = 4.0
    if len(rows) > 1:
        rows[-2].keep_with_next = True  # the last line never stands alone
    return [head(part.title), *rows]


def _picture(part: PicturePart, width: float, page_width: float) -> list[_Chunk]:
    if part.width_mm > page_width - 2 * PICTURE_EDGE_MM + TOLERANCE_MM:
        raise RenderError(
            f"{part.name} is {part.width_mm:g} mm wide; this report page has room for "
            f"{page_width - 2 * PICTURE_EDGE_MM:g} mm",
            user_action="Make it narrower. A report prints it at its own size, so that its "
            "text stays as large as you chose.",
        )
    left = 0.0 if part.width_mm <= width else (width - part.width_mm) / 2
    picture = _Chunk(part.height_mm + 2.0, before_mm=2.0, name=part.name)
    picture.items = [dataclasses.replace(i, x_mm=i.x_mm + left, y_mm=i.y_mm) for i in part.items]
    first, *rest = _text(TextPart(part.caption, TextStyle.CAPTION), width)
    picture.texts = [dataclasses.replace(t, y_mm=t.y_mm + picture.height_mm) for t in first.texts]
    picture.height_mm += first.height_mm  # a picture is never without the start of its caption
    picture.after_mm, picture.keep_with_next = first.after_mm, bool(rest)
    return [picture, *rest]


# --------------------------------------------------------------------------- pages
class _Pages:
    def __init__(self, height_mm: float) -> None:
        self.room = height_mm - TOP_MM - BOTTOM_MM
        self.pages: list[list[tuple[float, _Chunk]]] = [[]]
        self.used = 0.0

    def _height(self, chunks: Sequence[_Chunk], fresh: bool) -> float:
        total = sum(c.before_mm + c.height_mm + c.after_mm for c in chunks) - chunks[-1].after_mm
        if fresh:
            total -= chunks[0].before_mm
            if chunks[0].header is not None:
                total += chunks[0].header.height_mm
        return total

    def _place(self, chunk: _Chunk) -> None:
        page = self.pages[-1]
        if not page and chunk.header is not None:
            page.append((0.0, chunk.header))
            self.used = chunk.header.height_mm
        elif page:
            self.used += chunk.before_mm
        page.append((self.used, chunk))
        self.used += chunk.height_mm + chunk.after_mm

    def add(self, group: list[_Chunk]) -> None:
        """Place a group on one page if any page can hold it, else piece by piece."""
        fresh = not self.pages[-1]
        if self.used + self._height(group, fresh) > self.room + TOLERANCE_MM:
            if self._height(group, True) > self.room + TOLERANCE_MM:
                if len(group) == 1:
                    raise RenderError(
                        f"{group[0].name} is {group[0].height_mm:.0f} mm high"
                        f"{' with its caption' if group[0].items else ''}; a page has room "
                        f"for {self.room:.0f} mm",
                        user_action="Make it lower, or choose another page size.",
                    )
                for chunk in group:
                    self.add([chunk])
                return
            if not fresh:
                self.pages.append([])
                self.used = 0.0
        for chunk in group:
            self._place(chunk)


def _groups(chunks: Iterable[_Chunk]) -> Iterable[list[_Chunk]]:
    group: list[_Chunk] = []
    for chunk in chunks:
        group.append(chunk)
        if not chunk.keep_with_next:
            yield group
            group = []
    if group:
        yield group


def lay_out(
    parts: Sequence[ReportPart], width_mm: float, height_mm: float, footer: str
) -> tuple[ReportPage, ...]:
    width = width_mm - 2 * SIDE_MM
    chunks: list[_Chunk] = []
    for part in parts:
        if isinstance(part, TextPart):
            chunks += _text(part, width)
        elif isinstance(part, TablePart):
            chunks += _table(part, width)
        else:
            chunks += _picture(part, width, width_mm)
    filled = _Pages(height_mm)
    for group in _groups(chunks):
        filled.add(group)
    return tuple(
        _page(placed, number, len(filled.pages), width_mm, height_mm, footer)
        for number, placed in enumerate(filled.pages, start=1)
    )


def _page(
    placed: Sequence[tuple[float, _Chunk]],
    number: int,
    count: int,
    width_mm: float,
    height_mm: float,
    footer: str,
) -> ReportPage:
    texts, rules, items = [], [], []
    for top, chunk in placed:
        y = TOP_MM + top
        texts += [dataclasses.replace(t, x_mm=t.x_mm + SIDE_MM, y_mm=t.y_mm + y)
                  for t in chunk.texts]  # fmt: skip
        rules += [dataclasses.replace(r, x_mm=r.x_mm + SIDE_MM, y_mm=r.y_mm + y)
                  for r in chunk.rules]  # fmt: skip
        items += [dataclasses.replace(i, x_mm=i.x_mm + SIDE_MM, y_mm=i.y_mm + y)
                  for i in chunk.items]  # fmt: skip
    line = height_mm - FOOTER_MM
    count_text = f"Page {number} of {count}"
    wide = text_width_mm(count_text, FOOTER_PT)
    room = width_mm - 2 * SIDE_MM - wide - 5
    name = " ".join(footer.split())
    if text_width_mm(name, FOOTER_PT) > room:
        name = name[: _fitting(name, room - text_width_mm("…", FOOTER_PT), FOOTER_PT, False)] + "…"
    texts.append(PlacedText(SIDE_MM, line, name, FOOTER_PT, grey=True))
    texts.append(PlacedText(width_mm - SIDE_MM - wide, line, count_text, FOOTER_PT, grey=True))
    return ReportPage(tuple(texts), tuple(rules), tuple(items))
