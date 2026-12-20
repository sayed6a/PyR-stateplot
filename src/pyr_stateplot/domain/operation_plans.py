"""Checking an edit or transformation against its input, before any value is touched.

:func:`plan` validates an operation against the version it reads and returns the output
columns with their metadata. :func:`to_parameters` and :func:`from_parameters` turn an
operation into the JSON stored in its transformation record and back, so the record alone
is enough to run it again (ADR-018).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

from pyr_stateplot.domain.dataset import (
    MAX_DESCRIPTION_LENGTH,
    NUMERIC_TYPES,
    TEMPORAL_TYPES,
    ColumnInfo,
    ColumnLimits,
    ColumnRole,
    ColumnSpec,
    DatasetVersionInfo,
    DataType,
    MeasurementLevel,
    validate_column_specs,
    validate_dataset_name,
)
from pyr_stateplot.domain.errors import TransformationError
from pyr_stateplot.domain.operations import (
    ARITHMETIC,
    MAX_CONDITIONS,
    MAX_EDITS,
    MISSING_OPS,
    ORDERING_OPS,
    CellEdit,
    ChangeType,
    ConditionOp,
    DeriveColumn,
    DeriveOperation,
    EditCells,
    FilterRows,
    Operation,
    ReshapeLonger,
    ReshapeWider,
    RowCondition,
    decode_value,
    encode_value,
    value_problem,
)
from pyr_stateplot.domain.transformation import TransformationKind

KINDS: dict[type, TransformationKind] = {
    EditCells: TransformationKind.CELL_EDIT,
    ChangeType: TransformationKind.TYPE_CHANGE,
    DeriveColumn: TransformationKind.DERIVE_COLUMN,
    FilterRows: TransformationKind.FILTER_ROWS,
    ReshapeLonger: TransformationKind.RESHAPE_LONGER,
    ReshapeWider: TransformationKind.RESHAPE_WIDER,
}

# Type changes that keep every value exactly (text is the way between other types).
_CONVERSIONS = {
    (DataType.INT64, DataType.FLOAT64),
    (DataType.FLOAT64, DataType.INT64),  # whole values only
    (DataType.DATE, DataType.DATETIME),  # at midnight
    (DataType.DATETIME, DataType.DATE),  # midnight values only
}


@dataclass(frozen=True)
class OperationPlan:
    kind: TransformationKind
    columns: tuple[ColumnSpec, ...]  # the output columns, in order
    origins: tuple[str | None, ...]  # the input column each output column comes from
    note: str | None
    new_dataset_name: str | None = None  # set when the output is a new dataset


def _refuse(message: str, problems: list[str] | None = None, action: str | None = None) -> None:
    raise TransformationError(message, problems or [message], user_action=action)


def _note(note: str | None, *, required: bool = False) -> str | None:
    cleaned = (note or "").strip() or None
    if required and cleaned is None:
        _refuse(
            "Give a reason; it is kept with the new version",
            action="Say why these rows are kept or removed.",
        )
    if cleaned is not None and len(cleaned) > MAX_DESCRIPTION_LENGTH:
        _refuse(f"The reason is longer than {MAX_DESCRIPTION_LENGTH} characters")
    return cleaned


def _spec(column: ColumnInfo, position: int, **changes: Any) -> ColumnSpec:
    spec = ColumnSpec(
        position,
        column.name,
        column.data_type,
        column.role,
        column.measurement_level,
        column.unit,
        column.description,
        levels=column.levels,
        date_format=column.date_format,
        limits=column.limits,
    )
    return replace(spec, **changes)


def _checked(specs: list[ColumnSpec]) -> tuple[ColumnSpec, ...]:
    return validate_column_specs(tuple(specs), len(specs))


class _Columns:
    def __init__(self, version: DatasetVersionInfo) -> None:
        self.version = version
        self.by_id = {column.column_id: column for column in version.columns}

    def get(self, column_id: str, what: str = "column") -> ColumnInfo:
        column = self.by_id.get(column_id)
        if column is None:
            _refuse(
                f"The {what} is not a column of {self.version.dataset_name} "
                f"version {self.version.version_number}",
                action="Reload the dataset and try again.",
            )
        assert column is not None
        return column


# --------------------------------------------------------------------------- plan
def plan(operation: Operation, version: DatasetVersionInfo) -> OperationPlan:
    """Check ``operation`` against ``version`` (its input); raise if it cannot be done."""
    if operation.source_version_id != version.dataset_version_id:
        _refuse("The operation names a different dataset version")
    columns = _Columns(version)
    if isinstance(operation, EditCells):
        return _plan_edits(operation, columns)
    if isinstance(operation, ChangeType):
        return _plan_type_change(operation, columns)
    if isinstance(operation, DeriveColumn):
        return _plan_derive(operation, columns)
    if isinstance(operation, FilterRows):
        return _plan_filter(operation, columns)
    if isinstance(operation, ReshapeLonger):
        return _plan_longer(operation, columns)
    return _plan_wider(operation, columns)


def _unchanged(columns: _Columns) -> tuple[tuple[ColumnSpec, ...], tuple[str | None, ...]]:
    version = columns.version
    specs = tuple(_spec(c, i) for i, c in enumerate(version.columns))
    return specs, tuple(c.column_id for c in version.columns)


def _plan_edits(operation: EditCells, columns: _Columns) -> OperationPlan:
    if not operation.edits:
        _refuse("No cell was changed, so no new version was made")
    if len(operation.edits) > MAX_EDITS:
        _refuse(f"At most {MAX_EDITS:,} cells can be changed in one version")
    problems: list[str] = []
    seen: set[tuple[int, str]] = set()
    rows = columns.version.row_count
    for edit in operation.edits:
        column = columns.get(edit.column_id)
        if type(edit.row) is not int or not 0 <= edit.row < rows:
            problems.append(f"row {edit.row!r} is not a row of the dataset")
            continue
        if (edit.row, edit.column_id) in seen:
            problems.append(f"{column.name!r} row {edit.row + 1} is changed twice")
        seen.add((edit.row, edit.column_id))
        problem = value_problem(edit.value, column)
        if problem is not None:
            problems.append(f"{problem} (row {edit.row + 1})")
    if problems:
        _refuse("Some cell values cannot be stored", problems)
    specs, origins = _unchanged(columns)
    return OperationPlan(TransformationKind.CELL_EDIT, specs, origins, _note(operation.note))


def _plan_type_change(operation: ChangeType, columns: _Columns) -> OperationPlan:
    column = columns.get(operation.column_id)
    try:
        target = DataType(operation.to_type)
    except ValueError:
        _refuse(f"Unknown type {operation.to_type!r}")
    source = column.data_type
    if target is source:
        _refuse(f"{column.name!r} is already stored as that type")
    if source is not DataType.STRING and target is not DataType.STRING:
        if (source, target) not in _CONVERSIONS:
            _refuse(
                f"{column.name!r} cannot be changed directly from {source} to {target}",
                action="Change it to text first if that is really meant; every value is kept.",
            )
    date_format = operation.date_format
    if target in TEMPORAL_TYPES and source in TEMPORAL_TYPES:
        date_format = column.date_format
    specs, origins = _unchanged(columns)
    changed = list(specs)
    changed[column.position] = replace(
        specs[column.position],
        data_type=target,
        date_format=date_format if target in TEMPORAL_TYPES else None,
        measurement_level=operation.measurement_level,
        levels=operation.levels,
        limits=operation.limits,
    )
    return OperationPlan(
        TransformationKind.TYPE_CHANGE, _checked(changed), origins, _note(operation.note)
    )


def _plan_derive(operation: DeriveColumn, columns: _Columns) -> OperationPlan:
    try:
        kind = DeriveOperation(operation.operation)
    except ValueError:
        _refuse(f"Unknown calculation {operation.operation!r}")
    first = columns.get(operation.column_id)
    operands = [first]
    if kind in ARITHMETIC:
        has_column = operation.other_column_id is not None
        has_constant = operation.constant is not None
        if has_column == has_constant:
            _refuse("Choose a second column or a number, not both")
        if has_column:
            operands.append(columns.get(operation.other_column_id or "", "second column"))
        else:
            constant = operation.constant
            if (
                isinstance(constant, bool)
                or not isinstance(constant, (int, float))
                or not math.isfinite(constant)
            ):
                _refuse("The number must be finite")
            if kind is DeriveOperation.DIVIDE and constant == 0:
                _refuse("Dividing by zero is not defined")
    elif operation.other_column_id is not None or operation.constant is not None:
        _refuse(f"{kind} uses one column only")
    for operand in operands:
        if operand.data_type not in NUMERIC_TYPES:
            _refuse(f"{operand.name!r} is not numeric, so it cannot be used in a calculation")
    specs, origins = _unchanged(columns)
    new = ColumnSpec(
        len(specs),
        operation.name,
        DataType.FLOAT64,
        operation.role,
        operation.measurement_level,
        operation.unit,
        operation.description,
    )
    return OperationPlan(
        TransformationKind.DERIVE_COLUMN,
        _checked([*specs, new]),
        (*origins, None),
        _note(operation.note),
    )


def condition_problem(condition: RowCondition, column: ColumnInfo) -> str | None:
    try:
        op = ConditionOp(condition.op)
    except ValueError:
        return f"unknown comparison {condition.op!r}"
    if op in MISSING_OPS:
        return None if condition.value is None else f"{op} takes no value"
    if condition.value is None:
        return f"{column.name!r} {op}: give a value"
    if op in ORDERING_OPS and not (
        column.data_type in NUMERIC_TYPES | TEMPORAL_TYPES
        or (column.measurement_level is MeasurementLevel.ORDINAL and column.levels is not None)
    ):
        return (
            f"{column.name!r} has no order, so only = and != apply (an ordinal column with "
            "levels, numbers and dates can be ordered)"
        )
    probe = replace(column, levels=None) if op in ORDERING_OPS else column
    return value_problem(condition.value, probe)


def _plan_filter(operation: FilterRows, columns: _Columns) -> OperationPlan:
    if not operation.conditions:
        _refuse("Add at least one condition")
    if len(operation.conditions) > MAX_CONDITIONS:
        _refuse(f"At most {MAX_CONDITIONS} conditions")
    if type(operation.keep) is not bool:
        _refuse("Say whether matching rows are kept or removed")
    problems = []
    for condition in operation.conditions:
        problem = condition_problem(condition, columns.get(condition.column_id))
        if problem is not None:
            problems.append(problem)
    if problems:
        _refuse("Some conditions cannot be used", problems)
    note = _note(operation.note, required=True)
    specs, origins = _unchanged(columns)
    return OperationPlan(TransformationKind.FILTER_ROWS, specs, origins, note)


def _ids(columns: _Columns, ids: tuple[str, ...], what: str) -> list[ColumnInfo]:
    found = [columns.get(column_id, what) for column_id in ids]
    if len({c.column_id for c in found}) != len(found):
        _refuse(f"A column is chosen twice as {what}")
    return found


def _plan_longer(operation: ReshapeLonger, columns: _Columns) -> OperationPlan:
    name = validate_dataset_name(operation.dataset_name)
    ids = _ids(columns, operation.id_column_ids, "an identifier")
    values = _ids(columns, operation.value_column_ids, "a value column")
    if len(values) < 2:
        _refuse("Choose at least two value columns")
    if {c.column_id for c in ids} & {c.column_id for c in values}:
        _refuse("A column cannot be both an identifier and a value column")
    first = values[0]
    problems = []
    for other in values[1:]:
        for label, attribute in (
            ("type", "data_type"),
            ("unit", "unit"),
            ("measurement level", "measurement_level"),
            ("levels", "levels"),
            ("limits", "limits"),
            ("date format", "date_format"),
        ):
            if getattr(other, attribute) != getattr(first, attribute):
                problems.append(
                    f"{other.name!r} and {first.name!r} differ in {label}: "
                    f"{getattr(other, attribute)!r} and {getattr(first, attribute)!r}"
                )
    if problems:
        _refuse(
            "The value columns must hold the same kind of measurement",
            problems,
            "Revise the column details first so they agree, or choose other columns.",
        )
    specs = [_spec(c, i) for i, c in enumerate(ids)]
    specs.append(
        ColumnSpec(
            len(specs),
            operation.names_to,
            DataType.STRING,
            ColumnRole.FACTOR,
            MeasurementLevel.NOMINAL,
            levels=tuple(c.name for c in values),
        )
    )
    specs.append(
        _spec(first, len(specs), name=operation.values_to, description=None, role=first.role)
    )
    origins = (*(c.column_id for c in ids), None, None)
    return OperationPlan(
        TransformationKind.RESHAPE_LONGER, _checked(specs), origins, _note(operation.note), name
    )


def _plan_wider(operation: ReshapeWider, columns: _Columns) -> OperationPlan:
    """Checks what can be known before reading values; the new columns follow from them."""
    name = validate_dataset_name(operation.dataset_name)
    ids = _ids(columns, operation.id_column_ids, "an identifier")
    if not ids:
        _refuse("Choose at least one identifier column")
    names_from = columns.get(operation.names_from_column_id, "names column")
    values_from = columns.get(operation.values_from_column_id, "values column")
    chosen = {c.column_id for c in ids}
    if names_from.column_id in chosen or values_from.column_id in chosen:
        _refuse("The names and values columns cannot also be identifiers")
    if names_from.column_id == values_from.column_id:
        _refuse("Choose different columns for the names and the values")
    if names_from.data_type not in (DataType.STRING, DataType.INT64):
        _refuse(f"{names_from.name!r} must hold text or whole numbers to name columns")
    specs = [_spec(c, i) for i, c in enumerate(ids)]
    return OperationPlan(
        TransformationKind.RESHAPE_WIDER,
        _checked(specs),
        tuple(c.column_id for c in ids),
        _note(operation.note),
        name,
    )


def wider_columns(
    operation: ReshapeWider, version: DatasetVersionInfo, names: list[str]
) -> tuple[tuple[ColumnSpec, ...], tuple[str | None, ...]]:
    """The full output columns of a wider reshape once the new column names are known."""
    base = plan(operation, version)
    values_from = _Columns(version).get(operation.values_from_column_id)
    specs = list(base.columns)
    for name in names:
        specs.append(_spec(values_from, len(specs), name=name, description=None))
    return _checked(specs), (*base.origins, *([values_from.column_id] * len(names)))


# ------------------------------------------------------------------ parameters
def to_parameters(operation: Operation) -> dict[str, Any]:
    """The operation as JSON-ready parameters (without the input version, kept separately)."""
    if isinstance(operation, EditCells):
        return {
            "edits": [
                {"row": e.row, "column_id": e.column_id, "value": encode_value(e.value)}
                for e in operation.edits
            ]
        }
    if isinstance(operation, ChangeType):
        return {
            "column_id": operation.column_id,
            "to_type": str(operation.to_type),
            "date_format": operation.date_format,
            "measurement_level": _text(operation.measurement_level),
            "levels": None if operation.levels is None else list(operation.levels),
            "limits": None if operation.limits is None else operation.limits.to_dict(),
        }
    if isinstance(operation, DeriveColumn):
        return {
            "name": operation.name,
            "calculation": str(operation.operation),
            "column_id": operation.column_id,
            "other_column_id": operation.other_column_id,
            "constant": operation.constant,
            "unit": operation.unit,
            "role": _text(operation.role),
            "measurement_level": _text(operation.measurement_level),
            "description": operation.description,
        }
    if isinstance(operation, FilterRows):
        return {
            "keep": operation.keep,
            "conditions": [
                {"column_id": c.column_id, "op": str(c.op), "value": encode_value(c.value)}
                for c in operation.conditions
            ],
        }
    if isinstance(operation, ReshapeLonger):
        return {
            "id_column_ids": list(operation.id_column_ids),
            "value_column_ids": list(operation.value_column_ids),
            "names_to": operation.names_to,
            "values_to": operation.values_to,
            "dataset_name": operation.dataset_name,
        }
    return {
        "id_column_ids": list(operation.id_column_ids),
        "names_from_column_id": operation.names_from_column_id,
        "values_from_column_id": operation.values_from_column_id,
        "dataset_name": operation.dataset_name,
    }


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def from_parameters(
    kind: TransformationKind, parameters: dict[str, Any], version: DatasetVersionInfo
) -> Operation:
    """Rebuild the operation from its record; ``version`` is its input."""
    p = parameters
    source = version.dataset_version_id
    note = p.get("note")
    types = {c.column_id: c.data_type for c in version.columns}

    def typed(column_id: str, raw: object) -> object:
        if column_id not in types:
            raise TransformationError("The record names a column the input does not have")
        return decode_value(raw, types[column_id])

    def optional(enum: type, raw: object) -> Any:
        return None if raw is None else enum(raw)

    if kind is TransformationKind.CELL_EDIT:
        edits = tuple(
            CellEdit(e["row"], e["column_id"], typed(e["column_id"], e["value"]))
            for e in p["edits"]
        )
        return EditCells(source, edits, note)
    if kind is TransformationKind.TYPE_CHANGE:
        limits = p.get("limits")
        return ChangeType(
            source,
            p["column_id"],
            DataType(p["to_type"]),
            p.get("date_format"),
            optional(MeasurementLevel, p.get("measurement_level")),
            None if p.get("levels") is None else tuple(p["levels"]),
            None if limits is None else ColumnLimits(**limits),
            note,
        )
    if kind is TransformationKind.DERIVE_COLUMN:
        return DeriveColumn(
            source,
            p["name"],
            DeriveOperation(p["calculation"]),
            p["column_id"],
            p.get("other_column_id"),
            p.get("constant"),
            p.get("unit"),
            optional(ColumnRole, p.get("role")),
            optional(MeasurementLevel, p.get("measurement_level")),
            p.get("description"),
            note,
        )
    if kind is TransformationKind.FILTER_ROWS:
        conditions = tuple(
            RowCondition(c["column_id"], ConditionOp(c["op"]), typed(c["column_id"], c["value"]))
            for c in p["conditions"]
        )
        return FilterRows(source, conditions, p["keep"], note or "")
    if kind is TransformationKind.RESHAPE_LONGER:
        return ReshapeLonger(
            source,
            tuple(p["id_column_ids"]),
            tuple(p["value_column_ids"]),
            p["names_to"],
            p["values_to"],
            p["dataset_name"],
            note,
        )
    if kind is TransformationKind.RESHAPE_WIDER:
        return ReshapeWider(
            source,
            tuple(p["id_column_ids"]),
            p["names_from_column_id"],
            p["values_from_column_id"],
            p["dataset_name"],
            note,
        )
    raise TransformationError(f"A {kind} record cannot be run as an operation")


def describe(kind: TransformationKind) -> str:
    return {
        TransformationKind.IMPORT: "Import",
        TransformationKind.METADATA_REVISION: "Column details revised",
        TransformationKind.UNRECORDED: "Not recorded",
        TransformationKind.CELL_EDIT: "Cells edited",
        TransformationKind.TYPE_CHANGE: "Column type changed",
        TransformationKind.DERIVE_COLUMN: "Column calculated",
        TransformationKind.FILTER_ROWS: "Rows filtered",
        TransformationKind.RESHAPE_LONGER: "Reshaped wide to long",
        TransformationKind.RESHAPE_WIDER: "Reshaped long to wide",
    }[kind]
