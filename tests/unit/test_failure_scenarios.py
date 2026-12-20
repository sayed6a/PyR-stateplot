"""The record of required failure scenarios names tests that exist (PRD v1.0 section 19.3)."""

from __future__ import annotations

import re
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
RECORD = REPOSITORY / "docs" / "testing" / "FAILURE_SCENARIOS.md"


def test_every_scenario_has_an_existing_test_or_a_reason():
    tests = {
        name
        for path in (REPOSITORY / "tests").rglob("test_*.py")
        for name in re.findall(r"^ *def (test_\w+)", path.read_text(encoding="utf-8"), re.M)
    }
    rows = [
        line.split("|")[1:4]
        for line in RECORD.read_text(encoding="utf-8").splitlines()
        if line.startswith("|") and not line.startswith(("|---", "| Scenario"))
    ]
    assert len(rows) == 15  # as many as the specification lists
    for scenario, behaviour, named in rows:
        names = re.findall(r"`(test_\w+)`", named)
        assert names or "Not applicable" in behaviour, scenario
        assert set(names) <= tests, scenario
