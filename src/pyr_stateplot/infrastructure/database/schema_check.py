"""Does a project database have the tables and rules this application creates?

A project may come from someone else. Triggers protect stored results and original files; one
that was added would run whenever the project is used, and one that was removed leaves records
unprotected. The expected schema comes from running the same migrations on an empty database.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from functools import lru_cache

from pyr_stateplot.infrastructure.database.migrator import (
    Migration,
    applied_versions,
    apply_migrations,
)

Schema = dict[tuple[str, str], str]  # (kind, name) -> SQL
_RULES = ("trigger", "view")


def _schema(conn: sqlite3.Connection) -> Schema:
    return {
        (kind, name): sql or ""
        for kind, name, sql in conn.execute("SELECT type, name, sql FROM sqlite_master")
        if not name.startswith("sqlite_")
    }


@lru_cache(maxsize=32)
def _expected(migrations: tuple[Migration, ...]) -> Schema:
    conn = sqlite3.connect(":memory:", autocommit=True)
    try:
        apply_migrations(conn, migrations)
        return _schema(conn)
    finally:
        conn.close()


def schema_differences(
    conn: sqlite3.Connection, migrations: Sequence[Migration]
) -> tuple[list[str], list[str]]:
    """(differences in triggers and views, differences in tables and indexes).

    Both are empty for a database without a usable history: the caller reports that itself.
    """
    applied = applied_versions(conn)
    if not applied or applied != list(range(1, len(applied) + 1)):
        return [], []
    if len(applied) > len(migrations):
        return [], []
    expected, found = _expected(tuple(migrations[: len(applied)])), _schema(conn)
    rules: list[str] = []
    tables: list[str] = []
    for key in sorted(expected.keys() | found.keys()):
        if key not in found:
            change = "missing"
        elif key not in expected:
            change = "added"
        elif expected[key] != found[key]:
            change = "changed"
        else:
            continue
        kind, name = key
        (rules if kind in _RULES else tables).append(f"{kind} {name} {change}")
    return rules, tables
