"""Dataset import end to end: preview, import, storage, metadata, reopen."""

from __future__ import annotations

import csv
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import textwrap
from pathlib import Path

import pyarrow.parquet as pq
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
from pyr_stateplot.domain.errors import (
    DatasetFileError,
    DatasetImportError,
    DuplicateDatasetNameError,
    InvalidColumnSpecError,
    ProjectIntegrityError,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.database.connection import connect
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from tests.fixtures.data_files import REFERENCE_SHA256, write_large_csv
from tests.fixtures.projects import (
    DATABASE_FILE,
    MANIFEST_FILE,
    fake_clock,
    make_service,
    read_json,
    write_json,
)

SRC = Path(__file__).resolve().parents[2] / "src"
CSV = ImportOptions(SourceFormat.DELIMITED)
XLSX = ImportOptions(SourceFormat.XLSX)


class Project:
    def __init__(self, parent: Path) -> None:
        self.root = parent / "ReferenceStudy"
        self.projects = make_service()
        self.projects.create_project(self.root, "ReferenceStudy", "Synthetic prototype study")
        clock = fake_clock(1000)
        self.datasets = DatasetService(lambda root: FileSystemDatasetStore(root, now=clock))
        self.session = self.projects.open_project(self.root)

    def preview(self, path: Path, options: ImportOptions = CSV):
        return self.datasets.preview_import(self.session, path, options)

    def request(self, path: Path, options=CSV, name=None, changes=None, preview=None):
        preview = preview or self.preview(path, options)
        specs = list(preview.suggested_specs())
        for position, values in (changes or {}).items():
            specs[position] = specs[position].__class__(**{**specs[position].__dict__, **values})
        return ImportRequest(
            path, preview.options, tuple(specs), name or path.stem, None, preview.sha256
        )

    def import_file(self, path: Path, options=CSV, name=None, changes=None):
        request = self.request(path, options, name, changes)
        return self.datasets.import_dataset(self.session, request)

    def rows(self, sql: str, params=()):
        conn = connect(self.root / DATABASE_FILE, read_only=True)
        try:
            return [tuple(r) for r in conn.execute(sql, params)]
        finally:
            conn.close()

    def read_all(self, version):
        reader = self.datasets.open_table(self.session, version.dataset_version_id)
        try:
            return reader.read_rows(0, reader.row_count)
        finally:
            reader.close()


@pytest.fixture
def project(tmp_path):
    p = Project(tmp_path)
    yield p
    p.session.close()


def data_files_listing(root: Path) -> list[str]:
    data = root / "data"
    return sorted(p.relative_to(root).as_posix() for p in data.rglob("*")) if data.exists() else []


def expected_reference_rows(data_files):
    with data_files["reference_groups.csv"].open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))[1:]
    return [(a, b, int(c)) for a, b, c in rows]


