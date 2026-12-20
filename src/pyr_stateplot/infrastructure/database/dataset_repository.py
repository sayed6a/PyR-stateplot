"""SQL for datasets, preserved raw files, the import journal (migration 002), column levels
and transformation records (migration 006)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from pyr_stateplot.domain.dataset import (
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    DatasetVersionInfo,
    DataType,
    InterruptedImport,
    MeasurementLevel,
    RawFileInfo,
)
from pyr_stateplot.domain.errors import DatasetNotFoundError
from pyr_stateplot.domain.transformation import (
    TransformationInput,
    TransformationKind,
    TransformationRecord,
)
from pyr_stateplot.shared.ids import new_id


@dataclass(frozen=True)
class RegisteredFile:
    """A file the database says the project manages, with its recorded checksum."""

    relative_path: str
    sha256: str
    size_bytes: int | None
    role: str  # "raw_file" or "dataset_version"


def has_dataset_tables(conn: sqlite3.Connection) -> bool:
    """False for a database still at schema version 1 (before migration 002)."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'raw_files'"
    ).fetchone()
    return row is not None


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def registered_files(conn: sqlite3.Connection) -> list[RegisteredFile]:
    """Every file the database says the project manages (raw copies, Parquet, analysis files)."""
    if not has_dataset_tables(conn):
        return []
    sql = (
        "SELECT relative_path, sha256, size_bytes, 'raw_file' AS role FROM raw_files "
        # Metadata revisions share their source version's file: list each file once.
        "UNION ALL SELECT DISTINCT relative_path, sha256, size_bytes, 'dataset_version' "
        "FROM dataset_versions"
    )
    if _table_exists(conn, "analysis_artifacts"):
        sql += (
            " UNION ALL SELECT relative_path, sha256, size_bytes, 'analysis_artifact' "
            "FROM analysis_artifacts"
        )
    if _table_exists(conn, "image_assets"):
        sql += (
            " UNION ALL SELECT relative_path, sha256, size_bytes, 'image_asset' FROM image_assets"
        )
    rows = conn.execute(sql + " ORDER BY 1").fetchall()
    return [RegisteredFile(r[0], r[1], r[2], r[3]) for r in rows]


def project_id(conn: sqlite3.Connection) -> str:
    return conn.execute("SELECT project_id FROM projects").fetchone()[0]


def record_event(
    conn: sqlite3.Connection,
    project: str,
    event_type: str,
    object_type: str,
    object_id: str,
    payload: dict[str, Any],
    now: str,
) -> None:
    conn.execute(
        "INSERT INTO provenance_events (event_id, project_id, event_type, object_type, "
        "object_id, event_payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (new_id(), project, event_type, object_type, object_id, _json(payload), now),
    )


def _json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


# ------------------------------------------------------------------ import journal
def insert_operation(
    conn: sqlite3.Connection,
    operation_id: str,
    project: str,
    source_name: str,
    staged: dict[str, list[str]],
    now: str,
) -> None:
    conn.execute(
        "INSERT INTO import_operations (operation_id, project_id, state, source_name, "
        "staged_paths_json, started_at) VALUES (?, ?, 'started', ?, ?, ?)",
        (operation_id, project, source_name, _json(staged), now),
    )


def finish_operation(
    conn: sqlite3.Connection,
    operation_id: str,
    state: str,
    now: str,
    *,
    dataset_version_id: str | None = None,
    error: dict[str, Any] | None = None,
) -> None:
    conn.execute(
        "UPDATE import_operations SET state = ?, finished_at = ?, dataset_version_id = ?, "
        "error_json = ? WHERE operation_id = ? AND state = 'started'",
        (state, now, dataset_version_id, None if error is None else _json(error), operation_id),
    )


def interrupted_operations(conn: sqlite3.Connection) -> list[InterruptedImport]:
    if not has_dataset_tables(conn):
        return []
    rows = conn.execute(
        "SELECT operation_id, source_name, started_at, staged_paths_json FROM "
        "import_operations WHERE state = 'started' ORDER BY started_at"
    ).fetchall()
    result = []
    for row in rows:
        staged = json.loads(row[3])
        paths = tuple(staged.get("files", [])) if isinstance(staged, dict) else ()
        result.append(InterruptedImport(row[0], row[1], row[2], paths))
    return result


def staged_directories(conn: sqlite3.Connection, operation_id: str) -> list[str]:
    row = conn.execute(
        "SELECT staged_paths_json FROM import_operations WHERE operation_id = ?",
        (operation_id,),
    ).fetchone()
    staged = json.loads(row[0]) if row else {}
    return list(staged.get("directories", [])) if isinstance(staged, dict) else []


def is_registered_path(conn: sqlite3.Connection, relative_path: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM raw_files WHERE relative_path = ? UNION ALL "
        "SELECT 1 FROM dataset_versions WHERE relative_path = ?",
        (relative_path, relative_path),
    ).fetchone()
    return row is not None


# ----------------------------------------------------------------------- datasets
def dataset_name_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM datasets WHERE lower(name) = lower(?)", (name,)).fetchone()
    return row is not None


