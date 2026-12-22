"""Derived dataset versions: storing edits and transformations, and reproducing any version.

Sequence of :func:`transform` (the same recovery order as an import, ADR-007):

1. Check the operation against its input (the latest version, unless the output is a new
   dataset) and compute the output table with :func:`engine.run`.
2. Journal the operation in ``import_operations`` with the paths it may create.
3. Write the Parquet file under a staged name, verify and checksum it, rename it into
   ``data/derived/``.
4. One transaction registers the version, its columns, the transformation record and a
   ``dataset.transformed`` provenance event, and marks the operation committed.

:func:`reproduce` runs a version's record again from its stored inputs (for an import, the
preserved original file) and compares the result with the stored version (ADR-018).
"""

from __future__ import annotations

import dataclasses
import os
import platform
import sqlite3
from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pyarrow.parquet as pq

from pyr_stateplot import __version__
from pyr_stateplot.domain.dataset import (
    ColumnInfo,
    ColumnSpec,
    DatasetVersionInfo,
    DataType,
    ImportOptions,
    validate_column_specs,
)
from pyr_stateplot.domain.errors import (
    DatasetFileError,
    DuplicateDatasetNameError,
    InvalidColumnSpecError,
    ProjectError,
    TransformationError,
)
from pyr_stateplot.domain.operation_plans import KINDS, describe, from_parameters, to_parameters
from pyr_stateplot.domain.operations import NEW_DATASET_OPERATIONS, Operation
from pyr_stateplot.domain.transformation import (
    REVISABLE_FIELDS,
    ColumnMetadata,
    Reproduction,
    ReproductionStatus,
    TransformationInput,
    TransformationKind,
    TransformationRecord,
)
from pyr_stateplot.infrastructure.database import dataset_repository as repo
from pyr_stateplot.infrastructure.database.connection import transaction
from pyr_stateplot.infrastructure.importers.conversion import convert_table
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.parquet_store import write_parquet_staged
from pyr_stateplot.infrastructure.transform.compare import (
    compare_columns,
    compare_results,
    compare_tables,
)
from pyr_stateplot.infrastructure.transform.engine import run
from pyr_stateplot.shared.ids import new_id

if TYPE_CHECKING:
    from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore

DERIVED_DIR = "data/derived"


def engine_info() -> dict[str, str]:
    return {"pyarrow": pa.__version__, "python": platform.python_version()}


def read_table(store: FileSystemDatasetStore, version: DatasetVersionInfo) -> pa.Table:
    """Every stored value of ``version``, after its checksum and shape are verified."""
    store.open_reader(version.dataset_version_id).close()  # checksum, row count and types
    try:
        table = pq.read_table(store.path(version.relative_path))
    except (pa.ArrowException, OSError) as exc:
        raise DatasetFileError(f"The dataset file cannot be read: {exc}") from exc
    table = table.replace_schema_metadata(None)
    return table.rename_columns([c.name for c in version.columns])


