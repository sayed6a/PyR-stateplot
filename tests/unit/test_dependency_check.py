import importlib.metadata
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pyr_stateplot.bootstrap.app_config import load_config
from pyr_stateplot.bootstrap.dependency_check import (
    CheckResult,
    CheckStatus,
    check_program_files,
    check_python,
    check_qt,
    check_r,
    find_rscript,
    format_report,
    has_errors,
)


def fake_run(stdout="", stderr="", returncode=0, raises=None, calls=None):
    def run(args, **kwargs):
        if calls is not None:
            calls.append((args, kwargs))
        if raises is not None:
            raise raises
        return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=stderr)

    return run


class PythonCheckTests(unittest.TestCase):
    def test_supported_versions(self):
        self.assertIs(check_python((3, 13, 15)).status, CheckStatus.OK)
        self.assertIs(check_python((3, 14, 10)).status, CheckStatus.OK)

    def test_unsupported_versions(self):
        self.assertIs(check_python((3, 12, 9)).status, CheckStatus.ERROR)
        self.assertIs(check_python((3, 15, 0)).status, CheckStatus.ERROR)


class RCheckTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.rscript = Path(self._tmp.name) / "Rscript"
        self.rscript.write_text("placeholder executable for tests")

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_r_is_a_setup_warning(self):
        result = check_r(None)
        self.assertIs(result.status, CheckStatus.WARNING)
        self.assertIn("R was not found", result.summary)

    def test_configured_path_that_does_not_exist_is_an_error(self):
        result = check_r(Path("/nonexistent/bin/Rscript"))
        self.assertIs(result.status, CheckStatus.ERROR)

    def test_supported_r_with_jsonlite_is_ok(self):
        calls = []
        run = fake_run("R_VERSION=4.5.2\nJSONLITE=2.0.0\n", calls=calls)
        result = check_r(self.rscript, run=run)
        self.assertIs(result.status, CheckStatus.OK)
        self.assertEqual(result.details["version"], "4.5.2")
        self.assertEqual(result.details["jsonlite"], "2.0.0")
        args, kwargs = calls[0]
        self.assertIsInstance(args, list)
        self.assertEqual(args[:3], [str(self.rscript), "--vanilla", "-e"])
        self.assertIs(kwargs["shell"], False)
        self.assertIn("timeout", kwargs)

    def test_old_r_is_a_warning(self):
        result = check_r(self.rscript, run=fake_run("R_VERSION=4.4.1\nJSONLITE=2.0.0\n"))
        self.assertIs(result.status, CheckStatus.WARNING)
        self.assertIn("older than the supported minimum", result.summary)

    def test_missing_jsonlite_is_a_warning(self):
        result = check_r(self.rscript, run=fake_run("R_VERSION=4.5.2\nJSONLITE=NA\n"))
        self.assertIs(result.status, CheckStatus.WARNING)
        self.assertIn("jsonlite", result.summary)

    def test_nonzero_exit_reports_stderr(self):
        result = check_r(self.rscript, run=fake_run(stderr="Error: boom\n", returncode=1))
        self.assertIs(result.status, CheckStatus.ERROR)
        self.assertIn("boom", result.details["stderr"])

    def test_timeout_and_start_failure_are_errors(self):
        timeout = subprocess.TimeoutExpired(cmd="Rscript", timeout=1)
        self.assertIs(check_r(self.rscript, run=fake_run(raises=timeout)).status, CheckStatus.ERROR)
        denied = PermissionError("denied")
        self.assertIs(check_r(self.rscript, run=fake_run(raises=denied)).status, CheckStatus.ERROR)

    def test_unparseable_output_is_an_error(self):
        result = check_r(self.rscript, run=fake_run("something unexpected\n"))
        self.assertIs(result.status, CheckStatus.ERROR)


class FindRscriptTests(unittest.TestCase):
    def test_override_wins_over_path(self):
        rscript = Path(os.path.abspath("/opt/R/bin/Rscript"))
        env = {"PYR_STATEPLOT_RSCRIPT": str(rscript)}
        cfg = load_config(env=env, platform="darwin", home=Path("/h"))
        found = find_rscript(cfg, which=lambda _: "/usr/bin/Rscript")
        self.assertEqual(found, rscript)

    def test_path_lookup_and_absence(self):
        cfg = load_config(env={}, platform="darwin", home=Path("/h"))
        found = find_rscript(cfg, which=lambda _: "/usr/local/bin/Rscript")
        self.assertEqual(found, Path("/usr/local/bin/Rscript"))
        self.assertIsNone(find_rscript(cfg, which=lambda _: None, candidates=()))


class QtCheckTests(unittest.TestCase):
    def test_missing_pyside6_is_an_error(self):
        self.assertIs(check_qt(find_spec=lambda _: None).status, CheckStatus.ERROR)

    def test_present_pyside6_reports_version(self):
        result = check_qt(find_spec=lambda _: object(), version_of=lambda _: "6.12.0")
        self.assertIs(result.status, CheckStatus.OK)
        self.assertEqual(result.details["version"], "6.12.0")

    def test_version_comes_from_pyside6_essentials(self):
        def only_essentials(name):
            if name != "PySide6-Essentials":
                raise importlib.metadata.PackageNotFoundError(name)
            return "6.12.0"

        result = check_qt(find_spec=lambda _: object(), version_of=only_essentials)
        self.assertEqual(result.summary, "PySide6 6.12.0")

    def test_unknown_version_is_still_ok(self):
        def no_metadata(_):
            raise importlib.metadata.PackageNotFoundError("PySide6")

        result = check_qt(find_spec=lambda _: object(), version_of=no_metadata)
        self.assertIs(result.status, CheckStatus.OK)


class ReportTests(unittest.TestCase):
    def test_report_and_error_detection(self):
        results = [
            CheckResult("Python", CheckStatus.OK, "Python 3.13.15", {"version": "3.13.15"}),
            CheckResult("R", CheckStatus.WARNING, "R was not found"),
        ]
        text = format_report(results)
        self.assertIn("[OK     ] Python: Python 3.13.15", text)
        self.assertIn("[WARNING] R: R was not found", text)
        self.assertFalse(has_errors(results))
        qt_missing = CheckResult("Qt (PySide6)", CheckStatus.ERROR, "missing")
        self.assertTrue(has_errors([*results, qt_missing]))


class ProgramFilesTests(unittest.TestCase):
    MODULE = "pyr_stateplot.bootstrap.dependency_check"

    def test_a_complete_program(self):
        result = check_program_files()
        self.assertIs(result.status, CheckStatus.OK)
        self.assertIn("7 R scripts, database version 10", result.summary)

    def test_an_incomplete_program_is_named(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "one_way_anova.R").write_text("", encoding="utf-8")
        engine = "pyr_stateplot.infrastructure.statistics.r_engine.resources.files"
        with mock.patch(engine, return_value=folder):
            result = check_program_files()
        self.assertIs(result.status, CheckStatus.ERROR)
        self.assertIn("two_group.R", result.summary)
        self.assertNotIn("one_way_anova.R", result.summary)
        self.assertIn("Install the program again", result.summary)

    def test_migrations_that_are_missing_or_damaged(self):
        with mock.patch(f"{self.MODULE}.load_migrations", return_value=[]):
            self.assertIn("database migrations", check_program_files().summary)
        with mock.patch(f"{self.MODULE}.load_migrations", side_effect=RuntimeError("a gap")):
            result = check_program_files()
        self.assertIs(result.status, CheckStatus.ERROR)
        self.assertIn("a gap", result.summary)
