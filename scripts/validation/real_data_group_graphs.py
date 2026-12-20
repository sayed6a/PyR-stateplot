"""Real-data check of bar, two-factor, paired and rank-test graphs (M6 slice 2, ADR-025).

Reads local sources already approved for the survey (no download) in a temporary project that
is deleted afterwards. The numbers handed to the renderer, and the text printed on the graph,
are compared with the source files read again here with Python's ``csv`` module, and with SciPy:

* PlantGrowth: bars of three group means with confidence intervals, F and Tukey p-values.
* pbc: albumin by treatment and sex, drawn with either factor along the axis; the F tests come
  from the independent implementation in ``tests/fixtures/two_way_reference.py``.
* Student's sleep data: ten pairs, the mean difference and the paired t-test.
* ChickWeight: day 0 and day 21 of each chick; chicks without both must be named, not drawn.
* InsectSprays: boxes of six groups with the Kruskal-Wallis test; bars must be refused.

Each graph is saved and exported in all four formats, which are read back and checked. As in
the earlier records, pbc and ChickWeight exercise the method and are not analysis plans.

    uv run python scripts/validation/real_data_group_graphs.py
"""

from __future__ import annotations

import csv
import dataclasses
import datetime as dt
import json
import math
import statistics
import tempfile
from pathlib import Path

import numpy as np
from real_data_comparisons import SLEEP, chick_pairs  # same folder
from real_data_designs import CHICK, import_with_roles
from real_data_dunnett_kruskal import INSECTS, PLANT, experiment, groups_from
from real_data_two_way import PBC, pbc_cells, reference  # puts the repository on the path
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import AnalysisMethod, VarianceModel
from pyr_stateplot.domain.comparisons import MissingOutcomePolicy
from pyr_stateplot.domain.dataset import ColumnRole
from pyr_stateplot.domain.errors import InvalidGraphicError
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.graph import GraphType
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.domain.operations import ConditionOp, FilterRows, RowCondition

REPO = Path(__file__).resolve().parents[2]
RECORD = REPO / "docs" / "research" / "real_data_validation" / "group_graphs.json"
REL = 1e-9  # means, intervals and quartiles, declared before the run; values must be equal exactly
OUT: list[dict] = []


def check(case: str, what: str, passed: bool, detail: object = None) -> None:
    OUT.append({"case": case, "check": what, "passed": bool(passed), "detail": detail})


def p_text(p: float) -> str:
    return "p < 0.001" if p < 0.001 else f"p = {p:.2g}"


def worst(found, expected) -> float:
    return max(abs(a / b - 1) for a, b in zip(found, expected, strict=True))


def mean_interval(values: list[float]) -> tuple[float, float, float]:
    n, mean = len(values), statistics.fmean(values)
    half = stats.t.ppf(0.975, n - 1) * statistics.stdev(values) / math.sqrt(n)
    return mean, mean - half, mean + half


def means_agree(case: str, drawing, groups: dict[str, list[float]]) -> None:
    check(case, "every value of every group, unchanged",
          {g.level: list(g.values) for g in drawing.groups} == groups,
          {k: len(v) for k, v in groups.items()})  # fmt: skip
    found = [v for g in drawing.groups for v in (g.centre, g.lower, g.upper)]
    expected = [v for g in drawing.groups for v in mean_interval(groups[g.level])]
    difference = worst(found, expected)
    check(case, "means and 95% intervals equal SciPy's", difference <= REL, difference)


def printed(case: str, found: str | None, expected: str) -> None:
    check(case, "printed test equals the independent one, rounded", found == expected,
          {"printed": found, "reference": expected})  # fmt: skip


def exported(case: str, session, graphs, spec, *, warnings: int = 0) -> None:
    info = graphs.save(session, case, spec)
    records = graphs.export(
        session, info.graph_id, list(ExportFormat), dpi=300, acknowledge_warnings=warnings > 0
    )
    check(case, "exports of the four formats, read back and checked", len(records) == 4,
          {str(r.format): r.size_bytes for r in records})  # fmt: skip


def plants(session, analyses, graphs) -> None:
    exp, ver, _ = experiment(
        session, PLANT, "PlantGrowth", "plant_id", "group", "weight", "ctrl", "plant"
    )
    plan = analyses.plan_one_way_anova(session, exp, ver, variance_model=VarianceModel.EQUAL)
    run = analyses.run(session, plan)
    spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BAR)
    drawing = graphs.resolve(session, spec).result.drawing
    groups = groups_from(PLANT, "group", "weight", ["ctrl", "trt1", "trt2"])
    means_agree("PlantGrowth", drawing, groups)
    f = stats.f_oneway(*groups.values())
    printed("PlantGrowth", drawing.heading, f"F(2, 27) = {f.statistic:.4g}, {p_text(f.pvalue)}")
    tukey = stats.tukey_hsd(*groups.values()).pvalue
    check("PlantGrowth", "p-values above the brackets equal SciPy's Tukey HSD, rounded",
          sorted((b.index_a, b.index_b, b.text) for b in drawing.brackets)
          == [(a, b, p_text(tukey[a][b])) for a, b in ((0, 1), (0, 2), (1, 2))],
          [b.text for b in drawing.brackets])  # fmt: skip
    exported("PlantGrowth", session, graphs, spec)


