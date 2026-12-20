"""M3 exit gate: every edit and transformation is reproducible from its record (ADR-018).

Each version is re-made from its stored record alone: the operation is rebuilt from the
recorded parameters, run on the recorded input (for an import, the preserved original
file) and compared with the stored version, column by column and value by value. A
changed record, a damaged file or a missing input is reported, never passed.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3

import pyarrow as pa
import pytest

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.domain.dataset import (
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    MeasurementLevel,
    SourceFormat,
)
from pyr_stateplot.domain.operations import (
    CellEdit,
    ChangeType,
    ConditionOp,
    DeriveColumn,
    DeriveOperation,
    EditCells,
    FilterRows,
    ReshapeLonger,
    ReshapeWider,
    RowCondition,
)
from pyr_stateplot.domain.transformation import ReproductionStatus, TransformationKind
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.transform.compare import compare_results, compare_tables
from tests.fixtures.projects import DATABASE_FILE
from tests.integration.test_data_model_store import Project

CSV_NA = ImportOptions(SourceFormat.DELIMITED, missing_tokens=("NA",))
SEMICOLON = ImportOptions(SourceFormat.DELIMITED, delimiter=";", decimal_separator=",")


def ids(version):
    return {c.name: c.column_id for c in version.columns}


@pytest.fixture
def project(tmp_path):
    p = Project(tmp_path)
    yield p
    p.session.close()


@pytest.fixture
def chain(project):
    """One version of every kind, each made from the one before."""
    t = project.datasets.transform
    s = project.session
    v = {"import": project.import_visits()}
    v["metadata_revision"] = project.revise(v["import"], conc={"description": "plasma"})
    c = ids(v["metadata_revision"])
    v["cell_edit"] = t(
        s,
        EditCells(
            v["metadata_revision"].dataset_version_id,
            (CellEdit(0, c["conc"], 0.25), CellEdit(3, c["conc"], 0.4)),
            "re-read from the instrument file",
        ),
    )
    c = ids(v["cell_edit"])
    v["type_change"] = t(
        s,
        ChangeType(
            v["cell_edit"].dataset_version_id,
            c["score"],
            DataType.FLOAT64,
            measurement_level=MeasurementLevel.INTERVAL,
        ),
    )
    c = ids(v["type_change"])
    v["derive_column"] = t(
        s,
        DeriveColumn(
            v["type_change"].dataset_version_id,
            "log_conc",
            DeriveOperation.LOG,
            c["conc"],
            measurement_level=MeasurementLevel.INTERVAL,
        ),
    )
    c = ids(v["derive_column"])
    v["standardise"] = t(
        s,
        DeriveColumn(
            v["derive_column"].dataset_version_id, "z", DeriveOperation.STANDARDISE, c["conc"]
        ),
    )
    c = ids(v["standardise"])
    v["filter_rows"] = t(
        s,
        FilterRows(
            v["standardise"].dataset_version_id,
            (RowCondition(c["dose"], ConditionOp.EQUAL, "high"),),
            False,
            "the high dose arm stopped early",
        ),
    )
    c = ids(v["filter_rows"])
    v["reshape_longer"] = t(
        s,
        ReshapeLonger(
            v["filter_rows"].dataset_version_id,
            (c["unit"], c["dose"]),
            (c["log_conc"], c["score"]),
            "measure",
            "value",
            "Long",
        ),
    )
    c = ids(v["reshape_longer"])
    v["reshape_wider"] = t(
        s,
        ReshapeWider(
            v["reshape_longer"].dataset_version_id,
            (c["unit"],),
            c["measure"],
            c["value"],
            "Wide",
        ),
    )
    return v


def test_every_kind_of_version_reproduces_exactly_from_its_record(project, chain):
    kinds = set()
    for label, version in chain.items():
        result = project.datasets.reproduce(project.session, version.dataset_version_id)
        assert result.status is ReproductionStatus.REPRODUCED, (label, result.differences)
        assert result.exact, label
        assert result.differences == ()
        kinds.add(result.kind)
    assert kinds == {
        TransformationKind.IMPORT,
        TransformationKind.METADATA_REVISION,
        TransformationKind.CELL_EDIT,
        TransformationKind.TYPE_CHANGE,
        TransformationKind.DERIVE_COLUMN,
        TransformationKind.FILTER_ROWS,
        TransformationKind.RESHAPE_LONGER,
        TransformationKind.RESHAPE_WIDER,
    }


@pytest.mark.parametrize(
    "name, options",
    [
        ("reference_groups.csv", ImportOptions(SourceFormat.DELIMITED)),
        ("reference_groups.xlsx", ImportOptions(SourceFormat.XLSX)),
        ("missing_response_token.csv", CSV_NA),
        ("reference_semicolon_comma.csv", SEMICOLON),
        ("blank_columns.xlsx", ImportOptions(SourceFormat.XLSX)),
    ],
)  # fmt: skip
def test_imports_reproduce_from_the_preserved_original(tmp_path, data_files, name, options):
    """The import is re-read from the stored copy with the recorded options and columns."""
    from tests.fixtures.projects import make_service

    projects = make_service()
    root = tmp_path / "P"
    projects.create_project(root, "P", None)
    datasets = DatasetService(FileSystemDatasetStore)
    with projects.open_project(root) as session:
        preview = datasets.preview_import(session, data_files[name], options)
        specs = list(preview.suggested_specs())
        if name == "blank_columns.xlsx":  # leave the blank columns out, explicitly
            specs = [
                dataclasses.replace(s, include=False) if s.name.startswith("column_") else s
                for s in specs
            ]
        request = ImportRequest(
            data_files[name], preview.options, tuple(specs), "Data", None, preview.sha256
        )
        version = datasets.import_dataset(session, request)
        result = datasets.reproduce(session, version.dataset_version_id)
    assert result.status is ReproductionStatus.REPRODUCED, result.differences
    assert result.exact


def drop_trigger(project, name):
    conn = sqlite3.connect(project.root / DATABASE_FILE)
    try:
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
        conn.execute(f"DROP TRIGGER {name}")
        conn.commit()
    finally:
        conn.close()
    return sql


def tamper(project, version_id, change):
    """Change a stored record as a damaged or hand-edited database would."""
    restore = drop_trigger(project, "transformations_no_update")
    conn = sqlite3.connect(project.root / DATABASE_FILE)
    try:
        (raw,) = conn.execute(
            "SELECT parameters_json FROM transformations WHERE output_dataset_version_id = ?",
            (version_id,),
        ).fetchone()
        parameters = json.loads(raw)
        change(parameters)
        conn.execute(
            "UPDATE transformations SET parameters_json = ? WHERE output_dataset_version_id = ?",
            (json.dumps(parameters), version_id),
        )
        conn.execute(restore)
        conn.commit()
    finally:
        conn.close()


@pytest.mark.parametrize(
    "label, change, expected",
    [
        (
            "filter_rows",
            lambda p: p["conditions"][0].update(value="low"),
            "2 rows instead of the stored 3",
        ),
        ("filter_rows", lambda p: p["results"].update(removed_rows=5), "results.removed_rows"),
        ("cell_edit", lambda p: p["edits"][0].update(value=0.26), "column 'conc'"),
        ("cell_edit", lambda p: p["results"]["before"].__setitem__(0, 9.9), "results.before[0]"),
        ("derive_column", lambda p: p.update(calculation="log10"), "column 'log_conc'"),
        ("derive_column", lambda p: p.update(unit="mg"), "unit 'mg' instead of None"),
        ("type_change", lambda p: p.update(measurement_level="ratio"), "measurement level"),
        ("reshape_longer", lambda p: p["value_column_ids"].reverse(), "values differ"),
        ("standardise", lambda p: p["results"].update(mean=0.5), "results.mean"),
        ("metadata_revision", lambda p: p["changes"][0].update(after="serum"), "description"),
    ],
)
def test_a_changed_record_is_reported_as_different(project, chain, label, change, expected):
    version_id = chain[label].dataset_version_id
    tamper(project, version_id, change)
    result = project.datasets.reproduce(project.session, version_id)
    assert result.status is ReproductionStatus.DIFFERENT
    assert any(expected in d for d in result.differences), result.differences


def test_a_record_that_no_longer_runs_is_reported_as_different(project, chain):
    version_id = chain["derive_column"].dataset_version_id
    column_id = ids(chain["type_change"])["unit"]
    tamper(project, version_id, lambda p: p.update(column_id=column_id))
    result = project.datasets.reproduce(project.session, version_id)
    assert result.status is ReproductionStatus.DIFFERENT
    assert "refused" in result.message and "not numeric" in result.message


def test_missing_or_damaged_inputs_are_not_reproducible(project, chain):
    version = chain["import"]
    raw = project.root / version.raw_file.relative_path
    raw.write_bytes(raw.read_bytes() + b"U99,low,1,,,\n")
    result = project.datasets.reproduce(project.session, version.dataset_version_id)
    assert result.status is ReproductionStatus.NOT_REPRODUCIBLE
    assert "original file no longer matches its checksum" in result.message
    raw.unlink()
    result = project.datasets.reproduce(project.session, version.dataset_version_id)
    assert "original file is missing" in result.message

    derived = project.root / chain["filter_rows"].relative_path
    derived.write_bytes(derived.read_bytes()[:-10])
    result = project.datasets.reproduce(project.session, chain["filter_rows"].dataset_version_id)
    assert result.status is ReproductionStatus.NOT_REPRODUCIBLE
    assert "checksum" in result.message
    # The next version's input is the damaged file, so it cannot be re-made either.
    result = project.datasets.reproduce(project.session, chain["reshape_longer"].dataset_version_id)
    assert result.status is ReproductionStatus.NOT_REPRODUCIBLE


def test_an_unrecorded_version_is_not_reproducible(project, chain):
    version_id = chain["import"].dataset_version_id
    restore = drop_trigger(project, "transformations_no_update")
    conn = sqlite3.connect(project.root / DATABASE_FILE)
    try:
        conn.execute(
            "UPDATE transformations SET kind = 'unrecorded' WHERE output_dataset_version_id = ?",
            (version_id,),
        )
        conn.execute(restore)
        conn.commit()
    finally:
        conn.close()
    result = project.datasets.reproduce(project.session, version_id)
    assert result.status is ReproductionStatus.NOT_REPRODUCIBLE
    assert "No operation was recorded" in result.message


def test_decimal_values_may_agree_within_the_tolerance_but_not_beyond():
    stored = pa.table({"x": [1.0, 2.5, None], "y": ["a", "b", "c"]})
    last_digit = pa.table({"x": [1.0, 2.5000000000000004, None], "y": ["a", "b", "c"]})
    differences, exact = compare_tables(stored, last_digit)
    assert differences == [] and exact is False
    far = pa.table({"x": [1.0, 2.5000001, None], "y": ["a", "b", "c"]})
    assert compare_tables(stored, far)[0] == ["column 'x': values differ from row 2"]
    moved = pa.table({"x": [1.0, None, 2.5], "y": ["a", "b", "c"]})
    assert compare_tables(stored, moved)[0] == ["column 'x': values differ from row 2"]
    text = pa.table({"x": [1.0, 2.5, None], "y": ["a", "B", "c"]})
    assert compare_tables(stored, text)[0] == ["column 'y': values differ from row 2"]
    assert compare_tables(stored, stored) == ([], True)
    assert compare_results({"mean": 0.1, "n": 3}, {"mean": 0.1 + 1e-18, "n": 3}) == ([], True)
    assert compare_results({"mean": 0.1}, {"mean": 0.10000000000000003})[1] is False
    assert compare_results({"n": 3}, {"n": 3.0})[0] == ["results.n: 3.0 instead of 3"]


def test_the_first_role_survives_the_reshape_and_is_checked(project, chain):
    long = chain["reshape_longer"]
    by_name = {c.name: c for c in long.columns}
    assert by_name["measure"].role is ColumnRole.FACTOR
    assert by_name["measure"].levels == ("log_conc", "score")
