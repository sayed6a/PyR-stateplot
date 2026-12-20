"""Check that an exported file has the right type and page size."""

from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from pyr_stateplot.domain.graphics import MM_PER_INCH, POINTS_PER_INCH, ExportFormat

_MEDIA_BOX = re.compile(rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]")
POINT_TOLERANCE = 0.1
PIXEL_TOLERANCE = 1


def pdf_page_sizes(data: bytes) -> list[tuple[float, float]]:
    """Width and height in points of every page (Matplotlib writes page entries plainly)."""
    return [
        (float(m[3]) - float(m[1]), float(m[4]) - float(m[2])) for m in _MEDIA_BOX.finditer(data)
    ]


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG file")
    return struct.unpack(">II", data[16:24])


def tiff_size(data: bytes) -> tuple[int, int]:
    """Width and height of the first image."""
    order = {b"II*\x00": "<", b"MM\x00*": ">"}.get(data[:4])
    if order is None:
        raise ValueError("not a TIFF file")
    (offset,) = struct.unpack_from(order + "I", data, 4)
    (count,) = struct.unpack_from(order + "H", data, offset)
    tags = {}
    for i in range(count):
        entry = offset + 2 + 12 * i
        tag, kind = struct.unpack_from(order + "HH", data, entry)
        if tag in (256, 257):
            tags[tag] = struct.unpack_from(order + ("H" if kind == 3 else "I"), data, entry + 8)[0]
    return tags[256], tags[257]


def svg_size(data: bytes) -> tuple[float, float]:
    """Width and height in points. Only files this application just wrote are parsed."""
    root = ElementTree.fromstring(data)
    if not root.tag.endswith("svg"):
        raise ValueError("not an SVG file")
    return float(root.attrib["width"].removesuffix("pt")), float(
        root.attrib["height"].removesuffix("pt")
    )


def pdf_problems(data: bytes, width_mm: float, height_mm: float, page_count: int) -> list[str]:
    """Whether a PDF is complete and has ``page_count`` pages of this size."""
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-64:]:
        return ["the PDF file is incomplete"]
    pages = pdf_page_sizes(data)
    if len(pages) != page_count:
        expected = "one" if page_count == 1 else page_count
        return [f"the PDF has {len(pages)} pages, expected {expected}"]
    wanted = [mm / MM_PER_INCH * POINTS_PER_INCH for mm in (width_mm, height_mm)]
    return [
        f"page {number} is {found[0]:g} × {found[1]:g} pt, expected "
        f"{wanted[0]:.1f} × {wanted[1]:.1f} pt"
        for number, found in enumerate(pages, start=1)
        if any(abs(a - b) > POINT_TOLERANCE for a, b in zip(found, wanted, strict=True))
    ]


def export_problems(
    path: Path, format: ExportFormat, width_mm: float, height_mm: float, dpi: int
) -> list[str]:
    data = path.read_bytes()
    if not data:
        return ["the file is empty"]
    points = (width_mm / MM_PER_INCH * POINTS_PER_INCH, height_mm / MM_PER_INCH * POINTS_PER_INCH)
    pixels = (width_mm / MM_PER_INCH * dpi, height_mm / MM_PER_INCH * dpi)
    try:
        if format is ExportFormat.PDF:
            return pdf_problems(data, width_mm, height_mm, 1)
        elif format is ExportFormat.SVG:
            found, expected, tolerance, unit = svg_size(data), points, POINT_TOLERANCE, "pt"
        elif format is ExportFormat.PNG:
            found, expected, tolerance, unit = png_size(data), pixels, PIXEL_TOLERANCE, "px"
        else:
            found, expected, tolerance, unit = tiff_size(data), pixels, PIXEL_TOLERANCE, "px"
    except (ValueError, KeyError, struct.error, ElementTree.ParseError) as exc:
        return [f"the {format.upper()} file cannot be read back: {exc}"]
    if any(abs(a - b) > tolerance for a, b in zip(found, expected, strict=True)):
        return [
            f"the page is {found[0]:g} × {found[1]:g} {unit}, expected "
            f"{expected[0]:.1f} × {expected[1]:.1f} {unit}"
        ]
    return []
