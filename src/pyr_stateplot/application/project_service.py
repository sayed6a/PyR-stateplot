"""Project use cases: create, inspect, open, save, close, migrate, rebuild manifest.

Opening always runs the read-only integrity inspection first. A project is
opened for writing only when there are no errors, its versions are supported
and no migration is pending; migrations run only through
:meth:`ProjectService.migrate_project`, never implicitly on open.

Single writer (PRD v1.1 §11.3, ADR-016): within one service a project can be open
only once, recognised by the folder's file identity, so differently cased paths,
symbolic links and ``..`` all name the same project. Across services and processes
the store's lock refuses a second writer. Every operation that writes (open,
upgrade, manifest rebuild, recovery, restore) holds that lock.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import TracebackType

from pyr_stateplot.application.ports import CancelCheck, OpenProjectHandle, ProjectStore
from pyr_stateplot.domain.errors import (
    IncompatibleProjectError,
    MigrationRequiredError,
    ProjectAlreadyOpenError,
    ProjectIntegrityError,
    ProjectNotFoundError,
)
from pyr_stateplot.domain.project import IntegrityReport, ProjectIdentity, RestoreResult

INCOMPATIBLE_CODES = frozenset({"project_format_too_new", "schema_too_new"})
MANIFEST_CODES = frozenset(
    {"manifest_missing", "manifest_malformed", "manifest_unsupported", "manifest_project_mismatch"}
)


FolderKey = tuple[int, int] | str


def folder_key(root: Path) -> FolderKey:
    """Identify a folder independently of how its path is spelled.

    The device and file number are the same for every spelling (letter case, links,
    ``..``). A filesystem without file numbers falls back to the normalised path.
    """
    resolved = Path(root).resolve()
    try:
        info = os.stat(resolved)
    except OSError:
        return os.path.normcase(str(resolved))
    if info.st_ino == 0:  # some Windows filesystems
        return os.path.normcase(str(resolved))
    return (info.st_dev, info.st_ino)


class ProjectSession:
    """An open project. Close it (or use it as a context manager) to release it."""

    def __init__(
        self, service: ProjectService, key: FolderKey, root: Path, handle: OpenProjectHandle
    ) -> None:
        self._service = service
        self._key = key
        self._root = root
        self._handle = handle
        self.closed = False

    @property
    def root(self) -> Path:
        return self._root

    @property
    def identity(self) -> ProjectIdentity:
        return self._handle.identity

    @property
    def handle(self) -> OpenProjectHandle:
        return self._handle

    def save(self) -> ProjectIdentity:
        return self._handle.save()

    def close(self) -> None:
        """Release the project. Does not save: database writes are already committed in
        their own transactions, and saving would change the recorded modification time."""
        if self.closed:
            return
        try:
            self._handle.close()
        finally:
            self.closed = True
            self._service._release(self._key)

    def __enter__(self) -> ProjectSession:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class ProjectService:
    def __init__(self, store: ProjectStore) -> None:
        self._store = store
        self._open: dict[FolderKey, ProjectSession] = {}

    def create_project(
        self, root: Path, name: str, description: str | None = None
    ) -> ProjectIdentity:
        return self._store.create(Path(root), name, description)

    def inspect_project(self, root: Path) -> IntegrityReport:
        return self._store.inspect(Path(root))

    def open_project(self, root: Path) -> ProjectSession:
        root = Path(root)
        if not root.is_dir():
            raise ProjectNotFoundError(
                f"Project folder not found: {root}",
                user_action="Check the location or choose another project.",
            )
        key = folder_key(root)
        if key in self._open:
            raise ProjectAlreadyOpenError(
                f"Project is already open: {root}",
                user_action="It is open in this window; use it there.",
            )
        # Lock before inspecting, so no other copy writes while the project is checked.
        lock = self._store.lock(root)
        try:
            report = self._store.inspect(root)
            self._raise_for_report(report, allowed=frozenset())
            if report.pending_migrations:
                raise MigrationRequiredError(
                    "The project database is from an older version and must be upgraded "
                    f"(pending migrations: {report.pending_migrations})",
                    user_action="Upgrade the project; a backup is made before any change.",
                    details={"pending_migrations": report.pending_migrations},
                )
            handle = self._store.open(root, lock)
        except BaseException:
            lock.release()
            raise
        session = ProjectSession(self, key, root.resolve(), handle)
        self._open[key] = session
        return session

    def migrate_project(self, root: Path) -> list[int]:
        root = Path(root)
        if self.is_open(root):
            raise ProjectAlreadyOpenError("Close the project before upgrading it")
        lock = self._store.lock(root)
        try:
            report = self._store.inspect(root)
            self._raise_for_report(report, allowed=frozenset({"schema_version_mismatch"}))
            return self._store.migrate(root)
        finally:
            lock.release()

    def rebuild_manifest(self, root: Path) -> None:
        """Repair a missing or broken manifest when everything else is consistent."""
        root = Path(root)
        self._require_closed(root)
        lock = self._store.lock(root)
        try:
            report = self._store.inspect(root)
            self._raise_for_report(report, allowed=MANIFEST_CODES)
            self._store.rebuild_manifest(root, report.project_id)
        finally:
            lock.release()

    # ------------------------------------------------------------------- repair
    def _require_closed(self, root: Path) -> None:
        if self.is_open(root):
            raise ProjectAlreadyOpenError(
                "The project is open", user_action="Close the project before repairing it."
            )

    def recover_database(self, root: Path) -> Path:
        """Finish an interrupted database write. Returns the folder with untouched copies."""
        self._require_closed(root)
        lock = self._store.lock(Path(root))
        try:
            return self._store.recover_database(Path(root))
        finally:
            lock.release()

    def restore_files(
        self, root: Path, source: Path, cancel: CancelCheck | None = None
    ) -> RestoreResult:
        """Put back missing or changed files from ``source`` (a file or folder).

        A file is used only when its checksum is the recorded one.
        """
        self._require_closed(root)
        lock = self._store.lock(Path(root))
        try:
            return self._store.restore_files(Path(root), Path(source), cancel)
        finally:
            lock.release()

    def is_open(self, root: Path) -> bool:
        """Open in this service (another copy of the app is told apart by the lock)."""
        return Path(root).is_dir() and folder_key(Path(root)) in self._open

    def _release(self, key: FolderKey) -> None:
        self._open.pop(key, None)

    @staticmethod
    def _raise_for_report(report: IntegrityReport, *, allowed: frozenset[str]) -> None:
        if report.has_code("project_root_missing"):
            raise ProjectNotFoundError(f"Project folder not found: {report.root}")
        incompatible = [i for i in report.errors() if i.code in INCOMPATIBLE_CODES]
        if incompatible:
            raise IncompatibleProjectError(
                incompatible[0].message,
                user_action="Open the project with a newer version of PyR stateplot.",
                details={"codes": [i.code for i in incompatible]},
            )
        blocking = [i for i in report.errors() if i.code not in allowed]
        if blocking:
            raise ProjectIntegrityError(
                report,
                user_action="Review the listed problems; restore damaged files from a backup "
                "or rebuild the manifest if only the manifest is affected.",
                details={"codes": [i.code for i in blocking]},
            )
