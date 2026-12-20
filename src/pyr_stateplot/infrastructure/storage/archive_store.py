"""Portable project archives (P6, ADR-013).

Export: a consistent copy of the database is taken with SQLite's backup function, and the
files that copy registers are archived; anything else in the folder stays behind. The ZIP
file gets its final name only after it has been read back and every checksum agrees.

Import: an archive is untrusted. Its entry names, sizes and list of contents are checked
before anything is written; files go to a hidden staging folder, and that folder becomes
the project only after a full integrity check. An existing folder is never touched.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, BinaryIO

from pyr_stateplot import APP_DISPLAY_NAME, __version__
from pyr_stateplot.domain.archive import (
    ARCHIVE_VERSION,
    ENVIRONMENT_PREFIX,
    MANIFEST_NAME,
    MAX_ENTRIES,
    MAX_MANIFEST_BYTES,
    PROJECT_PREFIX,
    README_NAME,
    ArchiveExport,
    ArchiveFile,
    ArchiveManifest,
    ArchiveOptions,
    name_problems,
)
from pyr_stateplot.domain.errors import (
    ArchiveCancelledError,
    ArchiveError,
    IncompatibleProjectError,
    InvalidArchiveError,
    ProjectAlreadyExistsError,
    ProjectIntegrityError,
    ProjectNotFoundError,
)
from pyr_stateplot.domain.project import ProjectIdentity
from pyr_stateplot.infrastructure.database import dataset_repository as datasets
from pyr_stateplot.infrastructure.database.backup import backup_database, interrupted_write_files
from pyr_stateplot.infrastructure.database.connection import (
    connect,
    integrity_problems,
    transaction,
)
from pyr_stateplot.infrastructure.database.dataset_repository import registered_files
from pyr_stateplot.infrastructure.database.migrator import applied_versions
from pyr_stateplot.infrastructure.database.schema_check import schema_differences
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.manifest import (
    DATABASE_FILE,
    MANIFEST_FILE,
    PROJECT_FILE,
)
from pyr_stateplot.infrastructure.storage.paths import resolve_inside
from pyr_stateplot.infrastructure.storage.project_lock import LOCK_FILE
from pyr_stateplot.infrastructure.storage.project_store import (
    BACKUPS_DIR,
    FileSystemProjectStore,
    load_identity,
)
from pyr_stateplot.shared.ids import new_id

Progress = Callable[[str, float | None], None]
Cancel = Callable[[], bool]

_CHUNK = 1024 * 1024
_HOME = re.compile(r'(?:/Users/|/home/|[A-Za-z]:(?:\\|/)+Users(?:\\|/)+)[^/\\":]+')
_TEXT_SUFFIXES = {".json", ".log", ".txt", ".csv"}
_SCANNED_ROLES = {"analysis_artifact", "export_description"}
_FIXED = frozenset({PROJECT_FILE, DATABASE_FILE, MANIFEST_FILE})
# Columns that can mention folders on this computer (hide_local_folders).
_LOCAL_TEXT = (
    ("analysis_executions", "runtime_json"),
    ("analysis_executions", "error_json"),
    ("import_operations", "error_json"),
)

README = """{project}
Project archive made by {app} {version} on {created}

To open it in {app}: File > Import Archive...

To open it by hand: unzip it, then use File > Open Project on the folder named
"project". Importing is safer, because it checks every file first.

