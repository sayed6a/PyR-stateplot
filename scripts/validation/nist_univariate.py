"""NIST StRD univariate summary-statistics sets through the app (M5 slice 5, ADR-024).

Reads the nine files in ``validation_data/sources/nist-strd-univariate`` (NIST Standard
Reference Database 140, downloaded 2026-12-18 with the owner's approval; copyrighted under the
Standard Reference Data Act, used locally to evaluate this software, never bundled). The record
holds the files' SHA-256 and the agreement, not the certified values.

Rules, written before the first run:

* Criterion: LRE >= 6 (log relative error, capped at 15) for the certified mean and the
  certified standard deviation (n - 1), the provisional project criterion of the other sets.
* The lag-1 autocorrelation is also certified; the app does not compute it: not applicable.
* Beside each, the ceiling: the LRE of the exact statistics (rational arithmetic) of the
  stored 64-bit values. A calculation can pass it only by a lucky rounding.
* Each set has one variable and a measured-variables design needs two, so the row number is
  the second. Several sets are ordered series; their independence is confirmed only so that
  the method runs, and the confidence interval is not checked or reported.

    uv run python scripts/validation/nist_univariate.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import hashlib
import json
import re
import tempfile
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

from nist_linear_regression import MIN_LRE, lre  # same folder
from real_data_variables import import_numbers  # same folder

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.experiment import DatasetMapping

REPO = Path(__file__).resolve().parents[2]
SOURCE = REPO / "validation_data" / "sources" / "nist-strd-univariate"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "nist_univariate.json"
ORDER = ("PiDigits", "Lottery", "Lew", "Mavro", "Michelso", "NumAcc1", "NumAcc2", "NumAcc3",
         "NumAcc4")  # fmt: skip


def read(name: str) -> dict:
    raw = (SOURCE / f"{name}.dat").read_bytes()
    text = raw.decode("ascii")
    number = r"([-+]?[\d.]+)"
    n = int(re.search(r"Number of Observations:\s+(\d+)", text).group(1))
    first, last = re.search(r"^\s*Data\s*: lines\s+(\d+) to\s+(\d+)", text, re.M).groups()
    values = [v.strip() for v in text.splitlines()[int(first) - 1 : int(last)] if v.strip()]
    assert len(values) == n, (name, len(values), n)
    level = re.search(r"(\w+) Level of Difficulty", text)
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "difficulty": None if level is None else level.group(1),  # one file does not say
        "observed": "This is an observed" in text,
        "mean": float(re.search(rf"ybar:\s+{number}", text).group(1)),
        "sd": float(re.search(rf"\bs:\s+{number}", text).group(1)),
        "values": values,
    }


def exact(values: list[float]) -> tuple[float, float]:
    """Mean and SD of the stored doubles, in rational arithmetic, rounded once."""
    x = [Fraction(v) for v in values]
    mean = sum(x) / len(x)
    variance = sum((v - mean) ** 2 for v in x) / (len(x) - 1)
    with localcontext() as context:
        context.prec = 60
        sd = (Decimal(variance.numerator) / Decimal(variance.denominator)).sqrt()
    return float(mean), float(sd)


def main() -> int:
    projects = services.create_project_service()
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    sets: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        projects.create_project(tmp / "NIST", "NIST")
        with projects.open_project(tmp / "NIST") as session:
            for name in ORDER:
                ref = read(name)
                entry = sets[name] = {k: ref[k] for k in ("sha256", "difficulty", "observed")}
                path = tmp / f"{name}.csv"
                with path.open("w", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerows(
                        [["row_id", "y", "row_number"],
                         *([f"{name}-{i}", v, i] for i, v in enumerate(ref["values"], start=1))]
                    )  # fmt: skip
                version = import_numbers(session, path, name)
                ids = {c.name: c.column_id for c in version.columns}
                proposal = experiments.propose_measured_variables_design(
                    session, version.dataset_version_id, ids["row_id"], name=name
                )
                design = dataclasses.replace(proposal.design, independence_confirmed=True)
                mapping = DatasetMapping(
                    version.dataset_version_id, ids["row_id"], (), (ids["y"], ids["row_number"])
                )
                info = experiments.create_experiment(session, design, mapping)
                run = analyses.run(
                    session,
                    analyses.plan_descriptives(
                        session, info.experiment_id, version.dataset_version_id
                    ),
                )
                if run.result is None:
                    entry["outcome"] = f"FAILED: {run.execution.message}"
                    continue
                y = run.result.series[0]
                mean, sd = exact([float(v) for v in ref["values"]])
                entry["lre"] = {"mean": lre(y.mean, ref["mean"]), "sd": lre(y.sd, ref["sd"])}
                entry["ceiling"] = {"mean": lre(mean, ref["mean"]), "sd": lre(sd, ref["sd"])}
                entry["against_exact_stored"] = {"mean": lre(y.mean, mean), "sd": lre(y.sd, sd)}
                good = min(entry["lre"].values()) >= MIN_LRE and y.n == len(ref["values"])
                entry["outcome"] = "meets the criterion" if good else "FAILED"
    report = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "criterion": f"LRE >= {MIN_LRE} for the mean and the SD, declared before the run",
        "sets": sets,
    }
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, e in sets.items():
        shown = {k: {q: round(v, 1) for q, v in e[k].items()}
                 for k in ("lre", "ceiling", "against_exact_stored") if k in e}  # fmt: skip
        print(
            name,
            e["difficulty"],
            "observed" if e["observed"] else "constructed",
            "|",
            e["outcome"],
            "|",
            shown,
        )
    return 1 if any(e["outcome"].startswith("FAILED") for e in sets.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
