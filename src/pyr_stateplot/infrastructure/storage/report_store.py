"""Reports and their exported files of one project folder (M8, ADR-027).

A report is a description in the database; its text blocks are the author's own words and its
other blocks are links. Exported files can be made again, so a missing one never stops a
project from opening; each is recorded with its checksum.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pyr_stateplot import __version__
from pyr_stateplot.domain.errors import DuplicateReportNameError, ReportError
from pyr_stateplot.domain.report import ReportExport, ReportInfo, ReportSpec
from pyr_stateplot.infrastructure.database import dataset_repository as datasets
from pyr_stateplot.infrastructure.database import report_repository as repo
from pyr_stateplot.infrastructure.database.connection import connect, stored_records, transaction
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.file_store import safe_file_name
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE
from pyr_stateplot.infrastructure.storage.paths import resolve_inside, to_relative
from pyr_stateplot.shared.clock import utc_now_iso
from pyr_stateplot.shared.ids import new_id

EXPORT_DIR = "reports/exports"


class FileSystemReportStore:
    def __init__(self, root: Path, *, now: Callable[[], str] = utc_now_iso) -> None:
        self.root = Path(root)
        self.now = now

    def _read(self, query: Callable[[sqlite3.Connection], Any]) -> Any:
        conn = connect(self.root / DATABASE_FILE, read_only=True)
        try:
            with stored_records("a report"):
                return query(conn)
        finally:
            conn.close()

    def save_report(self, name: str, spec: ReportSpec, report_id: str | None) -> ReportInfo:
        name = name.strip()
        if not name:
            raise ReportError("The name is empty", user_action="Enter a name.")
        conn = connect(self.root / DATABASE_FILE)
        try:
            project, now = datasets.project_id(conn), self.now()
            with transaction(conn):
                owner = repo.name_owner(conn, name)
                if owner is not None and owner != report_id:
                    raise DuplicateReportNameError(
                        f"The name {name!r} is already used", user_action="Choose another name."
                    )
                event = "report.updated" if report_id else "report.created"
                if report_id is None:
                    report_id = new_id()
                    repo.insert_report(conn, report_id, project, name, spec, now)
                else:
                    repo.update_report(conn, report_id, name, spec, now)
                datasets.record_event(
                    conn,
                    project,
                    event,
                    "report",
                    report_id,
                    {"name": name, "specification": spec.to_dict(), "app_version": __version__},
                    now,
                )
            return repo.load_report(conn, report_id)
        finally:
            conn.close()

    def get_report(self, report_id: str) -> ReportInfo:
        return self._read(lambda conn: repo.load_report(conn, report_id))

    def list_reports(self) -> list[ReportInfo]:
        return self._read(repo.list_reports)

    # ----------------------------------------------------------------- exports
    def export_path(self, name: str) -> Path:
        """A PDF path in the project's export folder that no file uses yet."""
        stamp = self.now().replace("-", "").replace(":", "").split(".")[0]
        stem = safe_file_name(f"{name}.x", "report").removesuffix(".x").replace(" ", "_")
        number = 1
        while True:
            extra = "" if number == 1 else f"-{number}"
            base = resolve_inside(self.root, f"{EXPORT_DIR}/{stem}_{stamp}{extra}")
            taken = [base.with_name(base.name + suffix) for suffix in (".pdf", ".json")]
            if not any(path.exists() for path in taken):
                base.parent.mkdir(parents=True, exist_ok=True)
                return taken[0]
            number += 1

    def record_export(self, record: ReportExport) -> None:
        conn = connect(self.root / DATABASE_FILE)
        try:
            project = datasets.project_id(conn)
            with transaction(conn):
                repo.insert_export(conn, project, record)
                datasets.record_event(
                    conn,
                    project,
                    "report.exported",
                    "report",
                    record.report_id,
                    {
                        "export_id": record.export_id,
                        "format": "pdf",
                        "path": record.relative_path,
                        "sha256": record.sha256,
                        "source_revision": record.source_revision,
                        "pages": record.page_count,
                    },
                    record.created_at,
                )
        finally:
            conn.close()

    def list_exports(self) -> list[ReportExport]:
        return self._read(repo.list_exports)

    def relative(self, path: Path) -> str:
        return to_relative(self.root, path)

    def file_facts(self, path: Path) -> tuple[str, int]:
        return sha256_file(path), path.stat().st_size

    def timestamp(self) -> str:
        return self.now()
