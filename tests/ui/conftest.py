"""Shared Qt fixtures for offscreen UI tests."""

from __future__ import annotations

import importlib.util
import os

import pytest


@pytest.fixture(scope="session")
def app():
    if importlib.util.find_spec("PySide6") is None:
        pytest.skip("PySide6 not installed")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])