# ----------------------------------------------------------------------- transform
def transform(store: FileSystemDatasetStore, operation: Operation) -> DatasetVersionInfo:
    conn = store.connect()
    try:
        current = repo.load_version(conn, operation.source_version_id)
        new_dataset = isinstance(operation, NEW_DATASET_OPERATIONS)
        if not new_dataset:
            latest = repo.next_version_number(conn, current.dataset_id) - 1
            if current.version_number != latest:
                raise TransformationError(
                    f"Version {current.version_number} is not the latest; version {latest} is",
                    ["not the latest version"],
                    code="not_latest_version",
                    user_action="Open the latest version of the dataset and try again.",
                )
        result = run(operation, current, read_table(store, current))
        name = result.plan.new_dataset_name
        if name is not None and repo.dataset_name_exists(conn, name):
            raise DuplicateDatasetNameError(
                f"A dataset named {name!r} already exists in this project",
                user_action="Choose a different dataset name.",
            )
        kind = KINDS[type(operation)]
        operation_id, version_id = new_id(), new_id()
        parquet_rel = f"{DERIVED_DIR}/{version_id}.parquet"
        staged_rel = f"{DERIVED_DIR}/.{version_id}.parquet.partial"
        staged = {"files": [staged_rel, parquet_rel], "directories": []}
        project = repo.project_id(conn)
        label = f"{describe(kind)}: {current.dataset_name} version {current.version_number}"
        with transaction(conn):
            repo.insert_operation(conn, operation_id, project, label, staged, store.now())
        try:
            final = store.path(parquet_rel)
            partial = store.path(staged_rel)
            final.parent.mkdir(parents=True, exist_ok=True)
            sha, size = write_parquet_staged(result.table, partial, version_id)
            if final.exists():
                raise ProjectError(f"Refusing to overwrite existing file {final}")
            os.rename(partial, final)
            now = store.now()
            columns = tuple(
                _column_info(position, spec, origin)
                for position, (spec, origin) in enumerate(
                    zip(result.columns, result.origins, strict=True)
                )
            )
            parameters: dict[str, Any] = {
                "operation": str(kind),
                "source_dataset_version_id": current.dataset_version_id,
                "source_dataset_name": current.dataset_name,
                "source_version_number": current.version_number,
                **to_parameters(operation),
                "note": result.plan.note,
                "results": result.results,
                "app_version": __version__,
            }
            version = DatasetVersionInfo(
                dataset_id=new_id() if new_dataset else current.dataset_id,
                dataset_name=name or current.dataset_name,
                description=None if new_dataset else current.description,
                dataset_version_id=version_id,
                version_number=1 if new_dataset else current.version_number + 1,
                storage_format="parquet",
                relative_path=parquet_rel,
                row_count=result.table.num_rows,
                column_count=result.table.num_columns,
                sha256=sha,
                size_bytes=size,
                created_at=now,
                raw_file=current.raw_file,
                transformation=parameters,
                columns=columns,
                source_dataset_version_id=current.dataset_version_id,
            )
            with transaction(conn):
                repo.insert_dataset_version(conn, version, project, new_dataset=new_dataset)
                repo.insert_transformation(
                    conn,
                    project,
                    TransformationRecord(
                        transformation_id=new_id(),
                        kind=kind,
                        output_dataset_version_id=version_id,
                        inputs=(
                            TransformationInput(dataset_version_id=current.dataset_version_id),
                        ),
                        parameters=parameters,
                        app_version=__version__,
                        engine=engine_info(),
                        created_at=now,
                    ),
                )
                repo.record_event(
                    conn,
                    project,
                    "dataset.transformed",
                    "dataset_version",
                    version_id,
                    {
                        "kind": str(kind),
                        "dataset_id": version.dataset_id,
                        "source_dataset_version_id": current.dataset_version_id,
                        "version_number": version.version_number,
                        "new_dataset": new_dataset,
                        "row_count": version.row_count,
                        "column_count": version.column_count,
                        "parquet_sha256": sha,
                        "app_version": __version__,
                    },
                    now,
                )
                repo.finish_operation(
                    conn, operation_id, "committed", now, dataset_version_id=version_id
                )
        except BaseException as exc:
            try:
                store.remove_unregistered(conn, staged)
            except OSError:  # e.g. another program has the file open on Windows
                raise exc from None  # stays 'started': discard_interrupted_imports cleans up
            error = exc.to_dict() if isinstance(exc, ProjectError) else {"message": str(exc)}
            try:
                with transaction(conn):
                    repo.finish_operation(conn, operation_id, "failed", store.now(), error=error)
            except sqlite3.Error:
                pass
            raise
    finally:
        conn.close()
    store.rebuild_manifest()
    return store.get_version(version_id)


