"""Archive manifests and entry-name rules."""

from __future__ import annotations

import pytest

from pyr_stateplot.domain.archive import (
    ArchiveFile,
    ArchiveManifest,
    ArchiveOptions,
    name_problems,
    unsafe_name,
)

MANIFEST = ArchiveManifest(
    "p", "Étude 1", "2026-12-11T10:00:00.000Z", "0.1.0", 5, ArchiveOptions(False, True),
    (ArchiveFile("project/a.csv", "raw_file", 3, "0" * 64), ArchiveFile("x", "y", 2, "f" * 64)),
    ("a note",),
)  # fmt: skip


def test_manifest_round_trips_and_counts():
    assert ArchiveManifest.from_dict(MANIFEST.to_dict()) == MANIFEST
    assert MANIFEST.total_bytes == 5
    assert [f.path for f in MANIFEST.project_files] == ["project/a.csv"]


@pytest.mark.parametrize(
    "name",
    [
        "/etc/passwd", "../x", "project/../../x", "project/./x", "project//x", "project/",
        "C:/x", "C:x", "project\\x", "project/a\x00b", "project/a\nb", "", "x" * 2000,
        "project/con", "project/LPT1.txt", "project/a ", "project/ a", "project/a.", "a/b:ads",
    ],
)  # fmt: skip
def test_unsafe_names(name):
    assert unsafe_name(name)


@pytest.mark.parametrize(
    "name", ["project/data/raw/1/My data (2).csv", "a", "project/été/数据.csv", "a/.hidden"]
)
def test_safe_names(name):
    assert unsafe_name(name) is None


@pytest.mark.parametrize(
    "names",
    [
        ["a/b", "a/b"],
        ["a/Data.csv", "a/data.CSV"],  # one file on macOS and Windows
        ["a/\u00e9", "a/e\u0301"],  # two spellings of one character
        ["a/b", "a/b/c"],  # a file and a folder
        ["A/b", "a/B/c"],
    ],
)
def test_names_that_would_collide(names):
    assert len(name_problems(names)) == 1
    assert name_problems(["a/b", "a/c", "b"]) == []


def changed(**changes):
    return {**MANIFEST.to_dict(), **changes}


@pytest.mark.parametrize(
    "data",
    [
        None, [], {}, changed(format="zip"), changed(archive_version=2),
        changed(archive_version=0), changed(archive_version="1"), changed(archive_version=True),
        changed(project_id=1), changed(project_name=None), changed(options=None),
        changed(database_schema_version="5"), changed(files=None), changed(files=["a"]),
        *(
            changed(files=[{"path": "a", "role": "r", "size_bytes": 1, "sha256": "0" * 64, **bad}])
            for bad in (
                {"path": 1}, {"role": None}, {"size_bytes": -1}, {"size_bytes": True},
                {"size_bytes": 1.5}, {"sha256": "0" * 63}, {"sha256": "G" * 64}, {"sha256": None},
            )
        ),
    ],
)  # fmt: skip
def test_malformed_manifests_are_refused(data):
    with pytest.raises(ValueError):
        ArchiveManifest.from_dict(data)
