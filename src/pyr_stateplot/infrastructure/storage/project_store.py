"""Folder-based project store, project format version 1 (ADR-006).

A new project contains only ``project.json``, ``project.sqlite`` and
``manifest.json``; other folders (``data/``, ``backups/`` ...) are created when
first needed. The SQLite ``projects`` row is authoritative; ``project.json`` is
an identity/version file rewritten on save, and ``manifest.json`` lists managed
files with checksums. :meth:`FileSystemProjectStore.inspect` never writes.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pyr_stateplot import __version__
from pyr_stateplot.application.ports import ProjectLockHandle
from pyr_stateplot.domain.errors import (
    IncompatibleProjectError,
    MigrationError,
    MigrationRequiredError,
    PathContainmentError,
    ProjectAlreadyExistsError,
    ProjectError,
    ProjectNotFoundError,
)
from pyr_stateplot.domain.project import (
    PROJECT_FORMAT_VERSION,
    FileProblem,
    IntegrityReport,
    ProjectIdentity,
    RestoreResult,
    Severity,
    validate_project_name,
)
from pyr_stateplot.infrastructure.database.analysis_repository import running_executions
from pyr_stateplot.infrastructure.database.backup import backup_database, interrupted_write_files
from pyr_stateplot.infrastructure.database.connection import (
    connect,
    integrity_problems,
    transaction,
)
from pyr_stateplot.infrastructure.database.dataset_repository import (
    RegisteredFile,
    interrupted_operations,
    registered_files,
)
from pyr_stateplot.infrastructure.database.migrator import (
    Migration,
    applied_versions,
    apply_migrations,
    check_history,
    load_migrations,
    validate_migrations,
)
from pyr_stateplot.infrastructure.database.schema_check import schema_differences
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.json_files import read_json_object, write_json_atomic
from pyr_stateplot.infrastructure.storage.manifest import (
    DATABASE_FILE,
    FIXED_FILES,
    MANIFEST_FILE,
    MANIFEST_VERSION,
    PROJECT_FILE,
    write_manifest,
)
from pyr_stateplot.infrastructure.storage.paths import resolve_inside
from pyr_stateplot.infrastructure.storage.project_lock import ProjectLock, acquire_project_lock
from pyr_stateplot.infrastructure.storage.recovery import (
    file_problems,
    recover_database,
    restore_files,
)
from pyr_stateplot.shared.clock import utc_now_iso
from pyr_stateplot.shared.ids import is_valid_id, new_id

BACKUPS_DIR = "backups"
FORMAT_MARKER = "pyr-stateplot-project"

_INT_FIELDS = ("project_format_version", "database_schema_version")
_STR_FIELDS = ("project_id", "name", "created_at", "updated_at")


def load_identity(conn: sqlite3.Connection) -> ProjectIdentity:
    rows = conn.execute(
        "SELECT project_id, name, description, created_at, updated_at FROM projects"
    ).fetchall()
    if len(rows) != 1:
        raise ProjectError(f"Expected exactly one project record, found {len(rows)}")
    row = rows[0]
    return ProjectIdentity(
        row["project_id"], row["name"], row["description"], row["created_at"], row["updated_at"]
    )


def _record_event(
    conn: sqlite3.Connection, project_id: str, event_type: str, payload: dict[str, Any], now: str
) -> None:
    conn.execute(
        "INSERT INTO provenance_events (event_id, project_id, event_type, object_type, "
        "object_id, event_payload_json, created_at) VALUES (?, ?, ?, 'project', ?, ?, ?)",
        (new_id(), project_id, event_type, project_id, json.dumps(payload, sort_keys=True), now),
    )


class OpenProject:
    """A project opened for reading and writing; owns one SQLite connection and the lock."""

    def __init__(
        self,
        store: FileSystemProjectStore,
        root: Path,
        conn: sqlite3.Connection,
        lock: ProjectLockHandle | None = None,
    ):
        self._store = store
        self.root = root
        self.connection = conn
        self._lock = lock
        self._identity = load_identity(conn)
        self.closed = False

    @property
    def identity(self) -> ProjectIdentity:
        return self._identity

    def save(self) -> ProjectIdentity:
        """Record the save time in the database, then rewrite project.json and manifest.json."""
        now = self._store.now()
        with transaction(self.connection):
            self.connection.execute(
                "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                (now, self._identity.project_id),
            )
        self._identity = load_identity(self.connection)
        self._store.write_identity_files(self.root, self._identity)
        return self._identity

    def close(self) -> None:
        if not self.closed:
            try:
                self.connection.close()
            finally:
                self.closed = True
                if self._lock is not None:
                    self._lock.release()


class FileSystemProjectStore:
    def __init__(
        self,
        migrations: Sequence[Migration] | None = None,
        now: Callable[[], str] = utc_now_iso,
    ) -> None:
        self._migrations = validate_migrations(
            load_migrations() if migrations is None else migrations
        )
        self.now = now

    @property
    def migrations(self) -> list[Migration]:
        return list(self._migrations)

    @property
    def latest_schema_version(self) -> int:
        return len(self._migrations)

    # ------------------------------------------------------------------ creation
    def create(self, root: Path, name: str, description: str | None = None) -> ProjectIdentity:
        name = validate_project_name(name)
        description = description.strip() or None if description is not None else None
        root = Path(root)
        if not root.is_absolute():
            raise ProjectError(
                f"Project location must be an absolute path: {root}",
                user_action="Choose the project folder with the folder picker.",
            )
        if root.exists() or root.is_symlink():
            raise ProjectAlreadyExistsError(
                f"A file or folder already exists at {root}",
                user_action="Choose a new folder name for the project.",
            )
        if not root.parent.is_dir():
            raise ProjectNotFoundError(f"Parent folder does not exist: {root.parent}")

        staging = root.parent / f".{root.name}.creating-{new_id()}"
        staging.mkdir()
        try:
            now = self.now()
            identity = ProjectIdentity(new_id(), name, description, now, now)
            conn = connect(staging / DATABASE_FILE)
            try:
                apply_migrations(conn, self._migrations, now=self.now)
                with transaction(conn):
                    conn.execute(
                        "INSERT INTO projects (project_id, name, description, created_at, "
                        "updated_at) VALUES (?, ?, ?, ?, ?)",
                        (identity.project_id, name, description, now, now),
                    )
                    _record_event(
                        conn,
                        identity.project_id,
                        "project.created",
                        {
                            "name": name,
                            "app_version": __version__,
                            "project_format_version": PROJECT_FORMAT_VERSION,
                            "database_schema_version": self.latest_schema_version,
                        },
                        now,
                    )
            finally:
                conn.close()
            self.write_identity_files(staging, identity)
            if root.exists():
                raise ProjectAlreadyExistsError(f"{root} was created by another process")
            os.rename(staging, root)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)  # only the staging folder created above
            raise
        return identity

    # -------------------------------------------------------------- identity files
    def write_identity_files(self, root: Path, identity: ProjectIdentity) -> None:
        project = {
            "format": FORMAT_MARKER,
            "project_id": identity.project_id,
            "name": identity.name,
            "description": identity.description,
            "project_format_version": PROJECT_FORMAT_VERSION,
            "database_schema_version": self.latest_schema_version,
            "created_at": identity.created_at,
            "updated_at": identity.updated_at,
            "written_by_app_version": __version__,
        }
        write_json_atomic(root / PROJECT_FILE, project)
        self.rebuild_manifest(root, identity.project_id)

    def rebuild_manifest(self, root: Path, project_id: str | None = None) -> None:
        """Regenerate manifest.json: identity file, database and every registered file."""
        if project_id is None:
            project_id = read_json_object(root / PROJECT_FILE)["project_id"]
        conn = connect(root / DATABASE_FILE, read_only=True)
        try:
            registered = registered_files(conn)
        finally:
            conn.close()
        write_manifest(root, project_id, self.now(), registered)

    # ------------------------------------------------------------------ lock
    def lock(self, root: Path) -> ProjectLock:
        """Take the cross-process lock (ADR-016); raises ProjectLockedError if held."""
        return acquire_project_lock(Path(root), self.now)

    # ------------------------------------------------------------------ open
    def open(self, root: Path, lock: ProjectLockHandle | None = None) -> OpenProject:
        """Open read-write. Callers lock and run :meth:`inspect` first (the service does).

        The handle owns ``lock`` from here on and releases it when closed."""
        conn = connect(root / DATABASE_FILE)
        try:
            pending = check_history(applied_versions(conn), self._migrations)
            if pending:
                raise MigrationRequiredError(
                    "The project database needs an upgrade before it can be opened",
                    user_action="Upgrade the project (a backup is made first).",
                )
            return OpenProject(self, root, conn, lock)
        except BaseException:
            conn.close()
            raise

    # ------------------------------------------------------------------ migration
    def migrate(self, root: Path) -> list[int]:
        """Back up the database, apply pending migrations, record provenance."""
        database = root / DATABASE_FILE
        conn = connect(database)
        try:
            before = len(applied_versions(conn))
            pending = check_history(applied_versions(conn), self._migrations)
            if not pending:
                return []
            now = self.now()
            stamp = now.replace("-", "").replace(":", "")
            backup = root / BACKUPS_DIR / f"project-{stamp}-schema-v{before}.sqlite"
            backup_database(conn, backup)
            applied = apply_migrations(conn, self._migrations, now=self.now)
            identity = load_identity(conn)
            with transaction(conn):
                conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE project_id = ?",
                    (now, identity.project_id),
                )
                _record_event(
                    conn,
                    identity.project_id,
                    "project.migrated",
                    {
                        "from_schema_version": before,
                        "to_schema_version": applied[-1],
                        "backup": backup.relative_to(root).as_posix(),
                        "app_version": __version__,
                    },
                    now,
                )
            identity = load_identity(conn)
        finally:
            conn.close()
        self.write_identity_files(root, identity)
        return applied

    # ------------------------------------------------------------------ repair
    def recover_database(self, root: Path) -> Path:
        return recover_database(Path(root), self.now(), self._migrations)

    def file_problems(self, root: Path) -> list[FileProblem]:
        return file_problems(Path(root))

    def restore_files(
        self, root: Path, source: Path, cancel: Callable[[], bool] | None = None
    ) -> RestoreResult:
        return restore_files(Path(root), Path(source), self.now(), self._migrations, cancel)

    # ------------------------------------------------------------------ inspection
    def inspect(self, root: Path) -> IntegrityReport:
        """Read-only integrity inspection. Never creates or modifies files."""
        root = Path(root)
        report = IntegrityReport(root=str(root))
        if not root.is_dir():
            report.add(Severity.ERROR, "project_root_missing", f"Project folder not found: {root}")
            return report
        project_data = self._inspect_project_file(root, report)
        registered: list[RegisteredFile] = []
        identity = self._inspect_database(root, report, registered)
        self._inspect_registered_files(root, report, registered)
        if project_data is not None and identity is not None:
            if project_data["project_id"] != identity.project_id:
                report.add(
                    Severity.ERROR,
                    "project_id_mismatch",
                    "project.json and the database identify different projects",
                    PROJECT_FILE,
                )
            if (
                report.database_schema_version is not None
                and project_data["database_schema_version"] != report.database_schema_version
            ):
                report.add(
                    Severity.WARNING,
                    "schema_version_mismatch",
                    "project.json records a different database schema version than the "
                    "database; the database is authoritative and project.json is rewritten "
                    "on the next save",
                    PROJECT_FILE,
                )
        expected_id = identity.project_id if identity else report.project_id
        self._inspect_manifest(
            root, report, expected_id, registered if identity is not None else None
        )
        return report

    def _fixed_file(self, root: Path, name: str, report: IntegrityReport) -> Path | None:
        try:
            return resolve_inside(root, name)
        except PathContainmentError as exc:
            report.add(Severity.ERROR, "path_outside_project", exc.message, name)
            return None

    def _inspect_project_file(self, root: Path, report: IntegrityReport) -> dict[str, Any] | None:
        path = self._fixed_file(root, PROJECT_FILE, report)
        if path is None:
            return None
        if not path.is_file():
            report.add(
                Severity.ERROR, "project_file_missing", "project.json is missing", PROJECT_FILE
            )
            return None
        try:
            data = read_json_object(path)
        except (ValueError, UnicodeDecodeError) as exc:
            report.add(
                Severity.ERROR,
                "project_file_malformed",
                f"project.json is not valid: {exc}",
                PROJECT_FILE,
            )
            return None
        problems = []
        if data.get("format") != FORMAT_MARKER:
            problems.append("missing or wrong 'format' marker")
        problems += [f"'{k}' must be text" for k in _STR_FIELDS if type(data.get(k)) is not str]
        problems += [
            f"'{k}' must be an integer" for k in _INT_FIELDS if type(data.get(k)) is not int
        ]
        if (
            "description" in data
            and data["description"] is not None
            and type(data["description"]) is not str
        ):
            problems.append("'description' must be text or null")
        if type(data.get("project_id")) is str and not is_valid_id(data["project_id"]):
            problems.append("'project_id' is not a valid identifier")
        if problems:
            report.add(
                Severity.ERROR,
                "project_file_invalid",
                "project.json is invalid: " + "; ".join(problems),
                PROJECT_FILE,
            )
            return None
        report.project_id = data["project_id"]
        report.project_format_version = data["project_format_version"]
        if data["project_format_version"] > PROJECT_FORMAT_VERSION:
            report.add(
                Severity.ERROR,
                "project_format_too_new",
                f"Project format version {data['project_format_version']} is newer than this "
                f"application supports ({PROJECT_FORMAT_VERSION})",
                PROJECT_FILE,
            )
            return None
        if data["project_format_version"] < 1:
            report.add(
                Severity.ERROR,
                "project_file_invalid",
                "project_format_version must be at least 1",
                PROJECT_FILE,
            )
            return None
        return data

    def _inspect_database(
        self, root: Path, report: IntegrityReport, registered: list[RegisteredFile]
    ) -> ProjectIdentity | None:
        path = self._fixed_file(root, DATABASE_FILE, report)
        if path is None:
            return None
        if not path.is_file():
            report.add(
                Severity.ERROR, "database_missing", "project.sqlite is missing", DATABASE_FILE
            )
            return None
        if interrupted_write_files(path):
            report.add(
                Severity.ERROR,
                "database_needs_recovery",
                "The last change to the database was interrupted; it needs recovery before "
                "it can be checked",
                DATABASE_FILE,
            )
            return None
        try:
            conn = connect(path, read_only=True)
        except sqlite3.Error as exc:
            report.add(
                Severity.ERROR,
                "database_unreadable",
                f"Cannot open project.sqlite: {exc}",
                DATABASE_FILE,
            )
            return None
        try:
            for problem in integrity_problems(conn):
                code = (
                    "foreign_key_violation"
                    if problem.startswith("foreign key")
                    else "database_corrupt"
                )
                report.add(Severity.ERROR, code, problem, DATABASE_FILE)
            applied = applied_versions(conn)
            if not applied:
                report.add(
                    Severity.ERROR,
                    "database_uninitialised",
                    "project.sqlite has no recorded schema",
                    DATABASE_FILE,
                )
                return None
            report.database_schema_version = max(applied)
            try:
                pending = check_history(applied, self._migrations)
            except IncompatibleProjectError as exc:
                report.add(Severity.ERROR, "schema_too_new", exc.message, DATABASE_FILE)
                return None
            except MigrationError as exc:
                report.add(Severity.ERROR, "schema_history_invalid", exc.message, DATABASE_FILE)
                return None
            report.pending_migrations = [m.version for m in pending]
            rules, tables = schema_differences(conn, self._migrations)
            if rules:
                report.add(
                    Severity.ERROR,
                    "schema_altered",
                    "The rules that protect the project's records were altered outside "
                    f"PyR stateplot: {'; '.join(rules[:3])}",
                    DATABASE_FILE,
                )
                return None
            if tables:
                report.add(
                    Severity.WARNING,
                    "schema_differs",
                    f"The database was altered outside PyR stateplot: {'; '.join(tables[:3])}",
                    DATABASE_FILE,
                )
            count = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
            if count != 1:
                report.add(
                    Severity.ERROR,
                    "project_record_count",
                    f"The database contains {count} project records; exactly one is required",
                    DATABASE_FILE,
                )
                return None
            for operation in interrupted_operations(conn):
                report.add(
                    Severity.WARNING,
                    "import_interrupted",
                    f"An import of {operation.source_name!r} started at {operation.started_at} "
                    "did not finish; its partial files can be removed safely",
                )
            for _execution, analysis_id, revision in running_executions(conn):
                report.add(
                    Severity.WARNING,
                    "analysis_interrupted",
                    f"Analysis revision {revision} of {analysis_id} did not finish; it is "
                    "recorded as interrupted when the project is opened",
                )
            registered.extend(registered_files(conn))
            return load_identity(conn)
        except sqlite3.DatabaseError as exc:
            report.add(
                Severity.ERROR,
                "database_unreadable",
                f"project.sqlite is unreadable: {exc}",
                DATABASE_FILE,
            )
            return None
        finally:
            conn.close()

    def _inspect_registered_files(
        self, root: Path, report: IntegrityReport, registered: list[RegisteredFile]
    ) -> None:
        """Every file the database registers must exist and match its recorded checksum."""
        for item in registered:
            try:
                path = resolve_inside(root, item.relative_path)
            except PathContainmentError as exc:
                report.add(Severity.ERROR, "path_outside_project", exc.message, item.relative_path)
                continue
            if not path.is_file():
                report.add(
                    Severity.ERROR,
                    "data_file_missing",
                    f"A file recorded in the database is missing: {item.relative_path}",
                    item.relative_path,
                )
            elif (
                item.size_bytes is not None and path.stat().st_size != item.size_bytes
            ) or sha256_file(path) != item.sha256:
                report.add(
                    Severity.ERROR,
                    "data_file_checksum_mismatch",
                    f"A file no longer matches the checksum recorded when it was stored: "
                    f"{item.relative_path}",
                    item.relative_path,
                )

    def _inspect_manifest(
        self,
        root: Path,
        report: IntegrityReport,
        project_id: str | None,
        registered: list[RegisteredFile] | None,
    ) -> None:
        """Check manifest.json. With a readable database (``registered`` not None) data
        files are verified against the database, and disagreement is a warning."""
        path = self._fixed_file(root, MANIFEST_FILE, report)
        if path is None:
            return
        if not path.is_file():
            report.add(
                Severity.ERROR, "manifest_missing", "manifest.json is missing", MANIFEST_FILE
            )
            return
        try:
            manifest = read_json_object(path)
        except (ValueError, UnicodeDecodeError) as exc:
            report.add(
                Severity.ERROR,
                "manifest_malformed",
                f"manifest.json is not valid: {exc}",
                MANIFEST_FILE,
            )
            return
        if manifest.get("manifest_version") != MANIFEST_VERSION:
            report.add(
                Severity.ERROR,
                "manifest_unsupported",
                f"Unsupported manifest_version {manifest.get('manifest_version')!r}",
                MANIFEST_FILE,
            )
            return
        if project_id is not None and manifest.get("project_id") != project_id:
            report.add(
                Severity.ERROR,
                "manifest_project_mismatch",
                "manifest.json belongs to a different project",
                MANIFEST_FILE,
            )
        files = manifest.get("files")
        if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
            report.add(
                Severity.ERROR,
                "manifest_malformed",
                "manifest.json 'files' must be a list",
                MANIFEST_FILE,
            )
            return
        recorded = {item.relative_path: item for item in registered or []}
        stale: list[str] = []
        for entry in files:
            relative = entry.get("path")
            if registered is not None and relative not in FIXED_FILES:
                item = recorded.pop(relative, None) if isinstance(relative, str) else None
                if item is not None:
                    if entry.get("sha256") != item.sha256:
                        stale.append(relative)
                    continue  # verified against the database checksum above
                stale.append(str(relative))  # not registered: still checked on disk below
            try:
                target = resolve_inside(root, relative)
            except PathContainmentError as exc:
                report.add(Severity.ERROR, "path_outside_project", exc.message, str(relative))
                continue
            if not target.is_file():
                report.add(
                    Severity.ERROR,
                    "managed_file_missing",
                    f"Managed file is missing: {relative}",
                    relative,
                )
                continue
            expected = entry.get("sha256")
            if expected is not None and sha256_file(target) != expected:
                report.add(
                    Severity.ERROR,
                    "checksum_mismatch",
                    f"Checksum does not match the manifest: {relative}",
                    relative,
                )
        stale.extend(recorded)
        if stale:
            report.add(
                Severity.WARNING,
                "manifest_out_of_date",
                "manifest.json does not match the files recorded in the database "
                f"({', '.join(sorted(stale)[:3])}); the database is authoritative and the "
                "manifest is rewritten on the next save",
                MANIFEST_FILE,
            )
