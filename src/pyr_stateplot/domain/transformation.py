"""Transformation records and metadata revisions (PRD v1.0 section 8.5, ADR-017).

Every dataset version is the output of exactly one recorded transformation: an import
from a preserved original file, or an operation on earlier versions. The record keeps
its inputs, parameters, application version and time, so the lineage from an
original file to any version can be followed and repeated.

A metadata revision changes what the columns *mean* (names, roles, measurement levels,
units, descriptions, levels, limits), never the stored values or their types. It
creates a new version that shares the earlier version's data file.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from pyr_stateplot.domain.dataset import (
    MAX_DESCRIPTION_LENGTH,
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    ColumnSpec,
    DatasetVersionInfo,
    MeasurementLevel,
    validate_column_specs,
)
from pyr_stateplot.domain.errors import InvalidColumnSpecError


class TransformationKind(StrEnum):
    IMPORT = "import"
    METADATA_REVISION = "metadata_revision"
    UNRECORDED = "unrecorded"  # back-filled from a version whose record names no operation
    # M3 edits and transformations (ADR-018)
    CELL_EDIT = "cell_edit"
    TYPE_CHANGE = "type_change"
    DERIVE_COLUMN = "derive_column"
    FILTER_ROWS = "filter_rows"
    RESHAPE_LONGER = "reshape_longer"
    RESHAPE_WIDER = "reshape_wider"
    # M10 (ADR-029)
    SUMMARISE_REPEATS = "summarise_repeats"
    UNITS_FROM_COLUMNS = "units_from_columns"
    SUMMARY_MEASURES = "summary_measures"


@dataclass(frozen=True)
class TransformationInput:
    """One input: an earlier dataset version or a preserved original file."""

    dataset_version_id: str | None = None
    raw_file_id: str | None = None

    def __post_init__(self) -> None:
        if (self.dataset_version_id is None) == (self.raw_file_id is None):
            raise ValueError("an input is either a dataset version or a raw file")


@dataclass(frozen=True)
class TransformationRecord:
    transformation_id: str
    kind: TransformationKind
    output_dataset_version_id: str
    inputs: tuple[TransformationInput, ...]
    parameters: dict[str, Any]
    app_version: str
    engine: dict[str, Any]
    created_at: str
    backfilled: bool = False  # written by migration 006 from an earlier import record


# The fields a metadata revision may change, in the order they are reported.
REVISABLE_FIELDS = (
    "name",
    "role",
    "measurement_level",
    "unit",
    "description",
    "levels",
    "limits",
)


@dataclass(frozen=True)
class ColumnMetadata:
    """The wanted metadata of one existing column, identified by its column ID."""

    column_id: str
    name: str
    role: ColumnRole | None = None
    measurement_level: MeasurementLevel | None = None
    unit: str | None = None
    description: str | None = None
    levels: tuple[str, ...] | None = None
    limits: ColumnLimits | None = None

    @classmethod
    def of(cls, column: ColumnInfo) -> ColumnMetadata:
        """The column's current metadata, to be changed with :func:`dataclasses.replace`."""
        return cls(
            column.column_id,
            column.name,
            column.role,
            column.measurement_level,
            column.unit,
            column.description,
            column.levels,
            column.limits,
        )


@dataclass(frozen=True)
class MetadataRevision:
    """New metadata for every column of ``dataset_version_id``, with a reason."""

    dataset_version_id: str
    columns: tuple[ColumnMetadata, ...]
    note: str | None = None


@dataclass(frozen=True)
class MetadataChange:
    column_id: str
    column_name: str  # the name after the revision
    field: str
    before: Any
    after: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "column_id": self.column_id,
            "column_name": self.column_name,
            "field": self.field,
            "before": self.before,
            "after": self.after,
        }


def _plain(value: Any) -> Any:
    if isinstance(value, ColumnLimits):
        return value.to_dict()
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, StrEnum):
        return str(value)
    return value


def validate_metadata_revision(
    current: DatasetVersionInfo, revision: MetadataRevision
) -> tuple[tuple[ColumnMetadata, ...], tuple[MetadataChange, ...]]:
    """Check a revision against the version it revises.

    Every column must be listed exactly once. The same rules apply as at import (names,
    roles, levels, limits); storage types and date formats stay as they are. Returns the
    normalised columns in stored order and the changes. Raises
    :class:`InvalidColumnSpecError` if anything is invalid or nothing changes.
    """
    if revision.dataset_version_id != current.dataset_version_id:
        raise InvalidColumnSpecError("The revision names a different dataset version")
    by_id = {column.column_id: column for column in current.columns}
    wanted = [column.column_id for column in revision.columns]
    if sorted(wanted) != sorted(by_id) or len(set(wanted)) != len(wanted):
        raise InvalidColumnSpecError(
            "A metadata revision must list every column of the version exactly once",
            user_action="Reload the dataset and try again.",
        )
    note = (revision.note or "").strip() or None
    if note is not None and len(note) > MAX_DESCRIPTION_LENGTH:
        raise InvalidColumnSpecError(
            f"The reason is longer than {MAX_DESCRIPTION_LENGTH} characters"
        )
    asked = {column.column_id: column for column in revision.columns}
    specs = []
    for stored in current.columns:
        meta = asked[stored.column_id]
        specs.append(
            ColumnSpec(
                stored.position,
                meta.name,
                stored.data_type,
                meta.role,
                meta.measurement_level,
                meta.unit,
                meta.description,
                levels=meta.levels,
                date_format=stored.date_format,
                limits=meta.limits,
            )
        )
    checked = validate_column_specs(tuple(specs), len(specs))
    columns = []
    changes = []
    for stored, spec in zip(current.columns, checked, strict=True):
        meta = ColumnMetadata(
            stored.column_id,
            spec.name,
            spec.role,
            spec.measurement_level,
            spec.unit,
            spec.description,
            spec.levels,
            spec.limits,
        )
        columns.append(meta)
        before = ColumnMetadata.of(stored)
        if before.limits is not None and before.limits.is_empty():
            before = replace(before, limits=None)
        for field in REVISABLE_FIELDS:
            old, new = getattr(before, field), getattr(meta, field)
            if old != new:
                changes.append(
                    MetadataChange(stored.column_id, meta.name, field, _plain(old), _plain(new))
                )
    if not changes:
        raise InvalidColumnSpecError(
            "Nothing was changed, so no new version was made",
            code="no_metadata_change",
            user_action="Change at least one name, role, unit, level or limit.",
        )
    return tuple(columns), tuple(changes)


class ReproductionStatus(StrEnum):
    REPRODUCED = "reproduced"  # running the record again gave the stored version
    DIFFERENT = "different"  # it ran but gave something else
    NOT_REPRODUCIBLE = "not_reproducible"  # it could not be run (no record, missing input)


@dataclass(frozen=True)
class Reproduction:
    """The result of running a version's transformation record again (ADR-018)."""

    dataset_version_id: str
    kind: TransformationKind
    status: ReproductionStatus
    message: str
    differences: tuple[str, ...] = ()
    exact: bool = True  # False: decimal values agree only within REPRODUCTION_TOLERANCE


# Decimal results may differ in their last digits between maths libraries (for example
# logarithms on another operating system); agreement within this relative tolerance is
# reported as reproduced but not exact.
REPRODUCTION_TOLERANCE = 1e-12