def dataset_names_for_checksum(conn: sqlite3.Connection, sha256: str) -> list[str]:
    if not has_dataset_tables(conn):
        return []
    rows = conn.execute(
        "SELECT DISTINCT d.name FROM raw_files r JOIN dataset_versions v "
        "ON v.raw_file_id = r.raw_file_id JOIN datasets d ON d.dataset_id = v.dataset_id "
        "WHERE r.sha256 = ? ORDER BY d.name",
        (sha256,),
    ).fetchall()
    return [r[0] for r in rows]


def insert_raw_file(
    conn: sqlite3.Connection, raw: RawFileInfo, project: str, **source: Any
) -> None:
    conn.execute(
        "INSERT INTO raw_files (raw_file_id, project_id, original_name, source_path, "
        "source_modified_at, relative_path, media_type, size_bytes, sha256, imported_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            raw.raw_file_id,
            project,
            raw.original_name,
            source.get("source_path"),
            source.get("source_modified_at"),
            raw.relative_path,
            raw.media_type,
            raw.size_bytes,
            raw.sha256,
            raw.imported_at,
        ),
    )


def insert_dataset_version(
    conn: sqlite3.Connection, version: DatasetVersionInfo, project: str, *, new_dataset: bool
) -> None:
    if new_dataset:
        conn.execute(
            "INSERT INTO datasets (dataset_id, project_id, experiment_id, name, description, "
            "created_at) VALUES (?, ?, NULL, ?, ?, ?)",
            (
                version.dataset_id,
                project,
                version.dataset_name,
                version.description,
                version.created_at,
            ),
        )
    conn.execute(
        "INSERT INTO dataset_versions (dataset_version_id, dataset_id, version_number, "
        "storage_format, relative_path, row_count, column_count, sha256, "
        "source_dataset_version_id, transformation_json, created_at, raw_file_id, size_bytes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            version.dataset_version_id,
            version.dataset_id,
            version.version_number,
            version.storage_format,
            version.relative_path,
            version.row_count,
            version.column_count,
            version.sha256,
            version.source_dataset_version_id,
            _json(version.transformation),
            version.created_at,
            version.raw_file.raw_file_id if version.raw_file else None,
            version.size_bytes,
        ),
    )
    for column in version.columns:
        conn.execute(
            "INSERT INTO dataset_columns (column_id, dataset_version_id, column_name, "
            "data_type, measurement_level, scientific_role, unit_symbol, column_position, "
            "metadata_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                column.column_id,
                version.dataset_version_id,
                column.name,
                str(column.data_type),
                None if column.measurement_level is None else str(column.measurement_level),
                None if column.role is None else str(column.role),
                column.unit,
                column.position,
                _json(_column_metadata(column)),
            ),
        )
        for position, level in enumerate(column.levels or ()):
            conn.execute(
                "INSERT INTO dataset_column_levels (column_id, level_position, level_value) "
                "VALUES (?, ?, ?)",
                (column.column_id, position, level),
            )


def _column_metadata(column: ColumnInfo) -> dict[str, Any]:
    metadata = {**column.metadata, "description": column.description}
    if column.date_format is not None:
        metadata["date_format"] = column.date_format
    if column.limits is not None and not column.limits.is_empty():
        metadata["limits"] = column.limits.to_dict()
    return metadata


def _levels(conn: sqlite3.Connection, version_id: str) -> dict[str, tuple[str, ...]]:
    if not _table_exists(conn, "dataset_column_levels"):
        return {}
    rows = conn.execute(
        "SELECT l.column_id, l.level_value FROM dataset_column_levels l "
        "JOIN dataset_columns c ON c.column_id = l.column_id "
        "WHERE c.dataset_version_id = ? ORDER BY l.column_id, l.level_position",
        (version_id,),
    ).fetchall()
    found: dict[str, list[str]] = {}
    for column_id, value in rows:
        found.setdefault(column_id, []).append(value)
    return {column_id: tuple(values) for column_id, values in found.items()}


def _columns(conn: sqlite3.Connection, version_id: str) -> tuple[ColumnInfo, ...]:
    rows = conn.execute(
        "SELECT column_id, column_position, column_name, data_type, scientific_role, "
        "measurement_level, unit_symbol, metadata_json FROM dataset_columns "
        "WHERE dataset_version_id = ? ORDER BY column_position",
        (version_id,),
    ).fetchall()
    levels = _levels(conn, version_id)
    columns = []
    for r in rows:
        metadata = json.loads(r[7])
        description = metadata.pop("description", None)
        date_format = metadata.pop("date_format", None)
        limits = metadata.pop("limits", None)
        columns.append(
            ColumnInfo(
                column_id=r[0],
                position=r[1],
                name=r[2],
                data_type=DataType(r[3]),
                role=None if r[4] is None else ColumnRole(r[4]),
                measurement_level=None if r[5] is None else MeasurementLevel(r[5]),
                unit=r[6],
                description=description,
                metadata=metadata,
                levels=levels.get(r[0]),
                date_format=date_format,
                limits=None if limits is None else ColumnLimits(**limits),
            )
        )
    return tuple(columns)


