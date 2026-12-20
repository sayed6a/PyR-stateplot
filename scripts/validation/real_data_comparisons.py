"""Real-data check of the two-group comparisons (M5 slice 1, ADR-020).

Reads two local sources already approved for the survey (no download) and works in a
temporary project that is deleted afterwards:

1. PlantGrowth (R datasets): ctrl against trt1 after a recorded filter that leaves out trt2.
   Welch's t, Student's t and the Mann-Whitney test, run through the app (R), against SciPy
   on the plain CSV.
2. ChickWeight (R datasets): weight on day 0 against day 21 of each chick as a same-unit
   paired design. With the default policy the five incomplete pairs must be refused; with
   the recorded ``exclude_incomplete_pairs`` policy the paired t-test and the Wilcoxon
   signed-rank test run on the 45 complete pairs, against SciPy on the plain CSV.

Days 0 and 21 and the pooling over the four diets exercise the method; they are not an
analysis plan for these data. No published analysis of these comparisons was available here,
so agreement is with an independent implementation, not a reproduction of a published result.

    uv run python scripts/validation/real_data_comparisons.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import math
import statistics
import tempfile
from collections import defaultdict
from pathlib import Path

from real_data_designs import CHICK, import_with_roles, issues  # same folder
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod
from pyr_stateplot.domain.comparisons import MissingOutcomePolicy
from pyr_stateplot.domain.dataset import ColumnRole
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.operations import ConditionOp, FilterRows, RowCondition

REPO = Path(__file__).resolve().parents[2]
PLANTS = REPO / "validation_data" / "sources" / "r-plantgrowth" / "PlantGrowth.csv"
SLEEP = REPO / "validation_data" / "sources" / "r-sleep" / "sleep.csv"
# Student (1908), Illustration I, difference column (2 - 1), as printed (read from the
# Wikisource transcription; see open_access_sources.json, student-1908). Student's S.D.
# divides by n; z = mean / S.D.; the probability is read from his own table by interpolation.
STUDENT_1908 = {"mean": 1.58, "sd_n": 1.17, "z": 1.35, "probability": 0.9985}
# Printed to 2 decimals: agreement means equal after rounding. The probability tolerance
# (absolute 0.0005) was set AFTER seeing R's exact value (0.99858): Student interpolated in a
# 4-decimal table, and for column 1 of the same illustration his .8873 differs from the
# exact t probability (.8912) by 0.004, so this comparison is a loose check only.
PROBABILITY_ABS = 0.0005
RECORD = REPO / "docs" / "research" / "real_data_validation" / "comparisons.json"
REL = 1e-9  # declared before the run: relative agreement for every statistic and p-value


def plant_values() -> tuple[list[float], list[float]]:
    with PLANTS.open(newline="") as f:
        rows = list(csv.DictReader(f))
    ctrl = [float(r["weight"]) for r in rows if r["group"] == "ctrl"]
    trt1 = [float(r["weight"]) for r in rows if r["group"] == "trt1"]
    return ctrl, trt1


def chick_pairs() -> tuple[list[float], list[float], list[str]]:
    with CHICK.open(newline="") as f:
        rows = list(csv.DictReader(f))
    by_chick: dict[str, dict[str, float]] = defaultdict(dict)
    for r in rows:
        if r["Time"] in ("0", "21"):
            by_chick[r["Chick"]][r["Time"]] = float(r["weight"])
    complete = sorted((c for c, t in by_chick.items() if len(t) == 2), key=int)
    incomplete = sorted((c for c, t in by_chick.items() if len(t) < 2), key=int)
    return (
        [by_chick[c]["0"] for c in complete],
        [by_chick[c]["21"] for c in complete],
        incomplete,
    )


def pooled_d(a: list[float], b: list[float]) -> float:
    na, nb = len(a), len(b)
    pooled = math.sqrt(
        ((na - 1) * statistics.variance(a) + (nb - 1) * statistics.variance(b)) / (na + nb - 2)
    )
    return (statistics.fmean(b) - statistics.fmean(a)) / pooled


def same(app: float, ref: float) -> bool:
    return math.isclose(app, ref, rel_tol=REL, abs_tol=1e-15)


def record(run) -> dict:
    r = run.result
    return {
        "analysis": f"{run.analysis_id}/{run.revision}",
        "status": str(run.execution.status),
        "test": r.test.__dict__,
        "estimate": r.estimate.__dict__,
        "effect_sizes": [e.__dict__ for e in r.effect_sizes],
        "groups": [g.__dict__ for g in r.group_summaries],
        "difference_summary": None
        if r.difference_summary is None
        else r.difference_summary.__dict__,
        "excluded_pairs": list(r.excluded_pairs),
        "warnings": list(r.warnings),
        "diagnostics": [d.__dict__ | {"df": list(d.df)} for d in r.diagnostics],
        "environment": r.environment,
    }


def main() -> int:
    report: dict = {
        "run_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "tolerance_relative": REL,
    }
    projects = services.create_project_service()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "M5 comparisons"
        projects.create_project(root, "M5 comparisons")
        session = projects.open_project(root)
        try:
            checks = plants(session, report) | chicks(session, report)
            published = sleep(session, report)
        finally:
            session.close()
    report["checks"] = {name: {"app": a, "independent": b} for name, (a, b) in checks.items()}
    failures = [
        name
        for name, (a, b) in checks.items()
        if not (same(a, b) if isinstance(a, float) and isinstance(b, float) else a == b)
    ]
    report["published_reference"] = published
    failures += [name for name, entry in published.items() if not entry["agrees"]]
    report["failures"] = failures
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report["checks"], indent=2, ensure_ascii=False))
    print("failures:", failures)
    return 1 if failures else 0


def plants(session, report: dict) -> dict:
    datasets = services.create_dataset_service()
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    v1 = import_with_roles(
        session,
        PLANTS,
        "PlantGrowth",
        {"plant_id": ColumnRole.EXPERIMENTAL_UNIT_ID, "group": ColumnRole.GROUP,
         "weight": ColumnRole.OUTCOME},
    )  # fmt: skip
    ids = {c.name: c.column_id for c in v1.columns}
    v2 = datasets.transform(
        session,
        FilterRows(
            v1.dataset_version_id,
            (RowCondition(ids["group"], ConditionOp.EQUAL, "trt2"),),
            keep=False,
            note="ctrl against trt1 only (M5 real-data check of the two-group comparisons)",
        ),
    )
    ids = {c.name: c.column_id for c in v2.columns}
    proposal = experiments.propose_design(
        session, v2.dataset_version_id, ids["plant_id"], ids["group"],
        name="PlantGrowth ctrl vs trt1", expected_levels=["ctrl", "trt1"],
        reference_level="ctrl", unit_type="plant",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        v2.dataset_version_id, ids["plant_id"], (("group", ids["group"]),), (ids["weight"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    runs = {}
    for method in (AnalysisMethod.WELCH_T, AnalysisMethod.STUDENT_T, AnalysisMethod.MANN_WHITNEY):
        plan = analyses.plan_comparison(
            session, info.experiment_id, v2.dataset_version_id, method=method
        )
        runs[method] = analyses.run(session, plan)
    report["plantgrowth"] = {
        "filtered_rows": v2.row_count,
        **{str(m): record(r) for m, r in runs.items()},
        "draft_text_welch": analyses.manuscript_text(
            session, runs[AnalysisMethod.WELCH_T]
        ).as_text(),
    }
    ctrl, trt1 = plant_values()
    welch = stats.ttest_ind(trt1, ctrl, equal_var=False)
    student = stats.ttest_ind(trt1, ctrl, equal_var=True)
    ties = len(set(ctrl + trt1)) < len(ctrl + trt1)
    mw = stats.mannwhitneyu(trt1, ctrl, alternative="two-sided", use_continuity=True,
                            method="asymptotic" if ties else "exact")  # fmt: skip
    w, s, m = (runs[k].result for k in (AnalysisMethod.WELCH_T, AnalysisMethod.STUDENT_T,
                                         AnalysisMethod.MANN_WHITNEY))  # fmt: skip
    wci, sci = welch.confidence_interval(0.95), student.confidence_interval(0.95)
    df = len(ctrl) + len(trt1) - 2
    j = math.exp(math.lgamma(df / 2) - math.log(math.sqrt(df / 2)) - math.lgamma((df - 1) / 2))
    return {
        "PlantGrowth rows after filter": (v2.row_count, len(ctrl) + len(trt1)),
        "PlantGrowth Welch t": (w.test.statistic, float(welch.statistic)),
        "PlantGrowth Welch df": (w.test.df, float(welch.df)),
        "PlantGrowth Welch p": (w.test.p_value, float(welch.pvalue)),
        "PlantGrowth Welch CI lower": (w.estimate.ci_lower, float(wci.low)),
        "PlantGrowth Welch CI upper": (w.estimate.ci_upper, float(wci.high)),
        "PlantGrowth Student t": (s.test.statistic, float(student.statistic)),
        "PlantGrowth Student p": (s.test.p_value, float(student.pvalue)),
        "PlantGrowth Student CI lower": (s.estimate.ci_lower, float(sci.low)),
        "PlantGrowth Student CI upper": (s.estimate.ci_upper, float(sci.high)),
        "PlantGrowth Cohen's d": (s.effect("cohens_d").value, pooled_d(ctrl, trt1)),
        "PlantGrowth Hedges' g": (s.effect("hedges_g").value, pooled_d(ctrl, trt1) * j),
        "PlantGrowth Mann-Whitney W": (m.test.statistic, float(mw.statistic)),
        "PlantGrowth Mann-Whitney p": (m.test.p_value, float(mw.pvalue)),
        "PlantGrowth Mann-Whitney p method": (
            m.test.p_value_method,
            "normal approximation with continuity correction" if ties else "exact",
        ),
        "PlantGrowth rank-biserial": (
            m.effect("rank_biserial").value,
            2 * float(mw.statistic) / (len(ctrl) * len(trt1)) - 1,
        ),
    }


def chicks(session, report: dict) -> dict:
    datasets = services.create_dataset_service()
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    v1 = import_with_roles(
        session,
        CHICK,
        "ChickWeight",
        {"Chick": ColumnRole.EXPERIMENTAL_UNIT_ID, "Time": ColumnRole.GROUP,
         "weight": ColumnRole.OUTCOME},
    )  # fmt: skip
    ids = {c.name: c.column_id for c in v1.columns}
    v2 = datasets.transform(
        session,
        FilterRows(
            v1.dataset_version_id,
            (RowCondition(ids["Time"], ConditionOp.GREATER, 0),
             RowCondition(ids["Time"], ConditionOp.LESS, 21)),
            keep=False,
            note="Day 0 vs day 21 of each chick (M5 real-data check of the paired tests)",
        ),
    )  # fmt: skip
    ids = {c.name: c.column_id for c in v2.columns}
    proposal = experiments.propose_paired_design(
        session, v2.dataset_version_id, ids["Chick"], ids["Time"], name="ChickWeight day 0 vs 21",
        expected_levels=["0", "21"], reference_level="0", unit_type="chick",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        v2.dataset_version_id, ids["Chick"], (("Time", ids["Time"]),), (ids["weight"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    refused = analyses.plan_comparison(
        session, info.experiment_id, v2.dataset_version_id, method=AnalysisMethod.PAIRED_T
    )
    runs = {}
    for method in (AnalysisMethod.PAIRED_T, AnalysisMethod.WILCOXON_SIGNED_RANK):
        plan = analyses.plan_comparison(
            session, info.experiment_id, v2.dataset_version_id, method=method,
            missing_outcome_policy=MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS,
        )  # fmt: skip
        runs[method] = analyses.run(session, plan)
    report["chickweight"] = {
        "default_policy_issues": issues(refused.issues),
        **{str(m): record(r) for m, r in runs.items()},
        "draft_text_paired_t": analyses.manuscript_text(
            session, runs[AnalysisMethod.PAIRED_T]
        ).as_text(),
    }
    day0, day21, incomplete = chick_pairs()
    d = [b - a for a, b in zip(day0, day21, strict=True)]
    nonzero = [v for v in d if v != 0]
    ties = len(set(abs(v) for v in nonzero)) < len(nonzero)
    zeros = len(d) - len(nonzero)
    exact = len(nonzero) < 50 and not ties and zeros == 0
    paired = stats.ttest_rel(day21, day0)
    pci = paired.confidence_interval(0.95)
    wil = stats.wilcoxon(day21, day0, zero_method="wilcox", correction=True,
                         method="exact" if exact else "asymptotic")  # fmt: skip
    ranks = stats.rankdata([abs(v) for v in nonzero])
    plus = float(sum(r for r, v in zip(ranks, nonzero, strict=True) if v > 0))
    t, wr = runs[AnalysisMethod.PAIRED_T].result, runs[AnalysisMethod.WILCOXON_SIGNED_RANK].result
    return {
        "ChickWeight refused under the default policy": (
            [i.code for i in refused.issues if i.severity.value == "error"],
            ["incomplete_pairs"],
        ),
        "ChickWeight pairs analysed": (t.pairs, len(d)),
        "ChickWeight pairs left out": (list(t.excluded_pairs), incomplete),
        "ChickWeight paired t": (t.test.statistic, float(paired.statistic)),
        "ChickWeight paired df": (t.test.df, float(paired.df)),
        "ChickWeight paired p": (t.test.p_value, float(paired.pvalue)),
        "ChickWeight mean difference": (t.estimate.value, statistics.fmean(d)),
        "ChickWeight CI lower": (t.estimate.ci_lower, float(pci.low)),
        "ChickWeight CI upper": (t.estimate.ci_upper, float(pci.high)),
        "ChickWeight d_z": (
            t.effect("cohens_dz").value,
            statistics.fmean(d) / statistics.stdev(d),
        ),
        "ChickWeight Wilcoxon V": (wr.test.statistic, plus),
        "ChickWeight Wilcoxon p": (wr.test.p_value, float(wil.pvalue)),
        "ChickWeight Wilcoxon zero differences": (wr.difference_summary.zero_differences, zeros),
    }


def sleep(session, report: dict) -> dict:
    """Student's sleep data: the paired t-test against the published 1908 figures."""
    experiments = services.create_experiment_service()
    analyses = services.create_analysis_service()
    v = import_with_roles(
        session,
        SLEEP,
        "sleep",
        {"ID": ColumnRole.EXPERIMENTAL_UNIT_ID, "group": ColumnRole.GROUP,
         "extra": ColumnRole.OUTCOME},
    )  # fmt: skip
    ids = {c.name: c.column_id for c in v.columns}
    proposal = experiments.propose_paired_design(
        session, v.dataset_version_id, ids["ID"], ids["group"], name="Student's sleep data",
        expected_levels=["1", "2"], reference_level="1", unit_type="patient",
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(
        v.dataset_version_id, ids["ID"], (("group", ids["group"]),), (ids["extra"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    plan = analyses.plan_comparison(
        session, info.experiment_id, v.dataset_version_id, method=AnalysisMethod.PAIRED_T
    )
    run = analyses.run(session, plan)
    r = run.result
    n = r.difference_summary.n
    sd_n = r.difference_summary.sd * math.sqrt((n - 1) / n)  # Student's divisor n
    z = r.estimate.value / sd_n
    probability = 1 - r.test.p_value / 2  # P(mean difference > 0), as Student tabulated
    report["sleep"] = {
        "pairs": n,
        "paired_t": record(run),
        "draft_text": analyses.manuscript_text(session, run).as_text(),
    }
    out = {}
    for name, app in (("mean", r.estimate.value), ("sd_n", sd_n), ("z", z)):
        out[f"sleep {name}"] = {
            "app": app,
            "published": STUDENT_1908[name],
            "rule": "equal after rounding to the printed 2 decimals",
            "agrees": round(app, 2) == STUDENT_1908[name],
        }
    out["sleep probability"] = {
        "app": probability,
        "published": STUDENT_1908["probability"],
        "rule": f"absolute difference at most {PROBABILITY_ABS} (set after inspection)",
        "agrees": abs(probability - STUDENT_1908["probability"]) <= PROBABILITY_ABS,
    }
    out["sleep pairs"] = {"app": n, "published": 10, "rule": "equal", "agrees": n == 10}
    return out


if __name__ == "__main__":
    raise SystemExit(main())
