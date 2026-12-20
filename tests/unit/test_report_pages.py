"""Report pages: wrapping, tables, page breaks and the PDF file (M8, ADR-027)."""

from __future__ import annotations

import re
import zlib

import pytest

from pyr_stateplot.application.ports import (
    PicturePart,
    RenderItem,
    TablePart,
    TextPart,
    TextStyle,
)
from pyr_stateplot.domain.errors import ExportCancelledError, RenderError
from pyr_stateplot.infrastructure.rendering import report_layout as layout
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import matplotlib_settings
from pyr_stateplot.infrastructure.rendering.report_renderer import MatplotlibReportRenderer

A4 = (210.0, 297.0)
RENDERER = MatplotlibReportRenderer()
SENTENCE = "The experimental unit was the plant, with one value for each unit. "


def pages_of(*parts, size=A4, footer="Report"):
    return RENDERER.lay_out(parts, *size, footer)


def words(page):
    """The text of a page in reading order, without the footer."""
    return [t.text for t in page.texts[:-2]]


def picture(width=85.0, height=75.0, caption="Figure 1. A picture."):
    item = RenderItem(0, 0, width, height, text="P")
    return PicturePart("The graph P", (item,), width, height, caption)


def small_table(rows, title="Table 1. Groups"):
    return TablePart(title, ("Group", "n"), tuple((f"g{i}", str(i)) for i in range(rows)))


# --------------------------------------------------------------------------- text
def test_lines_fit_and_no_word_is_lost():
    text = SENTENCE * 9 + "\n\n" + "x" * 300 + " end"
    lines = layout.wrap(text, 100, 9.5)
    assert all(layout.text_width_mm(line, 9.5) <= 100 for line in lines)
    assert "".join("".join(lines).split()) == "".join(text.split())
    assert "" in lines  # the empty line between the paragraphs stays
    assert layout.wrap("one two", 100, 9.5) == ["one two"]


def test_measured_widths_are_at_least_those_that_are_drawn():
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    with matplotlib_settings():
        figure = Figure(figsize=(10, 2), dpi=300)
        renderer = FigureCanvasAgg(figure).get_renderer()
        for bold in (False, True):
            for text in (SENTENCE.strip(), "AVAVA To WA. 0.0012 − η²", "illicit filling"):
                drawn = figure.text(
                    0, 0.5, text, fontsize=9.5, fontweight="bold" if bold else "normal"
                )
                wide = drawn.get_window_extent(renderer).width / 300 * 25.4
                measured = layout.text_width_mm(text, 9.5, bold)
                assert wide - 0.3 <= measured <= wide * 1.06 + 0.5


def test_characters_the_font_lacks_are_named_once():
    assert RENDERER.unprintable("η² − ≤ é\n\tab") == ""
    assert RENDERER.unprintable("中a中\u0985") == "中\u0985"


def test_long_text_runs_over_pages_inside_the_margins():
    pages = pages_of(TextPart("Title", TextStyle.TITLE), TextPart(SENTENCE * 220))
    assert len(pages) == 3
    joined = " ".join(w for p in pages for w in words(p))
    assert " ".join(joined.split()) == "Title " + (SENTENCE * 220).strip()
    for number, page in enumerate(pages, 1):
        body = page.texts[:-2]
        assert min(t.y_mm for t in body) > layout.TOP_MM
        assert max(t.y_mm for t in body) <= A4[1] - layout.BOTTOM_MM
        assert len(body) >= 2  # no line stands alone
        right = max(t.x_mm + layout.text_width_mm(t.text, t.size_pt, t.bold) for t in body)
        assert right <= A4[0] - layout.SIDE_MM + 0.01
        assert page.texts[-1].text == f"Page {number} of 3"


def test_a_heading_stays_with_its_text():
    line = layout.LOOKS[TextStyle.BODY].size_pt * layout.LEADING * layout.MM_PER_PT
    room = A4[1] - layout.TOP_MM - layout.BOTTOM_MM
    for left_over in range(1, 7):
        filler = "\n".join(["filler"] * (int(room / line) - left_over))
        pages = pages_of(
            TextPart(filler), TextPart("Results", TextStyle.HEADING), TextPart(SENTENCE * 4)
        )
        [page] = [p for p in pages if "Results" in words(p)]
        assert len(words(page)) >= words(page).index("Results") + 3


def test_a_list_has_one_bullet_for_each_entry():
    [page] = pages_of(TextPart("first\n" + SENTENCE * 3 + "\nlast", TextStyle.LIST))
    assert words(page).count("•") == 3
    assert {t.x_mm for t in page.texts[:-2]} == {
        layout.SIDE_MM + 1.0, layout.SIDE_MM + layout.INDENT_MM,
    }  # fmt: skip