# --------------------------------------------------------------------- exit gate
def test_reference_csv_imports_exactly(project, data_files):
    source = data_files["reference_groups.csv"]
    preview = project.preview(source)
    assert [str(s.spec.data_type) for s in preview.suggestions] == ["string", "string", "int64"]
    assert preview.sha256 == REFERENCE_SHA256 and not preview.issues
    request = project.request(
        source,
        name="Reference groups",
        changes={
            0: {"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
            1: {"role": ColumnRole.GROUP, "measurement_level": MeasurementLevel.NOMINAL},
            2: {"role": ColumnRole.OUTCOME, "measurement_level": MeasurementLevel.RATIO},
        },
        preview=preview,
    )
    version = project.datasets.import_dataset(project.session, request)

    # Original preserved byte for byte, analytical copy exact.
    assert (version.row_count, version.column_count, version.version_number) == (18, 3, 1)
    raw_path = project.root / version.raw_file.relative_path
    assert raw_path.read_bytes() == source.read_bytes()
    assert version.raw_file.sha256 == REFERENCE_SHA256
    assert project.read_all(version) == expected_reference_rows(data_files)
    table = pq.read_table(project.root / version.relative_path)
    assert [str(f.type) for f in table.schema] == ["string", "string", "int64"]
    assert table.column("response").to_pylist() == [
        r[2] for r in expected_reference_rows(data_files)
    ]

    # Folders are created only as needed.
    assert data_files_listing(project.root) == sorted(
        [
            "data/imported",
            version.relative_path,
            "data/raw",
            str(Path(version.raw_file.relative_path).parent.as_posix()),
            version.raw_file.relative_path,
        ]
    )

    # Persisted rows, inspected directly.
    assert project.rows("SELECT original_name, media_type, size_bytes, sha256 FROM raw_files") == [
        ("reference_groups.csv", "text/csv", source.stat().st_size, REFERENCE_SHA256)
    ]
    assert project.rows(
        "SELECT version_number, storage_format, row_count, column_count, raw_file_id "
        "FROM dataset_versions"
    ) == [(1, "parquet", 18, 3, version.raw_file.raw_file_id)]
    columns = project.rows(
        "SELECT column_position, column_name, data_type, scientific_role, measurement_level, "
        "metadata_json FROM dataset_columns ORDER BY column_position"
    )
    assert [c[:5] for c in columns] == [
        (0, "unit_id", "string", "experimental_unit_id", None),
        (1, "group", "string", "group", "nominal"),
        (2, "response", "int64", "outcome", "ratio"),
    ]
    metadata = json.loads(columns[2][5])
    assert metadata["source_name"] == "response" and metadata["blank_count"] == 0
    assert metadata["non_missing_count"] == 18
    transformation = json.loads(
        project.rows("SELECT transformation_json FROM dataset_versions")[0][0]
    )
    assert transformation["operation"] == "import"
    assert transformation["options"]["delimiter"] == ","
    assert transformation["source"]["sha256"] == REFERENCE_SHA256
    assert "pyarrow" in transformation["engine"]
    events = project.rows(
        "SELECT event_type, object_id, event_payload_json FROM provenance_events "
        "WHERE event_type = 'dataset.imported'"
    )
    assert events[0][1] == version.dataset_version_id
    assert json.loads(events[0][2])["parquet_sha256"] == version.sha256
    assert project.rows("SELECT state, dataset_version_id FROM import_operations") == [
        ("committed", version.dataset_version_id)
    ]

    # Manifest lists both files with the database checksums; project is consistent.
    manifest = {f["path"]: f for f in read_json(project.root, MANIFEST_FILE)["files"]}
    assert manifest[version.relative_path]["sha256"] == version.sha256
    assert manifest[version.raw_file.relative_path]["sha256"] == REFERENCE_SHA256
    assert project.projects.inspect_project(project.root).issues == []


CHILD_REOPEN = """
import json, sys
from pathlib import Path
from pyr_stateplot.bootstrap.services import create_dataset_service, create_project_service
projects, datasets = create_project_service(), create_dataset_service()
with projects.open_project(Path(sys.argv[1])) as session:
    [version] = datasets.list_datasets(session)
    reader = datasets.open_table(session, version.dataset_version_id)
    rows = reader.read_rows(0, reader.row_count)
    reader.close()
print(json.dumps({"rows": rows, "sha256": version.raw_file.sha256,
                  "shape": [version.row_count, version.column_count]}))
"""


def test_reference_dataset_survives_save_close_and_process_restart(tmp_path, data_files):
    project = Project(tmp_path)
    version = project.import_file(data_files["reference_groups.csv"])
    project.session.save()
    project.session.close()
    env = dict(os.environ, PYTHONPATH=str(SRC))
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(CHILD_REOPEN), str(project.root)],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    state = json.loads(result.stdout)
    assert state["shape"] == [18, 3] and state["sha256"] == REFERENCE_SHA256
    assert [tuple(r) for r in state["rows"]] == expected_reference_rows(data_files)
    assert version.row_count == 18


