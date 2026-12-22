"""Data tables typed into the app, stored through the services (M10 slice 2, ADR-029)."""

from __future__ import annotations

import hashlib
import sqlite3

import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.data_tables import (
    DataTableDraft,
    InvalidDataTableError,
    ReplicateKind,
    TableKind,
)
from pyr_stateplot.domain.dataset import DataType
from pyr_stateplot.domain.errors import DuplicateDatasetNameError
from pyr_stateplot.domain.transformation import ReproductionStatus
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Typed"
    projects.create_project(root, "Typed")
    return projects, root


def groups(rows) -> DataTableDraft:
    start = DataTableDraft.starting(TableKind.GROUPS)
    return DataTableDraft(start.kind, start.columns, tuple(tuple(r) for r in rows))


ROWS = [("4.1", "5.0", "6.25"), ("3.9", "", "6.0"), ("", "5.5", "1e1"), ("", "", "")]


def test_a_typed_table_is_kept_as_an_original_and_read_back_exactly(project):
    projects, root = project
    datasets = services.create_dataset_service()
    draft = groups(ROWS)
    with projects.open_project(root) as session:
        version = datasets.create_data_table(session, draft, "Plant height", "typed in")
        # the preserved original holds the cells as typed, with their checksum
        raw = version.raw_file
        assert raw is not None
        stored = (root / raw.relative_path).read_bytes()
        assert stored == draft.to_csv_bytes()
        assert raw.sha256 == hashlib.sha256(stored).hexdigest()
        assert raw.original_name == "Plant height.csv"
        # the analytical copy: numbers, and a blank cell as a missing value
        assert version.row_count == 3
        assert [c.name for c in version.columns] == ["Group A", "Group B", "Group C"]
        assert {c.data_type for c in version.columns} == {DataType.FLOAT64}
        assert all(c.role is None for c in version.columns)  # the design says, later
        reader = datasets.open_table(session, version.dataset_version_id)
        try:
            assert reader.read_rows(0, 3) == [(4.1, 5.0, 6.25), (3.9, None, 6.0), (None, 5.5, 10.0)]
        finally:
            reader.close()
        # what the table is, and that it was typed, is recorded with the version
        layout = version.transformation["typed_table"]
        assert layout == draft.layout()
        assert layout["kind"] == "groups"
        assert layout["rows"] == 3
        result = datasets.reproduce(session, version.dataset_version_id)
        assert result.status is ReproductionStatus.REPRODUCED, result.differences
        version_id = version.dataset_version_id

    conn = sqlite3.connect(root / DATABASE_FILE)
    try:
        source_path, modified = conn.execute(
            "SELECT source_path, source_modified_at FROM raw_files"
        ).fetchone()
        (event,) = conn.execute(
            "SELECT event_payload_json FROM provenance_events WHERE event_type = 'dataset.imported'"
        ).fetchone()
    finally:
        conn.close()
    assert source_path is None and modified is None  # no outside file to point to
    assert '"typed_table"' in event

    report = projects.inspect_project(root)
    assert report.ok, report
    with projects.open_project(root) as session:
        again = datasets.get_version(session, version_id)
        assert again.transformation["typed_table"] == draft.layout()


def test_each_kind_is_stored_with_its_column_types(project):
    projects, root = project
    datasets = services.create_dataset_service()
    cells = {
        TableKind.GROUPS: [("1", "2", "3")],
        TableKind.TWO_FACTORS: [("low", "male", "4.5"), ("high", "female", "")],
        TableKind.PAIRED: [("P1", "10", "12"), ("P2", "9", "")],
        TableKind.XY: [("0", "1.0", "1.1"), ("5", "2.0", "")],
        TableKind.MEASURED_VARIABLES: [("plot 1", "3", "4")],
        TableKind.BLANK: [("a", "1", "")],
    }
    expected = {
        TableKind.GROUPS: ["float64"] * 3,
        TableKind.TWO_FACTORS: ["string", "string", "float64"],
        TableKind.PAIRED: ["string", "float64", "float64"],
        TableKind.XY: ["float64"] * 3,
        TableKind.MEASURED_VARIABLES: ["string", "float64", "float64"],
        TableKind.BLANK: ["string", "float64", "string"],
    }
    with projects.open_project(root) as session:
        for kind, rows in cells.items():
            start = DataTableDraft.starting(kind)
            replicates = ReplicateKind.UNITS if kind is TableKind.XY else None
            draft = DataTableDraft(kind, start.columns, tuple(rows), replicates)
            version = datasets.create_data_table(session, draft, f"Table {kind.value}")
            assert [c.data_type.value for c in version.columns] == expected[kind], kind
            assert version.transformation["typed_table"]["kind"] == kind.value
        assert len(datasets.list_datasets(session)) == len(TableKind)


def test_a_table_that_cannot_be_stored_leaves_nothing_behind(project):
    projects, root = project
    datasets = services.create_dataset_service()
    with projects.open_project(root) as session:
        with pytest.raises(InvalidDataTableError, match="is not a number"):
            datasets.create_data_table(session, groups([("4,1", "5", "6")]), "Bad")
        datasets.create_data_table(session, groups(ROWS), "Good")
        with pytest.raises(DuplicateDatasetNameError):
            datasets.create_data_table(session, groups(ROWS), "Good")
        assert [d.dataset_name for d in datasets.list_datasets(session)] == ["Good"]
    raw_files = [p for p in (root / "data" / "raw").rglob("*") if p.is_file()]
    assert len(raw_files) == 1
