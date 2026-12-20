"""Line icons for the toolbar, drawn from SVG at any size (24-unit grid, 1.8 stroke)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_FOLDER = (
    '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5'
    'a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>'
)
_BOX = '<path d="M3.5 8h17v11.5a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/><path d="M2.5 4.5h19V8h-19z"/>'

ICONS = {
    "new_project": _FOLDER + '<path d="M12 10.5v6"/><path d="M9 13.5h6"/>',
    "open_project": '<path d="M3 18.5V6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h7A1.5 1.5 0 0 1 19.5 9v1.5"/>'
    '<path d="M3 18.5l2.6-7A1.5 1.5 0 0 1 7 10.5h13.2a.8.8 0 0 1 .75 1.1L18.5 18.5'
    'a1.5 1.5 0 0 1-1.4 1H4.5A1.5 1.5 0 0 1 3 18.5z"/>',
    "import_data": '<path d="M12 3v11"/><path d="M7.5 9.5L12 14l4.5-4.5"/>'
    '<path d="M4 15v4.5h16V15"/>',
    # A table whose columns change: a grid with an arrow under it.
    "transform": '<rect x="3.5" y="3.5" width="17" height="11" rx="1.5"/><path d="M3.5 7.5h17"/>'
    '<path d="M9.5 3.5v11"/><path d="M15 3.5v11"/>'
    '<path d="M6 19.5h12"/><path d="M15 17l3 2.5-3 2.5"/>',
    # A design: units (circles) assigned to two groups (brackets).
    "design": '<circle cx="7" cy="7" r="2"/><circle cx="7" cy="17" r="2"/>'
    '<circle cx="17" cy="7" r="2"/><circle cx="17" cy="17" r="2"/>'
    '<path d="M3 4v6"/><path d="M3 14v6"/><path d="M21 4v6"/><path d="M21 14v6"/>',
    "validate": '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.3l2.7 2.7L16.3 9.4"/>',
    # Three groups compared: means with intervals.
    "analysis": '<path d="M5 6v8"/><path d="M12 9v9"/><path d="M19 4v7"/>'
    '<path d="M3.5 10h3"/><path d="M10.5 13.5h3"/><path d="M17.5 7.5h3"/><path d="M3 21h18"/>',
    "rerun": '<path d="M19.5 12a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4v4h-4"/>',
    "graph": '<path d="M4 3.5v16.5h16.5"/><circle cx="8.5" cy="14" r="1.3"/>'
    '<circle cx="12.5" cy="10" r="1.3"/><circle cx="16.5" cy="12" r="1.3"/>'
    '<circle cx="18.5" cy="6.5" r="1.3"/>',
    "figure": '<rect x="3" y="4" width="18" height="16" rx="1.5"/><path d="M12 4v16"/>'
    '<path d="M5.5 7h2.5"/><path d="M14.5 7h2.5"/>',
    # A page with a heading, lines of text and a small graph.
    "report": '<path d="M5 3h10l4 4v14H5z"/><path d="M8 8h5"/><path d="M8 11.5h8"/>'
    '<path d="M8.5 18v-2"/><path d="M12 18v-3.5"/><path d="M15.5 18v-1.2"/>',
    "save": '<path d="M5 3.5h11l3.5 3.5v12a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19V5'
    'A1.5 1.5 0 0 1 5 3.5z"/><path d="M7.5 3.5v5h8v-5"/><path d="M7.5 20.5v-6h9v6"/>',
    "export": '<path d="M12 14V3"/><path d="M7.5 7.5L12 3l4.5 4.5"/><path d="M4 13v6.5h16V13"/>',
    "export_archive": _BOX + '<path d="M12 17.5v-6.5"/><path d="M9.5 13.5L12 11l2.5 2.5"/>',
    "import_archive": _BOX + '<path d="M12 11v6.5"/><path d="M9.5 15L12 17.5l2.5-2.5"/>',
    "check_project": '<path d="M12 3l7.5 3v5.5c0 4.5-3.2 8-7.5 9.5-4.3-1.5-7.5-5-7.5-9.5V6z"/>'
    '<path d="M8.8 12l2.3 2.3 4.2-4.3"/>',
}


def svg(name: str, colour: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{colour}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        f"{ICONS[name]}</svg>"
    )


@lru_cache(maxsize=128)
def icon(name: str, colour: str = "#33373D", size: int = 20) -> QIcon:
    """The named icon, with a paler copy for the disabled state."""
    result = QIcon()
    for mode, ink in ((QIcon.Mode.Normal, colour), (QIcon.Mode.Disabled, "#A3A8AF")):
        renderer = QSvgRenderer(QByteArray(svg(name, ink).encode("utf-8")))
        for scale in (1, 2):
            pixmap = QPixmap(size * scale, size * scale)
            pixmap.fill(Qt.GlobalColor.transparent)
            pixmap.setDevicePixelRatio(scale)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, size, size))
            painter.end()
            result.addPixmap(pixmap, mode)
    return result
