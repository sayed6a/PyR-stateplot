"""Draws report pages with Matplotlib: text stays text, graphs stay vector (ADR-027)."""

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from pyr_stateplot import APP_DISPLAY_NAME, __version__
from pyr_stateplot.application.ports import CancelCheck, ReportPage, ReportPart
from pyr_stateplot.domain.errors import ExportCancelledError
from pyr_stateplot.domain.graphics import MM_PER_INCH, RendererInfo
from pyr_stateplot.infrastructure.rendering import report_layout
from pyr_stateplot.infrastructure.rendering.export_check import pdf_problems
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import (
    MatplotlibRenderer,
    matplotlib_settings,
)
from pyr_stateplot.infrastructure.rendering.palettes import INK

GREY = "#5F6570"
PDF_DPI = 300  # used only for parts that have to be pixels


class MatplotlibReportRenderer:
    def __init__(self, graphics: MatplotlibRenderer | None = None) -> None:
        self._graphics = graphics or MatplotlibRenderer()

    def info(self) -> RendererInfo:
        return self._graphics.info()

    def unprintable(self, text: str) -> str:
        with matplotlib_settings():
            return report_layout.unprintable(text)

    def lay_out(
        self, parts: Sequence[ReportPart], width_mm: float, height_mm: float, footer: str
    ) -> tuple[ReportPage, ...]:
        with matplotlib_settings():  # fonts are shared with whatever else is being drawn
            return report_layout.lay_out(parts, width_mm, height_mm, footer)

    def _draw(self, page: ReportPage, width_mm: float, height_mm: float, dpi: int) -> Figure:
        size = (width_mm / MM_PER_INCH, height_mm / MM_PER_INCH)
        figure = Figure(figsize=size, dpi=dpi, facecolor="white")
        FigureCanvasAgg(figure)
        self._graphics.draw_items(figure, page.items, width_mm, height_mm)
        for rule in page.rules:
            y = 1 - rule.y_mm / height_mm
            ends = [rule.x_mm / width_mm, (rule.x_mm + rule.width_mm) / width_mm]
            figure.add_artist(Line2D(ends, [y, y], color=INK, linewidth=rule.line_width_pt))
        for text in page.texts:
            figure.text(
                text.x_mm / width_mm, 1 - text.y_mm / height_mm, text.text, ha="left",
                va="baseline", fontsize=text.size_pt, color=GREY if text.grey else INK,
                fontweight="bold" if text.bold else "normal", parse_math=False,
            )  # fmt: skip
        return figure

    def page_png(self, page: ReportPage, width_mm: float, height_mm: float, dpi: int) -> bytes:
        buffer = io.BytesIO()
        with matplotlib_settings():
            self._draw(page, width_mm, height_mm, dpi).savefig(buffer, format="png", dpi=dpi)
        return buffer.getvalue()

    def write_pdf(
        self,
        pages: Sequence[ReportPage],
        width_mm: float,
        height_mm: float,
        path: Path,
        *,
        title: str,
        authors: str,
        cancel: CancelCheck | None = None,
    ) -> None:
        metadata = {
            "Title": title,
            "Creator": f"{APP_DISPLAY_NAME} {__version__}",
            "CreationDate": None,
        }
        if authors.strip():
            metadata["Author"] = " ".join(authors.split())
        with matplotlib_settings(), PdfPages(path, metadata=metadata) as pdf:
            for page in pages:
                if cancel is not None and cancel():
                    raise ExportCancelledError("The export was cancelled")
                figure = self._draw(page, width_mm, height_mm, PDF_DPI)
                pdf.savefig(figure, dpi=PDF_DPI, facecolor="white")

    def check_pdf(
        self, path: Path, page_count: int, width_mm: float, height_mm: float
    ) -> list[str]:
        return pdf_problems(path.read_bytes(), width_mm, height_mm, page_count)
