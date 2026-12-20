"""M3 data-quality checks: each finding names its columns and rows; nothing changes."""

from __future__ import annotations

from dataclasses import replace

import pytest

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.domain.dataset import (
    ColumnLimits,
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    MeasurementLevel,
    SourceFormat,
)
from pyr_stateplot.domain.quality import Concern, QualityCheck
from pyr_stateplot.infrastructure.storage.checksums import sha256_file
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from tests.fixtures.projects import make_service

SOURCE = (
    "unit,group,dose,conc,note,batch,site\n"
    "U01,Control,low,0.02,1.5,B1,A\n"  # row 1: below LOD (0.05)
    "U02,Control,low,0.07,2.5,B1,A\n"  # row 2: between LOD and LLOQ (0.1)
    "U03,control ,high,0.5,<0.1,B1,A\n"  # row 3: spelling variant, text among numbers
    "U03,Treated,high,3.0,4,B1,A\n"  # row 4: U03 in two groups; above ULOQ (2.0)
    "U05,Treated,high,,5,B1,A\n"  # row 5: missing outcome
    "U05,Treated,high,,5,B1,A\n"  # row 6: exact repeat of row 5
)


def import_csv(tmp_path, text, roles):
    projects = make_service()
    root = tmp_path / "Q"
    projects.create_project(root, "Q", None)
    source = tmp_path / "q.csv"
    source.write_text(text, encoding="utf-8")
    datasets = DatasetService(FileSystemDatasetStore)
    session = projects.open_project(root)
    preview = datasets.preview_import(session, source, ImportOptions(SourceFormat.DELIMITED))
    specs = {s.name: s for s in preview.suggested_specs()}
    for name, fields in roles.items():
        specs[name] = replace(specs[name], **fields)
    request = ImportRequest(
        source, preview.options, tuple(specs.values()), "Q", None, preview.sha256
    )
    return session, datasets, datasets.import_dataset(session, request), root


@pytest.fixture
def checked(tmp_path):
    session, datasets, version, root = import_csv(
        tmp_path,
        SOURCE,
        {
            "unit": {"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
            "group": {"role": ColumnRole.GROUP, "measurement_level": MeasurementLevel.NOMINAL},
            "conc": {
                "role": ColumnRole.OUTCOME,
                "measurement_level": MeasurementLevel.RATIO,
                "limits": ColumnLimits(0.05, 0.1, 2.0),
            },
            "note": {"data_type": DataType.STRING},
        },
    )
    before = sha256_file(root / version.relative_path)
    report = datasets.check_quality(session, version.dataset_version_id)
    assert sha256_file(root / version.relative_path) == before  # checks change nothing
    yield report
    session.close()


def find(report, check):
    found = [i for i in report.issues if i.check is check]
    assert found, [i.check for i in report.issues]
    return found


def test_every_planted_problem_is_found_with_its_rows(checked):
    report = checked
    assert report.row_count == 6
    (missing,) = find(report, QualityCheck.MISSING_VALUES)
    assert missing.columns == ("conc",) and missing.rows == (4, 5)
    assert missing.concern is Concern.WARNING  # an outcome
    (repeat,) = find(report, QualityCheck.DUPLICATE_ROWS)
    assert repeat.rows == (5,) and "6 repeats 5" in repeat.message
    (ids,) = find(report, QualityCheck.DUPLICATE_IDENTIFIERS)
    assert ids.concern is Concern.NOTE and ids.rows == (2, 3, 4, 5)
    assert "pseudoreplication" in ids.user_action
    (conflict,) = find(report, QualityCheck.UNIT_GROUP_CONFLICT)
    assert conflict.rows == (2, 3) and "'U03'" in conflict.message
    (variant,) = find(report, QualityCheck.CATEGORY_VARIANTS)
    assert variant.rows == (2,) and "'Control' / 'control '" in variant.message
    (text,) = find(report, QualityCheck.TEXT_IN_NUMBER_COLUMN)
    assert text.rows == (2,) and "'<0.1' (row 3)" in text.message
    (below,) = find(report, QualityCheck.BELOW_DETECTION_LIMIT)
    assert below.rows == (0,)
    (outside,) = find(report, QualityCheck.OUTSIDE_QUANTIFICATION_RANGE)
    assert outside.rows == (1, 3) and "0.1–2" in outside.message
    constant = find(report, QualityCheck.CONSTANT_COLUMN)
    assert {c.columns for c in constant} == {("batch",), ("site",)}
    (no_unit,) = find(report, QualityCheck.MEASUREMENT_WITHOUT_UNIT)
    assert no_unit.columns == ("conc",)
    # Problems first, then warnings, then notes.
    order = [i.concern for i in report.issues]
    assert order == sorted(order, key=[Concern.PROBLEM, Concern.WARNING, Concern.NOTE].index)


def test_a_clean_dataset_has_no_warnings(tmp_path, data_files):
    session, datasets, version, _root = import_csv(
        tmp_path,
        data_files["reference_groups.csv"].read_text(encoding="utf-8"),
        {
            "unit_id": {"role": ColumnRole.EXPERIMENTAL_UNIT_ID},
            "group": {"role": ColumnRole.GROUP},
            "response": {"role": ColumnRole.OUTCOME, "unit": "mg"},
        },
    )
    try:
        report = datasets.check_quality(session, version.dataset_version_id)
    finally:
        session.close()
    assert report.by_concern(Concern.PROBLEM) == ()
    assert report.by_concern(Concern.WARNING) == ()
    assert report.issues == ()


def test_missing_metadata_is_noted(tmp_path):
    session, datasets, version, _root = import_csv(tmp_path, "a,b\n1,x\n2,y\n", {})
    try:
        report = datasets.check_quality(session, version.dataset_version_id)
    finally:
        session.close()
    assert [i.check for i in report.issues] == [QualityCheck.NO_UNIT_IDENTIFIER]


def test_values_outside_levels_are_a_problem(tmp_path):
    """Levels are enforced on every write, so this is found only in a damaged project."""
    import pyarrow as pa

    from pyr_stateplot.domain.dataset import ColumnInfo
    from pyr_stateplot.infrastructure.quality import check_quality

    column = ColumnInfo(
        "c", 0, "dose", DataType.STRING, None, MeasurementLevel.ORDINAL, None, None, {},
        levels=("low", "high"),
    )  # fmt: skip
    session, datasets, version, _root = import_csv(tmp_path, "dose\nlow\n", {})
    session.close()
    report = check_quality(
        replace(version, columns=(column,)), pa.table({"dose": ["low", "mid", None]})
    )
    (issue,) = [i for i in report.issues if i.check is QualityCheck.OUTSIDE_LEVELS]
    assert issue.concern is Concern.PROBLEM and issue.rows == (1,)
