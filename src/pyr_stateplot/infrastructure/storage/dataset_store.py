"""Dataset import and access for one project folder (ADR-003, ADR-007).

Import sequence (PRD v1.1 section 15.1, ordered for recovery):

1. Record the operation in ``import_operations`` with every path it may create.
2. Copy the original into ``data/raw/<raw_file_id>/`` under a staged name,
   hashing it in the same pass; compare with the checksum taken at preview.
3. Read and convert the *preserved copy* (so the analytical data derive from
   exactly the stored bytes), write the Parquet file under a staged name,
   read it back and checksum it.
4. Rename both staged files into place.
5. One database transaction registers the raw file, dataset, version,
   columns and provenance event and marks the operation committed.
6. Rebuild the manifest.

Files are put in place before the database commit so the database never
refers to a file that does not exist. If the process stops between steps 1
and 5, the journal still says ``started``; :meth:`discard_interrupted_imports`
removes the listed files that the database does not register.

Each operation opens its own SQLite connection, so imports can run on a worker
thread while the project's main connection stays on the GUI thread.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import os
import platform
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import openpyxl
import pyarrow as pa

from pyr_stateplot import __version__
from pyr_stateplot.domain.dataset import (
    DEFAULT_PREVIEW_ROWS,
    ColumnInfo,
    DatasetVersionInfo,
    ImportIssue,
    ImportOptions,
    ImportPreview,
    ImportRequest,
    InterruptedImport,
    RawFileInfo,
    SourceFormat,
    validate_column_specs,
    validate_dataset_name,
)
from pyr_stateplot.domain.errors import (
    DatasetFileError,
    DatasetImportError,
    DuplicateDatasetNameError,
    ImportCancelledError,
    InvalidColumnSpecError,
    PathContainmentError,
    ProjectError,
)
from pyr_stateplot.domain.operations import Operation, RowCondition
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.quality import QualityReport
from pyr_stateplot.domain.transformation import (
    ColumnMetadata,
    MetadataRevision,
    Reproduction,
    TransformationInput,
    TransformationKind,
    TransformationRecord,
    validate_metadata_revision,
)
from pyr_stateplot.infrastructure.database import dataset_repository as repo
from pyr_stateplot.infrastructure.database.connection import connect, stored_records, transaction
from pyr_stateplot.infrastructure.importers.conversion import (
    convert_table,
    excluded_value_count,
    suggest_columns,
    suggest_names,
)
from pyr_stateplot.infrastructure.importers.csv_importer import read_delimited
from pyr_stateplot.infrastructure.importers.raw_table import CancelCheck, RawTable, check_cancel
from pyr_stateplot.infrastructure.importers.xlsx_importer import read_xlsx
from pyr_stateplot.infrastructure.quality import check_quality
from pyr_stateplot.infrastructure.storage import derived_versions
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.file_store import copy_with_checksum, safe_file_name
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE, write_manifest
from pyr_stateplot.infrastructure.storage.parquet_store import (
    ParquetTableReader,
    write_parquet_staged,
)
from pyr_stateplot.infrastructure.storage.paths import resolve_inside
from pyr_stateplot.infrastructure.transform import views
from pyr_stateplot.shared.clock import utc_now_iso
from pyr_stateplot.shared.ids import new_id

RAW_DIR = "data/raw"
IMPORTED_DIR = "data/imported"
DERIVED_DIR = derived_versions.DERIVED_DIR  # edits and transformations (ADR-018)
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ProgressCallback = Callable[[str, float | None], None]


def media_type(options: ImportOptions) -> str:
    if options.source_format == SourceFormat.XLSX:
        return XLSX_MEDIA_TYPE
    return {",": "text/csv", "\t": "text/tab-separated-values"}.get(options.delimiter, "text/plain")


def read_source(
    path: Path,
    options: ImportOptions,
    *,
    max_rows: int | None = None,
    cancel: CancelCheck | None = None,
) -> RawTable:
    if options.source_format == SourceFormat.XLSX:
        return read_xlsx(path, options, max_rows=max_rows, cancel=cancel)
    return read_delimited(path, options, max_rows=max_rows, cancel=cancel)


def engine_versions(options: ImportOptions) -> dict[str, str]:
    versions = {"pyarrow": pa.__version__}
    if options.source_format == SourceFormat.XLSX:
        versions["openpyxl"] = openpyxl.__version__
    return versions


def _source_error(code: str, message: str, action: str) -> DatasetImportError:
    return DatasetImportError(
        message, [ImportIssue(Severity.ERROR, code, message, action)], user_action=action
    )


def _stat_source(source: Path) -> os.stat_result:
    try:
        if not source.is_file():
            raise _source_error(
                "source_missing", f"Source file not found: {source}", "Choose an existing file."
            )
        return source.stat()
    except OSError as exc:
        raise _source_error(
            "source_unreadable", f"Cannot read {source}: {exc}", "Check the file permissions."
        ) from exc


class FileSystemDatasetStore:
    def __init__(self, root: Path, *, now: Callable[[], str] = utc_now_iso) -> None:
        self.root = Path(root)
        self.now = now

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        return connect(self.root / DATABASE_FILE, read_only=read_only)

    # ------------------------------------------------------------------ preview
    def preview(
        self, source: Path, options: ImportOptions, max_rows: int = DEFAULT_PREVIEW_ROWS
    ) -> ImportPreview:
        options = options.validated()
        source = Path(source)
        stat = _stat_source(source)
        sha = sha256_file(source)
        conn = self._connect(read_only=True)
        try:
            already = tuple(repo.dataset_names_for_checksum(conn, sha))
        finally:
            conn.close()
        common = dict(
            source_path=str(source),
            source_name=source.name,
            size_bytes=stat.st_size,
            sha256=sha,
            already_imported_as=already,
        )
        try:
            raw = read_source(source, options, max_rows=max_rows)
        except DatasetImportError as exc:
            return ImportPreview(
                options=options,
                sheet_names=(),
                source_names=(),
                rows=(),
                rows_truncated=False,
                suggestions=(),
                issues=tuple(exc.issues),
                **common,
            )
        if raw.resolved_sheet is not None:
            options = dataclasses.replace(options, sheet=raw.resolved_sheet)
        names, name_issues = suggest_names(raw.header, raw.column_count)
        suggestions = suggest_columns(raw, options, names)
        # A blank column that is left out needs no name, so its missing header is not raised.
        left_out = {s.spec.name for s in suggestions if not s.spec.include}
        issues = [
            *raw.issues,
            *(
                i
                for i in name_issues
                if not (i.code == "blank_column_name" and i.column in left_out)
            ),
        ]
        if raw.row_count == 0:
            issues.append(
                ImportIssue(
                    Severity.WARNING,
                    "empty_dataset",
                    "The source has no data rows; importing it creates an empty dataset",
                )
            )
        rows = tuple(zip(*(c.to_pylist() for c in raw.columns), strict=True))
        return ImportPreview(
            options=options,
            sheet_names=raw.sheet_names,
            source_names=tuple(raw.header)
            if raw.header is not None
            else (None,) * raw.column_count,
            rows=rows,
            rows_truncated=raw.truncated,
            suggestions=tuple(suggestions),
            issues=tuple(issues),
            **common,
        )

    # ------------------------------------------------------------------ import
    def import_dataset(
        self,
        request: ImportRequest,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> DatasetVersionInfo:
        def step(label: str, fraction: float) -> None:
            check_cancel(cancel)
            if progress is not None:
                progress(label, fraction)

        options = request.options.validated()
        name = validate_dataset_name(request.dataset_name)
        description = (request.description or "").strip() or None
        source = Path(request.source_path)
        stat = _stat_source(source)

        operation_id, raw_file_id, dataset_id, version_id = (new_id() for _ in range(4))
        stored_name = safe_file_name(source.name)
        raw_dir = f"{RAW_DIR}/{raw_file_id}"
        raw_rel = f"{raw_dir}/{stored_name}"
        raw_staged_rel = f"{raw_dir}/.partial-{stored_name}"  # keeps the extension readers need
        parquet_rel = f"{IMPORTED_DIR}/{version_id}.parquet"
        parquet_staged_rel = f"{IMPORTED_DIR}/.{version_id}.parquet.partial"
        staged = {
            "files": [raw_staged_rel, raw_rel, parquet_staged_rel, parquet_rel],
            "directories": [raw_dir],
        }

        conn = self._connect()
        try:
            project = repo.project_id(conn)
            if repo.dataset_name_exists(conn, name):
                raise DuplicateDatasetNameError(
                    f"A dataset named {name!r} already exists in this project",
                    user_action="Choose a different dataset name.",
                )
            started = self.now()
            with transaction(conn):
                repo.insert_operation(conn, operation_id, project, source.name, staged, started)
            try:
                step("Copying the original file", 0.05)
                raw_path = self._path(raw_rel)
                raw_staged = self._path(raw_staged_rel)
                raw_path.parent.mkdir(parents=True, exist_ok=False)
                raw_sha, raw_size = copy_with_checksum(source, raw_staged)
                if request.expected_sha256 and raw_sha != request.expected_sha256:
                    raise _source_error(
                        "source_changed",
                        "The source file changed after it was previewed",
                        "Preview the file again before importing it.",
                    )

                step("Reading the preserved copy", 0.2)
                raw = read_source(raw_staged, options, cancel=cancel)
                specs = validate_column_specs(tuple(request.columns), raw.column_count)

                step("Converting columns", 0.45)
                table, stats, warnings = convert_table(raw, specs, options, cancel)

                step("Writing and verifying the Parquet file", 0.65)
                parquet_path = self._path(parquet_rel)
                parquet_staged = self._path(parquet_staged_rel)
                parquet_path.parent.mkdir(parents=True, exist_ok=True)
                parquet_sha, parquet_size = write_parquet_staged(table, parquet_staged, version_id)

                step("Moving files into place", 0.85)
                for staged_path, final in ((raw_staged, raw_path), (parquet_staged, parquet_path)):
                    if final.exists():
                        raise ProjectError(f"Refusing to overwrite existing file {final}")
                    os.rename(staged_path, final)

                now = self.now()
                raw_info = RawFileInfo(
                    raw_file_id, source.name, raw_rel, media_type(options), raw_size, raw_sha, now
                )
                version = self._version_record(
                    request, options, specs, stats, raw, table.num_rows, warnings,
                    ids=(dataset_id, version_id, operation_id),
                    name=name,
                    description=description,
                    raw_info=raw_info,
                    parquet=(parquet_rel, parquet_sha, parquet_size),
                    now=now,
                )  # fmt: skip
                if progress is not None:
                    progress("Recording metadata", 0.95)
                with transaction(conn):
                    typed = request.typed_table is not None  # no outside file to point to
                    repo.insert_raw_file(
                        conn,
                        raw_info,
                        project,
                        source_path=None if typed else str(source.resolve()),
                        source_modified_at=None if typed else _mtime(stat),
                    )
                    repo.insert_dataset_version(conn, version, project, new_dataset=True)
                    repo.insert_transformation(
                        conn,
                        project,
                        TransformationRecord(
                            transformation_id=new_id(),
                            kind=TransformationKind.IMPORT,
                            output_dataset_version_id=version_id,
                            inputs=(TransformationInput(raw_file_id=raw_file_id),),
                            parameters=version.transformation,
                            app_version=__version__,
                            engine=engine_versions(options),
                            created_at=now,
                        ),
                    )
                    repo.record_event(
                        conn,
                        project,
                        "dataset.imported",
                        "dataset_version",
                        version_id,
                        {
                            "dataset_id": dataset_id,
                            "dataset_name": name,
                            "import_operation_id": operation_id,
                            "raw_file_id": raw_file_id,
                            "raw_sha256": raw_sha,
                            "parquet_sha256": parquet_sha,
                            "row_count": table.num_rows,
                            "column_count": table.num_columns,
                            "excluded_source_columns": [
                                c.source_position for c in specs if not c.include
                            ],
                            "options": options.to_dict(),
                            "engine": engine_versions(options),
                            "app_version": __version__,
                            **(
                                {"typed_table": request.typed_table}
                                if request.typed_table is not None
                                else {}
                            ),
                        },
                        now,
                    )
                    repo.finish_operation(
                        conn, operation_id, "committed", now, dataset_version_id=version_id
                    )
            except BaseException as exc:
                try:
                    self._remove_unregistered(conn, staged)
                except OSError:  # e.g. another program has the file open on Windows
                    raise exc from None  # stays 'started': discard_interrupted_imports cleans up
                state = "cancelled" if isinstance(exc, ImportCancelledError) else "failed"
                error = exc.to_dict() if isinstance(exc, ProjectError) else {"message": str(exc)}
                try:
                    with transaction(conn):
                        repo.finish_operation(conn, operation_id, state, self.now(), error=error)
                except sqlite3.Error:
                    pass  # stays 'started'; discard_interrupted_imports cleans up later
                raise
        finally:
            conn.close()
        self.rebuild_manifest()
        result = self.get_version(version_id)
        return dataclasses.replace(result, warnings=tuple(warnings))

    def _version_record(
        self,
        request: ImportRequest,
        options: ImportOptions,
        specs: tuple[Any, ...],
        stats: list[dict[str, Any]],
        raw: RawTable,
        row_count: int,
        warnings: list[ImportIssue],
        *,
        ids: tuple[str, str, str],
        name: str,
        description: str | None,
        raw_info: RawFileInfo,
        parquet: tuple[str, str, int],
        now: str,
    ) -> DatasetVersionInfo:
        dataset_id, version_id, operation_id = ids

        def source_name(spec: Any) -> str | None:
            return raw.header[spec.source_position] if raw.header is not None else None

        included = [spec for spec in specs if spec.include]
        excluded = [
            {
                "source_position": spec.source_position,
                "source_name": source_name(spec),
                "non_blank_values": excluded_value_count(raw, spec.source_position),
            }
            for spec in specs
            if not spec.include
        ]
        columns = []
        # Positions number the stored columns 0..n-1; the source position is in the metadata.
        for position, (spec, column_stats) in enumerate(zip(included, stats, strict=True)):
            metadata = {
                "source_name": source_name(spec),
                "source_position": spec.source_position,
                **column_stats,
            }
            columns.append(
                ColumnInfo(
                    new_id(),
                    position,
                    spec.name,
                    spec.data_type,
                    spec.role,
                    spec.measurement_level,
                    spec.unit,
                    spec.description,
                    metadata,
                    levels=spec.levels,
                    date_format=spec.date_format,
                    limits=spec.limits,
                )
            )
        transformation = {
            "operation": "import",
            "import_operation_id": operation_id,
            "source": {
                "raw_file_id": raw_info.raw_file_id,
                "original_name": raw_info.original_name,
                "sha256": raw_info.sha256,
                "media_type": raw_info.media_type,
            },
            "options": options.to_dict(),
            "engine": engine_versions(options),
            "app_version": __version__,
            "source_column_count": raw.column_count,
            "excluded_columns": excluded,  # left out by the user's explicit choice
            "warnings": [w.to_dict() for w in [*raw.issues, *warnings]],
        }
        if request.typed_table is not None:
            transformation["typed_table"] = request.typed_table
        return DatasetVersionInfo(
            dataset_id=dataset_id,
            dataset_name=name,
            description=description,
            dataset_version_id=version_id,
            version_number=1,
            storage_format="parquet",
            relative_path=parquet[0],
            row_count=row_count,
            column_count=len(included),
            sha256=parquet[1],
            size_bytes=parquet[2],
            created_at=now,
            raw_file=raw_info,
            transformation=transformation,
            columns=tuple(columns),
        )

    def _path(self, relative: str) -> Path:
        return resolve_inside(self.root, relative)

    # Used by derived_versions, which shares this store's connection, paths and clean-up.
    def connect(self) -> sqlite3.Connection:
        return self._connect()

    def path(self, relative: str) -> Path:
        return self._path(relative)

    def remove_unregistered(
        self, conn: sqlite3.Connection, staged: dict[str, list[str]]
    ) -> list[str]:
        return self._remove_unregistered(conn, staged)

    def _remove_unregistered(
        self, conn: sqlite3.Connection, staged: dict[str, list[str]]
    ) -> list[str]:
        """Delete files an unfinished operation created; never a registered file."""
        removed = []
        for relative in staged.get("files", []):
            if not relative.startswith(("data/raw/", "data/imported/", "data/derived/")):
                continue
            try:
                path = self._path(relative)
            except PathContainmentError:
                continue
            if path.is_file() and not repo.is_registered_path(conn, relative):
                path.unlink()
                removed.append(relative)
        for relative in staged.get("directories", []):
            if relative.startswith("data/raw/"):
                try:
                    self._path(relative).rmdir()  # only if empty
                except (OSError, PathContainmentError):
                    pass
        for relative in (RAW_DIR, IMPORTED_DIR, DERIVED_DIR, "data"):
            try:
                (self.root / relative).rmdir()  # leave no empty folders behind
            except OSError:
                pass
        return removed

    # -------------------------------------------------------------- recovery
    def interrupted_imports(self) -> list[InterruptedImport]:
        conn = self._connect(read_only=True)
        try:
            return repo.interrupted_operations(conn)
        finally:
            conn.close()

    def discard_interrupted_imports(self) -> list[InterruptedImport]:
        """Remove files left by imports that stopped before committing; record it."""
        conn = self._connect()
        try:
            operations = repo.interrupted_operations(conn)
            project = repo.project_id(conn) if operations else ""
            for operation in operations:
                staged = {
                    "files": list(operation.staged_paths),
                    "directories": repo.staged_directories(conn, operation.operation_id),
                }
                removed = self._remove_unregistered(conn, staged)
                now = self.now()
                with transaction(conn):
                    repo.finish_operation(
                        conn,
                        operation.operation_id,
                        "abandoned",
                        now,
                        error={"message": "interrupted before commit", "removed": removed},
                    )
                    repo.record_event(
                        conn,
                        project,
                        "dataset.import_abandoned",
                        "import_operation",
                        operation.operation_id,
                        {"source_name": operation.source_name, "removed_files": removed},
                        now,
                    )
            return operations
        finally:
            conn.close()

    # ---------------------------------------------------------- metadata revision
    def revise_metadata(self, revision: MetadataRevision) -> DatasetVersionInfo:
        """Record new column metadata as a new version sharing the same data file.

        Only the latest version can be revised, so each dataset's history stays a line.
        Declared levels are checked against every stored value first.
        """
        conn = self._connect()
        try:
            current = repo.load_version(conn, revision.dataset_version_id)
            columns, changes = validate_metadata_revision(current, revision)
            latest = repo.next_version_number(conn, current.dataset_id) - 1
            if current.version_number != latest:
                raise InvalidColumnSpecError(
                    f"Version {current.version_number} is not the latest; version {latest} is",
                    code="not_latest_version",
                    user_action="Revise the latest version of the dataset.",
                )
            self._check_levels_cover_values(current, columns)
            now = self.now()
            version_id = new_id()
            new_columns = []
            for stored, meta in zip(current.columns, columns, strict=True):
                new_columns.append(
                    dataclasses.replace(
                        stored,
                        column_id=new_id(),
                        name=meta.name,
                        role=meta.role,
                        measurement_level=meta.measurement_level,
                        unit=meta.unit,
                        description=meta.description,
                        levels=meta.levels,
                        limits=meta.limits,
                        metadata={**stored.metadata, "revised_from_column_id": stored.column_id},
                    )
                )
            parameters = {
                "operation": str(TransformationKind.METADATA_REVISION),
                "source_dataset_version_id": current.dataset_version_id,
                "source_version_number": current.version_number,
                "note": (revision.note or "").strip() or None,
                "changes": [change.to_dict() for change in changes],
                "column_ids": {
                    old.column_id: new.column_id
                    for old, new in zip(current.columns, new_columns, strict=True)
                },
                "app_version": __version__,
            }
            version = dataclasses.replace(
                current,
                dataset_version_id=version_id,
                version_number=current.version_number + 1,
                created_at=now,
                transformation=parameters,
                columns=tuple(new_columns),
                warnings=(),
                source_dataset_version_id=current.dataset_version_id,
            )
            project = repo.project_id(conn)
            with transaction(conn):
                repo.insert_dataset_version(conn, version, project, new_dataset=False)
                repo.insert_transformation(
                    conn,
                    project,
                    TransformationRecord(
                        transformation_id=new_id(),
                        kind=TransformationKind.METADATA_REVISION,
                        output_dataset_version_id=version_id,
                        inputs=(
                            TransformationInput(dataset_version_id=current.dataset_version_id),
                        ),
                        parameters=parameters,
                        app_version=__version__,
                        engine={"python": platform.python_version()},
                        created_at=now,
                    ),
                )
                repo.record_event(
                    conn,
                    project,
                    "dataset.metadata_revised",
                    "dataset_version",
                    version_id,
                    {
                        "dataset_id": current.dataset_id,
                        "source_dataset_version_id": current.dataset_version_id,
                        "version_number": version.version_number,
                        "changed_fields": sorted({c.field for c in changes}),
                        "change_count": len(changes),
                        "app_version": __version__,
                    },
                    now,
                )
        finally:
            conn.close()
        self.rebuild_manifest()
        return self.get_version(version_id)

    def _check_levels_cover_values(
        self, current: DatasetVersionInfo, columns: tuple[ColumnMetadata, ...]
    ) -> None:
        """Every stored value of a column with (new) levels must be one of them."""
        checks = [
            (stored, meta)
            for stored, meta in zip(current.columns, columns, strict=True)
            if meta.levels is not None and meta.levels != stored.levels
        ]
        if not checks:
            return
        reader = self.open_reader(current.dataset_version_id)
        try:
            values = reader.column_values([stored.name for stored, _ in checks])
        finally:
            reader.close()
        problems = []
        for stored, meta in checks:
            assert meta.levels is not None
            allowed = set(meta.levels)
            outside = sorted(
                {str(v) for v in values[stored.name] if v is not None and str(v) not in allowed}
            )
            if outside:
                shown = ", ".join(repr(v) for v in outside[:5])
                more = f" and {len(outside) - 5} more" if len(outside) > 5 else ""
                problems.append(
                    f"{meta.name}: stored values {shown}{more} are not among the levels"
                )
        if problems:
            raise InvalidColumnSpecError(
                "The levels do not cover the stored values: " + "; ".join(problems),
                code="levels_do_not_cover_values",
                user_action="Add the missing levels. Values are never changed by a revision.",
                details={"problems": problems},
            )

    # ------------------------------------------------- edits and transformations
    def transform(self, operation: Operation) -> DatasetVersionInfo:
        """Store the result of an edit or transformation as a new version (ADR-018)."""
        return derived_versions.transform(self, operation)

    def reproduce(self, dataset_version_id: str) -> Reproduction:
        """Run the version's record again and compare the result with the stored version."""
        return derived_versions.reproduce(self, dataset_version_id)

    def check_quality(self, dataset_version_id: str) -> QualityReport:
        """Data-quality findings for the version; nothing is changed (PRD 8.6)."""
        version = self.get_version(dataset_version_id)
        return check_quality(version, derived_versions.read_table(self, version))

    def sort_order(self, dataset_version_id: str, column_id: str, descending: bool) -> list[int]:
        version = self.get_version(dataset_version_id)
        table = derived_versions.read_table(self, version)
        return views.sort_order(version, table, column_id, descending)

    def filtered_rows(
        self, dataset_version_id: str, conditions: tuple[RowCondition, ...]
    ) -> list[int]:
        version = self.get_version(dataset_version_id)
        return views.filtered_rows(version, derived_versions.read_table(self, version), conditions)

    def find_cells(self, dataset_version_id: str, text: str) -> list[tuple[int, int]]:
        version = self.get_version(dataset_version_id)
        return views.find_cells(version, derived_versions.read_table(self, version), text)

    def read_table(self, dataset_version_id: str) -> pa.Table:
        return derived_versions.read_table(self, self.get_version(dataset_version_id))

    def list_versions(self, dataset_id: str) -> list[DatasetVersionInfo]:
        conn = self._connect(read_only=True)
        try:
            with stored_records("a dataset"):
                return repo.versions_of(conn, dataset_id)
        finally:
            conn.close()

    def transformation_for(self, dataset_version_id: str) -> TransformationRecord:
        conn = self._connect(read_only=True)
        try:
            with stored_records("the record of a change"):
                return repo.transformation_for(conn, dataset_version_id)
        finally:
            conn.close()

    # ------------------------------------------------------------------ access
    def list_datasets(self) -> list[DatasetVersionInfo]:
        conn = self._connect(read_only=True)
        try:
            with stored_records("a dataset"):
                return repo.latest_versions(conn)
        finally:
            conn.close()

    def get_version(self, dataset_version_id: str) -> DatasetVersionInfo:
        conn = self._connect(read_only=True)
        try:
            with stored_records("a dataset"):
                return repo.load_version(conn, dataset_version_id)
        finally:
            conn.close()

    def open_reader(self, dataset_version_id: str) -> ParquetTableReader:
        """Open the version's Parquet file after verifying its recorded checksum."""
        version = self.get_version(dataset_version_id)
        try:
            path = self._path(version.relative_path)
        except PathContainmentError as exc:
            raise DatasetFileError(exc.message) from exc
        if not path.is_file():
            raise DatasetFileError(
                f"The dataset file is missing: {version.relative_path}",
                user_action="Restore the project from a backup or import the source again.",
            )
        if sha256_file(path) != version.sha256:
            raise DatasetFileError(
                f"The dataset file does not match its recorded checksum: {version.relative_path}",
                user_action="Restore the project from a backup or import the source again.",
            )
        if len(version.columns) != version.column_count:
            raise DatasetFileError("The dataset version does not match its recorded columns")
        reader = ParquetTableReader(path, column_names=[c.name for c in version.columns])
        if reader.row_count != version.row_count or reader.data_types != tuple(
            c.data_type for c in version.columns
        ):
            reader.close()
            raise DatasetFileError("The dataset file does not match its recorded shape")
        return reader

    def rebuild_manifest(self) -> None:
        conn = self._connect(read_only=True)
        try:
            project = repo.project_id(conn)
            registered = repo.registered_files(conn)
        finally:
            conn.close()
        write_manifest(self.root, project, self.now(), registered)


def _mtime(stat: os.stat_result) -> str:
    moment = dt.datetime.fromtimestamp(stat.st_mtime, tz=dt.UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
