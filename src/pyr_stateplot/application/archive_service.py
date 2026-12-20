"""Archive use cases: export a project to a portable file, look into one, import it (P6)."""

from __future__ import annotations

from pathlib import Path

from pyr_stateplot.application.graphics_support import check_open
from pyr_stateplot.application.ports import ArchiveStore, CancelCheck, ProgressCallback
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.archive import ArchiveExport, ArchiveManifest, ArchiveOptions
from pyr_stateplot.domain.project import ProjectIdentity


class ArchiveService:
    def __init__(self, store: ArchiveStore) -> None:
        self._store = store

    def export(
        self,
        session: ProjectSession,
        destination: Path,
        options: ArchiveOptions | None = None,
        *,
        overwrite: bool = False,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> ArchiveExport:
        """Write a checked archive of the saved project. Unsaved edits are not included."""
        check_open(session)
        return self._store.export(
            session.root,
            Path(destination),
            options or ArchiveOptions(),
            overwrite=overwrite,
            progress=progress,
            cancel=cancel,
        )

    def inspect(self, archive: Path) -> ArchiveManifest:
        return self._store.inspect(Path(archive))

    def import_archive(
        self,
        archive: Path,
        destination: Path,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> ProjectIdentity:
        """Unpack into a new folder. Nothing that exists is ever replaced."""
        return self._store.import_archive(
            Path(archive), Path(destination), progress=progress, cancel=cancel
        )
