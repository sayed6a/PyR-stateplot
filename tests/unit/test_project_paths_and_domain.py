import os

import pytest

from pyr_stateplot.domain.errors import (
    InvalidProjectNameError,
    PathContainmentError,
    ProjectIntegrityError,
)
from pyr_stateplot.domain.project import IntegrityReport, Severity, validate_project_name
from pyr_stateplot.infrastructure.storage.paths import resolve_inside, to_relative


@pytest.mark.parametrize(
    "bad",
    [
        "",
        " data/x.csv",
        "/etc/passwd",
        "../outside.txt",
        "data/../../outside.txt",
        "data/./x.csv",
        "data//x.csv",
        "data\\x.csv",
        "C:/Windows/x",
        "C:x",
        "data/x\x00.csv",
    ],
)
def test_resolve_inside_rejects_unsafe_paths(tmp_path, bad):
    with pytest.raises(PathContainmentError):
        resolve_inside(tmp_path, bad)


def test_resolve_inside_accepts_nested_relative_path(tmp_path):
    assert resolve_inside(tmp_path, "data/raw/x.csv") == tmp_path / "data" / "raw" / "x.csv"


def test_symlink_escaping_the_root_is_rejected(tmp_path):
    root = tmp_path / "project"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    os.symlink(outside, root / "link")
    with pytest.raises(PathContainmentError):
        resolve_inside(root, "link/secret.txt")


def test_symlink_inside_the_root_is_allowed(tmp_path):
    (tmp_path / "data").mkdir()
    os.symlink(tmp_path / "data", tmp_path / "alias")
    assert resolve_inside(tmp_path, "alias/x.csv").name == "x.csv"


def test_to_relative_uses_forward_slashes(tmp_path):
    target = tmp_path / "data" / "raw" / "x.csv"
    assert to_relative(tmp_path, target) == "data/raw/x.csv"


def test_project_name_validation():
    assert validate_project_name("  Reference Study  ") == "Reference Study"
    for bad in ["", "   ", "a" * 201, "line\nbreak", "tab\there"]:
        with pytest.raises(InvalidProjectNameError):
            validate_project_name(bad)
    with pytest.raises(InvalidProjectNameError):
        validate_project_name(None)  # type: ignore[arg-type]


def test_integrity_report_separates_errors_and_warnings():
    report = IntegrityReport(root="/p")
    assert report.ok
    report.add(Severity.WARNING, "schema_version_mismatch", "w")
    assert report.ok and len(report.warnings()) == 1
    report.add(Severity.ERROR, "manifest_missing", "manifest.json is missing", "manifest.json")
    assert not report.ok and report.has_code("manifest_missing")
    error = ProjectIntegrityError(report)
    assert "manifest.json is missing" in error.message
    assert error.to_dict()["code"] == "project_integrity_error"
