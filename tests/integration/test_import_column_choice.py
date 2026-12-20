"""Leaving columns out at import: blank columns, the user's choice, and its record."""

from __future__ import annotations

import json

import pyarrow.parquet as pq
import pytest

from pyr_stateplot.domain.dataset import ImportOptions, SourceFormat
from pyr_stateplot.domain.errors import InvalidColumnSpecError
from tests.integration.test_dataset_import import XLSX, Project

BLANK = "blank_columns.xlsx"


@pytest.fixture
def project(tmp_path):
    p = Project(tmp_path)
    yield p
    p.session.close()


def test_preview_leaves_out_columns_blank_in_every_row(project, data_files):
    preview = project.preview(data_files[BLANK], XLSX)
    assert not preview.rows_truncated
    included = [s.spec.include for s in preview.suggestions]
    # A blank | unit_id | group | D blank | response | notes (header only) | G two notes
    assert included == [False, True, True, False, True, False, True]
    for position in (0, 3, 5):
        assert preview.suggestions[position].reason.startswith("Blank in every row")
    assert preview.suggestions[6].values_examined == 2  # sparse but not blank: kept
    # Only the kept column without a header needs a name.
    unnamed = [i.column for i in preview.issues if i.code == "blank_column_name"]
    assert unnamed == ["column_7"]


def test_import_stores_only_chosen_columns_and_records_the_rest(project, data_files):
    version = project.import_file(data_files[BLANK], XLSX, name="blank")
    assert [c.name for c in version.columns] == ["unit_id", "group", "response", "column_7"]
    assert [c.position for c in version.columns] == [0, 1, 2, 3]
    assert [c.metadata["source_position"] for c in version.columns] == [1, 2, 4, 6]
    assert version.column_count == 4
    table = pq.read_table(project.root / version.relative_path)
    assert table.column_names == ["unit_id", "group", "response", "column_7"]

    # The same data as the plain reference sheet in the three shared columns.
    reference = project.import_file(data_files["reference_groups.xlsx"], XLSX, name="plain")
    assert [r[:3] for r in project.read_all(version)] == project.read_all(reference)

    transformation = version.transformation
    assert transformation["source_column_count"] == 7
    assert transformation["excluded_columns"] == [
        {"source_position": 0, "source_name": "", "non_blank_values": 0},
        {"source_position": 3, "source_name": "", "non_blank_values": 0},
        {"source_position": 5, "source_name": "notes", "non_blank_values": 0},
    ]
    assert not [w for w in version.warnings if w.code == "excluded_column_has_values"]
    [payload] = [
        json.loads(p)
        for (p,) in project.rows(
            "SELECT event_payload_json FROM provenance_events "
            "WHERE event_type = 'dataset.imported' AND object_id = ?",
            (version.dataset_version_id,),
        )
    ]
    assert payload["excluded_source_columns"] == [0, 3, 5]
    assert payload["column_count"] == 4
    # Reopening reads the same record from the database.
    stored = project.datasets.get_version(project.session, version.dataset_version_id)
    assert stored.transformation["excluded_columns"] == transformation["excluded_columns"]
    assert [c.name for c in stored.columns] == ["unit_id", "group", "response", "column_7"]


def test_leaving_out_a_column_with_values_is_reported(project, data_files):
    version = project.import_file(
        data_files[BLANK], XLSX, name="no notes", changes={6: {"include": False}}
    )
    assert [c.name for c in version.columns] == ["unit_id", "group", "response"]
    [warning] = [w for w in version.warnings if w.code == "excluded_column_has_values"]
    assert "holds 2 value(s)" in warning.message and "original file" in warning.message
    excluded = {c["source_position"]: c for c in version.transformation["excluded_columns"]}
    assert excluded[6]["non_blank_values"] == 2
    # The preserved original still has everything.
    raw = project.root / version.raw_file.relative_path
    assert raw.read_bytes() == data_files[BLANK].read_bytes()


def test_a_blank_column_can_be_imported_on_purpose(project, data_files):
    version = project.import_file(
        data_files[BLANK], XLSX, name="with notes", changes={5: {"include": True}}
    )
    notes = next(c for c in version.columns if c.name == "notes")
    assert notes.metadata["source_position"] == 5 and notes.metadata["non_missing_count"] == 0
    assert all(row[3] is None for row in project.read_all(version))


def test_at_least_one_column_must_be_imported(project, data_files):
    preview = project.preview(data_files[BLANK], XLSX)
    changes = {i: {"include": False} for i in range(preview.column_count)}
    with pytest.raises(InvalidColumnSpecError, match="at least one column"):
        project.import_file(data_files[BLANK], XLSX, changes=changes)
    assert project.datasets.list_datasets(project.session) == []


def test_column_blank_only_in_the_previewed_rows_is_kept(project, tmp_path):
    source = tmp_path / "late_values.csv"
    lines = ["a,b"] + [f"{i}," for i in range(30)] + ["30,late"]
    source.write_text("\n".join(lines) + "\n", encoding="utf-8")
    options = ImportOptions(SourceFormat.DELIMITED)
    preview = project.datasets.preview_import(project.session, source, options, max_rows=10)
    assert preview.rows_truncated
    suggestion = preview.suggestions[1]
    assert suggestion.spec.include is True
    assert suggestion.reason.startswith("Blank in the first 10 rows")
    full = project.datasets.preview_import(project.session, source, options)
    assert full.suggestions[1].spec.include is True  # it has a value, so it is not blank