def test_xlsx_reference_imports_to_the_same_data(project, data_files):
    from_csv = project.import_file(data_files["reference_groups.csv"], name="csv")
    from_xlsx = project.import_file(data_files["reference_groups.xlsx"], XLSX, name="xlsx")
    assert project.read_all(from_xlsx) == project.read_all(from_csv)
    assert [c.data_type for c in from_xlsx.columns] == [c.data_type for c in from_csv.columns]
    assert from_xlsx.raw_file.media_type.endswith("spreadsheetml.sheet")
    assert from_xlsx.transformation["options"]["sheet"] == "Data"
    assert "openpyxl" in from_xlsx.transformation["engine"]
    assert from_xlsx.columns[2].metadata["source_cell_types"] == {"number": 18}


@pytest.mark.parametrize(
    ("name", "options"),
    [
        ("reference_groups.tsv", ImportOptions(SourceFormat.DELIMITED, delimiter="\t")),
        ("preamble.csv", ImportOptions(SourceFormat.DELIMITED, skip_rows=2)),
        ("two_sheets.xlsx", ImportOptions(SourceFormat.XLSX, sheet="Measurements")),
    ],
)
def test_reference_variants_import_identically(project, data_files, name, options):
    version = project.import_file(data_files[name], options)
    assert project.read_all(version) == expected_reference_rows(data_files)


def test_decimal_comma_and_semicolon(project, data_files):
    options = ImportOptions(SourceFormat.DELIMITED, delimiter=";", decimal_separator=",")
    version = project.import_file(data_files["reference_semicolon_comma.csv"], options)
    assert version.columns[2].data_type is DataType.FLOAT64
    assert project.read_all(version)[0] == ("U01", "Control", 10.5)


def test_identifiers_keep_leading_zeros(project, data_files):
    source = data_files["leading_zero_ids.csv"]
    preview = project.preview(source)
    assert preview.suggestions[0].spec.data_type is DataType.STRING
    assert "leading zeros" in preview.suggestions[0].reason
    version = project.import_file(source, changes={0: {"role": ColumnRole.IDENTIFIER}})
    assert [r[0] for r in project.read_all(version)] == ["001", "002", "010"]
    with pytest.raises(InvalidColumnSpecError):
        project.import_file(
            source,
            name="as numbers",
            changes={0: {"role": ColumnRole.IDENTIFIER, "data_type": DataType.INT64}},
        )


def test_blank_cells_and_missing_tokens_are_counted_separately(project, data_files):
    blank = project.import_file(data_files["missing_response_blank.csv"])
    assert blank.columns[2].data_type is DataType.INT64
    assert project.read_all(blank)[3][2] is None
    assert blank.columns[2].metadata["blank_count"] == 1
    assert blank.columns[2].metadata["missing_token_counts"] == {}

    source = data_files["missing_response_token.csv"]
    preview = project.preview(source)
    assert preview.suggestions[2].spec.data_type is DataType.STRING
    assert preview.suggestions[2].suggested_missing_tokens == ("NA",)
    with pytest.raises(DatasetImportError) as excinfo:
        project.import_file(source, name="forced", changes={2: {"data_type": DataType.INT64}})
    assert excinfo.value.issues[0].code == "type_mismatch"
    options = ImportOptions(SourceFormat.DELIMITED, missing_tokens=("NA",))
    token = project.import_file(source, options, name="with token")
    assert project.read_all(token)[3][2] is None
    assert token.columns[2].metadata["blank_count"] == 0
    assert token.columns[2].metadata["missing_token_counts"] == {"NA": 1}
    assert token.transformation["options"]["missing_tokens"] == ["NA"]