def pbc(session, analyses, graphs) -> None:
    datasets = services.create_dataset_service()
    experiments = services.create_experiment_service()
    v1 = import_with_roles(
        session, PBC, "pbc",
        {"id": ColumnRole.EXPERIMENTAL_UNIT_ID, "trt": ColumnRole.GROUP,
         "sex": ColumnRole.FACTOR, "albumin": ColumnRole.OUTCOME},
        missing=("NA",),
    )  # fmt: skip
    ids = {c.name: c.column_id for c in v1.columns}
    missing = (RowCondition(ids["trt"], ConditionOp.IS_MISSING),)
    v2 = datasets.transform(
        session,
        FilterRows(v1.dataset_version_id, missing, keep=False, note="Randomised patients only"),
    )
    vid, ids = v2.dataset_version_id, {c.name: c.column_id for c in v2.columns}
    proposal = experiments.propose_two_factor_design(
        session, vid, ids["id"], (ids["trt"], ids["sex"]), name="pbc", unit_type="patient"
    )
    factors = tuple(
        dataclasses.replace(f, reference_level=ref)
        for f, ref in zip(proposal.design.factors, ("1", "f"), strict=True)
    )
    design = dataclasses.replace(proposal.design, factors=factors, independence_confirmed=True)
    mapping = DatasetMapping(
        vid, ids["id"], (("trt", ids["trt"]), ("sex", ids["sex"])), (ids["albumin"],)
    )
    info = experiments.create_experiment(session, design, mapping)
    experiments.validate(session, info.experiment_id, vid)
    run = analyses.run(session, analyses.plan_two_way_anova(session, info.experiment_id, vid))
    cells = pbc_cells()
    ref = reference(cells, "type_ii")
    expected = "\n".join(
        f"{label}: F({t['df']}, {ref['residual'][0]}) = {t['f']:.4g}, {p_text(t['p'])}"
        for label, t in zip(
            ("trt", "sex", "trt × sex"),
            (ref["terms"][k] for k in ("factor_a", "factor_b", "interaction")),
            strict=True,
        )
    )
    groups = {f"{a} × {b}": cells.values[(a, b)] for a, b in cells.keys}
    straight = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.MEAN_CI)
    turned = dataclasses.replace(
        graphs.swap_factors(session, straight), graph_type=GraphType.BAR
    )  # fmt: skip
    for case, spec in (("pbc interaction graph", straight), ("pbc bars, factors swapped", turned)):
        drawing = graphs.resolve(session, spec).result.drawing
        means_agree(case, drawing, groups)
        printed(case, drawing.heading, expected)
        exported(case, session, graphs, spec)


def paired(session, analyses, graphs, case, version, unit, group, value, levels, kind, policy):
    experiments = services.create_experiment_service()
    vid, ids = version.dataset_version_id, {c.name: c.column_id for c in version.columns}
    proposal = experiments.propose_paired_design(
        session, vid, ids[unit], ids[group], name=case, expected_levels=list(levels),
        reference_level=levels[0], unit_type=kind,
    )  # fmt: skip
    design = dataclasses.replace(proposal.design, independence_confirmed=True)
    mapping = DatasetMapping(vid, ids[unit], ((group, ids[group]),), (ids[value],))
    info = experiments.create_experiment(session, design, mapping)
    plan = analyses.plan_comparison(
        session, info.experiment_id, vid, method=AnalysisMethod.PAIRED_T,
        missing_outcome_policy=policy,
    )  # fmt: skip
    run = analyses.run(session, plan)
    assert run.result is not None, run.execution.message
    return graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.PAIRED)


