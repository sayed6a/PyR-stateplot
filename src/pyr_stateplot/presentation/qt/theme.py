"""The window's colours and stylesheet.

The look follows the CloneOne desktop design chosen by the product owner on 2026-12-11:
a light window, a grey sidebar where the selection is marked in navy on the name itself,
a pale toolbar of line icons parted by dotted dividers, an inspector on the right and wide
bars between the panes that are easy to take hold of. Written for this project; no
CloneOne code is copied.

Graphs and exports are drawn by Matplotlib and are not affected by this stylesheet.
"""

from __future__ import annotations

from typing import Any

COLOURS = {
    "ink": "#1D1D1F",
    "ink2": "#4A4F57",
    "muted": "#5F6570",
    "line": "#DADDE1",
    "line_soft": "#EEF0F2",
    "sidebar": "#F2F3F5",
    "toolbar": "#F6F7F8",
    "panel": "#FAFAFB",
    "window": "#FFFFFF",
    "hover": "#E6E8EB",
    "ring": "#C3C8CF",
    "selection": "#145DA0",
    "selection_soft": "#DCE6F3",
    "selection_ink": "#0E4A85",
    "navy": "#073B7C",
    "teal": "#007C79",
    "disabled": "#A3A8AF",
    "error": "#B42318",
}