def test_failed_import_leaves_no_trace(project, data_files):
    before_manifest = read_json(project.root, MANIFEST_FILE)["files"]
    with pytest.raises(DatasetImportError) as excinfo:
        project.import_file(
            data_files["non_numeric_response.csv"], changes={2: {"data_type": DataType.INT64}}
        )
    issue = excinfo.value.issues[0]
    assert issue.row == 7 and "'abc'" in issue.message and issue.column == "response"
    assert data_files_listing(project.root) == []
    assert project.rows("SELECT COUNT(*) FROM datasets") == [(0,)]
    assert project.rows("SELECT COUNT(*) FROM raw_files") == [(0,)]
    [(state, error)] = project.rows("SELECT state, error_json FROM import_operations")
    assert state == "failed" and json.loads(error)["code"] == "import_failed"
    assert read_json(project.root, MANIFEST_FILE)["files"] == before_manifest
    assert project.projects.inspect_project(project.root).issues == []


def test_duplicate_column_names(project, data_files):
    source = data_files["duplicate_headers.csv"]
    preview = project.preview(source)
    assert [s.spec.name for s in preview.suggestions] == ["value", "value_2", "column_3", "note"]
    assert {i.code for i in preview.issues} == {"duplicate_column_name", "blank_column_name"}
    version = project.import_file(source)
    assert version.columns[1].metadata["source_name"] == "value"
    assert version.columns[2].metadata["source_name"] == ""
    with pytest.raises(InvalidColumnSpecError, match="more than once"):
        project.import_file(source, name="dup", changes={1: {"name": "value"}})


def test_empty_sources(project, data_files):
    version = project.import_file(data_files["empty_with_header.csv"])
    assert (version.row_count, version.column_count) == (0, 3)
    assert [w.code for w in version.warnings] == ["empty_dataset"]
    assert project.read_all(version) == []
    preview = project.preview(data_files["empty_file.csv"])
    assert preview.has_errors and preview.column_count == 0
    with pytest.raises(InvalidColumnSpecError):
        project.import_file(data_files["empty_file.csv"])


@pytest.mark.parametrize(
    ("name", "rows"),
    [
        ("duplicate_unit_id.csv", 19),
        ("unknown_group.csv", 19),
        ("unequal_groups.csv", 16),
        ("repeated_measures.csv", 18),
    ],
)
def test_design_variants_are_imported_as_is(project, data_files, name, rows):
    """Import never removes rows or infers independence; design checks belong to P3."""
    version = project.import_file(data_files[name])
    assert version.row_count == rows
    assert len(project.read_all(version)) == rows


def test_special_values_round_trip_through_parquet(project, data_files):
    numbers = project.import_file(data_files["special_numbers.csv"])
    values = [r[0] for r in project.read_all(numbers)]
    assert values == [0.1, 1e-07, 5e-324, 1.7976931348623157e308, -0.0, 2.5]
    flags = project.import_file(data_files["booleans.csv"])
    assert [r[0] for r in project.read_all(flags)] == [True, False, True]
    quoted = project.import_file(data_files["quoted_fields.csv"])
    assert [r[1] for r in project.read_all(quoted)] == ["two\nlines", "has, comma", 'say "hi"']
    censored = project.preview(data_files["censored.csv"])
    assert censored.suggestions[0].spec.data_type is DataType.STRING


def test_versions_and_definitions_are_immutable(project, data_files):
    version = project.import_file(data_files["reference_groups.csv"])
    conn = connect(project.root / DATABASE_FILE)
    try:
        for sql in (
            "UPDATE dataset_versions SET row_count = 1",
            "DELETE FROM dataset_versions",
            "UPDATE raw_files SET sha256 = 'x'",
            "DELETE FROM raw_files",
            "UPDATE dataset_columns SET data_type = 'float64'",
            "DELETE FROM dataset_columns",
            # Since migration 006 metadata is immutable too; a change is a new version.
            "UPDATE dataset_columns SET unit_symbol = 'mg' WHERE column_position = 2",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql)
    finally:
        conn.close()
    assert project.datasets.get_version(project.session, version.dataset_version_id).row_count == 18


