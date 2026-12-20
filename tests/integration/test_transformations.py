"""M3 edits and transformations: stored as new versions, refused when inexact (ADR-018)."""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3

import pyarrow.parquet as pq
import pytest

from pyr_stateplot.domain.dataset import ColumnLimits, ColumnRole, DataType, MeasurementLevel
from pyr_stateplot.domain.errors import DuplicateDatasetNameError, TransformationError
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
from pyr_stateplot.domain.transformation import TransformationKind
from pyr_stateplot.infrastructure.database import dataset_repository
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from tests.integration.test_data_model_store import Project


@pytest.fixture
def project(tmp_path):
    p = Project(tmp_path)
    yield p
    p.session.close()


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def column(version, name):
    return next(c for c in version.columns if c.name == name)


def values(project, version, name):
    position = column(version, name).position
    return [row[position] for row in project.read(version.dataset_version_id)]


def transform(project, operation):
    return project.datasets.transform(project.session, operation)


def refused(project, operation, match):
    """The operation is refused; ``match`` is found in the message or one of the problems."""
    with pytest.raises(TransformationError) as caught:
        transform(project, operation)
    error = caught.value
    assert any(re.search(match, text) for text in [error.message, *error.problems]), error
    return error


def test_cell_edits_make_a_new_version_and_leave_the_input_unchanged(project):
    v1 = project.import_visits()
    original_sha = sha256_file(project.root / v1.relative_path)
    c = ids(v1)
    v2 = transform(
        project,
        EditCells(
            v1.dataset_version_id,
            (
                CellEdit(0, c["conc"], 0.15),
                CellEdit(2, c["visit"], dt.date(2026, 2, 3)),
                CellEdit(3, c["dose"], None),  # set to missing explicitly
            ),
            "transcription errors checked against the lab book",
        ),
    )
    assert (v2.dataset_id, v2.version_number) == (v1.dataset_id, 2)
    assert v2.relative_path.startswith("data/derived/") and v2.relative_path != v1.relative_path
    assert v2.source_dataset_version_id == v1.dataset_version_id
    assert v2.raw_file == v1.raw_file  # the original file it all came from
    assert values(project, v2, "conc") == [0.15, 0.8, 1.5, None]
    assert values(project, v2, "visit")[2] == dt.date(2026, 2, 3)
    assert values(project, v2, "dose") == ["low", "high", "medium", None]
    assert values(project, v1, "conc") == [0.12, 0.8, 1.5, None]
    assert sha256_file(project.root / v1.relative_path) == original_sha
    # Metadata carries over with new column IDs that point back to the input's.
    assert column(v2, "dose").levels == ("low", "medium", "high")
    assert column(v2, "conc").limits == ColumnLimits(0.05, 0.1, 2.0)
    assert column(v2, "conc").metadata["derived_from_column_id"] == c["conc"]
    assert column(v2, "conc").column_id != c["conc"]

    record = project.datasets.transformation_for(project.session, v2.dataset_version_id)
    assert record.kind is TransformationKind.CELL_EDIT
    assert [i.dataset_version_id for i in record.inputs] == [v1.dataset_version_id]
    assert record.parameters["note"] == "transcription errors checked against the lab book"
    assert record.parameters["edits"][1] == {
        "row": 2,
        "column_id": c["visit"],
        "value": "2026-02-03",
    }
    assert record.parameters["results"] == {
        "changed_cells": 3,
        "before": [0.12, "2026-02-01", "low"],
    }
    assert record.engine.keys() == {"pyarrow", "python"}
    events = project.rows(
        "SELECT event_payload_json FROM provenance_events WHERE event_type = 'dataset.transformed'"
    )
    assert json.loads(events[0][0])["kind"] == "cell_edit"
    manifest = json.loads((project.root / "manifest.json").read_text())
    assert v2.relative_path in {entry["path"] for entry in manifest["files"]}


def test_edits_are_checked_against_types_levels_and_rows(project):
    v1 = project.import_visits()
    c = ids(v1)
    error = refused(
        project,
        EditCells(
            v1.dataset_version_id,
            (
                CellEdit(0, c["dose"], "very high"),
                CellEdit(1, c["conc"], "0.5"),
                CellEdit(9, c["conc"], 1.0),
            ),
        ),
        "cannot be stored",
    )
    assert any("not one of the levels" in p for p in error.problems)
    assert any("'0.5' is not a valid finite decimal number" in p for p in error.problems)
    assert any("row 9 is not a row" in p for p in error.problems)
    refused(
        project,
        EditCells(v1.dataset_version_id, (CellEdit(0, c["conc"], 0.12),)),
        "already holds that value",
    )
    v2 = transform(project, EditCells(v1.dataset_version_id, (CellEdit(0, c["conc"], 0.2),)))
    error = refused(
        project,
        EditCells(v1.dataset_version_id, (CellEdit(0, c["conc"], 0.3),)),
        "not the latest",
    )
    assert error.code == "not_latest_version"
    assert v2.version_number == 2