def test_a_long_title_is_shortened_in_the_footer_only():
    [page] = pages_of(TextPart("x"), footer="Long title\n" * 30)
    footer, number = page.texts[-2:]
    assert footer.text.endswith("…") and footer.text.startswith("Long title Long")
    wide = layout.text_width_mm(footer.text, footer.size_pt)
    assert footer.x_mm + wide < number.x_mm


# -------------------------------------------------------------------------- tables
def test_a_long_table_repeats_its_header_and_keeps_every_row():
    pages = pages_of(small_table(130))
    assert len(pages) > 2
    seen = [w for p in pages for w in words(p) if w.startswith("g")]
    assert seen == [f"g{i}" for i in range(130)]
    assert words(pages[0])[0] == "Table 1. Groups"
    for page in pages[1:]:
        assert words(page)[:3] == ["Table 1. Groups (continued)", "Group", "n"]
    assert len(pages[0].rules) == 2 and len(pages[-1].rules) == 3  # the last line ends it
    assert sum(w.startswith("g") for w in words(pages[-1])) >= 2


def test_narrow_columns_keep_their_width_and_wide_ones_share_the_rest():
    rows = [("Shapiro–Wilk", "0.71", SENTENCE * 3), ("Other", "0.02", SENTENCE * 2)]
    widths = layout.column_widths(("Test", "p", "Note"), rows, 160)
    assert sum(widths) == pytest.approx(160)
    assert widths[0] == pytest.approx(
        layout.text_width_mm("Shapiro–Wilk", layout.TABLE_PT) + 2 * layout.CELL_MM
    )
    assert widths[1] < 12 < widths[2]
    natural = layout.column_widths(("a", "n"), [("b", "1")], 160)
    assert sum(natural) < 20  # a small table is not stretched; a narrow column is fine
    with pytest.raises(RenderError, match="20 columns"):
        layout.column_widths(["long heading"] * 20, [["x" * 20] * 20], 160)


def test_wrapped_cells_lose_nothing_and_stay_in_their_column():
    [page] = pages_of(TablePart("T", ("Test", "Note"), (("a", SENTENCE * 5), ("b", "short"))))
    cells = [t for t in page.texts[:-2] if t.size_pt == layout.TABLE_PT and not t.bold]
    notes = [t for t in cells if t.text not in ("a", "b", "short")]
    assert " ".join(t.text for t in notes) == (SENTENCE * 5).strip()
    assert len({t.x_mm for t in notes}) == 1
    after = next(t for t in cells if t.text == "b")
    assert after.y_mm > max(t.y_mm for t in notes)


def test_numbers_are_aligned_at_the_right():
    table = TablePart("", ("Group", "Value"), (("a", "−1.5"), ("b", "1234.5"), ("c", "—")))
    [page] = pages_of(table)
    ends = {
        round(t.x_mm + layout.text_width_mm(t.text, t.size_pt, t.bold), 6)
        for t in page.texts[:-2]
        if t.text in ("Value", "−1.5", "1234.5", "—")
    }
    assert len(ends) == 1
    for text in ("3.360e-06", "< 0.001", "0.05", "", "—", "12%"):
        assert layout.is_number(text), text
    for text in ("g1", "F = 61", "1.2 to 3.4", "not given"):
        assert not layout.is_number(text), text


def test_rows_of_labels_and_values_have_no_header():
    [page] = pages_of(TablePart("Data", (), (("Set, version 1", "18 rows\nSHA-256 ab"),)))
    assert words(page) == ["Data", "Set, version 1", "18 rows", "SHA-256 ab"]
    assert pages_of(TablePart("None", ("a",), ()))[0].rules == ()


# ------------------------------------------------------------------------ pictures
def test_pictures_keep_their_size_and_their_caption():
    pages = pages_of(*(picture(caption=f"Figure {i}. " + SENTENCE) for i in range(1, 5)))
    assert len(pages) == 2
    number = 1
    for page in pages:
        for item in page.items:
            assert (item.width_mm, item.height_mm, item.x_mm) == (85.0, 75.0, layout.SIDE_MM)
            assert item.y_mm + item.height_mm < A4[1] - layout.BOTTOM_MM
            caption = next(t for t in page.texts if t.text.startswith(f"Figure {number}. "))
            assert item.y_mm + item.height_mm < caption.y_mm < item.y_mm + item.height_mm + 8
            number += 1
    assert number == 5


