"""Real-data check of Dunnett's comparisons and the Kruskal-Wallis test (M5 slice 3,
ADR-022).

Reads two local sources already approved for the survey (no download) and works in a
temporary project that is deleted afterwards:

* PlantGrowth (R datasets; Dobson 1983): dried plant weight, a control and two treatments,
  10 plants each. The natural case for Dunnett (each treatment against the control), run
  through the app and compared with the independent integral in
  ``tests/fixtures/dunnett_reference.py`` and with SciPy ``stats.dunnett``; also the
  Kruskal-Wallis test with Dunn's comparisons.
* InsectSprays (R datasets; Beall 1942): insect counts on 12 plots for each of six
  sprays, with many tied counts. Kruskal-Wallis with Dunn's comparisons, compared with
  SciPy ``stats.kruskal`` and the reference Dunn and Holm calculations of
  ``tests/integration/test_r_kruskal.py``.

No published Dunnett or Kruskal-Wallis analysis of these data was available here, so the
agreement is with independent implementations, not a reproduction of a published result.

    uv run python scripts/validation/real_data_dunnett_kruskal.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import math
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))  # for tests.fixtures and the test references

import numpy as np  # noqa: E402
from real_data_designs import import_with_roles  # noqa: E402  (same folder)
from scipy import stats  # noqa: E402
from tests.fixtures.dunnett_reference import dunnett_reference  # noqa: E402
from tests.integration.test_r_kruskal import reference as kruskal_reference  # noqa: E402

from pyr_stateplot.bootstrap import services  # noqa: E402
from pyr_stateplot.domain.analysis import PostHocMethod, VarianceModel  # noqa: E402
from pyr_stateplot.domain.dataset import ColumnRole  # noqa: E402
from pyr_stateplot.domain.experiment import DatasetMapping  # noqa: E402

SOURCES = REPO / "validation_data" / "sources"
PLANT = SOURCES / "r-plantgrowth" / "PlantGrowth.csv"
INSECTS = SOURCES / "r-insectsprays" / "InsectSprays.csv"
RECORD = REPO / "docs" / "research" / "real_data_validation" / "dunnett_kruskal.json"
# Declared before the run (the same as the reference tests):
P_ABS = 1e-9  # Dunnett p-values against the reference integral
CRITICAL_ABS = 1e-8  # Dunnett critical value
SCIPY_P_ABS = 1e-3  # Dunnett p-values against SciPy's quasi-Monte Carlo
REL = 1e-12  # everything else


def groups_from(path: Path, group: str, value: str, order: list[str]) -> dict[str, list[float]]:
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    return {g: [float(r[value]) for r in rows if r[group] == g] for g in order}


def experiment(session, path, name, unit, group, outcome, reference, unit_type):
    experiments = services.create_experiment_service()
    version = import_with_roles(
        session, path, name,
        {unit: ColumnRole.EXPERIMENTAL_UNIT_ID, group: ColumnRole.GROUP,
         outcome: ColumnRole.OUTCOME},
    )  # fmt: skip
    ids = {c.name: c.column_id for c in version.columns}
    proposal = experiments.propose_design(
        session, version.dataset_version_id, ids[unit], ids[group],
        name=name, reference_level=reference, unit_type=unit_type,
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        version.dataset_version_id, ids[unit], ((group, ids[group]),), (ids[outcome],)
    )
    info = experiments.create_experiment(session, design, mapping)
    validation = experiments.validate(session, info.experiment_id, version.dataset_version_id)
    return info.experiment_id, version.dataset_version_id, str(validation.validation.status)


def kruskal_checks(label: str, run, groups) -> dict:
    ref = kruskal_reference(groups)
    r = run.result
    out = {
        f"{label} status": (str(run.execution.status), "completed"),
        f"{label} H": (r.test.statistic, ref["h"]),
        f"{label} p": (r.test.p_value, ref["p"]),
        f"{label} df": (r.test.df, len(groups) - 1),
        f"{label} tie correction": (r.test.tie_correction, ref["tie_correction"]),
        f"{label} tied values": (r.test.tied_values, ref["tied"]),
        f"{label} epsilon squared": (r.effect("epsilon_squared").value, ref["epsilon"]),
        f"{label} pairs": ([[c.group_a, c.group_b] for c in r.comparisons],
                           [list(p) for p in ref["pairs"]]),
    }  # fmt: skip
    for c, z, p, adj in zip(
        r.comparisons, ref["z"], ref["p_unadjusted"], ref["p_adjusted"], strict=True
    ):
        pair = f"{c.group_b}-{c.group_a}"
        out |= {
            f"{label} Dunn z {pair}": (c.z, float(z)),
            f"{label} Dunn p {pair}": (c.p_unadjusted, float(p)),
            f"{label} Holm p {pair}": (c.p_adjusted, float(adj)),
        }
    for g in r.group_summaries:
        q1, median, q3 = np.percentile(groups[g.group], [25, 50, 75], method="linear")
        out |= {
            f"{label} median {g.group}": (g.median, float(median)),
            f"{label} quartiles {g.group}": ([g.q1, g.q3], [float(q1), float(q3)]),
            f"{label} mean rank {g.group}": (g.mean_rank, float(ref["mean_rank"][g.group])),
        }
    return out


def summary(run) -> dict:
    return {
        "analysis": f"{run.analysis_id}/{run.revision}",
        "status": str(run.execution.status),
        "result": run.result.to_dict(),
    }


def main() -> int:
    report: dict = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tolerances": {"dunnett_p_absolute": P_ABS, "dunnett_critical_absolute": CRITICAL_ABS,
                       "scipy_dunnett_p_absolute": SCIPY_P_ABS, "relative": REL},
    }  # fmt: skip
    projects = services.create_project_service()
    analyses = services.create_analysis_service()
    plants = groups_from(PLANT, "group", "weight", ["ctrl", "trt1", "trt2"])
    insects = groups_from(INSECTS, "spray", "count", list("ABCDEF"))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "M5 slice 3"
        projects.create_project(root, "M5 slice 3")
        session = projects.open_project(root)
        try:
            exp, ver, status = experiment(
                session, PLANT, "PlantGrowth", "plant_id", "group", "weight", "ctrl", "plant"
            )
            dunnett = analyses.run(
                session,
                analyses.plan_one_way_anova(
                    session, exp, ver, variance_model=VarianceModel.EQUAL,
                    posthoc=PostHocMethod.DUNNETT,
                ),
            )  # fmt: skip
            plant_kw = analyses.run(session, analyses.plan_kruskal_wallis(session, exp, ver))
            report["PlantGrowth"] = {
                "design_validation": status,
                "dunnett": summary(dunnett),
                "dunnett_draft_text": analyses.manuscript_text(session, dunnett).as_text(),
                "kruskal_wallis": summary(plant_kw),
            }
            exp, ver, status = experiment(
                session, INSECTS, "InsectSprays", "plot_id", "spray", "count", "A", "plot"
            )
            insect_kw = analyses.run(session, analyses.plan_kruskal_wallis(session, exp, ver))
            report["InsectSprays"] = {
                "design_validation": status,
                "kruskal_wallis": summary(insect_kw),
                "kruskal_wallis_draft_text": analyses.manuscript_text(session, insect_kw).as_text(),
            }
        finally:
            session.close()

    ref = dunnett_reference(plants)
    samples = list(plants.values())
    scipy = stats.dunnett(*samples[1:], control=samples[0], rng=np.random.default_rng(2026))
    details = dunnett.result.model["dunnett"]
    checks: dict = {
        "PlantGrowth Dunnett status": (str(dunnett.execution.status), "completed"),
        "PlantGrowth Dunnett pairs": (
            [[c.group_a, c.group_b] for c in dunnett.result.comparisons],
            [["ctrl", "trt1"], ["ctrl", "trt2"]],
        ),
        "PlantGrowth Dunnett critical value": (details["critical_value"], ref.critical_value),
        "PlantGrowth Dunnett df": (dunnett.result.comparisons[0].df, float(ref.df)),
    }
    absolute = {"PlantGrowth Dunnett critical value": CRITICAL_ABS}
    for i, (c, est, se, p) in enumerate(
        zip(dunnett.result.comparisons, ref.estimates, ref.standard_errors, ref.p_values,
            strict=True)
    ):  # fmt: skip
        name = f"PlantGrowth Dunnett {c.group_b}"
        checks |= {
            f"{name} estimate": (c.estimate, est),
            f"{name} p": (c.p_adjusted, p),
            f"{name} CI lower": (c.ci_lower, est - ref.critical_value * se),
            f"{name} CI upper": (c.ci_upper, est + ref.critical_value * se),
            f"{name} p (SciPy dunnett)": (c.p_adjusted, float(scipy.pvalue[i])),
        }
        absolute |= {
            f"{name} p": P_ABS,
            f"{name} CI lower": CRITICAL_ABS * se,
            f"{name} CI upper": CRITICAL_ABS * se,
            f"{name} p (SciPy dunnett)": SCIPY_P_ABS,
        }
    checks |= kruskal_checks("PlantGrowth Kruskal-Wallis", plant_kw, plants)
    checks |= kruskal_checks("InsectSprays Kruskal-Wallis", insect_kw, insects)

    def agrees(name: str, app, independent) -> bool:
        if name in absolute:
            return abs(app - independent) <= absolute[name]
        if isinstance(app, list) and app and isinstance(app[0], float):
            return all(
                math.isclose(a, b, rel_tol=REL, abs_tol=1e-300)
                for a, b in zip(app, independent, strict=True)
            )
        if isinstance(app, float) and isinstance(independent, float):
            return math.isclose(app, independent, rel_tol=REL, abs_tol=1e-300)
        return app == independent

    failures = [name for name, (a, b) in checks.items() if not agrees(name, a, b)]
    report["checks"] = {
        name: {"app": a, "independent": b} | (
            {"absolute_tolerance": absolute[name]} if name in absolute else {}
        )
        for name, (a, b) in checks.items()
    }  # fmt: skip
    report["failures"] = failures
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(checks)} checks; failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