def test_type_changes_keep_every_value_or_are_refused(project):
    v1 = project.import_visits()
    c = ids(v1)
    as_text = transform(
        project,
        ChangeType(
            v1.dataset_version_id,
            c["taken_at"],
            DataType.STRING,
        ),
    )
    assert values(project, as_text, "taken_at") == [
        "2026-01-05 08:30:00",
        "2026-01-31 17:05:09.250000",
        None,
        "2026-02-02 00:00:00",
    ]
    t = ids(as_text)
    back = transform(
        project,
        ChangeType(as_text.dataset_version_id, t["taken_at"], DataType.DATETIME, "YYYY-MM-DD"),
    )
    assert values(project, back, "taken_at") == values(project, v1, "taken_at")
    b = ids(back)
    error = refused(
        project,
        ChangeType(back.dataset_version_id, b["taken_at"], DataType.DATE),
        "time of day",
    )
    assert "(row 1)" in error.problems[0]
    error = refused(
        project,
        ChangeType(back.dataset_version_id, b["conc"], DataType.INT64),
        "not whole numbers; nothing is rounded",
    )
    assert "0.12" in error.problems[0]
    refused(
        project,
        ChangeType(back.dataset_version_id, b["visit"], DataType.FLOAT64),
        "cannot be changed directly",
    )
    # Limits stay only if given again; a text column cannot hold them.
    with pytest.raises(Exception, match="limits need a numeric column"):
        transform(
            project,
            ChangeType(
                back.dataset_version_id,
                b["conc"],
                DataType.STRING,
                limits=ColumnLimits(0.05, 0.1, 2.0),
            ),
        )
    score_float = transform(
        project,
        ChangeType(
            back.dataset_version_id,
            b["score"],
            DataType.FLOAT64,
            measurement_level=MeasurementLevel.INTERVAL,
        ),
    )
    assert values(project, score_float, "score") == [1.0, 3.0, 2.0, 1.0]
    assert column(score_float, "score").levels is None
    # Whole numbers beyond 2**53 have no exact decimal: refused, never rounded.
    score_int = transform(
        project,
        ChangeType(score_float.dataset_version_id, ids(score_float)["score"], DataType.INT64),
    )
    big = transform(
        project,
        EditCells(score_int.dataset_version_id, (CellEdit(2, ids(score_int)["score"], 2**53 + 1),)),
    )
    error = refused(
        project,
        ChangeType(big.dataset_version_id, ids(big)["score"], DataType.FLOAT64),
        "too large to be exact decimals",
    )
    assert "(row 3)" in error.problems[0]


def test_text_to_number_reports_the_values_that_do_not_convert(project):
    v1 = project.import_visits()
    c = ids(v1)
    error = refused(
        project,
        ChangeType(v1.dataset_version_id, c["dose"], DataType.INT64),
        "cannot be stored as int64",
    )
    assert "'low' (row 1)" in error.problems[0]
    with pytest.raises(Exception, match="identifier and must be stored as text"):
        transform(project, ChangeType(v1.dataset_version_id, c["unit"], DataType.INT64))