def stylesheet() -> str:
    c = COLOURS
    return f"""
QMainWindow, QWidget#workspace {{ background: {c["window"]}; }}

QToolBar#mainToolbar {{ background: {c["toolbar"]}; border: 0;
    border-bottom: 1px solid {c["line"]}; padding: 4px 8px; spacing: 2px; }}
QToolBar#mainToolbar QToolButton {{ color: #33373D; font-size: 11px; padding: 3px 7px;
    border-radius: 7px; }}
QToolBar#mainToolbar QToolButton:hover {{ background: {c["hover"]}; }}
QToolBar#mainToolbar QToolButton:pressed {{ background: {c["selection_soft"]};
    color: {c["selection_ink"]}; }}
QToolBar#mainToolbar QToolButton:disabled {{ color: {c["disabled"]}; }}
QToolBar#mainToolbar QToolButton::menu-indicator {{ image: none; width: 0; }}
QWidget#toolbarDivider {{ border-left: 2px dotted {c["ring"]}; margin: 6px 5px; }}

QWidget#sidebar {{ background: {c["sidebar"]}; }}
QLabel#projectTitle {{ font-size: 15px; font-weight: 700; color: {c["ink"]}; }}
QLabel#projectHint {{ font-size: 12px; color: {c["muted"]}; }}
QLabel#sectionHeader {{ font-size: 11px; font-weight: 700; color: {c["muted"]};
    padding: 8px 2px 2px 2px; }}
QTreeWidget#sectionTree {{ background: {c["sidebar"]}; border: 0; font-size: 13px; outline: 0;
    color: {c["ink"]}; selection-background-color: transparent; selection-color: {c["navy"]}; }}
QTreeWidget#sectionTree::item {{ padding: 4px 2px; border-top: 1px solid transparent;
    border-bottom: 1px solid transparent; }}
/* What is selected is marked on the name itself, in navy, as in the CloneOne sidebar. */
QTreeWidget#sectionTree::item:selected, QTreeWidget#sectionTree::item:selected:active {{
    background: transparent; color: {c["navy"]}; font-weight: 700; }}
QTreeWidget#sectionTree::item:hover {{ border-top: 1px solid {c["ring"]};
    border-bottom: 1px solid {c["ring"]}; }}

QWidget#itemsPane {{ background: {c["window"]}; }}
QLabel#folderTitle {{ font-size: 17px; font-weight: 700; color: {c["ink"]}; }}
QTreeWidget#itemTable {{ border: 1px solid {c["line"]}; border-radius: 6px; font-size: 13px;
    outline: 0; selection-background-color: {c["selection"]}; selection-color: white;
    alternate-background-color: {c["panel"]}; }}
QTreeWidget#itemTable::item {{ padding: 3px 4px; }}
QTreeWidget#itemTable::item:selected {{ background: {c["selection"]}; color: white; }}
QScrollArea#inspectorScroll QScrollBar:vertical, QTreeWidget#itemTable QScrollBar:vertical {{
    width: 12px; background: transparent; margin: 0; border: 0; }}
QScrollArea#inspectorScroll QScrollBar::handle:vertical,
QTreeWidget#itemTable QScrollBar::handle:vertical {{
    background: {c["ring"]}; min-height: 32px; border-radius: 6px; margin: 2px; }}
QScrollArea#inspectorScroll QScrollBar::add-line:vertical,
QScrollArea#inspectorScroll QScrollBar::sub-line:vertical,
QTreeWidget#itemTable QScrollBar::add-line:vertical,
QTreeWidget#itemTable QScrollBar::sub-line:vertical {{ height: 0; }}

QTabWidget::pane {{ border: 0; background: {c["window"]}; }}
QTabBar::tab {{ background: transparent; color: {c["ink2"]}; padding: 6px 14px; border: 0;
    border-bottom: 2px solid transparent; font-size: 13px; }}
QTabBar::tab:hover {{ color: {c["ink"]}; }}
QTabBar::tab:selected {{ color: {c["navy"]}; font-weight: 700;
    border-bottom: 2px solid {c["navy"]}; }}
QLabel#viewTitle {{ font-size: 15px; font-weight: 700; color: {c["ink"]}; }}

QWidget#inspector, QScrollArea#inspectorScroll {{ background: {c["panel"]}; border: 0; }}
QLabel#inspectorKind {{ font-size: 11px; font-weight: 700; color: {c["muted"]}; }}
QLabel#inspectorTitle {{ font-size: 15px; font-weight: 700; color: {c["ink"]}; }}
QLabel#inspectorLabel {{ font-size: 11px; color: {c["muted"]}; padding-top: 6px; }}
QLabel#inspectorValue {{ font-size: 12px; color: {c["ink"]}; }}
QLabel#inspectorEmpty {{ font-size: 12px; color: {c["muted"]}; }}

QTableView {{ border: 1px solid {c["line"]}; border-radius: 6px; gridline-color: {c["line"]};
    font-size: 13px; selection-background-color: {c["selection"]}; selection-color: white; }}
QHeaderView::section {{ background: #F8F9FA; border: 0; border-right: 1px solid {c["line"]};
    border-bottom: 1px solid {c["line"]}; padding: 5px 8px; font-size: 12px; font-weight: 600;
    color: {c["ink2"]}; }}

QPushButton {{ border: 1px solid #C9CDD3; border-radius: 6px; background: {c["window"]};
    padding: 4px 10px; color: {c["ink"]}; }}
QPushButton:hover {{ background: {c["sidebar"]}; }}
QPushButton:default, QPushButton#primary {{ background: {c["selection"]};
    border-color: {c["selection"]}; color: white; font-weight: 600; }}
QPushButton:disabled {{ color: {c["disabled"]}; }}

QStatusBar {{ background: {c["toolbar"]}; border-top: 1px solid {c["line"]};
    color: {c["ink2"]}; font-size: 12px; }}
QStatusBar QLabel {{ color: {c["ink2"]}; padding: 0 8px; }}

/* The bars between the panes are always there to be taken hold of. */
QSplitter#workspaceSplitter::handle, QSplitter#centreSplitter::handle {{
    background: {c["line"]}; }}
QSplitter#workspaceSplitter::handle:horizontal {{ width: 10px; margin: 0;
    border-left: 1px solid {c["line_soft"]}; border-right: 1px solid {c["line_soft"]}; }}
QSplitter#centreSplitter::handle:vertical {{ height: 10px; margin: 0;
    border-top: 1px solid {c["line_soft"]}; border-bottom: 1px solid {c["line_soft"]}; }}
QSplitter#workspaceSplitter::handle:hover, QSplitter#centreSplitter::handle:hover {{
    background: {c["ring"]}; }}
QSplitter#workspaceSplitter::handle:pressed, QSplitter#centreSplitter::handle:pressed {{
    background: {c["selection"]}; }}
"""


def apply(app: Any) -> None:
    """Use the light appearance whatever the system setting, as in the chosen design."""
    from PySide6.QtCore import Qt

    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Light)
    app.setStyleSheet(stylesheet())
