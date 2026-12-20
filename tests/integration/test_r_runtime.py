"""Probe the real R installation (skipped when Rscript is not available)."""

import shutil
import unittest
from pathlib import Path

from pyr_stateplot.bootstrap.dependency_check import MIN_R, CheckStatus, check_r

RSCRIPT = shutil.which("Rscript")


@unittest.skipIf(RSCRIPT is None, "Rscript not found on PATH")
class RealRuntimeTests(unittest.TestCase):
    def test_real_rscript_probe(self):
        result = check_r(Path(RSCRIPT))
        self.assertIn(result.status, (CheckStatus.OK, CheckStatus.WARNING), result.summary)
        major, minor = (int(p) for p in result.details["version"].split(".")[:2])
        if (major, minor) >= MIN_R and result.details["jsonlite"] != "NA":
            self.assertIs(result.status, CheckStatus.OK)
