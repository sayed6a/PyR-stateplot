"""M2 storage: new types, levels and limits, transformation records, metadata revisions."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.dataset import (
    ColumnLimits,
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    MeasurementLevel,
    SourceFormat,
)
from pyr_stateplot.domain.errors import InvalidColumnSpecError
from pyr_stateplot.domain.transformation import (
    ColumnMetadata,
    MetadataRevision,
    TransformationKind,
)
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from tests.fixtures.projects import DATABASE_FILE, MANIFEST_FILE, fake_clock, make_service

CSV = ImportOptions(SourceFormat.DELIMITED)
SOURCE = (
    "unit,dose,score,visit,taken_at,conc\n"
    "U01,low,1,05/01/2026,2026-01-05 08:30,0.12\n"
    "U02,high,3,31/01/2026,2026-01-31 17:05:09.25,0.80\n"
    "U03,medium,2,1/2/2026,,1.5\n"
    "U04,low,1,,2026-02-02T00:00,\n"
)


class Project:
    def __init__(self, parent: Path) -> None:
        self.root = parent / "Study"
        self.projects = make_service()
        self.projects.create_project(self.root, "Study", None)
        self.datasets = DatasetService(
            lambda root: FileSystemDatasetStore(root, now=fake_clock(100))
        )
        self.session = self.projects.open_project(self.root)
        self.source = parent / "visits.csv"
        self.source.write_text(SOURCE, encoding="utf-8")

    def import_visits(self, **changes):
        preview = self.datasets.preview_import(self.session, self.source, CSV)
        specs = {s.name: s for s in preview.suggested_specs()}
        wanted = {
            "unit": {"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
            "dose": {
                "role": ColumnRole.GROUP,
                "measurement_level": MeasurementLevel.ORDINAL,
                "levels": ("low", "medium", "high"),
            },
            "score": {"measurement_level": MeasurementLevel.ORDINAL, "levels": ("1", "2", "3")},
            "visit": {"data_type": DataType.DATE, "date_format": "DD/MM/YYYY"},
            "conc": {
                "role": ColumnRole.OUTCOME,
                "unit": "ng/mL",
                "limits": ColumnLimits(0.05, 0.1, 2.0),
            },
        }
        for name, fields in {**wanted, **changes}.items():
            specs[name] = replace(specs[name], **fields)
        request = ImportRequest(
            self.source, preview.options, tuple(specs.values()), "Visits", None, preview.sha256
        )
        return self.datasets.import_dataset(self.session, request)

    def rows(self, sql: str, params=()):
        conn = sqlite3.connect(self.root / DATABASE_FILE)
        try:
            return [tuple(r) for r in conn.execute(sql, params)]
        finally:
            conn.close()

    def read(self, version_id: str):
        reader = self.datasets.open_table(self.session, version_id)
        try:
            return reader.read_rows(0, reader.row_count)
        finally:
            reader.close()

    def revise(self, version, note="reason", **per_column):
        columns = tuple(
            replace(ColumnMetadata.of(c), **per_column.get(c.name, {})) for c in version.columns
        )
        return self.datasets.revise_metadata(
            self.session, MetadataRevision(version.dataset_version_id, columns, note)
        )


@pytest.fixture
def project(tmp_path):
    p = Project(tmp_path)
    yield p
    p.session.close()


def test_dates_levels_and_limits_are_stored_and_read_back(project):
    version = project.import_visits()
    by_name = {c.name: c for c in version.columns}
    assert by_name["visit"].data_type is DataType.DATE
    assert by_name["visit"].date_format == "DD/MM/YYYY"
    assert by_name["taken_at"].data_type is DataType.DATETIME  # suggested from ISO values
    assert by_name["taken_at"].date_format == "YYYY-MM-DD"
    assert by_name["dose"].levels == ("low", "medium", "high")
    assert by_name["score"].levels == ("1", "2", "3")
    assert by_name["conc"].limits == ColumnLimits(0.05, 0.1, 2.0)
    assert by_name["unit"].levels is None and by_name["unit"].limits is None

    schema = pq.read_schema(project.root / version.relative_path)
    assert schema.field("visit").type == pa.date32()
    assert schema.field("taken_at").type == pa.timestamp("us")  # no time zone
    rows = project.read(version.dataset_version_id)
    assert [r[3] for r in rows] == [
        dt.date(2026, 1, 5),
        dt.date(2026, 1, 31),
        dt.date(2026, 2, 1),
        None,
    ]
    assert [r[4] for r in rows] == [
        dt.datetime(2026, 1, 5, 8, 30),
        dt.datetime(2026, 1, 31, 17, 5, 9, 250000),
        None,
        dt.datetime(2026, 2, 2),
    ]
    # The conc values are stored as written; limits never change them.
    assert [r[5] for r in rows] == [0.12, 0.8, 1.5, None]
    # Reopening reads the same metadata from SQLite.
    again = project.datasets.get_version(project.session, version.dataset_version_id)
    assert again.columns == version.columns
    assert project.rows(
        "SELECT level_position, level_value FROM dataset_column_levels WHERE column_id = ? "
        "ORDER BY level_position",
        (by_name["dose"].column_id,),
    ) == [(0, "low"), (1, "medium"), (2, "high")]


def test_values_outside_the_levels_stop_the_import(project):
    from pyr_stateplot.domain.errors import DatasetImportError

    with pytest.raises(DatasetImportError) as caught:
        project.import_visits(dose={"levels": ("low", "high"), "measurement_level": "ordinal"})
    assert [i.code for i in caught.value.issues] == ["unexpected_level"]
    assert "'medium' (row 3)" in caught.value.issues[0].message
    assert project.datasets.list_datasets(project.session) == []


def test_an_import_writes_one_transformation_record(project):
    version = project.import_visits()
    record = project.datasets.transformation_for(project.session, version.dataset_version_id)
    assert record.kind is TransformationKind.IMPORT and not record.backfilled
    assert [(i.raw_file_id, i.dataset_version_id) for i in record.inputs] == [
        (version.raw_file.raw_file_id, None)
    ]
    assert record.parameters == version.transformation
    assert record.app_version == version.transformation["app_version"]
    assert set(record.engine) == {"pyarrow"}  # the library that parsed and wrote the data


def test_a_metadata_revision_is_a_new_version_sharing_the_file(project):
    first = project.import_visits()
    second = project.revise(
        first,
        "unit was mislabelled",
        conc={"name": "conc_ug", "unit": "µg/L", "limits": ColumnLimits(detection=0.05)},
        dose={"levels": ("low", "medium", "high", "very high")},
    )
    assert second.version_number == 2 and second.dataset_id == first.dataset_id
    assert second.source_dataset_version_id == first.dataset_version_id
    assert (second.relative_path, second.sha256) == (first.relative_path, first.sha256)
    assert second.raw_file == first.raw_file
    assert {c.column_id for c in second.columns}.isdisjoint(c.column_id for c in first.columns)
    assert [c.metadata["revised_from_column_id"] for c in second.columns] == [
        c.column_id for c in first.columns
    ]
    # The data reads under the new names; the first version is unchanged.
    assert project.read(second.dataset_version_id) == project.read(first.dataset_version_id)
    reader = project.datasets.open_table(project.session, second.dataset_version_id)
    try:
        assert reader.column_values(["conc_ug"])["conc_ug"] == [0.12, 0.8, 1.5, None]
    finally:
        reader.close()
    old = project.datasets.get_version(project.session, first.dataset_version_id)
    assert old.columns == first.columns

    record = project.datasets.transformation_for(project.session, second.dataset_version_id)
    assert record.kind is TransformationKind.METADATA_REVISION
    assert [i.dataset_version_id for i in record.inputs] == [first.dataset_version_id]
    assert record.parameters["note"] == "unit was mislabelled"
    assert [(c["column_name"], c["field"]) for c in record.parameters["changes"]] == [
        ("dose", "levels"),
        ("conc_ug", "name"),
        ("conc_ug", "unit"),
        ("conc_ug", "limits"),
    ]
    events = project.rows(
        "SELECT event_payload_json FROM provenance_events "
        "WHERE event_type = 'dataset.metadata_revised'"
    )
    assert len(events) == 1
    assert json.loads(events[0][0])["changed_fields"] == ["levels", "limits", "name", "unit"]
    assert [
        v.version_number for v in project.datasets.list_versions(project.session, first.dataset_id)
    ] == [1, 2]
    listed = project.datasets.list_datasets(project.session)
    assert [v.version_number for v in listed] == [2]  # the list shows the latest version

    # The shared file is registered once, and the project checks clean.
    manifest = json.loads((project.root / MANIFEST_FILE).read_text(encoding="utf-8"))
    paths = [f["path"] for f in manifest["files"]]
    assert len(paths) == len(set(paths)) and first.relative_path in paths
    assert project.projects.inspect_project(project.root).issues == []


def test_only_the_latest_version_can_be_revised(project):
    first = project.import_visits()
    project.revise(first, conc={"unit": "mg/L"})
    with pytest.raises(InvalidColumnSpecError) as caught:
        project.revise(first, conc={"unit": "g/L"})
    assert caught.value.code == "not_latest_version"


def test_levels_must_cover_every_stored_value(project):
    first = project.import_visits(dose={"levels": None, "measurement_level": "nominal"})
    with pytest.raises(InvalidColumnSpecError) as caught:
        project.revise(first, dose={"levels": ("low", "high")})
    assert caught.value.code == "levels_do_not_cover_values"
    assert "'medium'" in caught.value.message
    # Whole-number levels are compared as numbers written canonically.
    with pytest.raises(InvalidColumnSpecError, match="'3'"):
        project.revise(first, score={"levels": ("1", "02")})
    revised = project.revise(first, dose={"levels": ("low", "medium", "high")})
    assert revised.columns[1].levels == ("low", "medium", "high")


def test_failed_revisions_leave_no_trace(project):
    first = project.import_visits()
    before = project.rows("SELECT COUNT(*) FROM dataset_versions")
    with pytest.raises(InvalidColumnSpecError) as caught:
        project.revise(first)
    assert caught.value.code == "no_metadata_change"
    with pytest.raises(InvalidColumnSpecError):
        project.revise(first, visit={"limits": ColumnLimits(1)})
    assert project.rows("SELECT COUNT(*) FROM dataset_versions") == before
    assert project.rows("SELECT COUNT(*) FROM transformations") == [(1,)]


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE dataset_columns SET column_name = 'x'",
        "UPDATE dataset_columns SET metadata_json = '{}'",
        "UPDATE transformations SET kind = 'import'",
        "DELETE FROM transformations",
        "UPDATE transformation_inputs SET input_position = 5",
        "DELETE FROM transformation_inputs",
        "UPDATE dataset_column_levels SET level_value = 'x'",
        "DELETE FROM dataset_column_levels",
    ],
)
def test_records_are_immutable(project, sql):
    project.import_visits()
    conn = sqlite3.connect(project.root / DATABASE_FILE)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="immutable|cannot be deleted"):
            conn.execute(sql)
    finally:
        conn.close()


def test_archive_round_trip_keeps_revisions_and_records(project, tmp_path):
    first = project.import_visits()
    second = project.revise(first, conc={"unit": "mg/L"})
    exported = services.create_archive_service().export(project.session, tmp_path / "s.zip")
    copy = tmp_path / "Copy"
    services.create_archive_service().import_archive(exported.path, copy)
    projects = services.create_project_service()
    assert projects.inspect_project(copy).ok
    datasets = services.create_dataset_service()
    with projects.open_project(copy) as session:
        record = datasets.transformation_for(session, second.dataset_version_id)
        assert record.kind is TransformationKind.METADATA_REVISION
        assert datasets.get_version(session, second.dataset_version_id).columns[5].unit == "mg/L"
        reader = datasets.open_table(session, second.dataset_version_id)
        try:
            assert reader.row_count == 4
        finally:
            reader.close()


def test_xlsx_date_cells_import_as_date_and_time(project, data_files):
    source = data_files["xlsx_cell_types.xlsx"]
    options = ImportOptions(SourceFormat.XLSX)
    preview = project.datasets.preview_import(project.session, source, options)
    specs = list(preview.suggested_specs())
    assert specs[2].data_type is DataType.DATETIME and specs[2].date_format == "YYYY-MM-DD"
    request = ImportRequest(source, preview.options, tuple(specs), "Cells", None, preview.sha256)
    version = project.datasets.import_dataset(project.session, request)
    rows = project.read(version.dataset_version_id)
    assert [r[2] for r in rows] == [dt.datetime(2026, 1, 2, 3, 4, 5), dt.datetime(2026, 1, 3), None]