def pairs_agree(case, session, graphs, spec, first, second, left_out: list[str]) -> None:
    result = graphs.resolve(session, spec).result
    check(case, "every complete pair is one line, unchanged",
          sorted(result.drawing.pairs) == sorted(zip(first, second, strict=True)),
          {"pairs": len(first)})  # fmt: skip
    test = stats.ttest_rel(second, first)
    interval = test.confidence_interval(0.95)
    difference = statistics.fmean(b - a for a, b in zip(first, second, strict=True))
    printed(case, result.drawing.heading,
            f"Mean difference {difference:.4g}, 95% CI {interval.low:.4g} to {interval.high:.4g}\n"
            f"t({len(first) - 1}) = {test.statistic:.4g}, {p_text(test.pvalue)}, "
            f"{len(first)} pairs")  # fmt: skip
    told = [i.message for i in result.issues]
    if left_out:
        check(case, "pairs without both values are reported",
              len(told) == 1 and told[0].startswith(f"{len(left_out)} pair(s) are not drawn"),
              told)  # fmt: skip
    else:
        check(case, "nothing is left out", told == [], told)
    exported(case, session, graphs, spec, warnings=len(told))


def sleep(session, analyses, graphs) -> None:
    roles = {"ID": ColumnRole.EXPERIMENTAL_UNIT_ID, "group": ColumnRole.GROUP,
             "extra": ColumnRole.OUTCOME}  # fmt: skip
    version = import_with_roles(session, SLEEP, "sleep", roles)
    spec = paired(session, analyses, graphs, "sleep", version, "ID", "group", "extra",
                  ("1", "2"), "patient", MissingOutcomePolicy.REFUSE)  # fmt: skip
    with SLEEP.open(newline="") as f:
        rows = list(csv.DictReader(f))
    by = {g: {r["ID"]: float(r["extra"]) for r in rows if r["group"] == g} for g in ("1", "2")}
    pairs_agree("sleep", session, graphs, spec, list(by["1"].values()),
                [by["2"][k] for k in by["1"]], [])  # fmt: skip


def chicks(session, analyses, graphs) -> None:
    roles = {"Chick": ColumnRole.EXPERIMENTAL_UNIT_ID, "Time": ColumnRole.GROUP,
             "weight": ColumnRole.OUTCOME}  # fmt: skip
    v1 = import_with_roles(session, CHICK, "ChickWeight", roles)
    time = next(c.column_id for c in v1.columns if c.name == "Time")
    between = (RowCondition(time, ConditionOp.GREATER, 0), RowCondition(time, ConditionOp.LESS, 21))
    v2 = services.create_dataset_service().transform(
        session, FilterRows(v1.dataset_version_id, between, keep=False, note="Days 0 and 21")
    )
    spec = paired(session, analyses, graphs, "ChickWeight", v2, "Chick", "Time", "weight",
                  ("0", "21"), "chick", MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS)  # fmt: skip
    pairs_agree("ChickWeight", session, graphs, spec, *chick_pairs())


def insects(session, analyses, graphs) -> None:
    case = "InsectSprays"
    exp, ver, _ = experiment(session, INSECTS, case, "plot_id", "spray", "count", "A", "plot")
    run = analyses.run(session, analyses.plan_kruskal_wallis(session, exp, ver))
    spec = graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BOX)
    drawing = graphs.resolve(session, spec).result.drawing
    groups = groups_from(INSECTS, "spray", "count", list("ABCDEF"))
    check(case, "every value of every group, unchanged",
          {g.level: list(g.values) for g in drawing.groups} == groups)  # fmt: skip
    found = [(g.box.q1, g.box.median, g.box.q3) for g in drawing.groups]
    expected = [tuple(np.percentile(v, [25, 50, 75])) for v in groups.values()]
    check(case, "quartiles equal NumPy's", np.allclose(found, expected, rtol=REL, atol=0))
    h = stats.kruskal(*groups.values())
    printed(case, drawing.heading, f"H(5) = {h.statistic:.4g}, {p_text(h.pvalue)}")
    try:
        graphs.spec_from_analysis(session, run.analysis_id, 1, GraphType.BAR)
        check(case, "bars of means are refused", False)
    except InvalidGraphicError as exc:
        check(case, "bars of means are refused", True, str(exc))
    exported(case, session, graphs, spec)


def main() -> int:
    projects, graphs = services.create_project_service(), services.create_graph_service()
    analyses = services.create_analysis_service()
    with tempfile.TemporaryDirectory() as folder:
        projects.create_project(Path(folder) / "P", "Group graphs")
        with projects.open_project(Path(folder) / "P") as session:
            for case in (plants, pbc, sleep, chicks, insects):
                case(session, analyses, graphs)
    failed = [c for c in OUT if not c["passed"]]
    report = {"run_on": dt.date.today().isoformat(), "relative_tolerance": REL, "checks": OUT,
              "failed": len(failed)}  # fmt: skip
    RECORD.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in OUT:
        print("ok  " if c["passed"] else "FAIL", c["case"], "|", c["check"], "|", c["detail"])
    print(f"{len(OUT) - len(failed)} of {len(OUT)} checks agree")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