def test_names_and_repeated_sources(project, data_files):
    source = data_files["reference_groups.csv"]
    project.import_file(source, name="Reference")
    with pytest.raises(DuplicateDatasetNameError):
        project.import_file(source, name="reference")
    assert project.preview(source).already_imported_as == ("Reference",)
    second = project.import_file(source, name="Reference again")
    assert (
        second.raw_file.relative_path
        != project.datasets.list_datasets(project.session)[0].raw_file.relative_path
    )
    assert [v.dataset_name for v in project.datasets.list_datasets(project.session)] == [
        "Reference",
        "Reference again",
    ]


def test_source_changed_after_preview(project, data_files, tmp_path):
    source = tmp_path / "changing.csv"
    shutil.copy(data_files["reference_groups.csv"], source)
    request = project.request(source)
    source.write_text(source.read_text(encoding="utf-8") + "U19,Control,12\n", encoding="utf-8")
    with pytest.raises(DatasetImportError) as excinfo:
        project.datasets.import_dataset(project.session, request)
    assert excinfo.value.issues[0].code == "source_changed"
    assert data_files_listing(project.root) == []


def test_reader_windows_cross_row_groups(project, tmp_path):
    source = write_large_csv(tmp_path / "large.csv", 70_000)
    version = project.import_file(source)
    assert [c.data_type for c in version.columns] == [
        DataType.STRING,
        DataType.STRING,
        DataType.INT64,
        DataType.FLOAT64,
    ]
    reader = project.datasets.open_table(project.session, version.dataset_version_id)
    try:
        window = reader.read_rows(65_530, 12)
        assert [r[0] for r in window] == [f"U{i:07d}" for i in range(65_530, 65_542)]
        assert reader.row_groups_read == 2
        assert reader.read_rows(69_998, 10) == reader.read_rows(69_998, 2)
        assert reader.read_rows(70_000, 5) == []
    finally:
        reader.close()


# --------------------------------------------------------------- integrity checks
def test_modified_or_corrupt_files_are_detected(tmp_path, data_files):
    project = Project(tmp_path)
    version = project.import_file(data_files["reference_groups.csv"])
    project.session.close()
    raw = project.root / version.raw_file.relative_path
    parquet = project.root / version.relative_path

    raw.write_bytes(raw.read_bytes().replace(b"U01,Control,10", b"U01,Control,99"))
    report = project.projects.inspect_project(project.root)
    assert [i.path for i in report.errors() if i.code == "data_file_checksum_mismatch"] == [
        version.raw_file.relative_path
    ]
    with pytest.raises(ProjectIntegrityError):
        project.projects.open_project(project.root)
    shutil.copy(data_files["reference_groups.csv"], raw)  # restore

    original = parquet.read_bytes()
    parquet.write_bytes(original[:100] + b"\x00" * 50 + original[150:])
    assert project.projects.inspect_project(project.root).has_code("data_file_checksum_mismatch")
    store = FileSystemDatasetStore(project.root)
    with pytest.raises(DatasetFileError, match="checksum"):
        store.open_reader(version.dataset_version_id)
    parquet.unlink()
    assert project.projects.inspect_project(project.root).has_code("data_file_missing")
    with pytest.raises(DatasetFileError, match="missing"):
        store.open_reader(version.dataset_version_id)


def test_stale_manifest_is_a_warning_fixed_on_save(project, data_files):
    project.import_file(data_files["reference_groups.csv"])
    manifest = read_json(project.root, MANIFEST_FILE)
    manifest["files"] = manifest["files"][:2]  # as if the process stopped before the rebuild
    write_json(project.root, MANIFEST_FILE, manifest)
    report = project.projects.inspect_project(project.root)
    assert report.ok
    assert [i.code for i in report.issues if i.severity is Severity.WARNING] == [
        "manifest_out_of_date"
    ]
    project.session.save()
    assert project.projects.inspect_project(project.root).issues == []
