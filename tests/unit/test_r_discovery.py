"""Finding Rscript when PATH is short (an app opened from Finder or the Start menu)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from pyr_stateplot.bootstrap.app_config import load_config
from pyr_stateplot.bootstrap.dependency_check import (
    CheckStatus,
    RscriptLocation,
    RscriptSource,
    check_located_r,
    locate_rscript,
    standard_rscript_locations,
)
from pyr_stateplot.bootstrap.user_settings import (
    SETTINGS_FILE,
    UserSettings,
    load_settings,
    save_settings,
    settings_path,
)
from pyr_stateplot.shared.errors import ConfigurationError


def config_for(tmp_path: Path, **env: str):
    return load_config(env={"PYR_STATEPLOT_DATA_DIR": str(tmp_path / "data"), **env})


def executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


# ---------------------------------------------------------------- precedence
def test_environment_variable_comes_first(tmp_path):
    chosen = tmp_path / "env" / "Rscript"
    cfg = config_for(tmp_path, PYR_STATEPLOT_RSCRIPT=str(chosen))
    found = locate_rscript(
        cfg,
        which=lambda _: "/path/Rscript",
        settings=UserSettings(rscript=Path("/saved/Rscript")),
        candidates=[Path("/std/Rscript")],
        is_executable=lambda _p: True,
    )
    assert found == RscriptLocation(chosen, RscriptSource.ENVIRONMENT)
    assert "PYR_STATEPLOT_RSCRIPT" in found.describe()


def test_saved_setting_beats_path_and_is_kept_even_if_missing(tmp_path):
    cfg = config_for(tmp_path)
    found = locate_rscript(
        cfg,
        which=lambda _: "/path/Rscript",
        settings=UserSettings(rscript=tmp_path / "gone" / "Rscript"),
        candidates=[],
    )
    # A chosen R that disappeared is reported, never swapped for another R.
    assert found.path == tmp_path / "gone" / "Rscript"
    assert found.source is RscriptSource.SETTINGS


def test_path_beats_standard_locations(tmp_path):
    found = locate_rscript(
        config_for(tmp_path),
        which=lambda _: "/path/Rscript",
        settings=UserSettings(),
        candidates=[Path("/std/Rscript")],
        is_executable=lambda _p: True,
    )
    assert found == RscriptLocation(Path("/path/Rscript"), RscriptSource.PATH)


def test_first_executable_standard_location_is_used(tmp_path):
    missing = tmp_path / "a" / "Rscript"
    not_executable = tmp_path / "b" / "Rscript"
    not_executable.parent.mkdir()
    not_executable.write_text("text", encoding="utf-8")
    good = executable(tmp_path / "c" / "Rscript")
    later = executable(tmp_path / "d" / "Rscript")
    found = locate_rscript(
        config_for(tmp_path),
        which=lambda _: None,
        settings=UserSettings(),
        candidates=[missing, not_executable, good, later],
    )
    if os.name == "posix":
        assert found == RscriptLocation(good, RscriptSource.STANDARD)
    assert "standard install location" in found.describe()


def test_nothing_found(tmp_path):
    found = locate_rscript(
        config_for(tmp_path), which=lambda _: None, settings=UserSettings(), candidates=[]
    )
    assert found == RscriptLocation(None, RscriptSource.NONE)
    result = check_located_r(found)
    assert result.status is CheckStatus.WARNING
    assert "Settings" in result.summary


def test_saved_settings_are_read_from_the_data_folder(tmp_path):
    cfg = config_for(tmp_path)
    chosen = executable(tmp_path / "R" / "Rscript")
    save_settings(settings_path(cfg), UserSettings(rscript=chosen))
    found = locate_rscript(cfg, which=lambda _: "/path/Rscript", candidates=[])
    assert found == RscriptLocation(chosen, RscriptSource.SETTINGS)


def test_a_damaged_settings_file_stops_the_search(tmp_path):
    cfg = config_for(tmp_path)
    settings_path(cfg).parent.mkdir(parents=True)
    settings_path(cfg).write_text("{not json", encoding="utf-8")
    found = locate_rscript(cfg, which=lambda _: "/path/Rscript", candidates=[])
    assert found.path is None and found.problem
    assert str(settings_path(cfg)) in found.problem
    result = check_located_r(found)
    assert result.status is CheckStatus.ERROR
    assert "not valid JSON" in result.summary


def test_found_r_is_checked_and_its_source_shown(tmp_path):
    def run(args, **_kwargs):
        import subprocess

        return subprocess.CompletedProcess(args, 0, "R_VERSION=4.5.2\nJSONLITE=2.0.0\n", "")

    rscript = executable(tmp_path / "Rscript")
    result = check_located_r(RscriptLocation(rscript, RscriptSource.STANDARD), run=run)
    assert result.status is CheckStatus.OK
    assert result.summary == "R 4.5.2 with jsonlite 2.0.0 (found in a standard install location)"
    assert result.details["found by"] == "standard install location"
    assert result.details["path"] == str(rscript)


# ---------------------------------------------------------- install folders
def test_macos_locations_in_shell_path_order(tmp_path):
    found = standard_rscript_locations("darwin", {}, root=tmp_path)
    assert found == [
        tmp_path / "opt/homebrew/bin/Rscript",
        tmp_path / "usr/local/bin/Rscript",
        tmp_path / "Library/Frameworks/R.framework/Resources/bin/Rscript",
        tmp_path / "opt/local/bin/Rscript",
    ]


def test_windows_versions_are_listed_newest_first(tmp_path):
    program_files = tmp_path / "Program Files"
    for release in ("R-4.4.3", "R-4.10.0", "R-4.5.2"):
        (program_files / "R" / release / "bin").mkdir(parents=True)
    (program_files / "R" / "not-r").mkdir()
    local = tmp_path / "Local"
    (local / "Programs" / "R" / "R-4.5.1" / "bin").mkdir(parents=True)
    env = {
        "ProgramFiles": str(program_files),
        "ProgramW6432": str(program_files),  # the same folder is listed once
        "LOCALAPPDATA": str(local),
    }
    found = standard_rscript_locations("win32", env)
    releases = [path.parents[1].name for path in found if path.parent.name == "bin"]
    assert releases == ["R-4.10.0", "R-4.5.2", "R-4.4.3", "R-4.5.1"]
    assert found[1] == program_files / "R" / "R-4.10.0" / "bin" / "x64" / "Rscript.exe"


def test_windows_without_r_folders(tmp_path):
    assert standard_rscript_locations("win32", {"ProgramFiles": str(tmp_path)}) == []
    assert standard_rscript_locations("win32", {}) == []


def test_linux_fixed_then_opt_r_newest_first(tmp_path):
    for release in ("4.4.1", "4.5.2"):
        (tmp_path / "opt" / "R" / release / "bin").mkdir(parents=True)
    found = standard_rscript_locations("linux", {}, root=tmp_path)
    assert found == [
        tmp_path / "usr/bin/Rscript",
        tmp_path / "usr/local/bin/Rscript",
        tmp_path / "opt/R/4.5.2/bin/Rscript",
        tmp_path / "opt/R/4.4.1/bin/Rscript",
    ]


# ---------------------------------------------------------------- settings
def test_settings_round_trip_and_file_format(tmp_path):
    path = tmp_path / "data" / SETTINGS_FILE
    rscript = tmp_path / "R" / "bin" / "Rscript"
    assert load_settings(path) == UserSettings()
    save_settings(path, UserSettings(rscript=rscript))
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "schema_version": 1,
        "rscript": str(rscript),
    }
    assert load_settings(path) == UserSettings(rscript=rscript)
    save_settings(path, UserSettings())
    assert load_settings(path) == UserSettings()
    assert [p.name for p in path.parent.iterdir()] == [SETTINGS_FILE]  # no temp files left


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("[]", "must hold an object"),
        ('{"schema_version": 2}', "schema version 2"),
        ('{"schema_version": 1, "rscript": "relative/Rscript"}', "absolute path"),
        ('{"schema_version": 1, "rscript": 5}', "must be text"),
    ],
)
def test_bad_settings_files_are_reported(tmp_path, content, message):
    path = tmp_path / SETTINGS_FILE
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigurationError, match=message):
        load_settings(path)


def test_relative_rscript_is_not_saved(tmp_path):
    path = tmp_path / SETTINGS_FILE
    with pytest.raises(ConfigurationError, match="absolute"):
        save_settings(path, UserSettings(rscript=Path("Rscript")))
    assert not path.exists()
