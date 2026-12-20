"""Builders for valid, malformed, partially missing and incompatible project folders.

Fixtures are generated in temporary folders from a freshly created valid project
rather than committed as binary files, so they always match the current format.
"""

from __future__ import annotations

import itertools
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pyr_stateplot.application.project_service import ProjectService
from pyr_stateplot.infrastructure.database.migrator import Migration, load_migrations
from pyr_stateplot.infrastructure.storage.project_store import (
    DATABASE_FILE,
    MANIFEST_FILE,
    PROJECT_FILE,
    FileSystemProjectStore,
)

# The schema version the shipped migrations produce, and one extra migration used only
# by tests to exercise upgrades with real data.
LATEST_SCHEMA_VERSION = len(load_migrations())
ALL_VERSIONS = list(range(1, LATEST_SCHEMA_VERSION + 1))
TEST_MIGRATION = Migration(
    LATEST_SCHEMA_VERSION + 1,
    "test_project_notes",
    "CREATE TABLE project_notes (\n"
    "    note_id TEXT PRIMARY KEY,\n"
    "    project_id TEXT NOT NULL,\n"
    "    body TEXT NOT NULL,\n"
    "    FOREIGN KEY (project_id) REFERENCES projects(project_id)\n"
    ");\n",
)


def fake_clock(start_second: int = 0) -> Callable[[], str]:
    """Deterministic, strictly increasing UTC timestamps."""
    counter = itertools.count(start_second)

    def now() -> str:
        second = next(counter)
        return f"2026-11-15T10:{second // 60:02d}:{second % 60:02d}.000Z"

    return now


def make_service(*, with_test_migration: bool = False) -> ProjectService:
    migrations = load_migrations() + ([TEST_MIGRATION] if with_test_migration else [])
    return ProjectService(FileSystemProjectStore(migrations=migrations, now=fake_clock()))


def create_valid_project(parent: Path, name: str = "ReferenceStudy") -> Path:
    root = parent / name
    make_service().create_project(root, name, "Synthetic prototype study")
    return root


def raw_connection(root: Path) -> sqlite3.Connection:
    """A plain connection with foreign keys OFF, used only to damage fixtures on purpose."""
    conn = sqlite3.connect(root / DATABASE_FILE, autocommit=True)
    conn.execute("PRAGMA foreign_keys = OFF")
    return conn


def read_json(root: Path, name: str) -> dict[str, Any]:
    return json.loads((root / name).read_text(encoding="utf-8"))


def write_json(root: Path, name: str, data: dict[str, Any]) -> None:
    (root / name).write_text(json.dumps(data), encoding="utf-8")


def set_project_field(root: Path, key: str, value: Any) -> None:
    data = read_json(root, PROJECT_FILE)
    data[key] = value
    write_json(root, PROJECT_FILE, data)


def snapshot(root: Path) -> dict[str, tuple[int, bytes]]:
    """Every file under root with its modification time and content."""
    return {
        str(p.relative_to(root)): (p.stat().st_mtime_ns, p.read_bytes())
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


__all__ = [
    "DATABASE_FILE",
    "MANIFEST_FILE",
    "PROJECT_FILE",
    "ALL_VERSIONS",
    "LATEST_SCHEMA_VERSION",
    "TEST_MIGRATION",
    "create_valid_project",
    "fake_clock",
    "make_service",
    "raw_connection",
    "read_json",
    "set_project_field",
    "snapshot",
    "write_json",
]