def test_a_long_caption_goes_with_its_picture_to_the_next_page():
    caption = "Figure 1. " + SENTENCE * 4
    # Room for the picture and the first line of its caption, but not for all of it.
    used = TextPart("\n".join(["line"] * 10))
    first, second = pages_of(used, picture(height=195, caption=caption))
    assert not first.items and len(second.items) == 1
    assert " ".join(words(second)) == caption.strip()


def test_a_wide_picture_uses_the_side_margins_evenly():
    [page] = pages_of(picture(width=180))
    [item] = page.items
    assert item.x_mm == pytest.approx(15.0)  # (210 - 180) / 2
    pages_of(picture(width=200))
    with pytest.raises(RenderError, match="200.5 mm wide; this report page has room for 200 mm"):
        pages_of(picture(width=200.5))


def test_a_picture_that_is_too_high_stops_the_report():
    heading = TextPart("Figures", TextStyle.HEADING)
    _, page = pages_of(heading, picture(height=244))  # it needs a page without the heading
    assert page.items and "Figure 1. A picture." in words(page)
    with pytest.raises(RenderError, match="The graph P is 306 mm high with its caption; a page"):
        pages_of(picture(height=300))


# ---------------------------------------------------------------------------- file
def pdf_text(data):
    """The plain letters of a PDF that Matplotlib wrote (two bytes for each character).

    Joined letters such as "ff" have codes of their own. They are read through the PDF's own
    character map, as a reader does when text is copied.
    """
    streams = [
        zlib.decompress(m[1])
        for m in re.finditer(rb"/FlateDecode.*?stream\r?\n(.*?)\r?\nendstream", data, re.S)
        if m[1][:1] == b"x"
    ]
    joined = {}
    for stream in streams:
        for m in re.finditer(rb"<0000> <[0-9a-f]+> \[(.*?)\]", stream):
            for code, letters in enumerate(re.findall(rb"<([0-9a-f]+)>", m[1])):
                joined[code] = bytes.fromhex(letters.decode()).decode("utf-16-be")
    found = []
    for stream in streams:
        for shown in re.finditer(rb"\[(.*?)\]\s*TJ", stream, re.S):
            parts = re.findall(rb"\(((?:\\.|[^\\)])*)\)", shown[1], re.S)
            codes = re.sub(rb"\\([()\\])", rb"\1", b"".join(parts)).decode("utf-16-be")
            found.append("".join(joined[ord(c)] if ord(c) < 32 else c for c in codes))
    return " ".join(found)


def test_the_pdf_has_every_page_as_text_and_is_the_same_each_time(tmp_path):
    pages = pages_of(TextPart("Title", TextStyle.TITLE), TextPart(SENTENCE * 60), small_table(60))
    for name in ("a.pdf", "b.pdf"):
        RENDERER.write_pdf(pages, *A4, tmp_path / name, title="Growth", authors="A.\nB.")
    data = (tmp_path / "a.pdf").read_bytes()
    assert data == (tmp_path / "b.pdf").read_bytes()
    assert RENDERER.check_pdf(tmp_path / "a.pdf", len(pages), *A4) == []
    assert b"Growth" in data and b"A. B." in data
    assert b"/Subtype /Image" not in data and b"FontFile2" in data  # text, not pictures
    text = pdf_text(data)
    assert text.startswith("Title The experimental unit was the plant")
    assert text.count("one value for each unit") == 60 and "Table 1. Groups" in text
    for count, size in ((len(pages) + 1, A4), (len(pages), (210.0, 290.0))):
        assert RENDERER.check_pdf(tmp_path / "a.pdf", count, *size)
    (tmp_path / "a.pdf").write_bytes(data[:-200])
    assert RENDERER.check_pdf(tmp_path / "a.pdf", len(pages), *A4) == ["the PDF file is incomplete"]


def test_dollar_signs_are_printed_and_not_read_as_mathematics(tmp_path):
    pages = pages_of(TextPart("Costs $x_1$ and $2$."))
    RENDERER.write_pdf(pages, *A4, tmp_path / "a.pdf", title="", authors="")
    assert "Costs $x_1$ and $2$." in pdf_text((tmp_path / "a.pdf").read_bytes())


def test_writing_stops_when_it_is_cancelled(tmp_path):
    with pytest.raises(ExportCancelledError):
        RENDERER.write_pdf(
            pages_of(TextPart("x")), *A4, tmp_path / "a.pdf", title="", authors="",
            cancel=lambda: True,
        )  # fmt: skip


def test_a_page_picture_has_the_page_size():
    [page] = pages_of(TextPart("x"))
    png = RENDERER.page_png(page, *A4, 72)
    assert int.from_bytes(png[16:20]) in (595, 596) and int.from_bytes(png[20:24]) in (841, 842)
