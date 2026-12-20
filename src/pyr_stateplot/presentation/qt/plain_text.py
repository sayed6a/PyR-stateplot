"""Showing text from a project or a file exactly as it is.

Qt guesses whether a text is HTML. A dataset named ``<img src="...">`` would otherwise load
that file, and on Windows the name of a file can be an address on the network. So text that
the program did not write itself is shown in one of these ways:

* a label made by :func:`plain_label`, or any label set to ``PlainText``;
* :func:`plain` for tooltips and message boxes, which have no such setting;
* ``html.escape`` inside text with markup, in a label set to ``RichText``.
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


def plain(text: str) -> str:
    """``text`` for a place that accepts HTML; without special characters it is unchanged."""
    if "<" not in text and "&" not in text:
        return text
    return f"<p style='margin:0; white-space:pre-wrap'>{html.escape(text)}</p>"


def plain_label(text: str = "") -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)  # before the text: setText already loads images
    label.setText(text)
    return label


def rich_label(text: str = "") -> QLabel:
    """For markup written by the program, with every other text in it escaped."""
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setText(text)
    return label
