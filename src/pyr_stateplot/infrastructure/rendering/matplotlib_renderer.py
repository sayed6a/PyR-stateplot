"""Matplotlib renderer for graphs and figure pages (ADR-010).

Uses Matplotlib's object interface only (no pyplot, no global figure). Matplotlib is not
thread-safe and its settings are process-wide, so all drawing happens under one lock and
inside ``rc_context`` with Matplotlib's own defaults: a user's matplotlibrc cannot change
a figure. The bundled DejaVu Sans font makes output the same on every platform.

It draws the numbers in a :class:`GraphDrawing` and calculates no statistics.
"""

from __future__ import annotations

import io
import textwrap
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import matplotlib
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.image import imread
from matplotlib.text import Text
from matplotlib.ticker import MaxNLocator, MultipleLocator
from matplotlib.transforms import Affine2D, Bbox, ScaledTranslation, blended_transform_factory
from PIL import Image

from pyr_stateplot import APP_DISPLAY_NAME, __version__
from pyr_stateplot.application.ports import RenderItem
from pyr_stateplot.domain.errors import RenderError
from pyr_stateplot.domain.graph import (
    AxisScale,
    Bracket,
    GraphDrawing,
    GraphType,
)
from pyr_stateplot.domain.graphics import MM_PER_INCH, ExportFormat, RendererInfo
from pyr_stateplot.infrastructure.rendering.export_check import export_problems
from pyr_stateplot.infrastructure.rendering.group_marks import draw_groups, draw_histogram
from pyr_stateplot.infrastructure.rendering.heat_marks import draw_heatmap
from pyr_stateplot.infrastructure.rendering.palettes import INK
from pyr_stateplot.infrastructure.rendering.shape_marks import draw_shape
from pyr_stateplot.infrastructure.rendering.time_marks import draw_time_course
from pyr_stateplot.infrastructure.rendering.xy_marks import draw_xy

_LOCK = threading.Lock()
FONT = "DejaVu Sans"
_SETTINGS = {
    "font.family": FONT,
    "axes.linewidth": 0.6,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "ytick.minor.width": 0.4,
    "pdf.fonttype": 42,  # TrueType: text stays text in the PDF
    "svg.fonttype": "path",  # outlines: the SVG looks the same without the font
    "hatch.linewidth": 0.5,
    "svg.hashsalt": "pyr-stateplot",
    "text.hinting": "none",  # the same text widths on screen and in print
}
_EDGE_PT = 1.0  # kept clear inside each graph's rectangle
_MIN_AXES_MM = 6.0
_MAX_TICKS = 50
# An A3 page at 600 dpi has 70 million. Matplotlib itself accepts any PNG, and a
# file of 0.2 MB can hold a picture that fills the memory.
MAX_IMAGE_PIXELS = 80_000_000
_LABELS_MM = 12.0  # kept for the labels of the vertical axis


@contextmanager
def matplotlib_settings() -> Iterator[None]:
    with _LOCK, matplotlib.rc_context():
        matplotlib.rcdefaults()
        matplotlib.rcParams.update(_SETTINGS)
        yield


