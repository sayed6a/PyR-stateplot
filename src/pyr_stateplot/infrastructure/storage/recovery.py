"""Repairing a project: an interrupted database write, missing or changed files (ADR-013).

Nothing is ever deleted. The database is copied before it is touched, and a changed file is
moved into ``backups/`` before the right one takes its place.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

from pyr_stateplot.domain.errors import PathContainmentError, RecoveryError
from pyr_stateplot.domain.project import FileProblem, RestoreResult
from pyr_stateplot.infrastructure.database import dataset_repository as datasets
from pyr_stateplot.infrastructure.database.backup import interrupted_write_files
from pyr_stateplot.infrastructure.database.connection import (
    ConnectionSetupError,
    connect,
    integrity_problems,
    transaction,
)
from pyr_stateplot.infrastructure.database.migrator import Migration
from pyr_stateplot.infrastructure.database.schema_check import schema_differences
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.file_store import copy_with_checksum
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE
from pyr_stateplot.infrastructure.storage.paths import resolve_inside
from pyr_stateplot.shared.ids import new_id

BACKUPS_DIR = "backups"
_IN_USE = {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}


def _stamp(now: str) -> str:
    return now.replace("-", "").replace(":", "")


def _refuse_altered_rules(conn: sqlite3.Connection, migrations: Sequence[Migration]) -> None:
    """Before anything is written: a trigger that someone added would run."""
    rules, _tables = schema_differences(conn, migrations)
    if rules:
        raise RecoveryError(
            "The rules that protect the project's records were altered outside PyR stateplot: "
            + "; ".join(rules[:3]),
            code="schema_altered",
            user_action="Import an archive of the project.",
        )


def recover_database(root: Path, now: str, migrations: Sequence[Migration]) -> Path:
    """Let SQLite finish or undo an interrupted write, then check the result.

    Committed data are kept; the unfinished change is undone. Returns the folder holding
    copies of the files as they were found.
    """
    database = resolve_inside(root, DATABASE_FILE)
    left = interrupted_write_files(database)
    if not database.is_file() or not left:
        raise RecoveryError("The database has no interrupted write to recover from")
    copies = root / BACKUPS_DIR / f"recovery-{_stamp(now)}"
    copies.mkdir(parents=True)
    # Plain copies are right here: these are the files exactly as they were found.
    for path in (database, *left):
        shutil.copy2(path, copies / path.name)
    where = copies.relative_to(root).as_posix()
    try:
        conn = connect(database)  # rolls back a journal, or folds in a write-ahead log
        try:
            conn.execute("BEGIN EXCLUSIVE")  # refused while another program uses it
            conn.execute("ROLLBACK")
            problems = integrity_problems(conn)
            if not problems:
                _refuse_altered_rules(conn, migrations)
                project = datasets.project_id(conn)
                with transaction(conn):
                    datasets.record_event(
                        conn, project, "project.recovered", "project", project,
                        {"copies": where, "found": [p.name for p in left]}, now,
                    )  # fmt: skip
        finally:
            conn.close()
    except (sqlite3.Error, ConnectionSetupError) as exc:
        if getattr(exc, "sqlite_errorcode", 0) & 0xFF in _IN_USE:
            shutil.rmtree(copies)  # nothing was changed
            raise RecoveryError(
                "Another program is using the project's database",
                user_action="Close the other program and try again.",
            ) from exc
        raise RecoveryError(
            f"The database could not be recovered: {exc}",
            user_action=f"Import an archive of the project. Copies of the files as they "
            f"were found are in {where}.",
        ) from exc
    if problems:
        raise RecoveryError(
            "The database is damaged: " + "; ".join(problems[:3]),
            user_action=f"Import an archive of the project. Copies of the files as they "
            f"were found are in {where}.",
        )
    return copies


# ------------------------------------------------------------------ files
def _matches(path: Path, sha256: str, size: int | None) -> bool:
    return (size is None or path.stat().st_size == size) and sha256_file(path) == sha256


def file_problems(root: Path) -> list[FileProblem]:
    """Registered files that are missing or changed. Changes nothing."""
    conn = connect(resolve_inside(root, DATABASE_FILE), read_only=True)
    try:
        registered = datasets.registered_files(conn)
    finally:
        conn.close()
    problems = []
    for item in registered:
        try:
            path = resolve_inside(root, item.relative_path)
        except PathContainmentError:
            continue  # reported by the integrity check; never written to
        if path.is_file() and _matches(path, item.sha256, item.size_bytes):
            continue
        problems.append(
            FileProblem(item.relative_path, item.sha256, item.size_bytes, not path.exists())
        )
    return problems


def _candidates(source: Path) -> Iterator[Path]:
    if source.is_file() and not source.is_symlink():
        yield source
        return
    for folder, _folders, names in os.walk(source, followlinks=False):
        for name in names:
            path = Path(folder) / name
            if path.is_file() and not path.is_symlink():
                yield path


def restore_files(
    root: Path,
    source: Path,
    now: str,
    migrations: Sequence[Migration],
    cancel: Callable[[], bool] | None = None,
) -> RestoreResult:
    """Copy files whose recorded checksum matches from ``source`` into their places."""
    conn = connect(resolve_inside(root, DATABASE_FILE), read_only=True)
    try:
        _refuse_altered_rules(conn, migrations)
    finally:
        conn.close()
    wanted = file_problems(root)
    sizes = {p.size_bytes for p in wanted}
    digests = {p.sha256 for p in wanted}
    found: dict[str, Path] = {}
    for path in _candidates(source) if wanted else ():
        if digests <= found.keys() or (cancel is not None and cancel()):
            break
        try:
            if None in sizes or path.stat().st_size in sizes:
                digest = sha256_file(path)
                if digest in digests:
                    found.setdefault(digest, path)
        except OSError:
            continue  # unreadable files cannot help
    replaced = f"{BACKUPS_DIR}/replaced-{_stamp(now)}"
    restored, unresolved = [], []
    for problem in wanted:
        match = found.get(problem.sha256)
        target = resolve_inside(root, problem.relative_path)
        if match is None or target.is_dir() or target.is_symlink():
            unresolved.append(problem.relative_path)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        staged = target.with_name(f".{target.name}.restoring-{new_id()}")
        try:
            digest, _size = copy_with_checksum(match, staged)
            if digest != problem.sha256:  # changed since it was found
                unresolved.append(problem.relative_path)
                continue
            if target.exists():
                aside = root / replaced / problem.relative_path
                aside.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, aside)
            os.replace(staged, target)
        finally:
            staged.unlink(missing_ok=True)
        restored.append(problem)
    if restored:
        conn = connect(root / DATABASE_FILE)
        try:
            project = datasets.project_id(conn)
            with transaction(conn):
                datasets.record_event(
                    conn, project, "project.files_restored", "project", project,
                    {
                        "files": [
                            {"path": p.relative_path, "sha256": p.sha256, "was_missing": p.missing}
                            for p in restored
                        ]
                    },
                    now,
                )  # fmt: skip
        finally:
            conn.close()
    return RestoreResult(tuple(p.relative_path for p in restored), tuple(unresolved))
