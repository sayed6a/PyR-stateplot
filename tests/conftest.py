"""Shared pytest fixtures."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.fixtures.data_files import write_fixtures


@pytest.fixture(scope="session")
def data_files(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Generated source files (read-only for tests: copy before modifying)."""
    return write_fixtures(tmp_path_factory.mktemp("data_files"))


@pytest.fixture(scope="session", autouse=True)
def private_data_folder(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Keep tests out of the user's real application data folder (settings, recent
    projects, logs). Tests that need their own folder set the variable themselves."""
    folder = tmp_path_factory.mktemp("app-data")
    previous = os.environ.get("PYR_STATEPLOT_DATA_DIR")
    os.environ["PYR_STATEPLOT_DATA_DIR"] = str(folder)
    try:
        yield folder
    finally:
        if previous is None:
            os.environ.pop("PYR_STATEPLOT_DATA_DIR", None)
        else:
            os.environ["PYR_STATEPLOT_DATA_DIR"] = previous