def test_derived_columns_compute_exactly_and_refuse_undefined_values(project):
    v1 = project.import_visits()
    c = ids(v1)
    doubled = transform(
        project,
        DeriveColumn(
            v1.dataset_version_id,
            "conc_pg",
            DeriveOperation.MULTIPLY,
            c["conc"],
            constant=1000,
            unit="pg/mL",
            role=ColumnRole.OUTCOME,
            measurement_level=MeasurementLevel.RATIO,
        ),
    )
    assert values(project, doubled, "conc_pg") == [120.0, 800.0, 1500.0, None]
    assert column(doubled, "conc_pg").position == len(v1.columns)
    assert column(doubled, "conc_pg").unit == "pg/mL"
    assert column(doubled, "conc_pg").metadata == {"new": True}
    record = project.datasets.transformation_for(project.session, doubled.dataset_version_id)
    assert record.parameters["results"] == {"missing_results": 1}  # missing stays missing

    d = ids(doubled)
    ratio = transform(
        project,
        DeriveColumn(
            doubled.dataset_version_id,
            "ratio",
            DeriveOperation.DIVIDE,
            d["conc_pg"],
            other_column_id=d["score"],
        ),
    )
    assert values(project, ratio, "ratio") == [120.0, 800.0 / 3, 750.0, None]

    r = ids(ratio)
    z = transform(
        project,
        DeriveColumn(ratio.dataset_version_id, "z", DeriveOperation.STANDARDISE, r["score"]),
    )
    results = project.datasets.transformation_for(project.session, z.dataset_version_id).parameters[
        "results"
    ]
    assert results["n"] == 4 and results["mean"] == 1.75 and results["sd_divisor"] == "n - 1"
    assert results["standard_deviation"] == pytest.approx(0.9574271077563381, rel=1e-15)
    assert sum(values(project, z, "z")) == pytest.approx(0.0, abs=1e-12)

    zero = transform(
        project,
        EditCells(z.dataset_version_id, (CellEdit(1, ids(z)["conc"], 0.0),), "below detection"),
    )
    error = refused(
        project,
        DeriveColumn(zero.dataset_version_id, "log_conc", DeriveOperation.LOG10, ids(zero)["conc"]),
        "defined only for values above zero; no value is made up",
    )
    assert "0.0' (row 2)" in error.problems[0]
    error = refused(
        project,
        DeriveColumn(
            zero.dataset_version_id,
            "per_conc",
            DeriveOperation.DIVIDE,
            ids(zero)["score"],
            other_column_id=ids(zero)["conc"],
        ),
        "Dividing by zero",
    )
    assert "(row 2)" in error.problems[0]
    refused(
        project,
        DeriveColumn(zero.dataset_version_id, "x", DeriveOperation.LOG, ids(zero)["unit"]),
        "not numeric",
    )
    refused(
        project,
        DeriveColumn(
            zero.dataset_version_id, "x", DeriveOperation.ADD, ids(zero)["conc"], "c", 1.0
        ),
        "not both",
    )
    with pytest.raises(Exception, match="used more than once"):
        transform(
            project,
            DeriveColumn(zero.dataset_version_id, "conc", DeriveOperation.LOG2, ids(zero)["score"]),
        )


def test_filter_needs_a_reason_and_records_the_removed_rows(project):
    v1 = project.import_visits()
    c = ids(v1)
    refused(
        project,
        FilterRows(
            v1.dataset_version_id,
            (RowCondition(c["dose"], ConditionOp.EQUAL, "low"),),
            False,
            "  ",
        ),
        "Give a reason",
    )
    kept = transform(
        project,
        FilterRows(
            v1.dataset_version_id,
            (RowCondition(c["dose"], ConditionOp.GREATER_EQUAL, "medium"),),  # by level order
            True,
            "only the two higher doses are analysed",
        ),
    )
    assert values(project, kept, "dose") == ["high", "medium"]
    record = project.datasets.transformation_for(project.session, kept.dataset_version_id)
    assert record.parameters["results"] == {
        "kept_rows": 2,
        "removed_rows": 2,
        "removed_row_numbers": [1, 4],
        "removed_rows_listed_in_full": True,
    }
    assert record.parameters["conditions"] == [
        {"column_id": c["dose"], "op": ">=", "value": "medium"}
    ]

    # Missing values never meet a comparison, not even "!=": row 4 has no conc.
    # (The view uses the same code as the transformation, and works on any version.)
    def matching(condition):
        return project.datasets.filtered_rows(project.session, v1.dataset_version_id, (condition,))

    assert matching(RowCondition(c["conc"], ConditionOp.GREATER, 0.5)) == [1, 2]
    assert matching(RowCondition(c["conc"], ConditionOp.NOT_EQUAL, 0.8)) == [0, 2]
    assert matching(RowCondition(c["conc"], ConditionOp.IS_MISSING)) == [3]
    k = ids(kept)
    refused(
        project,
        FilterRows(
            kept.dataset_version_id, (RowCondition(k["conc"], ConditionOp.LESS, 0.0),), False, "x"
        ),
        "No row would be removed",
    )
    refused(
        project,
        FilterRows(
            kept.dataset_version_id,
            (RowCondition(k["conc"], ConditionOp.NOT_MISSING),),
            False,
            "x",
        ),
        "Every row would be removed",
    )
    later = transform(
        project,
        FilterRows(
            kept.dataset_version_id,
            (RowCondition(k["visit"], ConditionOp.LESS, dt.date(2026, 2, 1)),),
            False,
            "visits before February were pilot visits",
        ),
    )
    assert values(project, later, "visit") == [dt.date(2026, 2, 1)]
    refused(
        project,
        FilterRows(
            later.dataset_version_id,
            (RowCondition(ids(later)["unit"], ConditionOp.LESS, "U02"),),
            True,
            "x",
        ),
        "has no order",
    )


