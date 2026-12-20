"""NIST StRD linear-regression sets through the app (M5 slice 4, ADR-023).

Reads the eleven files in ``validation_data/sources/nist-strd-linear-regression`` (NIST
Standard Reference Database 140, downloaded 2026-12-18 with the owner's approval; copyrighted
under the Standard Reference Data Act, used locally to evaluate this software, never bundled).
The record holds the files' SHA-256 and the agreement, not the certified tables.

Rules, written before the first run:

* Criterion: LRE >= 6 (log relative error, capped at 15) for every certified estimate,
  standard deviation of an estimate, residual standard deviation, R squared and F. This is
  the provisional project criterion already used for the NIST ANOVA sets, not a NIST mark.
* Powers of x for the polynomial sets are formed exactly in decimal and then rounded once.
* NoInt1 and NoInt2 have no intercept: the app always fits one, so they are not applicable.
* Wampler1 and Wampler2 are exact fits: the app must refuse them (no residual variation).
* Every other set is run as it is. A refusal is recorded as a failure, with its message.

    uv run python scripts/validation/nist_linear_regression.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import hashlib
import json
import math
import re
import tempfile
from decimal import Decimal, localcontext
from pathlib import Path

from real_data_variables import import_numbers  # same folder

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.experiment import DatasetMapping

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "validation_data" / "sources" / "nist-strd-linear-regression"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "nist_linear_regression.json"
MIN_LRE, CAP = 6.0, 15.0
DEGREE = {"Pontius": 2, "Filip": 10} | {f"Wampler{i}": 5 for i in range(1, 6)}
NOT_APPLICABLE = ("NoInt1", "NoInt2")
MUST_REFUSE = ("Wampler1", "Wampler2")
ORDER = ("Norris", "Pontius", "NoInt1", "NoInt2", "Filip", "Longley",
         "Wampler1", "Wampler2", "Wampler3", "Wampler4", "Wampler5")  # fmt: skip


def lre(value: float, certified: float) -> float:
    if value == certified:
        return CAP
    error = abs(value - certified) / abs(certified) if certified else abs(value)
    return min(CAP, -math.log10(error))


def read(name: str) -> dict:
    raw = (SOURCE / f"{name}.dat").read_bytes()
    text = raw.decode("ascii")
    number = r"([-+]?[\d.]+(?:E[-+]?\d+)?)"
    head, _, data = text.rpartition("Data:")
    terms = re.findall(rf"^\s+B\d+\s+{number}\s+{number}\s*$", head, re.M)
    anova = re.search(rf"^Regression\s+(\d+)\s+{number}\s+{number}\s+(\S+)", head, re.M)
    residual = re.search(r"^Residual\s+(\d+)\s", head, re.M)
    difficulty = re.search(r"(\w+) Level of Difficulty", head)
    assert anova and residual and difficulty, name
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "difficulty": difficulty.group(1),
        "observed": "Observed Data" in head,
        "estimates": [float(a) for a, _ in terms],
        "deviations": [float(b) for _, b in terms],
        "s": float(re.search(rf"Standard Deviation\s+{number}\s*$", head, re.M).group(1)),
        "r2": float(re.search(rf"R-Squared\s+{number}", head).group(1)),
        "f": float(anova.group(4)),
        "df": (int(anova.group(1)), int(residual.group(1))),
        "rows": [line.split() for line in data.splitlines()[1:] if line.strip()],
    }  # fmt: skip


def design_rows(name: str, rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    if name not in DEGREE:
        return ["y"] + [f"x{i}" for i in range(1, len(rows[0]))], rows
    with localcontext() as context:
        context.prec = 200  # the powers are exact; each is rounded once, on import
        powers = range(1, DEGREE[name] + 1)
        out = [[y, *(format(Decimal(x) ** k, "f") for k in powers)] for y, x in rows]
    return ["y", *(f"x_power_{k}" for k in powers)], out


def main() -> int:
    projects = services.create_project_service()
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    report: dict = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "criterion": f"LRE >= {MIN_LRE} for every certified quantity, declared before the run",
        "sets": {},
    }
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        projects.create_project(tmp / "NIST", "NIST")
        session = projects.open_project(tmp / "NIST")
        try:
            for name in ORDER:
                ref = read(name)
                entry = {k: ref[k] for k in ("sha256", "difficulty", "observed")}
                report["sets"][name] = entry
                if name in NOT_APPLICABLE:
                    entry["outcome"] = "not applicable: the model has no intercept"
                    continue
                header, rows = design_rows(name, ref["rows"])
                assert len(rows) == sum(ref["df"]) + 1, name
                path = tmp / f"{name}.csv"
                with path.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["row_id", *header])
                    writer.writerows([f"{name}-{i}", *r] for i, r in enumerate(rows, start=1))
                version = import_numbers(session, path, name)
                ids = {c.name: c.column_id for c in version.columns}
                proposal = experiments.propose_measured_variables_design(
                    session, version.dataset_version_id, ids["row_id"], name=name
                )
                design = dataclasses.replace(proposal.design, independence_confirmed=True)
                mapping = DatasetMapping(
                    version.dataset_version_id, ids["row_id"], (), tuple(ids[h] for h in header)
                )
                info = experiments.create_experiment(session, design, mapping)
                plan = analyses.plan_linear_regression(
                    session, info.experiment_id, version.dataset_version_id, ids["y"],
                    [ids[h] for h in header[1:]],
                )  # fmt: skip
                run = analyses.run(session, plan)
                if run.result is None:
                    entry["refusal"] = run.execution.message
                    expected = name in MUST_REFUSE and "exactly" in (run.execution.message or "")
                    entry["outcome"] = "refused, as required" if expected else "FAILED: refused"
                    continue
                r = run.result
                entry["lre"] = {
                    "estimates": [lre(c.estimate, v) for c, v in
                                  zip(r.coefficients, ref["estimates"], strict=True)],
                    "standard_deviations": [lre(c.standard_error, v) for c, v in
                                            zip(r.coefficients, ref["deviations"], strict=True)],
                    "residual_sd": lre(r.fit.residual_standard_error, ref["s"]),
                    "r_squared": lre(r.fit.r_squared, ref["r2"]),
                    "f": lre(r.fit.f_statistic, ref["f"]),
                }  # fmt: skip
                flat = [v for x in entry["lre"].values() for v in (x if type(x) is list else [x])]
                entry["minimum_lre"] = min(flat)
                right_df = (r.fit.df_model, r.fit.df_residual) == ref["df"]
                good = min(flat) >= MIN_LRE and right_df and name not in MUST_REFUSE
                entry["outcome"] = "meets the criterion" if good else "FAILED"
                entry["warnings"] = list(r.warnings)
        finally:
            session.close()
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, e in report["sets"].items():
        print(name, e["difficulty"], "|", e["outcome"], "|", e.get("minimum_lre", ""),
              e.get("refusal", ""), e.get("warnings", ""))  # fmt: skip
        if "lre" in e:
            print("   ", {k: [round(v, 1) for v in x] if type(x) is list else round(x, 1)
                          for k, x in e["lre"].items()})  # fmt: skip
    return 1 if any(e["outcome"].startswith("FAILED") for e in report["sets"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
