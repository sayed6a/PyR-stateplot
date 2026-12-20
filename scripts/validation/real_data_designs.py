"""Real-data check of paired and two-factor designs (M4, ADR-019).

Reads two local sources already approved for the survey (no download) and works in a
temporary project that is deleted afterwards, so the validation project is not changed:

1. ChickWeight: weight on day 0 and day 21 as a same-unit paired design, after a recorded
   row filter. Chicks, rows and complete or incomplete pairs are compared with a plain-csv
   count, and one-way ANOVA must refuse the design.
2. Palmer penguins (raw): species x sex as two crossed factors with ``Individual ID`` as the
   unit. Units, repeated IDs and conflicting species and sex are compared with a plain-csv
   count; the design must be refused.

    uv run python scripts/validation/real_data_designs.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import re
import tempfile
from collections import defaultdict
from pathlib import Path

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.dataset import (
    ColumnRole,
    DataType,
    ImportOptions,
    ImportRequest,
    SourceFormat,
)
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.operations import ConditionOp, FilterRows, RowCondition

REPO = Path(__file__).resolve().parents[2]
SOURCES = REPO / "validation_data" / "sources"
CHICK = SOURCES / "r-chickweight" / "ChickWeight.csv"
PENGUINS = SOURCES / "palmerpenguins" / "penguins_raw.csv"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "designs.json"


def import_with_roles(session, source: Path, name: str, roles: dict, missing=()):
    datasets = services.create_dataset_service()
    options = ImportOptions(SourceFormat.DELIMITED, missing_tokens=missing)
    preview = datasets.preview_import(session, source, options)
    columns = []
    for spec in preview.suggested_specs():
        role = roles.get(spec.name, spec.role)
        changes: dict = {"role": role}
        if role is ColumnRole.EXPERIMENTAL_UNIT_ID:
            changes["data_type"] = DataType.STRING  # identifiers are text (import rule)
        columns.append(dataclasses.replace(spec, **changes))
    request = ImportRequest(source, preview.options, tuple(columns), name, None, preview.sha256)
    return datasets.import_dataset(session, request)


def issues(found) -> list[dict]:
    return [
        {
            "severity": str(i.severity),
            "code": i.code,
            "units": list(getattr(i, "units", ())),
            "message": i.message,
            "action": i.user_action,
        }
        for i in found
    ]


def chick_counts() -> dict:
    with CHICK.open(newline="") as f:
        rows = list(csv.DictReader(f))
    times: dict[str, set[int]] = defaultdict(set)
    for r in rows:
        times[r["Chick"]].add(int(r["Time"]))
    return {
        "rows": len(rows),
        "chicks": len(times),
        "rows_day_0_or_21": sum(1 for r in rows if r["Time"] in ("0", "21")),
        "complete_pairs": sum(1 for t in times.values() if {0, 21} <= t),
        "day_0_only": sorted((c for c, t in times.items() if 0 in t and 21 not in t), key=int),
    }


def penguin_counts() -> dict:
    with PENGUINS.open(newline="") as f:
        rows = list(csv.DictReader(f))
    n: dict[str, int] = defaultdict(int)
    species: dict[str, set[str]] = defaultdict(set)
    sex: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        n[r["Individual ID"]] += 1
        species[r["Individual ID"]].add(r["Species"])
        if r["Sex"] not in ("", "NA"):
            sex[r["Individual ID"]].add(r["Sex"])
    return {
        "rows": len(rows),
        "ids": len(n),
        "ids_with_several_rows": sum(1 for v in n.values() if v > 1),
        "ids_under_several_species": sum(1 for v in species.values() if len(v) > 1),
        "ids_with_conflicting_sex": sum(1 for v in sex.values() if len(v) > 1),
    }


def main() -> int:
    expected = {"chickweight": chick_counts(), "penguins": penguin_counts()}
    report: dict = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "independent_counts": expected,
    }
    failures: list[str] = []
    projects = services.create_project_service()
    experiments = services.create_experiment_service()
    datasets = services.create_dataset_service()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "M4 designs"
        projects.create_project(root, "M4 designs")
        session = projects.open_project(root)
        try:
            checks = run(session, experiments, datasets, expected, report)
        finally:
            session.close()
    report["checks"] = {name: {"app": a, "independent": b} for name, (a, b) in checks.items()}
    failures = [name for name, (a, b) in checks.items() if a != b]
    report["failures"] = failures
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["checks"], indent=2, ensure_ascii=False))
    print("failures:", failures)
    return 1 if failures else 0


def run(session, experiments, datasets, expected: dict, report: dict) -> dict:
    v1 = import_with_roles(
        session,
        CHICK,
        "ChickWeight",
        {
            "Chick": ColumnRole.EXPERIMENTAL_UNIT_ID,
            "Time": ColumnRole.GROUP,
            "weight": ColumnRole.OUTCOME,
        },
    )
    ids = {c.name: c.column_id for c in v1.columns}
    v2 = datasets.transform(
        session,
        FilterRows(
            v1.dataset_version_id,
            (
                RowCondition(ids["Time"], ConditionOp.GREATER, 0),
                RowCondition(ids["Time"], ConditionOp.LESS, 21),
            ),
            keep=False,
            note="Day 0 vs day 21 comparison of each chick (M4 real-data check)",
        ),
    )
    ids = {c.name: c.column_id for c in v2.columns}
    proposal = experiments.propose_paired_design(
        session,
        v2.dataset_version_id,
        ids["Chick"],
        ids["Time"],
        name="ChickWeight day 0 vs 21",
        expected_levels=["0", "21"],
        reference_level="0",
        unit_type="chick",
    )
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        v2.dataset_version_id, ids["Chick"], (("Time", ids["Time"]),), (ids["weight"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    stored = experiments.latest_validation(session, info.experiment_id, v2.dataset_version_id)
    plan = services.create_analysis_service().plan_one_way_anova(
        session, info.experiment_id, v2.dataset_version_id
    )
    as_groups = experiments.propose_design(
        session, v2.dataset_version_id, ids["Chick"], ids["Time"], name="as groups"
    )
    summary = stored.validation.summary
    report["chickweight"] = {
        "filtered_rows": v2.row_count,
        "proposal_issues": issues(proposal.issues),
        "validation_status": str(stored.validation.status),
        "validation_summary": summary,
        "validation_issues": issues(stored.validation.issues),
        "one_way_anova": issues(plan.issues),
        "as_independent_groups": issues(as_groups.issues),
    }
    chick = expected["chickweight"]
    outcome = summary["outcomes"]["weight"]
    incomplete = [i for i in stored.validation.issues if i.code == "incomplete_pair"]
    checks = {
        "rows after filter": (v2.row_count, chick["rows_day_0_or_21"]),
        "independent units": (summary["independent_units"], chick["chicks"]),
        "complete pairs": (outcome["complete_pairs"], chick["complete_pairs"]),
        "incomplete pairs": (outcome["incomplete_pairs"], len(chick["day_0_only"])),
        "incomplete chicks": (
            sorted(incomplete[0].units, key=int) if incomplete else [],
            chick["day_0_only"],
        ),
        "one-way ANOVA refused": (
            any(i.code == "design_not_one_way" for i in plan.issues) and plan.data is None,
            True,
        ),
        "refused as independent groups": (as_groups.has_errors, True),
    }

    p = import_with_roles(
        session,
        PENGUINS,
        "Penguins raw",
        {
            "Individual ID": ColumnRole.EXPERIMENTAL_UNIT_ID,
            "Species": ColumnRole.GROUP,
            "Sex": ColumnRole.FACTOR,
            "Body Mass (g)": ColumnRole.OUTCOME,
        },
        missing=("NA",),  # R writes missing values as NA; declared, never assumed
    )
    ids = {c.name: c.column_id for c in p.columns}
    two = experiments.propose_two_factor_design(
        session,
        p.dataset_version_id,
        ids["Individual ID"],
        (ids["Species"], ids["Sex"]),
        name="Penguins species x sex",
        unit_type="penguin",
    )
    report["penguins"] = {
        "rows": two.row_count,
        "units": len(two.design.units),
        "refused": two.has_errors,
        "issues": issues(two.issues),
    }
    penguin = expected["penguins"]

    def count(code: str, pattern: str) -> int:
        for i in two.issues:
            match = re.search(pattern, i.message) if i.code == code else None
            if match:
                return int(match.group(1))
        return 0

    checks |= {
        "penguin units": (len(two.design.units), penguin["ids"]),
        "penguin IDs with several rows": (
            count("duplicate_unit_rows", r"rows: (\d+) unit\(s\) have more than one row"),
            penguin["ids_with_several_rows"],
        ),
        "penguin IDs under several species": (
            count("conflicting_assignment", r"^(\d+) unit\(s\) appear with different Species"),
            penguin["ids_under_several_species"],
        ),
        "penguin IDs with conflicting sex": (
            count("conflicting_assignment", r"^(\d+) unit\(s\) appear with different Sex"),
            penguin["ids_with_conflicting_sex"],
        ),
        "penguin design refused": (two.has_errors, True),
    }
    return checks


if __name__ == "__main__":
    raise SystemExit(main())