def test_reshape_longer_and_wider_round_trip_as_new_datasets(project):
    v1 = project.import_visits()
    c = ids(v1)
    with_copy = transform(
        project,
        DeriveColumn(
            v1.dataset_version_id,
            "conc_repeat",
            DeriveOperation.ADD,
            c["conc"],
            constant=0.0,
            unit="ng/mL",
            role=ColumnRole.OUTCOME,
        ),
    )
    w = ids(with_copy)
    refused(
        project,
        ReshapeLonger(
            with_copy.dataset_version_id,
            (w["unit"],),
            (w["conc"], w["conc_repeat"]),
            "reading",
            "conc",
            "Long",
        ),
        "same kind of measurement",
    )  # conc has limits, the copy has none
    copy = transform(
        project,
        DeriveColumn(
            with_copy.dataset_version_id,
            "conc_b",
            DeriveOperation.ADD,
            w["conc"],
            constant=0.5,
            unit="ng/mL",
        ),
    )
    p = ids(copy)
    long = transform(
        project,
        ReshapeLonger(
            copy.dataset_version_id,
            (p["unit"],),
            (p["conc_repeat"], p["conc_b"]),
            "reading",
            "conc",
            "Long",
            "one row per reading",
        ),
    )
    assert (long.dataset_name, long.version_number) == ("Long", 1)
    assert long.dataset_id != v1.dataset_id
    assert [c.name for c in long.columns] == ["unit", "reading", "conc"]
    assert values(project, long, "reading") == ["conc_repeat", "conc_b"] * 4
    assert values(project, long, "conc") == [0.12, 0.62, 0.8, 1.3, 1.5, 2.0, None, None]
    assert column(long, "reading").levels == ("conc_repeat", "conc_b")
    assert column(long, "conc").unit == "ng/mL"
    results = project.datasets.transformation_for(
        project.session, long.dataset_version_id
    ).parameters["results"]
    assert results["missing_values"] == 2
    assert {c["name"] for c in results["left_out_columns"]} == {
        "dose",
        "score",
        "visit",
        "taken_at",
        "conc",
    }

    lc = ids(long)
    wide = transform(
        project,
        ReshapeWider(long.dataset_version_id, (lc["unit"],), lc["reading"], lc["conc"], "Wide"),
    )
    assert [c.name for c in wide.columns] == ["unit", "conc_repeat", "conc_b"]
    assert values(project, wide, "conc_b") == [0.62, 1.3, 2.0, None]
    with pytest.raises(DuplicateDatasetNameError):
        transform(
            project,
            ReshapeWider(long.dataset_version_id, (lc["unit"],), lc["reading"], lc["conc"], "Wide"),
        )


def test_reshape_wider_refuses_to_combine_repeated_pairs(project):
    v1 = project.import_visits()
    c = ids(v1)
    error = refused(
        project,
        ReshapeWider(v1.dataset_version_id, (c["dose"],), c["score"], c["conc"], "By dose"),
        "nothing is combined",
    )
    assert "rows 1 and 4 (1)" in error.problems[0]  # dose low, score 1 twice
    long_missing = transform(
        project, EditCells(v1.dataset_version_id, (CellEdit(1, c["unit"], None),), "unknown")
    )
    m = ids(long_missing)
    error = refused(
        project,
        ReshapeWider(long_missing.dataset_version_id, (m["unit"],), m["dose"], m["conc"], "W"),
        "needs its identifiers",
    )
    assert "missing identifier: 2" in error.problems[0]


def test_a_failed_transformation_leaves_no_file_or_record(project, monkeypatch):
    v1 = project.import_visits()
    c = ids(v1)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(dataset_repository, "insert_transformation", broken)
    with pytest.raises(sqlite3.OperationalError):
        transform(project, EditCells(v1.dataset_version_id, (CellEdit(0, c["conc"], 0.3),)))
    assert not list((project.root / "data").glob("derived/*"))
    assert project.rows("SELECT COUNT(*) FROM dataset_versions") == [(1,)]
    assert project.rows(
        "SELECT state FROM import_operations WHERE source_name LIKE 'Cells edited%'"
    ) == [("failed",)]


def test_derived_files_are_checked_archived_and_reproduce_in_the_copy(project, tmp_path):
    from pyr_stateplot.bootstrap import services
    from pyr_stateplot.domain.transformation import ReproductionStatus

    v1 = project.import_visits()
    v2 = transform(
        project, EditCells(v1.dataset_version_id, (CellEdit(0, ids(v1)["conc"], 0.3),), "fix")
    )
    assert pq.read_table(project.root / v2.relative_path).num_rows == 4
    exported = services.create_archive_service().export(project.session, tmp_path / "s.zip")
    copy = tmp_path / "Copy"
    services.create_archive_service().import_archive(exported.path, copy)
    projects = services.create_project_service()
    assert projects.inspect_project(copy).ok
    datasets = services.create_dataset_service()
    with projects.open_project(copy) as session:
        for version in (v1, v2):
            result = datasets.reproduce(session, version.dataset_version_id)
            assert result.status is ReproductionStatus.REPRODUCED, result.differences
