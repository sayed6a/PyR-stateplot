"""SQLite connection management.

Every connection enables and verifies foreign keys, sets a busy timeout and
disables trust in schema-defined functions. Transactions are always explicit:
connections are opened in autocommit mode and :func:`transaction` issues
``BEGIN IMMEDIATE`` / ``COMMIT`` / ``ROLLBACK``. Read-write connections use the
rollback journal (``journal_mode=DELETE``), never a write-ahead log (ADR-013).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pyr_stateplot.domain.errors import DamagedRecordError

BUSY_TIMEOUT_MS = 5000


class ConnectionSetupError(RuntimeError):
    """A connection could not be configured as required (for example foreign keys off)."""


def connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    """Open a configured connection. Read-only connections never create or modify files."""
    if read_only:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, autocommit=True)
    else:
        conn = sqlite3.connect(path, autocommit=True)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA trusted_schema = OFF")
        if not read_only:
            mode = conn.execute("PRAGMA journal_mode = DELETE").fetchone()[0]
            if str(mode).lower() != "delete":
                raise ConnectionSetupError(f"journal_mode is {mode!r}, expected 'delete'")
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise ConnectionSetupError("SQLite foreign key enforcement could not be enabled")
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block in one write transaction; roll back on any exception."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


@contextmanager
def stored_records(what: str) -> Iterator[None]:
    """Turn the many ways in which a damaged stored record fails to load into one error."""
    try:
        yield
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        raise DamagedRecordError(what, reason[:200]) from exc


def integrity_problems(conn: sqlite3.Connection) -> list[str]:
    """Return SQLite integrity and foreign-key problems (empty list when healthy)."""
    problems = [
        str(row[0]) for row in conn.execute("PRAGMA integrity_check") if str(row[0]) != "ok"
    ]
    for row in conn.execute("PRAGMA foreign_key_check"):
        problems.append(f"foreign key violation: table {row[0]} rowid {row[1]} references {row[2]}")
    return problems