def _column_info(position: int, spec: ColumnSpec, origin: str | None) -> ColumnInfo:
    metadata: dict[str, Any] = {"derived_from_column_id": origin} if origin else {"new": True}
    return ColumnInfo(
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


# ----------------------------------------------------------------------- reproduce
def reproduce(store: FileSystemDatasetStore, dataset_version_id: str) -> Reproduction:
    version = store.get_version(dataset_version_id)
    record = store.transformation_for(dataset_version_id)

    def outcome(status: ReproductionStatus, message: str, *more: Any) -> Reproduction:
        return Reproduction(dataset_version_id, record.kind, status, message, *more)

    if record.kind is TransformationKind.UNRECORDED:
        return outcome(
            ReproductionStatus.NOT_REPRODUCIBLE,
            "No operation was recorded for this version, so it cannot be run again.",
        )
    try:
        if record.kind is TransformationKind.METADATA_REVISION:
            differences = _revision_differences(store, version, record)
            exact = True
        elif record.kind is TransformationKind.IMPORT:
            differences, exact = _import_differences(store, version, record)
        else:
            differences, exact = _operation_differences(store, version, record)
    except (DatasetFileError, KeyError, TypeError, ValueError) as exc:
        reason = (
            exc.message if isinstance(exc, ProjectError) else f"the record is incomplete ({exc})"
        )
        return outcome(ReproductionStatus.NOT_REPRODUCIBLE, f"It could not be run again: {reason}")
    except (TransformationError, InvalidColumnSpecError) as exc:
        return outcome(
            ReproductionStatus.DIFFERENT,
            "Running the record again was refused: " + exc.message,
            tuple(getattr(exc, "problems", ()) or (exc.message,)),
        )
    if differences:
        return outcome(
            ReproductionStatus.DIFFERENT,
            "Running the record again gave a different result.",
            tuple(differences),
        )
    message = "Running the record again gave exactly the stored version."
    if not exact:
        message = (
            "Running the record again gave the stored version; some decimal values agree "
            "to within 1 part in 10¹² rather than exactly (maths libraries differ in the "
            "last digits)."
        )
    return outcome(ReproductionStatus.REPRODUCED, message, (), exact)


def _input_version(
    store: FileSystemDatasetStore, record: TransformationRecord
) -> DatasetVersionInfo:
    ids = [i.dataset_version_id for i in record.inputs if i.dataset_version_id]
    if len(ids) != 1:
        raise KeyError("the record does not name one input version")
    return store.get_version(ids[0])


def _operation_differences(
    store: FileSystemDatasetStore, version: DatasetVersionInfo, record: TransformationRecord
) -> tuple[list[str], bool]:
    source = _input_version(store, record)
    operation = from_parameters(record.kind, record.parameters, source)
    result = run(operation, source, read_table(store, source))
    differences = compare_columns(version, result.columns)
    values, exact = compare_tables(read_table(store, version), result.table)
    found, same = compare_results(record.parameters.get("results", {}), result.results)
    return differences + values + found, exact and same


def _revision_differences(
    store: FileSystemDatasetStore, version: DatasetVersionInfo, record: TransformationRecord
) -> list[str]:
    source = _input_version(store, record)
    differences = []
    if (version.relative_path, version.sha256) != (source.relative_path, source.sha256):
        differences.append("the version does not share its input's data file")
    expected = {c.column_id: ColumnMetadata.of(c) for c in source.columns}
    for change in record.parameters["changes"]:
        meta = expected[change["column_id"]]
        expected[change["column_id"]] = dataclasses.replace(
            meta, **{change["field"]: _typed_field(change["field"], change["after"])}
        )
    column_ids = record.parameters["column_ids"]
    for old_id, meta in expected.items():
        new = next((c for c in version.columns if c.column_id == column_ids.get(old_id)), None)
        if new is None:
            differences.append(f"column {meta.name!r} is missing from the version")
            continue
        actual = ColumnMetadata.of(new)
        for field in REVISABLE_FIELDS:
            want, have = getattr(meta, field), getattr(actual, field)
            if field == "limits":
                want = None if want is None or want.is_empty() else want
                have = None if have is None or have.is_empty() else have
            if want != have:
                differences.append(f"column {new.name!r}: {field} {have!r} instead of {want!r}")
    read_table(store, version)  # the shared file still matches its checksum
    return differences


def _typed_field(field: str, value: Any) -> Any:
    from pyr_stateplot.domain.dataset import ColumnLimits, ColumnRole, MeasurementLevel

    if value is None:
        return None
    if field == "role":
        return ColumnRole(value)
    if field == "measurement_level":
        return MeasurementLevel(value)
    if field == "levels":
        return tuple(value)
    if field == "limits":
        return ColumnLimits(**value)
    return value


def _import_differences(
    store: FileSystemDatasetStore, version: DatasetVersionInfo, record: TransformationRecord
) -> tuple[list[str], bool]:
    from pyr_stateplot.infrastructure.storage.dataset_store import read_source

    params = record.parameters
    raw = version.raw_file
    if raw is None:
        raise KeyError("the version has no preserved original file")
    path = store.path(raw.relative_path)
    if not path.is_file():
        raise DatasetFileError(f"the original file is missing: {raw.relative_path}")
    if sha256_file(path) != raw.sha256:
        raise DatasetFileError("the original file no longer matches its checksum")
    stored_options = dict(params["options"])
    stored_options["missing_tokens"] = tuple(stored_options.get("missing_tokens", ()))
    options = ImportOptions(**stored_options).validated()
    source = read_source(path, options)
    specs = [
        ColumnSpec(
            c.metadata["source_position"],
            c.name,
            c.data_type,
            c.role,
            c.measurement_level,
            c.unit,
            c.description,
            levels=c.levels,
            date_format=c.date_format,
            limits=c.limits,
        )
        for c in version.columns
    ]
    for excluded in params.get("excluded_columns", []):
        specs.append(
            ColumnSpec(
                excluded["source_position"],
                excluded.get("source_name") or "",
                DataType.STRING,
                include=False,
            )
        )
    checked = validate_column_specs(tuple(specs), source.column_count)
    table, _stats, _warnings = convert_table(source, checked, options)
    included = tuple(
        dataclasses.replace(spec, source_position=i)
        for i, spec in enumerate(s for s in checked if s.include)
    )
    differences = compare_columns(version, included)
    values, exact = compare_tables(read_table(store, version), table)
    return differences + values, exact
