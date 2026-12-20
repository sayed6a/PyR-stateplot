"""SQL for experiments, units, conditions, assignments, mappings and validations.

Units and assignments are stored only in ``experimental_units`` and
``unit_conditions`` (one row per unit, one row per assignment); the
experiment's ``configuration_json`` holds design-level settings. Designs are
rebuilt from those rows, so a reopened project shows exactly what is stored.

Conditions are unique per factor (schema 8, ADR-019). An assignment to a level of a
within-unit factor is stored with ``assignment_role = 'within_unit'`` (the unit is
measured under it), otherwise ``'assigned'``. A matched unit's pair label is kept in
the unit's ``metadata_json``.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from typing import Any

from pyr_stateplot.domain.errors import ExperimentNotFoundError
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignIssue,
    DesignRole,
    DesignType,
    DesignValidation,
    ExperimentDesign,
    ExperimentInfo,
    Factor,
    FactorKind,
    MappingInfo,
    PairingKind,
    StoredValidation,
    UnitDeclaration,
    ValidationStatus,
)
from pyr_stateplot.shared.ids import new_id


def _json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


def experiment_name_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM experiments WHERE lower(name) = lower(?)", (name,)).fetchone()
    return row is not None


def insert_experiment(
    conn: sqlite3.Connection, project: str, design: ExperimentDesign, now: str
) -> ExperimentInfo:
    experiment_id = new_id()
    conn.execute(
        "INSERT INTO experiments (experiment_id, project_id, name, design_type, "
        "configuration_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            experiment_id,
            project,
            design.name,
            str(design.design_type),
            _json({**design.configuration(), "description": design.description}),
            now,
        ),
    )
    condition_ids: dict[tuple[str, str], str] = {}
    roles: dict[str, str] = {}
    for factor in design.factors:
        roles[factor.name] = "within_unit" if factor.kind is FactorKind.WITHIN_UNITS else "assigned"
        for position, level in enumerate(factor.levels):
            condition_id = new_id()
            conn.execute(
                "INSERT INTO conditions (condition_id, experiment_id, factor_name, "
                "condition_name, condition_type, metadata_json) "
                "VALUES (?, ?, ?, ?, 'factor_level', ?)",
                (
                    condition_id,
                    experiment_id,
                    factor.name,
                    level,
                    _json(
                        {
                            "factor": factor.name,
                            "position": position,
                            "reference": level == factor.reference_level,
                        }
                    ),
                ),
            )
            condition_ids[(factor.name, level)] = condition_id
    unit_ids: dict[str, str] = {}
    for position, unit in enumerate(design.units):
        unit_id = new_id()
        conn.execute(
            "INSERT INTO experimental_units (unit_id, experiment_id, external_unit_label, "
            "unit_type, parent_unit_id, metadata_json) VALUES (?, ?, ?, ?, NULL, ?)",
            (
                unit_id,
                experiment_id,
                unit.label,
                design.unit_type,
                _json(
                    {"position": position, "replicate_role": design.replicate_role}
                    | ({} if unit.pair is None else {"pair": unit.pair})
                ),
            ),
        )
        unit_ids[unit.label] = unit_id
        for factor, level in unit.assignments:
            conn.execute(
                "INSERT INTO unit_conditions (unit_id, condition_id, assignment_role) "
                "VALUES (?, ?, ?)",
                (unit_id, condition_ids[(factor, level)], roles[factor]),
            )
    return ExperimentInfo(experiment_id, design, now, unit_ids, condition_ids)


def load_experiment(conn: sqlite3.Connection, experiment_id: str) -> ExperimentInfo:
    row = conn.execute(
        "SELECT name, design_type, configuration_json, created_at FROM experiments "
        "WHERE experiment_id = ?",
        (experiment_id,),
    ).fetchone()
    if row is None:
        raise ExperimentNotFoundError(f"No experiment {experiment_id!r} in this project")
    config = json.loads(row[2])
    levels: dict[str, list[tuple[int, str]]] = defaultdict(list)
    condition_ids: dict[tuple[str, str], str] = {}
    by_condition: dict[str, tuple[str, str]] = {}
    for condition_id, factor, name, metadata in conn.execute(
        "SELECT condition_id, factor_name, condition_name, metadata_json FROM conditions "
        "WHERE experiment_id = ?",
        (experiment_id,),
    ):
        levels[factor].append((json.loads(metadata)["position"], name))
        condition_ids[(factor, name)] = condition_id
        by_condition[condition_id] = (factor, name)
    factors = tuple(
        Factor(
            f["name"],
            tuple(name for _, name in sorted(levels.get(f["name"], []))),
            f.get("reference_level"),
            FactorKind(f.get("kind", FactorKind.BETWEEN_UNITS)),
        )
        for f in config["factors"]
    )
    assignments: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for unit_id, condition_id in conn.execute(
        "SELECT uc.unit_id, uc.condition_id FROM unit_conditions uc JOIN experimental_units u "
        "ON u.unit_id = uc.unit_id WHERE u.experiment_id = ? ORDER BY uc.rowid",
        (experiment_id,),
    ):
        assignments[unit_id].append(by_condition[condition_id])
    units = []
    unit_ids: dict[str, str] = {}
    for unit_id, label, metadata in conn.execute(
        "SELECT unit_id, external_unit_label, metadata_json FROM experimental_units "
        "WHERE experiment_id = ?",
        (experiment_id,),
    ):
        meta = json.loads(metadata)
        unit = UnitDeclaration(label, tuple(assignments[unit_id]), meta.get("pair"))
        units.append((meta.get("position", 0), unit))
        unit_ids[label] = unit_id
    design = ExperimentDesign(
        name=row[0],
        design_type=DesignType(row[1]),
        factors=factors,
        units=tuple(unit for _, unit in sorted(units, key=lambda item: item[0])),
        unit_type=config["unit_type"],
        replicate_role=config["replicate_role"],
        independence_confirmed=config["independence_confirmed"],
        observations_per_unit=config["observations_per_unit"],
        description=config.get("description"),
        # design schema 1 had no pairing
        pairing=PairingKind(config["pairing"]) if config.get("pairing") else None,
    )
    return ExperimentInfo(experiment_id, design, row[3], unit_ids, condition_ids)


def experiment_ids(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT experiment_id FROM experiments ORDER BY created_at")]


# ----------------------------------------------------------------------- mappings
def link_dataset(conn: sqlite3.Connection, experiment_id: str, dataset_version_id: str) -> None:
    conn.execute(
        "UPDATE datasets SET experiment_id = ? WHERE experiment_id IS NULL AND dataset_id = "
        "(SELECT dataset_id FROM dataset_versions WHERE dataset_version_id = ?)",
        (experiment_id, dataset_version_id),
    )


def insert_mapping(
    conn: sqlite3.Connection, experiment_id: str, mapping: DatasetMapping, now: str
) -> MappingInfo:
    mapping_id = new_id()
    link_dataset(conn, experiment_id, mapping.dataset_version_id)
    conn.execute(
        "INSERT INTO design_mappings (mapping_id, experiment_id, dataset_version_id, created_at) "
        "VALUES (?, ?, ?, ?)",
        (mapping_id, experiment_id, mapping.dataset_version_id, now),
    )
    for column_id, role, factor in mapping.column_roles():
        conn.execute(
            "INSERT INTO design_mapping_columns (mapping_id, dataset_version_id, column_id, "
            "design_role, factor_name) VALUES (?, ?, ?, ?, ?)",
            (mapping_id, mapping.dataset_version_id, column_id, str(role), factor),
        )
    return MappingInfo(mapping_id, experiment_id, mapping, now)


def load_mappings(conn: sqlite3.Connection, experiment_id: str) -> list[MappingInfo]:
    result = []
    for mapping_id, version_id, created_at in conn.execute(
        "SELECT mapping_id, dataset_version_id, created_at FROM design_mappings "
        "WHERE experiment_id = ? ORDER BY created_at",
        (experiment_id,),
    ).fetchall():
        unit = ""
        pair: str | None = None
        factors: list[tuple[str, str]] = []
        outcomes: list[str] = []
        for column_id, role, factor in conn.execute(
            "SELECT column_id, design_role, factor_name FROM design_mapping_columns "
            "WHERE mapping_id = ? ORDER BY rowid",
            (mapping_id,),
        ):
            if role == DesignRole.EXPERIMENTAL_UNIT:
                unit = column_id
            elif role == DesignRole.PAIR:
                pair = column_id
            elif role == DesignRole.FACTOR:
                factors.append((factor, column_id))
            else:
                outcomes.append(column_id)
        mapping = DatasetMapping(version_id, unit, tuple(factors), tuple(outcomes), pair)
        result.append(MappingInfo(mapping_id, experiment_id, mapping, created_at))
    return result


def column_versions(conn: sqlite3.Connection, column_ids: list[str]) -> dict[str, str]:
    found = {}
    for column_id in column_ids:
        row = conn.execute(
            "SELECT dataset_version_id FROM dataset_columns WHERE column_id = ?", (column_id,)
        ).fetchone()
        if row is not None:
            found[column_id] = row[0]
    return found


# -------------------------------------------------------------------- validations
def insert_validation(
    conn: sqlite3.Connection,
    experiment_id: str,
    mapping: MappingInfo,
    validation: DesignValidation,
    now: str,
) -> StoredValidation:
    validation_id = new_id()
    result = {
        "issues": [i.to_dict() for i in validation.issues],
        "summary": validation.summary,
    }
    conn.execute(
        "INSERT INTO design_validations (validation_id, experiment_id, mapping_id, "
        "dataset_version_id, status, error_count, warning_count, result_json, "
        "validator_version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            validation_id,
            experiment_id,
            mapping.mapping_id,
            mapping.mapping.dataset_version_id,
            str(validation.status),
            len(validation.errors),
            len(validation.warnings),
            _json(result),
            validation.validator_version,
            now,
        ),
    )
    return StoredValidation(
        validation_id,
        experiment_id,
        mapping.mapping_id,
        mapping.mapping.dataset_version_id,
        validation,
        now,
    )


def latest_validation(
    conn: sqlite3.Connection, experiment_id: str, dataset_version_id: str
) -> StoredValidation | None:
    row = conn.execute(
        "SELECT validation_id, mapping_id, status, result_json, validator_version, created_at "
        "FROM design_validations WHERE experiment_id = ? AND dataset_version_id = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (experiment_id, dataset_version_id),
    ).fetchone()
    if row is None:
        return None
    result = json.loads(row[3])
    validation = DesignValidation(
        ValidationStatus(row[2]),
        tuple(DesignIssue.from_dict(i) for i in result["issues"]),
        result["summary"],
        row[4],
    )
    return StoredValidation(row[0], experiment_id, row[1], dataset_version_id, validation, row[5])
