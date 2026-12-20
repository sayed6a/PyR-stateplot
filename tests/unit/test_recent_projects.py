"""The recent-projects list: order, limit, one entry per folder, damaged files (ADR-016)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap.recent_projects import (
    MAX_RECENT,
    RECENT_FILE,
    RecentProject,
    forget,
    load_recent,
    remember,
    save_recent,
)
from pyr_stateplot.shared.errors import ConfigurationError


def folders(tmp_path: Path, count: int) -> list[Path]:
    made = []
    for index in range(count):
        folder = tmp_path / f"P{index}"
        folder.mkdir()
        made.append(folder.resolve())
    return made


def test_newest_first_and_reopening_moves_to_the_front(tmp_path):
    a, b = folders(tmp_path, 2)
    entries = remember([], a, "A", "t1")
    entries = remember(entries, b, "B", "t2")
    assert [e.name for e in entries] == ["B", "A"]
    entries = remember(entries, a, "A renamed", "t3")
    assert [(e.name, e.opened_at) for e in entries] == [("A renamed", "t3"), ("B", "t2")]


def test_at_most_ten(tmp_path):
    entries: list[RecentProject] = []
    for index, folder in enumerate(folders(tmp_path, MAX_RECENT + 3)):
        entries = remember(entries, folder, f"P{index}", str(index))
    assert len(entries) == MAX_RECENT
    assert entries[0].name == "P12" and entries[-1].name == "P3"


def test_one_entry_per_folder_however_spelled(tmp_path):
    (a,) = folders(tmp_path, 1)
    entries = remember([], a, "A", "t1")
    spellings = [a / ".." / a.name]
    if (a.parent / a.name.swapcase()).exists():  # case-insensitive filesystem
        spellings.append(a.parent / a.name.swapcase())
    if os.name != "nt":
        link = tmp_path / "link"
        link.symlink_to(a, target_is_directory=True)
        spellings.append(link)
    for spelling in spellings:
        entries = remember(entries, spelling, "A", "t2")
        assert len(entries) == 1, spelling
    assert entries[0].path == a  # stored resolved


def test_forget_and_missing_folders(tmp_path):
    a, b = folders(tmp_path, 2)
    entries = remember(remember([], a, "A", "t1"), b, "B", "t2")
    b.rmdir()
    assert [e.available for e in entries] == [False, True]
    assert [e.name for e in forget(entries, b)] == ["A"]  # a missing folder can be removed
    assert [e.name for e in forget(entries, a)] == ["B"]


def test_round_trip_and_format(tmp_path):
    a, b = folders(tmp_path, 2)
    path = tmp_path / "data" / RECENT_FILE
    assert load_recent(path) == []
    entries = remember(remember([], a, "A", "t1"), b, "B & co", "t2")
    save_recent(path, entries)
    assert load_recent(path) == entries
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["projects"][0] == {"path": str(b), "name": "B & co", "opened_at": "t2"}


def test_damaged_entries_are_skipped(tmp_path):
    (a,) = folders(tmp_path, 1)
    path = tmp_path / RECENT_FILE
    projects = [
        {"path": "relative/folder", "name": "R", "opened_at": "t"},
        {"name": "no path"},
        "not an object",
        {"path": str(a), "name": "A", "opened_at": "t"},
    ]
    path.write_text(json.dumps({"schema_version": 1, "projects": projects}), encoding="utf-8")
    assert [e.name for e in load_recent(path)] == ["A"]


@pytest.mark.parametrize("content", ["{broken", "[]", '{"schema_version": 7}'])
def test_damaged_files_are_reported(tmp_path, content):
    path = tmp_path / RECENT_FILE
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigurationError):
        load_recent(path)
