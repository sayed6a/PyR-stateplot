"""Command-line smoke tests, in a child interpreter (as a user would) and in-process."""

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path

import pyr_stateplot
from pyr_stateplot.__main__ import EXIT_CHECK_FAILED, EXIT_OK
from pyr_stateplot.__main__ import main as cli_main

SRC = Path(__file__).resolve().parents[2] / "src"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONPATH=str(SRC), QT_QPA_PLATFORM="offscreen")
    return subprocess.run(
        [sys.executable, "-m", "pyr_stateplot", *args],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        check=False,
    )


class CliTests(unittest.TestCase):
    def test_version(self):
        result = run_cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(lines[0], f"PyR stateplot {pyr_stateplot.__version__}")
        self.assertEqual(lines[1], pyr_stateplot.COPYRIGHT)
        self.assertIn("GNU General Public License, version 3 or any later version", lines[2])
        self.assertIn("NO WARRANTY", lines[3])
        self.assertIn("LICENSE", lines[4])

    def test_check_environment_reports_each_component(self):
        result = run_cli("--check-environment")
        self.assertIn(result.returncode, (0, 1), result.stderr)
        for name in ("Python:", "R:", "Qt (PySide6):"):
            self.assertIn(name, result.stdout)
        has_error_line = "[ERROR  ]" in result.stdout
        self.assertEqual(result.returncode == 1, has_error_line)

    def test_in_process_version_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            cli_main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(pyr_stateplot.__version__, out.getvalue())

    def test_in_process_check_environment_matches_report(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["--check-environment"])
        expected = EXIT_CHECK_FAILED if "[ERROR  ]" in out.getvalue() else EXIT_OK
        self.assertEqual(code, expected)
        self.assertIn("Python:", out.getvalue())

    @unittest.skipIf(
        importlib.util.find_spec("PySide6") is not None, "PySide6 installed; covered by UI test"
    )
    def test_gui_launch_without_pyside6_fails_clearly(self):
        result = run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("PySide6", result.stderr)
