"""Numbered SQL migration runner.

Migrations are files named ``NNN_name.sql`` in the ``migrations`` package,
numbered contiguously from 001. Each pending migration runs in its own
transaction together with its ``schema_migrations`` row, so a failure leaves
the database at the previous version. Migration files must not contain
transaction control or ``PRAGMA foreign_keys`` (set per connection instead).
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib import resources

from pyr_stateplot.domain.errors import IncompatibleProjectError, MigrationError
from pyr_stateplot.infrastructure.database.connection import integrity_problems, transaction
from pyr_stateplot.shared.clock import utc_now_iso

MIGRATIONS_PACKAGE = "pyr_stateplot.infrastructure.database.migrations"
_FILE_NAME = re.compile(r"^(\d{3})_([a-z0-9_]+)\.sql$")
_FOREIGN_KEYS_OFF = "-- runner: foreign-keys-off"
_FORBIDDEN = re.compile(
    r"^\s*(BEGIN|COMMIT|END|ROLLBACK|PRAGMA\s+foreign_keys)\b", re.IGNORECASE | re.MULTILINE
)


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def foreign_keys_off(self) -> bool:
        lines = self.sql.splitlines()
        return bool(lines) and lines[0].strip() == _FOREIGN_KEYS_OFF


def validate_migrations(migrations: Sequence[Migration]) -> list[Migration]:
    """Check contiguous numbering from 1 and forbidden statements; return sorted list."""
    ordered = sorted(migrations, key=lambda m: m.version)
    expected = list(range(1, len(ordered) + 1))
    if [m.version for m in ordered] != expected:
        raise RuntimeError(f"Migrations must be numbered 1..n without gaps: {expected}")
    for migration in ordered:
        if _FORBIDDEN.search(migration.sql):
            raise RuntimeError(
                f"Migration {migration.version:03d} contains transaction control or "
                "PRAGMA foreign_keys, which the runner manages"
            )
    return ordered


def load_migrations() -> list[Migration]:
    """Load the migrations shipped with the application."""
    found = []
    for entry in resources.files(MIGRATIONS_PACKAGE).iterdir():
        match = _FILE_NAME.match(entry.name)
        if match:
            found.append(
                Migration(int(match.group(1)), match.group(2), entry.read_text(encoding="utf-8"))
            )
    return validate_migrations(found)


def applied_versions(conn: sqlite3.Connection) -> list[int]:
    """Versions recorded in ``schema_migrations`` (empty for a new database)."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if not exists:
        return []
    return [row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY 1")]


def check_history(applied: Sequence[int], migrations: Sequence[Migration]) -> list[Migration]:
    """Return pending migrations, or raise if the recorded history is unusable."""
    latest = len(migrations)
    if applied and max(applied) > latest:
        raise IncompatibleProjectError(
            f"Database schema version {max(applied)} is newer than this application "
            f"supports ({latest})",
            user_action="Open the project with a newer version of PyR stateplot.",
            details={"database_version": max(applied), "supported_version": latest},
        )
    if list(applied) != list(range(1, len(applied) + 1)):
        raise MigrationError(
            f"Recorded migration history is not contiguous: {list(applied)}",
            user_action="Restore the project database from a backup.",
        )
    return [m for m in migrations if m.version > len(applied)]


def _foreign_keys(conn: sqlite3.Connection, on: bool) -> None:
    conn.execute(f"PRAGMA foreign_keys = {'ON' if on else 'OFF'}")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != int(on):
        raise MigrationError(
            f"SQLite foreign key enforcement could not be turned {'on' if on else 'off'}",
            user_action="Close the project and open it again.",
        )


def _run(conn: sqlite3.Connection, migration: Migration, applied_at: str) -> None:
    with transaction(conn):
        conn.executescript(migration.sql)
        if migration.foreign_keys_off:
            violations = conn.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                tables = sorted({str(row[0]) for row in violations})
                raise MigrationError(
                    f"Migration {migration.version:03d}_{migration.name} would leave "
                    f"{len(violations)} foreign key violation(s) in {', '.join(tables)}",
                    user_action="The database was left at its previous version; "
                    "restore from the backup if needed.",
                    details={"violations": len(violations), "tables": tables},
                )
        conn.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
            (migration.version, migration.name, applied_at),
        )


def _apply(conn: sqlite3.Connection, migration: Migration, applied_at: str) -> None:
    if not migration.foreign_keys_off:
        _run(conn, migration, applied_at)
        return
    _foreign_keys(conn, False)
    try:
        _run(conn, migration, applied_at)
    finally:
        _foreign_keys(conn, True)


def apply_migrations(
    conn: sqlite3.Connection,
    migrations: Sequence[Migration] | None = None,
    *,
    now: Callable[[], str] = utc_now_iso,
) -> list[int]:
    """Apply pending migrations in order; return the versions applied (idempotent)."""
    known = validate_migrations(load_migrations() if migrations is None else migrations)
    pending = check_history(applied_versions(conn), known)
    applied = []
    for migration in pending:
        try:
            _apply(conn, migration, now())
        except sqlite3.Error as exc:
            raise MigrationError(
                f"Migration {migration.version:03d}_{migration.name} failed: {exc}",
                user_action="The database was left at its previous version; "
                "restore from the backup if needed.",
            ) from exc
        applied.append(migration.version)
    problems = integrity_problems(conn)
    if problems:
        raise MigrationError(
            "Integrity check failed after migration: " + "; ".join(problems[:5]),
            user_action="Restore the project database from the pre-migration backup.",
        )
    return applied