archive.json lists every file with its size and SHA-256 checksum.
The folder "environment" records the software versions that were used. Analyses need
R with the packages listed there; opening the project and its stored results does not.
"""


@dataclass(frozen=True)
class _Entry:
    path: str  # inside the archive
    role: str
    source: Path
    size: int
    sha256: str


class _Reporter:
    """Progress by bytes, and cancellation between chunks."""

    def __init__(self, progress: Progress | None, cancel: Cancel | None, total: int) -> None:
        self._progress = progress
        self._cancel = cancel
        self._total = max(1, total)
        self._done = 0

    def advance(self, label: str, count: int) -> None:
        if self._cancel is not None and self._cancel():
            raise ArchiveCancelledError("Stopped before it finished")
        self._done += count
        if self._progress is not None:
            self._progress(label, min(1.0, self._done / self._total))


@contextmanager
def _disk_errors(what: str) -> Iterator[None]:
    try:
        yield
    except sqlite3.Error as exc:
        raise ArchiveError(f"{what}: {exc}", user_action="Try again.") from exc
    except OSError as exc:
        full = exc.errno in (errno.ENOSPC, errno.EDQUOT)
        raise ArchiveError(
            f"{what}: {'the disk is full' if full else exc.strerror or exc}",
            user_action="Check free disk space and folder permissions, then try again.",
        ) from exc


def snapshot_database(root: Path, target: Path) -> None:
    """A consistent copy of the live database as a single file.

    SQLite's backup function includes committed changes that are still in a write-ahead
    log; copying the main file alone would lose them.
    """
    source = connect(root / DATABASE_FILE, read_only=True)
    try:
        backup_database(source, target)
    finally:
        source.close()


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return row.fetchone() is not None


def _hide_local_folders(conn: sqlite3.Connection) -> None:
    """Remove folder names of this computer from a *copy* of the database.

    Where each original file came from is cleared, and home folders become ``~``. The
    records are protected by triggers, which are put back unchanged afterwards.
    """
    with transaction(conn):
        triggers = conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'trigger'"
        ).fetchall()
        for name, _sql in triggers:
            conn.execute(f'DROP TRIGGER "{name}"')
        conn.execute("UPDATE raw_files SET source_path = NULL")
        for table, column in _LOCAL_TEXT:
            if not _table_exists(conn, table):
                continue
            rows = conn.execute(
                f"SELECT rowid, {column} FROM {table} WHERE {column} IS NOT NULL"
            ).fetchall()
            for rowid, text in rows:
                cleaned = _HOME.sub("~", text)
                if cleaned != text:
                    conn.execute(
                        f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (cleaned, rowid)
                    )
        for _name, sql in triggers:
            conn.execute(sql)
    conn.execute("VACUUM")  # deleted text would otherwise stay readable in unused pages


def _export_files(conn: sqlite3.Connection) -> dict[str, str | None]:
    """Recorded exports and the description file beside each, with checksums if recorded."""
    found: dict[str, str | None] = {}
    for table in ("graphic_exports", "report_exports"):
        if not _table_exists(conn, table):
            continue
        for path, sha256 in conn.execute(f"SELECT relative_path, sha256 FROM {table}"):
            found[path] = sha256
            found.setdefault(path.rsplit(".", 1)[0] + ".json", None)
    return found


def _r_versions(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    if not _table_exists(conn, "analysis_executions"):
        return []
    seen = []
    for (text,) in conn.execute("SELECT DISTINCT runtime_json FROM analysis_executions"):
        runtime = json.loads(text)
        item = {k: runtime[k] for k in ("engine", "version", "packages") if k in runtime}
        if item and item not in seen:
            seen.append(item)
    return seen


def _plain_file(root: Path, relative: str) -> Path:
    """The file at ``relative``, which must be a real file reached without any link."""
    path = resolve_inside(root, relative)
    step = root
    for part in relative.split("/"):
        step = step / part
        if step.is_symlink():
            raise ArchiveError(
                f"{relative} is reached through a symbolic link, which is never archived",
                code="symbolic_link",
                user_action="Replace the link with the file itself.",
            )
    return path


class FileSystemArchiveStore:
    def __init__(
        self,
        projects: FileSystemProjectStore | None = None,
        environment_files: Sequence[Path] = (),
    ) -> None:
        self._projects = projects or FileSystemProjectStore()
        self._environment_files = tuple(environment_files)

    # ------------------------------------------------------------------ export
    def export(
        self,
        root: Path,
        destination: Path,
        options: ArchiveOptions,
        *,
        overwrite: bool = False,
        progress: Progress | None = None,
        cancel: Cancel | None = None,
    ) -> ArchiveExport:
        root, destination = Path(root).resolve(), self._destination(Path(root), destination)
        self._refuse_existing(destination, overwrite)
        report = self._projects.inspect(root)
        if not report.ok:
            raise ProjectIntegrityError(
                report, user_action="Repair the project first (File › Check Project)."
            )
        now = self._projects.now()
        partial = destination.with_name(f".{destination.name}.partial-{new_id()}")
        with (
            _disk_errors("The archive could not be written"),
            tempfile.TemporaryDirectory(prefix="pyr-stateplot-") as folder,
        ):
            staged = Path(folder)
            snapshot_database(root, staged / DATABASE_FILE)
            entries, identity, schema, notes = self._plan(root, staged, options, now)
            manifest = ArchiveManifest(
                project_id=identity.project_id,
                project_name=identity.name,
                created_at=now,
                app_version=__version__,
                database_schema_version=schema,
                options=options,
                files=tuple(ArchiveFile(e.path, e.role, e.size, e.sha256) for e in entries),
                notes=tuple(notes),
            )
            report_ = _Reporter(progress, cancel, 2 * manifest.total_bytes)
            try:
                self._write(partial, manifest, entries, report_)
                self._check_written(partial, manifest, report_)
                self._refuse_existing(destination, overwrite)  # it may have appeared since
                sha256, size = sha256_file(partial), partial.stat().st_size
                os.replace(partial, destination)
            finally:
                partial.unlink(missing_ok=True)
        self._record_export(root, destination, sha256, manifest, now)
        return ArchiveExport(
            str(destination), sha256, size, manifest, self._left_out(root, manifest)
        )

    @staticmethod
    def _destination(root: Path, destination: Path) -> Path:
        destination = Path(destination)
        if not destination.is_absolute():
            raise ArchiveError("Choose the folder for the archive")
        if destination.suffix.lower() != ".zip":
            destination = destination.with_name(destination.name + ".zip")
        if not destination.parent.is_dir():
            raise ArchiveError(f"The folder does not exist: {destination.parent}")
        if destination.parent.resolve().is_relative_to(Path(root).resolve()):
            raise ArchiveError(
                "An archive cannot be kept inside the project it was made from",
                user_action="Choose another folder.",
            )
        return destination

    @staticmethod
    def _refuse_existing(destination: Path, overwrite: bool) -> None:
        if destination.is_dir() or (destination.exists() and not overwrite):
            raise ArchiveError(
                f"{destination.name} already exists",
                code="archive_exists",
                user_action="Choose another name, or replace it knowingly.",
            )

    def _plan(
        self, root: Path, staged: Path, options: ArchiveOptions, now: str
    ) -> tuple[list[_Entry], ProjectIdentity, int, list[str]]:
        """Everything the archive will hold, decided from the database copy."""
        notes: list[str] = []
        conn = connect(staged / DATABASE_FILE)
        try:
            if options.hide_local_folders:
                _hide_local_folders(conn)
            problems = integrity_problems(conn)
            if problems:
                raise ArchiveError(f"The copy of the database is damaged: {problems[0]}")
            identity = load_identity(conn)
            schema = max(applied_versions(conn))
            registered = registered_files(conn)
            exports = _export_files(conn) if options.include_exports else {}
            runtimes = _r_versions(conn)
        finally:
            conn.close()
        self._projects.write_identity_files(staged, identity)

        entries = [
            self._entry(PROJECT_PREFIX + name, role, staged / name)
            for name, role in (
                (PROJECT_FILE, "project_identity"),
                (DATABASE_FILE, "project_database"),
                (MANIFEST_FILE, "project_manifest"),
            )
        ]
        for item in registered:
            path = _plain_file(root, item.relative_path)
            size = path.stat().st_size if item.size_bytes is None else item.size_bytes
            entries.append(
                _Entry(PROJECT_PREFIX + item.relative_path, item.role, path, size, item.sha256)
            )
        for relative, sha256 in sorted(exports.items()):
            role = "export_description" if sha256 is None else "export"
            path = _plain_file(root, relative)
            if not path.is_file():
                notes.append(f"An exported file is no longer in the project: {relative}")
                continue
            entry = self._entry(PROJECT_PREFIX + relative, role, path)
            if sha256 is not None and entry.sha256 != sha256:
                notes.append(f"An exported file was changed after its export: {relative}")
            entries.append(entry)

        environment = {
            "app_version": __version__,
            "archive_version": ARCHIVE_VERSION,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "python_packages": dict(
                sorted((d.metadata["Name"], d.version) for d in metadata.distributions())
            ),
            "r_used_by_analyses": runtimes,
        }
        described = staged / "environment.json"
        described.write_text(
            json.dumps(environment, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        readme = staged / README_NAME
        readme.write_text(
            README.format(
                project=identity.name, app=APP_DISPLAY_NAME, version=__version__, created=now[:10]
            ),
            encoding="utf-8",
        )
        entries.append(self._entry(README_NAME, "instructions", readme))
        entries.append(self._entry(ENVIRONMENT_PREFIX + described.name, "environment", described))
        for path in self._environment_files:
            if path.is_file():
                entries.append(self._entry(ENVIRONMENT_PREFIX + path.name, "environment", path))

        if options.hide_local_folders:
            for entry in entries:
                if entry.role in _SCANNED_ROLES and entry.source.suffix in _TEXT_SUFFIXES:
                    if _HOME.search(entry.source.read_text(encoding="utf-8", errors="replace")):
                        notes.append(
                            "A file mentions a folder on the computer it was made on and was "
                            "left unchanged because its checksum is recorded: "
                            + entry.path.removeprefix(PROJECT_PREFIX)
                        )
        problems = name_problems(e.path for e in entries)
        if problems:
            raise ArchiveError("A file cannot be archived: " + "; ".join(problems[:3]))
        if len(entries) >= MAX_ENTRIES:
            raise ArchiveError(f"The project has more than {MAX_ENTRIES} files")
        return entries, identity, schema, notes

    @staticmethod
    def _entry(name: str, role: str, source: Path) -> _Entry:
        return _Entry(name, role, source, source.stat().st_size, sha256_file(source))

    def _write(
        self,
        partial: Path,
        manifest: ArchiveManifest,
        entries: Sequence[_Entry],
        report: _Reporter,
    ) -> None:
        created = manifest.created_at
        moment = (
            *(int(created[a:b]) for a, b in ((0, 4), (5, 7), (8, 10))),
            *(int(created[a:b]) for a, b in ((11, 13), (14, 16), (17, 19))),
        )

        def info(name: str) -> zipfile.ZipInfo:
            item = zipfile.ZipInfo(name, date_time=moment)  # type: ignore[arg-type]
            item.compress_type = zipfile.ZIP_DEFLATED
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            return item

        text = json.dumps(manifest.to_dict(), indent=2, ensure_ascii=False) + "\n"
        with partial.open("xb") as raw:
            with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(info(MANIFEST_NAME), text)
                for entry in entries:
                    digest, size = hashlib.sha256(), 0
                    with (
                        entry.source.open("rb") as source,
                        archive.open(info(entry.path), "w", force_zip64=True) as target,
                    ):
                        while chunk := source.read(_CHUNK):
                            digest.update(chunk)
                            size += len(chunk)
                            target.write(chunk)
                            report.advance("Writing the archive", len(chunk))
                    if digest.hexdigest() != entry.sha256 or size != entry.size:
                        raise ArchiveError(
                            f"A file changed while it was being archived: {entry.source.name}",
                            user_action="Try again.",
                        )
            raw.flush()
            os.fsync(raw.fileno())

    def _check_written(self, partial: Path, manifest: ArchiveManifest, report: _Reporter) -> None:
        """Read the finished file back exactly as an import would."""
        with _opened(partial) as (archive, found):
            if found != manifest:
                raise ArchiveError("The archive does not match what was written")
            for file in found.files:
                _copy_entry(archive, file, None, report, "Checking the archive")

    def _record_export(
        self, root: Path, destination: Path, sha256: str, manifest: ArchiveManifest, now: str
    ) -> None:
        conn = connect(root / DATABASE_FILE)
        try:
            with transaction(conn):
                datasets.record_event(
                    conn, manifest.project_id, "project.exported", "project", manifest.project_id,
                    {
                        "archive": destination.name,
                        "sha256": sha256,
                        "files": len(manifest.files),
                        "options": manifest.options.to_dict(),
                        "app_version": __version__,
                    },
                    now,
                )  # fmt: skip
        finally:
            conn.close()

    @staticmethod
    def _left_out(root: Path, manifest: ArchiveManifest) -> tuple[str, ...]:
        """Other files in the project folder (links are not followed).

        The lock file of the copy doing the export is the application's own and is
        neither archived nor listed (ADR-016)."""
        known = {f.path.removeprefix(PROJECT_PREFIX) for f in manifest.project_files}
        extra = []
        for folder, _folders, names in os.walk(root, followlinks=False):
            for name in names:
                relative = (Path(folder) / name).relative_to(root).as_posix()
                if relative == LOCK_FILE:
                    continue
                if relative not in known and not relative.startswith(BACKUPS_DIR + "/"):
                    extra.append(relative)
        return tuple(sorted(extra))

    # ------------------------------------------------------------------ import
    def inspect(self, archive: Path) -> ArchiveManifest:
        """What an archive says it holds. Its file list and names are checked; the contents
        are checked by :meth:`import_archive`."""
        with _disk_errors("The archive could not be read"), _opened(Path(archive)) as opened:
            return opened[1]

    def import_archive(
        self,
        archive: Path,
        destination: Path,
        *,
        progress: Progress | None = None,
        cancel: Cancel | None = None,
    ) -> ProjectIdentity:
        archive, destination = Path(archive), Path(destination)
        if not destination.is_absolute() or not destination.parent.is_dir():
            raise ProjectNotFoundError(f"The folder does not exist: {destination.parent}")
        self._refuse_folder(destination)
        staging = destination.parent / f".{destination.name}.importing-{new_id()}"
        with _disk_errors("The archive could not be imported"):
            with _opened(archive) as (opened, manifest):
                free = shutil.disk_usage(destination.parent).free
                if manifest.total_bytes > free:
                    raise ArchiveError(
                        f"The project needs {manifest.total_bytes / 1e6:,.0f} MB but only "
                        f"{free / 1e6:,.0f} MB are free",
                        user_action="Free some disk space or choose another disk.",
                    )
                report = _Reporter(progress, cancel, manifest.total_bytes)
                staging.mkdir()
                try:
                    for file in manifest.files:
                        target = None  # checked, but only the project is kept
                        if file.path.startswith(PROJECT_PREFIX):
                            relative = file.path.removeprefix(PROJECT_PREFIX)
                            target = resolve_inside(staging, relative)
                            target.parent.mkdir(parents=True, exist_ok=True)
                        _copy_entry(opened, file, target, report, "Unpacking and checking")
                    identity = self._accept(staging, manifest, archive)
                    self._refuse_folder(destination)
                    os.rename(staging, destination)
                except BaseException:
                    shutil.rmtree(staging, ignore_errors=True)  # only the folder made above
                    raise
        return identity

    @staticmethod
    def _refuse_folder(destination: Path) -> None:
        if destination.exists() or destination.is_symlink():
            raise ProjectAlreadyExistsError(
                f"A file or folder already exists at {destination}",
                user_action="Choose another name. An existing project is never replaced.",
            )

    def _accept(self, root: Path, manifest: ArchiveManifest, archive: Path) -> ProjectIdentity:
        """Check the unpacked project as a whole, then record where it came from."""
        self._check_schema(root)  # before anything is written to this database
        report = self._projects.inspect(root)
        if not report.ok:
            incompatible = {"project_format_too_new", "schema_too_new"}
            if incompatible & {i.code for i in report.errors()}:
                raise IncompatibleProjectError(
                    report.errors()[0].message,
                    user_action="Import it with a newer version of PyR stateplot.",
                )
            raise InvalidArchiveError(
                "The project in the archive is damaged: "
                + "; ".join(i.message for i in report.errors()[:3])
            )
        if report.project_id != manifest.project_id:
            raise InvalidArchiveError("The archive's description belongs to another project")
        sha256 = sha256_file(archive)
        conn = connect(root / DATABASE_FILE)
        try:
            known = {f.relative_path for f in registered_files(conn)}
            known |= _export_files(conn).keys() | _FIXED
            extra = [
                f.path for f in manifest.project_files
                if f.path.removeprefix(PROJECT_PREFIX) not in known
            ]  # fmt: skip
            if extra:
                raise InvalidArchiveError(
                    f"The archive holds a file that is not part of the project: {extra[0]}"
                )
            identity = load_identity(conn)
            with transaction(conn):
                datasets.record_event(
                    conn, identity.project_id, "project.imported", "project", identity.project_id,
                    {
                        "archive": archive.name,
                        "sha256": sha256,
                        "archived_at": manifest.created_at,
                        "app_version": __version__,
                    },
                    self._projects.now(),
                )  # fmt: skip
        finally:
            conn.close()
        return identity

    def _check_schema(self, root: Path) -> None:
        """The database must have exactly the tables and rules this application creates.

        A trigger or view added by someone else would run whenever the project is used, and
        a removed one would leave records unprotected.
        """
        path = resolve_inside(root, DATABASE_FILE)
        if not path.is_file():
            raise InvalidArchiveError("The archive holds no project database")
        if interrupted_write_files(path):  # before the database is opened
            raise InvalidArchiveError(
                "The project database was copied during an interrupted change"
            )
        try:
            conn = connect(path, read_only=True)
            try:
                rules, tables = schema_differences(conn, self._projects.migrations)
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise InvalidArchiveError(f"The project database is unreadable: {exc}") from exc
        if rules or tables:  # an unusable or newer history is reported by the integrity check
            raise InvalidArchiveError(
                "The project database was altered outside PyR stateplot",
                code="schema_altered",
            )


@contextmanager
def _opened(path: Path) -> Iterator[tuple[zipfile.ZipFile, ArchiveManifest]]:
    """Open an untrusted archive and check its list of contents."""
    if not path.is_file():
        raise ArchiveError(f"The archive was not found: {path}")
    with path.open("rb") as raw:
        try:
            archive = zipfile.ZipFile(raw)
        except (zipfile.BadZipFile, ValueError, NotImplementedError) as exc:
            raise InvalidArchiveError(
                "The file is not a complete ZIP archive",
                user_action="Copy or download it again.",
            ) from exc
        with archive:
            yield archive, _check_contents(archive)


def _check_contents(archive: zipfile.ZipFile) -> ArchiveManifest:
    infos = archive.infolist()
    if len(infos) > MAX_ENTRIES:
        raise InvalidArchiveError(f"The archive holds more than {MAX_ENTRIES} files")
    # orig_filename: zipfile shortens or rewrites some hostile names in ``filename``.
    problems = name_problems(i.orig_filename for i in infos)
    for info in infos:
        kind = stat.S_IFMT(info.external_attr >> 16)
        if kind not in (0, stat.S_IFREG):
            problems.append(f"{info.orig_filename!r}: it is a link or special file")
        elif info.flag_bits & 0x1:
            problems.append(f"{info.orig_filename!r}: it is encrypted")
        elif info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            problems.append(f"{info.orig_filename!r}: its compression is not supported")
    if problems:
        raise InvalidArchiveError(
            "The archive is not safe to open: " + "; ".join(problems[:3]),
            code="unsafe_archive",
            details={"problems": problems[:50]},
        )
    by_name = {i.orig_filename: i for i in infos}
    described = by_name.pop(MANIFEST_NAME, None)
    if described is None:
        raise InvalidArchiveError(
            "The file is not a PyR stateplot project archive",
            user_action="Choose a file made with File › Export Archive.",
        )
    if described.file_size > MAX_MANIFEST_BYTES:
        raise InvalidArchiveError("The archive's description is too large")
    try:
        with archive.open(described) as handle:
            manifest = ArchiveManifest.from_dict(json.loads(_read(handle, described.file_size)))
    except (ValueError, RecursionError, zipfile.BadZipFile, zlib.error, EOFError) as exc:
        raise InvalidArchiveError(f"The archive cannot be used: {exc}") from exc
    listed = {f.path: f for f in manifest.files}
    if len(listed) != len(manifest.files):
        raise InvalidArchiveError("The archive's description lists a file twice")
    missing, extra = listed.keys() - by_name.keys(), by_name.keys() - listed.keys()
    if missing or extra:
        raise InvalidArchiveError(
            f"A file is missing from the archive: {min(missing)}"
            if missing
            else f"The archive holds a file it does not list: {min(extra)}"
        )
    for name, file in listed.items():
        if by_name[name].file_size != file.size_bytes:
            raise InvalidArchiveError(f"A file has the wrong size in the archive: {name}")
        if not name.startswith((PROJECT_PREFIX, ENVIRONMENT_PREFIX)) and name != README_NAME:
            raise InvalidArchiveError(f"The archive holds an unknown file: {name}")
    return manifest


def _read(handle: Any, limit: int) -> bytes:
    data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("a file is larger than it says")
    return data


def _copy_entry(
    archive: zipfile.ZipFile,
    file: ArchiveFile,
    target: Path | None,
    report: _Reporter,
    label: str,
) -> None:
    """Read one entry, checking size and checksum, into ``target`` if one is given."""
    digest, size = hashlib.sha256(), 0
    output: BinaryIO | None = None
    try:
        output = target.open("xb") if target is not None else None
        with archive.open(file.path) as source:
            while chunk := source.read(_CHUNK):
                size += len(chunk)
                if size > file.size_bytes:
                    break
                digest.update(chunk)
                if output is not None:
                    output.write(chunk)
                report.advance(label, len(chunk))
        if output is not None:
            output.flush()
            os.fsync(output.fileno())
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as exc:
        raise InvalidArchiveError(
            f"The archive is damaged at {file.path}", user_action="Copy or download it again."
        ) from exc
    finally:
        if output is not None:
            output.close()
    if size != file.size_bytes or digest.hexdigest() != file.sha256:
        raise InvalidArchiveError(
            f"A file in the archive does not match its checksum: {file.path}",
            user_action="Copy or download the archive again.",
        )