_VERSION_SQL = (
    "SELECT d.dataset_id, d.name, d.description, v.dataset_version_id, v.version_number, "
    "v.storage_format, v.relative_path, v.row_count, v.column_count, v.sha256, v.size_bytes, "
    "v.created_at, v.transformation_json, r.raw_file_id, r.original_name, r.relative_path, "
    "r.media_type, r.size_bytes, r.sha256, r.imported_at, v.source_dataset_version_id "
    "FROM dataset_versions v "
    "JOIN datasets d ON d.dataset_id = v.dataset_id "
    "LEFT JOIN raw_files r ON r.raw_file_id = v.raw_file_id "
)


def _version(conn: sqlite3.Connection, r: sqlite3.Row) -> DatasetVersionInfo:
    raw = None
    if r[13] is not None:
        raw = RawFileInfo(r[13], r[14], r[15], r[16], r[17], r[18], r[19])
    return DatasetVersionInfo(
        dataset_id=r[0],
        dataset_name=r[1],
        description=r[2],
        dataset_version_id=r[3],
        version_number=r[4],
        storage_format=r[5],
        relative_path=r[6],
        row_count=r[7],
        column_count=r[8],
        sha256=r[9],
        size_bytes=r[10],
        created_at=r[11],
        raw_file=raw,
        transformation=json.loads(r[12]),
        columns=_columns(conn, r[3]),
        source_dataset_version_id=r[20],
    )


def load_version(conn: sqlite3.Connection, version_id: str) -> DatasetVersionInfo:
    row = conn.execute(_VERSION_SQL + "WHERE v.dataset_version_id = ?", (version_id,)).fetchone()
    if row is None:
        raise DatasetNotFoundError(f"No dataset version {version_id!r} in this project")
    return _version(conn, row)


def latest_versions(conn: sqlite3.Connection) -> list[DatasetVersionInfo]:
    rows = conn.execute(
        _VERSION_SQL + "WHERE v.version_number = (SELECT max(version_number) FROM "
        "dataset_versions x WHERE x.dataset_id = v.dataset_id) ORDER BY d.created_at, d.name"
    ).fetchall()
    return [_version(conn, r) for r in rows]


def versions_of(conn: sqlite3.Connection, dataset_id: str) -> list[DatasetVersionInfo]:
    """Every version of one dataset, oldest first."""
    rows = conn.execute(
        _VERSION_SQL + "WHERE v.dataset_id = ? ORDER BY v.version_number", (dataset_id,)
    ).fetchall()
    if not rows:
        raise DatasetNotFoundError(f"No dataset {dataset_id!r} in this project")
    return [_version(conn, r) for r in rows]


def next_version_number(conn: sqlite3.Connection, dataset_id: str) -> int:
    row = conn.execute(
        "SELECT max(version_number) FROM dataset_versions WHERE dataset_id = ?", (dataset_id,)
    ).fetchone()
    return int(row[0] or 0) + 1


# ------------------------------------------------------------------ transformations
def insert_transformation(
    conn: sqlite3.Connection, project: str, record: TransformationRecord
) -> None:
    conn.execute(
        "INSERT INTO transformations (transformation_id, project_id, kind, "
        "output_dataset_version_id, parameters_json, app_version, engine_json, created_at, "
        "backfilled) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record.transformation_id,
            project,
            str(record.kind),
            record.output_dataset_version_id,
            _json(record.parameters),
            record.app_version,
            _json(record.engine),
            record.created_at,
            int(record.backfilled),
        ),
    )
    for position, item in enumerate(record.inputs):
        conn.execute(
            "INSERT INTO transformation_inputs (transformation_id, input_position, "
            "dataset_version_id, raw_file_id) VALUES (?, ?, ?, ?)",
            (record.transformation_id, position, item.dataset_version_id, item.raw_file_id),
        )


def transformation_for(conn: sqlite3.Connection, version_id: str) -> TransformationRecord:
    """The transformation that produced ``version_id``."""
    row = conn.execute(
        "SELECT transformation_id, kind, output_dataset_version_id, parameters_json, "
        "app_version, engine_json, created_at, backfilled FROM transformations "
        "WHERE output_dataset_version_id = ?",
        (version_id,),
    ).fetchone()
    if row is None:
        raise DatasetNotFoundError(f"No transformation record for dataset version {version_id!r}")
    inputs = conn.execute(
        "SELECT dataset_version_id, raw_file_id FROM transformation_inputs "
        "WHERE transformation_id = ? ORDER BY input_position",
        (row[0],),
    ).fetchall()
    return TransformationRecord(
        transformation_id=row[0],
        kind=TransformationKind(row[1]),
        output_dataset_version_id=row[2],
        inputs=tuple(TransformationInput(i[0], i[1]) for i in inputs),
        parameters=json.loads(row[3]),
        app_version=row[4],
        engine=json.loads(row[5]),
        created_at=row[6],
        backfilled=bool(row[7]),
    )
