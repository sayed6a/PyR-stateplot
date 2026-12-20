"""Consistent database backups (SQLite online backup API) and restore."""

from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path


class BackupError(RuntimeError):
    pass


def backup_database(conn: sqlite3.Connection, destination: Path) -> Path:
    """Write a consistent copy of ``conn``'s database to a new file ``destination``."""
    if destination.exists():
        raise BackupError(f"Backup file already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".partial")
    target = sqlite3.connect(partial)
    try:
        conn.backup(target)
    finally:
        target.close()
    os.replace(partial, destination)
    return destination


def journal_path(database: Path) -> Path:
    return database.with_name(database.name + "-journal")


def wal_path(database: Path) -> Path:
    return database.with_name(database.name + "-wal")


def interrupted_write_files(database: Path) -> list[Path]:
    """Files left by an interrupted write: a rollback journal, or a write-ahead log
    holding changes that are not in the main file yet."""
    found = [journal_path(database)] if journal_path(database).exists() else []
    wal = wal_path(database)
    if wal.exists() and wal.stat().st_size > 0:
        found.append(wal)
    return found


def restore_database(backup: Path, database: Path) -> None:
    """Replace ``database`` with ``backup``. The database must not be open anywhere.

    Refuses when a rollback journal is present, because SQLite would replay it
    onto the restored file.
    """
    if not backup.is_file():
        raise BackupError(f"Backup not found: {backup}")
    if journal_path(database).exists():
        raise BackupError(
            f"A rollback journal exists for {database.name}; the database may be in use or "
            "need recovery. Close the project before restoring."
        )
    staging = database.with_name(database.name + ".restoring")
    shutil.copyfile(backup, staging)
    os.replace(staging, database)
