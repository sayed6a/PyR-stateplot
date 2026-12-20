"""Value objects shared by graphs and figures (standard library only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.project import Severity

MM_PER_INCH = 25.4
POINTS_PER_INCH = 72.0
MIN_SIZE_MM = 5.0
MAX_SIZE_MM = 1000.0
MIN_DPI = 72
MAX_DPI = 1200


class ExportFormat(StrEnum):
    PDF = "pdf"
    PNG = "png"
    SVG = "svg"
    TIFF = "tiff"

    @property
    def is_raster(self) -> bool:
        return self in (ExportFormat.PNG, ExportFormat.TIFF)


@dataclass(frozen=True)
class GraphicIssue:
    """An error stops drawing; a warning must be seen and accepted before exporting."""

    severity: Severity
    code: str
    message: str
    user_action: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "user_action": self.user_action,
        }


def graphic_error(code: str, message: str, action: str | None = None) -> GraphicIssue:
    return GraphicIssue(Severity.ERROR, code, message, action)


def graphic_warning(code: str, message: str, action: str | None = None) -> GraphicIssue:
    return GraphicIssue(Severity.WARNING, code, message, action)


@dataclass(frozen=True)
class RendererInfo:
    name: str
    version: str
    libraries: dict[str, str] = field(default_factory=dict)
    font: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "libraries": dict(self.libraries),
            "font": self.font,
        }


@dataclass(frozen=True)
class ExportRecord:
    export_id: str
    graph_id: str | None
    figure_id: str | None
    source_revision: int
    format: ExportFormat
    relative_path: str
    sha256: str
    size_bytes: int
    width_mm: float
    height_mm: float
    dpi: int | None  # raster formats only
    renderer: dict[str, Any]
    metadata: dict[str, Any]
    created_at: str


@dataclass(frozen=True)
class ImageAsset:
    """An image copied into the project unchanged."""

    asset_id: str
    name: str
    relative_path: str
    sha256: str
    size_bytes: int
    media_type: str
    width_px: int
    height_px: int
    created_at: str