class MatplotlibRenderer:
    def info(self) -> RendererInfo:
        return RendererInfo("matplotlib", matplotlib.__version__, {"backend": "Agg/PDF/SVG"}, FONT)

    # ------------------------------------------------------------------ images
    def image_size(self, path: Path) -> tuple[int, int]:
        with _LOCK:
            data = self._read_image(path)
        return int(data.shape[1]), int(data.shape[0])

    @staticmethod
    def _read_image(path: Path):
        try:
            with Image.open(path) as image:  # reads the size only
                width, height = image.size
            if width * height > MAX_IMAGE_PIXELS:
                raise ValueError(
                    f"it has {width:,} x {height:,} pixels; at most "
                    f"{MAX_IMAGE_PIXELS // 1_000_000} million can be used"
                )
            return imread(path)
        except Exception as exc:  # any decoder failure means the image cannot be used
            raise RenderError(
                f"The image {path.name} cannot be read: {exc}",
                user_action="Save it again as PNG or JPEG, with fewer pixels if it is very large.",
            ) from exc

    # ------------------------------------------------------------------ output
    def png(
        self,
        items: Sequence[RenderItem],
        width_mm: float,
        height_mm: float,
        *,
        dpi: int,
        transparent: bool = False,
    ) -> bytes:
        buffer = io.BytesIO()
        with matplotlib_settings():
            figure = self._page(items, width_mm, height_mm, dpi)
            figure.savefig(buffer, format="png", dpi=dpi, transparent=transparent)
        return buffer.getvalue()

    def export(
        self,
        items: Sequence[RenderItem],
        width_mm: float,
        height_mm: float,
        path: Path,
        format: ExportFormat,
        *,
        dpi: int,
        title: str,
    ) -> None:
        creator = f"{APP_DISPLAY_NAME} {__version__}"
        options: dict[str, object] = {}
        if format is ExportFormat.PDF:
            options["metadata"] = {"Title": title, "Creator": creator, "CreationDate": None}
        elif format is ExportFormat.SVG:
            options["metadata"] = {"Title": title, "Creator": creator, "Date": None}
        elif format is ExportFormat.PNG:
            options["metadata"] = {"Title": title, "Software": creator}
        else:
            options["pil_kwargs"] = {"compression": "tiff_lzw"}
        with matplotlib_settings():
            figure = self._page(items, width_mm, height_mm, dpi)
            # No bbox_inches: the exported page keeps exactly the requested size.
            figure.savefig(path, format=str(format), dpi=dpi, facecolor="white", **options)

    def check_export(
        self, path: Path, format: ExportFormat, width_mm: float, height_mm: float, dpi: int
    ) -> list[str]:
        return export_problems(path, format, width_mm, height_mm, dpi)

    # -------------------------------------------------------------------- page
    def _page(
        self, items: Sequence[RenderItem], width_mm: float, height_mm: float, dpi: int
    ) -> Figure:
        figure = Figure(
            figsize=(width_mm / MM_PER_INCH, height_mm / MM_PER_INCH), dpi=dpi, facecolor="white"
        )
        FigureCanvasAgg(figure)
        self.draw_items(figure, items, width_mm, height_mm)
        return figure

    def draw_items(
        self, figure: Figure, items: Sequence[RenderItem], width_mm: float, height_mm: float
    ) -> None:
        """Add the items to a page of this size; the caller holds ``matplotlib_settings``."""
        for item in sorted(items, key=lambda i: i.z_index):
            left = item.x_mm / width_mm
            top = 1 - item.y_mm / height_mm
            rect = Bbox.from_extents(
                left, top - item.height_mm / height_mm, left + item.width_mm / width_mm, top
            )
            if item.drawing is not None:
                self._graph(figure, rect, item.drawing, item.z_index)
            elif item.image is not None:
                self._image(figure, rect, item.image, item.z_index)
            elif item.shape is not None:
                draw_shape(figure, item, height_mm)
            elif item.text is not None:
                figure.text(
                    rect.x0, rect.y1, item.text, ha="left", va="top", color=INK,
                    fontsize=item.font_size_pt, fontweight="bold" if item.bold else "normal",
                    zorder=item.z_index, parse_math=False,
                )  # fmt: skip

    def _image(self, figure: Figure, rect: Bbox, path: Path, z: int) -> None:
        data = self._read_image(path)
        axes = figure.add_axes(rect.bounds, zorder=z)
        axes.set_axis_off()
        # Fixed limits: the display range is never stretched to the image's own values.
        top = 255 if data.dtype.kind == "u" else 1.0
        axes.imshow(data, cmap="gray", vmin=0, vmax=top, interpolation="none")

    # ------------------------------------------------------------------- graph
    def _graph(self, figure: Figure, rect: Bbox, drawing: GraphDrawing, z: int) -> None:
        axes = figure.add_axes(rect.bounds, zorder=z)
        axes.patch.set_visible(False)
        for side in ("top", "right"):
            axes.spines[side].set_visible(False)
        if drawing.heat is not None:
            self._heatmap(figure, axes, rect, drawing)
            return
        if drawing.graph_type is GraphType.TIME_COURSE:
            self._time_graph(figure, axes, rect, drawing)
            return
        if drawing.series or drawing.bins:
            self._xy_graph(figure, axes, rect, drawing)
            return
        font = drawing.style.font_size_pt
        key = draw_groups(axes, drawing)
        names = drawing.ticks or tuple(g.level for g in drawing.groups)
        if drawing.axes.y_scale is AxisScale.LOG10:
            axes.set_yscale("log")
        axes.margins(y=0.08)
        axes.set_xlim(-0.6, len(names) - 0.4)
        if drawing.axes.y_min is not None or drawing.axes.y_max is not None:
            axes.set_ylim(bottom=drawing.axes.y_min, top=drawing.axes.y_max)
        if drawing.graph_type is GraphType.BAR and axes.get_ylim()[0] < 0:
            axes.axhline(0, color=INK, linewidth=0.6, zorder=1.5, gid="zero")
        axes.set_xticks(range(len(names)), names, fontsize=font, parse_math=False)
        axes.tick_params(axis="y", labelsize=font, which="both")
        axes.tick_params(axis="x", length=0)
        self._axis_options(axes, drawing, numeric_x=False)
        self._axis_labels(axes, drawing)
        title = drawing.series_label
        used = self._key(figure, axes, rect, key, font, title) if key else 0.0
        self._annotations(figure, axes, rect, drawing, above=used)
        self._fit(figure, axes, rect)
        if self._labels_collide(figure, axes):
            for label in axes.get_xticklabels():
                label.set(rotation=40, ha="right", rotation_mode="anchor")
            self._fit(figure, axes, rect)

    def _heatmap(self, figure: Figure, axes: Axes, rect: Bbox, drawing: GraphDrawing) -> None:
        """Cells with names on both sides; names and numbers that do not fit stop the drawing."""
        printed = draw_heatmap(figure, axes, drawing)
        self._axis_labels(axes, drawing)
        self._fit(figure, axes, rect)
        if self._labels_collide(figure, axes):
            for label in axes.get_xticklabels():
                label.set(rotation=90)
            self._fit(figure, axes, rect)
        renderer = figure.canvas.get_renderer()
        for labels, size in (
            (axes.get_xticklabels(), lambda box: (box.x0, box.x1)),
            (axes.get_yticklabels(), lambda box: (box.y0, box.y1)),
        ):
            spans = sorted(size(label.get_window_extent(renderer)) for label in labels)
            if any(a[1] > b[0] + 1 for a, b in zip(spans[:-1], spans[1:], strict=True)):
                raise RenderError(
                    "The names of the rows or columns overlap at this size",
                    user_action="Make the graph larger or the text smaller.",
                )
        cell = axes.get_window_extent(renderer)
        width, height = cell.width / len(drawing.ticks), cell.height / len(drawing.heat.rows)
        boxes = [text.get_window_extent(renderer) for text in printed]
        if any(box.width > width or box.height > height for box in boxes):
            raise RenderError(
                "The numbers do not fit in their cells",
                user_action="Make the graph larger or the text smaller, or do not show the values.",
            )

    @staticmethod
    def _axis_options(axes: Axes, drawing: GraphDrawing, *, numeric_x: bool) -> None:
        """Tick distances, grid lines and the reference lines that the user entered."""
        options, font = drawing.axes, drawing.style.font_size_pt
        dashes = {"color": INK, "linewidth": 0.8, "linestyle": (0, (4, 3)), "gid": "reference"}
        if options.y_line is not None:
            axes.axhline(options.y_line, zorder=1.8, **dashes)
            if options.y_line_label:  # beside the data area, so it never covers a value
                axes.text(
                    1.01, options.y_line, options.y_line_label, ha="left", va="center",
                    transform=axes.get_yaxis_transform(), fontsize=font, color=INK,
                    parse_math=False, gid="reference-label",
                )  # fmt: skip
        if options.x_line is not None:
            axes.axvline(options.x_line, zorder=1.8, **dashes)
            if options.x_line_label:
                axes.text(
                    options.x_line, 0.99, f" {options.x_line_label}", ha="left", va="top",
                    transform=axes.get_xaxis_transform(), fontsize=font, color=INK,
                    parse_math=False, gid="reference-label",
                )  # fmt: skip
        for axis, step in ((axes.xaxis, options.x_step), (axes.yaxis, options.y_step)):
            if step is None:
                continue
            low, high = sorted(axis.get_view_interval())
            if (high - low) / step > _MAX_TICKS:
                raise RenderError(
                    f"A tick every {step:g} gives more than {_MAX_TICKS} ticks",
                    user_action="Choose a larger distance between the ticks.",
                )
            axis.set_major_locator(MultipleLocator(step))
        if options.grid:
            axes.set_axisbelow(True)
            axes.grid(
                True, axis="both" if numeric_x else "y", color="#d9d9d9", linewidth=0.5, zorder=0
            )

    @staticmethod
    def _axis_labels(axes: Axes, drawing: GraphDrawing) -> None:
        font = drawing.style.font_size_pt
        if drawing.axes.x_label:
            axes.set_xlabel(drawing.axes.x_label, fontsize=font, parse_math=False)
        if drawing.axes.y_label:
            axes.set_ylabel(drawing.axes.y_label, fontsize=font, parse_math=False)

    def _xy_graph(self, figure: Figure, axes: Axes, rect: Bbox, drawing: GraphDrawing) -> None:
        """A scatter or line graph: two numeric axes and, above the data, a key."""
        font = drawing.style.font_size_pt
        if drawing.bins:
            key = []
            draw_histogram(axes, drawing)
            axes.yaxis.set_major_locator(MaxNLocator("auto", steps=[1, 2, 5, 10], integer=True))
        else:
            key = draw_xy(axes, drawing)
        axes.margins(0.05)
        limits = drawing.axes
        if limits.x_min is not None or limits.x_max is not None:
            axes.set_xlim(left=limits.x_min, right=limits.x_max)
        if limits.y_min is not None or limits.y_max is not None:
            axes.set_ylim(bottom=limits.y_min, top=limits.y_max)
        axes.tick_params(labelsize=font, which="both")
        for axis in (axes.xaxis, axes.yaxis):
            axis.get_offset_text().set_fontsize(font)
        self._axis_options(axes, drawing, numeric_x=True)
        self._axis_labels(axes, drawing)
        used = self._key(figure, axes, rect, key, font) if key else 0.0
        self._annotations(figure, axes, rect, drawing, above=used)
        self._fit(figure, axes, rect)

    def _time_graph(self, figure: Figure, axes: Axes, rect: Bbox, drawing: GraphDrawing) -> None:
        """Values over time: the times along the axis as measured, a key of treatments."""
        font = drawing.style.font_size_pt
        key = draw_time_course(axes, drawing)
        axes.margins(x=0.05, y=0.08)
        limits = drawing.axes
        if limits.y_min is not None or limits.y_max is not None:
            axes.set_ylim(bottom=limits.y_min, top=limits.y_max)
        axes.set_xticks(drawing.tick_positions, drawing.ticks, fontsize=font, parse_math=False)
        axes.tick_params(labelsize=font, which="both")
        axes.yaxis.get_offset_text().set_fontsize(font)
        self._axis_options(axes, drawing, numeric_x=False)
        self._axis_labels(axes, drawing)
        used = self._key(figure, axes, rect, key, font, drawing.series_label) if key else 0.0
        self._annotations(figure, axes, rect, drawing, above=used)
        self._fit(figure, axes, rect)
        if self._labels_collide(figure, axes):
            for label in axes.get_xticklabels():
                label.set(rotation=40, ha="right", rotation_mode="anchor")
            self._fit(figure, axes, rect)

    @staticmethod
    def _room(figure: Figure, rect: Bbox) -> float:
        """Width in points for text above the data area, which starts right of its axis labels."""
        kept = 2 * _EDGE_PT + _LABELS_MM / MM_PER_INCH * 72
        return rect.width * figure.get_size_inches()[0] * 72 - kept

    @staticmethod
    def _key(
        figure: Figure, axes: Axes, rect: Bbox, entries: list, font: float, title: str = ""
    ) -> float:
        """Name the series above the data area, in as few rows as fit; return the height in pt."""
        room = MatplotlibRenderer._room(figure, rect)
        lift = axes.transAxes + ScaledTranslation(0, 3 / 72, figure.dpi_scale_trans)
        for columns in range(len(entries), 0, -1):
            legend = axes.legend(
                handles=entries, loc="lower left", bbox_to_anchor=(0, 1), bbox_transform=lift,
                ncols=columns, fontsize=font, frameon=False, borderaxespad=0, borderpad=0,
                handlelength=1.8, handletextpad=0.4, columnspacing=1.2, labelcolor=INK,
                title=title or None, title_fontsize=font, alignment="left",
            )  # fmt: skip
            legend.get_title().set_color(INK)
            for text in (legend.get_title(), *legend.get_texts()):
                text.set_parse_math(False)
            box = legend.get_window_extent(figure.canvas.get_renderer())
            if box.width * 72 / figure.dpi <= room:
                break
        return 3 + box.height * 72 / figure.dpi

    @staticmethod
    def bracket_rows(brackets: Sequence[Bracket]) -> list[tuple[Bracket, int]]:
        """Short brackets lowest; brackets share a row only when they do not overlap."""
        rows: list[list[Bracket]] = []
        placed = []
        for bracket in sorted(brackets, key=lambda b: (b.index_b - b.index_a, b.index_a)):
            for number, row in enumerate(rows):
                if all(bracket.index_b <= o.index_a or bracket.index_a >= o.index_b for o in row):
                    row.append(bracket)
                    placed.append((bracket, number))
                    break
            else:
                rows.append([bracket])
                placed.append((bracket, len(rows) - 1))
        return placed

    def _annotations(
        self, figure: Figure, axes: Axes, rect: Bbox, drawing: GraphDrawing, above: float = 0.0
    ) -> None:
        """Brackets and the overall test, above the axes so they never cover data.

        Horizontal positions are in group units and vertical ones in points above the top of
        the axes, whatever the value scale. ``above`` points are already taken by a key.
        """
        font = drawing.style.font_size_pt
        above_top = (
            Affine2D().scale(1 / 72)
            + figure.dpi_scale_trans
            + ScaledTranslation(0, 1, axes.transAxes)
        )
        place = blended_transform_factory(axes.transData, above_top)
        step = font * 1.2 + 5
        top = 4.0 + above
        for bracket, row in self.bracket_rows(drawing.brackets):
            y = 4 + row * step
            a, b = bracket.index_a + 0.04, bracket.index_b - 0.04
            axes.plot(
                [a, a, b, b], [y, y + 2.5, y + 2.5, y], color=INK, linewidth=0.7,
                transform=place, clip_on=False, scalex=False, scaley=False, gid="bracket",
            )  # fmt: skip
            axes.text(
                (a + b) / 2, y + 3.0, bracket.text, ha="center", va="bottom", fontsize=font,
                color=INK, transform=place, parse_math=False, gid="bracket-text",
            )  # fmt: skip
            top = max(top, y + step)
        if drawing.heading:
            left = blended_transform_factory(axes.transAxes, above_top)
            heading = axes.text(
                0, top + 2, drawing.heading, ha="left", va="bottom", fontsize=font, color=INK,
                transform=left, parse_math=False, gid="heading",
            )  # fmt: skip
            self._wrap(figure, heading, self._room(figure, rect))

    @staticmethod
    def _wrap(figure: Figure, text: Text, room: float) -> None:
        """Break lines that are wider than ``room`` points, between words only."""
        renderer = figure.canvas.get_renderer()
        lines = []
        for line in text.get_text().split("\n"):
            text.set_text(line)
            width = text.get_window_extent(renderer).width * 72 / figure.dpi
            if width > room > 0:
                limit = max(12, int(len(line) * room / width))
                lines += textwrap.wrap(line, limit, break_long_words=False, break_on_hyphens=False)
            else:
                lines.append(line)
        text.set_text("\n".join(lines))

    @staticmethod
    def _fit(figure: Figure, axes: Axes, rect: Bbox) -> None:
        """Size the axes so that everything, labels included, lies inside ``rect``."""
        renderer = figure.canvas.get_renderer()
        width_in, height_in = figure.get_size_inches()
        pad_x, pad_y = _EDGE_PT / 72 / width_in, _EDGE_PT / 72 / height_in
        smallest_x = _MIN_AXES_MM / MM_PER_INCH / width_in
        smallest_y = _MIN_AXES_MM / MM_PER_INCH / height_in
        too_small = RenderError(
            "The graph's labels do not fit at this size",
            user_action="Make the graph larger, the text smaller or the labels shorter.",
        )
        for _ in range(8):
            taken = axes.get_tightbbox(renderer).transformed(figure.transFigure.inverted())
            now = axes.get_position()
            change = (
                rect.x0 + pad_x - taken.x0,
                rect.y0 + pad_y - taken.y0,
                rect.x1 - pad_x - taken.x1,
                rect.y1 - pad_y - taken.y1,
            )
            if max(abs(c) for c in change) < 1e-4:
                return
            new = Bbox.from_extents(
                now.x0 + change[0], now.y0 + change[1], now.x1 + change[2], now.y1 + change[3]
            )
            if new.width < smallest_x or new.height < smallest_y:
                raise too_small
            axes.set_position(new)
        taken = axes.get_tightbbox(renderer).transformed(figure.transFigure.inverted())
        if (
            taken.x0 < rect.x0 - pad_x
            or taken.y0 < rect.y0 - pad_y
            or taken.x1 > rect.x1 + pad_x
            or taken.y1 > rect.y1 + pad_y
        ):
            raise too_small

    @staticmethod
    def _labels_collide(figure: Figure, axes: Axes) -> bool:
        renderer = figure.canvas.get_renderer()
        boxes = [
            label.get_window_extent(renderer)
            for label in axes.get_xticklabels()
            if label.get_text()
        ]
        return any(a.x1 > b.x0 - 2 for a, b in zip(boxes[:-1], boxes[1:], strict=True))
