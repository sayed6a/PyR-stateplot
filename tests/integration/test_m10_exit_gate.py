"""M10 exit gate: tables typed with technical repeats are saved, reopened and analysed with
Release 1 methods, and nothing is averaged without a record (ADR-029).

A Groups table and an X–Y table, each with technical repeats, are typed into the app.
The project is closed and opened again. The repeats are summarised by a recorded step,
each unit becomes one row by another recorded step, a design is made from the roles,
and the analysis runs in real R. The number of units analysed is the number of units,
not of repeats, and the lineage from the analysed version back to the typed table holds
the summary with its statistic.

References: SciPy ``f_oneway`` (classical one-way ANOVA) and NumPy ``polyfit`` on the
unit means computed here with ``statistics.fmean``. Tolerances, fixed before comparing:
relative 1e-9 for F, its p value, the slope and the intercept.

Skipped (reported as not run, never as passed) when Rscript is not on PATH.
"""

from __future__ import annotations

import dataclasses
import math
import statistics
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.analysis import ExecutionStatus
from pyr_stateplot.domain.data_tables import DataTableDraft, ReplicateKind, TableKind
from pyr_stateplot.domain.dataset import ColumnRole
from pyr_stateplot.domain.experiment import DatasetMapping
from pyr_stateplot.domain.operations import (
    MissingRepeats,
    RepeatSet,
    RepeatStatistic,
    SummariseRepeats,
    UnitsFromColumns,
)
from pyr_stateplot.domain.transformation import TransformationKind
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.integration.test_analysis_service import service_for

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
REL = 1e-9
DONE = (ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED_WITH_WARNINGS)

# Groups: two wells per sample. Group B row 2 lost one well; Group C row 4 has no sample.
GROUP_ROWS = [
    ("4.1", "4.3", "5.2", "5.0", "6.1", "6.3"),
    ("4.4", "4.0", "5.6", "", "6.6", "6.2"),
    ("3.9", "4.2", "5.1", "5.5", "5.8", "6.0"),
    ("4.6", "4.5", "4.9", "5.3", "", ""),
]
# X–Y: three readings of each dose.
XY_ROWS = [
    ("0", "1.02", "0.98", "1.05"),
    ("1", "1.51", "1.47", "1.60"),
    ("2", "2.10", "1.95", "2.02"),
    ("3", "2.44", "2.58", "2.49"),
    ("4", "3.05", "2.97", "3.11"),
    ("5", "3.40", "3.52", "3.47"),
]


def typed(datasets, session, kind, rows, name, repeats=1):
    start = DataTableDraft.starting(kind, repeats=repeats)
    if kind is TableKind.XY:  # a third reading of each dose
        from pyr_stateplot.domain.data_tables import add_column

        start = add_column(start)
    draft = DataTableDraft(kind, start.columns, tuple(rows), ReplicateKind.TECHNICAL)
    return datasets.create_data_table(session, draft, name)


def ids(version):
    return {c.name: c.column_id for c in version.columns}


def lineage(datasets, session, version_id):
    """The kinds of the steps from this version back to the typed table, newest first."""
    kinds, records = [], []
    while version_id:
        record = datasets.transformation_for(session, version_id)
        kinds.append(record.kind)
        records.append(record)
        inputs = [i.dataset_version_id for i in record.inputs if i.dataset_version_id]
        version_id = inputs[0] if inputs else None
    return kinds, records


def unit_means(rows, pairs):
    """Per group, the mean of each unit's wells that have a value, as the app should."""
    means = {}
    for group, (a, b) in pairs.items():
        values = []
        for row in rows:
            wells = [float(v) for v in (row[a], row[b]) if v]
            if wells:
                values.append(statistics.fmean(wells))
        means[group] = values
    return means


@pytest.fixture
def project(tmp_path):
    projects = services.create_project_service()
    root = tmp_path / "Gate"
    projects.create_project(root, "Gate")
    datasets = services.create_dataset_service()
    with projects.open_project(root) as session:
        typed(datasets, session, TableKind.GROUPS, GROUP_ROWS, "Leaf wells", repeats=2)
        typed(datasets, session, TableKind.XY, XY_ROWS, "Dose readings")
    return projects, root, datasets


def summarise(datasets, session, version, sets):
    operation = SummariseRepeats(
        version.dataset_version_id, sets, RepeatStatistic.MEAN, MissingRepeats.USE_PRESENT
    )
    return datasets.transform(session, operation)


def test_a_groups_table_with_technical_repeats_reaches_a_one_way_anova(project):
    projects, root, datasets = project
    analyses = service_for(REngine(Path(REAL_RSCRIPT)))
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:  # opened again: nothing is held in memory
        (table,) = [d for d in datasets.list_datasets(session) if d.dataset_name == "Leaf wells"]
        version = datasets.get_version(session, table.dataset_version_id)
        layout = version.transformation["typed_table"]
        assert layout["replicates"] == "technical"
        c = ids(version)
        sets = tuple(
            RepeatSet(name, tuple(c[m] for m in members))
            for name, members in layout["replicate_sets"].items()
        )
        summary = summarise(datasets, session, version, sets)
        s = ids(summary)
        made = datasets.transform(
            session,
            UnitsFromColumns(
                summary.dataset_version_id,
                (s["Group A"], s["Group B"], s["Group C"]),
                ("Group A", "Group B", "Group C"),
                (),
                "Leaf",
                "Treatment",
                "Width",
                "Leaves",
            ),
        )
        assert made.row_count == 11  # eleven samples, from twenty-one wells
        m = ids(made)
        roles = {c.role for c in made.columns}
        assert {ColumnRole.EXPERIMENTAL_UNIT_ID, ColumnRole.GROUP, ColumnRole.OUTCOME} <= roles
        proposal = experiments.propose_design(
            session, made.dataset_version_id, m["Leaf"], m["Treatment"],
            name="Leaves", reference_level="Group A", unit_type="leaf",
        )  # fmt: skip
        assert not proposal.has_errors
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            made.dataset_version_id, m["Leaf"], (("Treatment", m["Treatment"]),), (m["Width"],)
        )
        experiment = experiments.create_experiment(session, design, mapping).experiment_id

    with projects.open_project(root) as session:
        plan = analyses.plan_one_way_anova(
            session, experiment, made.dataset_version_id, variance_model="equal"
        )
        assert plan.ready, [i.code for i in plan.issues]
        run = analyses.run(session, plan)
        assert run.execution.status in DONE, run.execution
        assert run.result.experimental_units == 11
        means = unit_means(GROUP_ROWS, {"A": (0, 1), "B": (2, 3), "C": (4, 5)})
        f, p = stats.f_oneway(*means.values())
        test = run.result.test
        assert math.isclose(test.statistic, f, rel_tol=REL), test
        assert math.isclose(test.p_value, p, rel_tol=REL), test

        kinds, records = lineage(datasets, session, made.dataset_version_id)
        assert kinds == [
            TransformationKind.UNITS_FROM_COLUMNS,
            TransformationKind.SUMMARISE_REPEATS,
            TransformationKind.IMPORT,
        ]
        assert records[1].parameters["statistic"] == "mean"
        assert records[1].parameters["missing"] == "use_present"
        assert records[0].parameters["results"]["blank_cells_left_out"] == 1


def test_an_x_y_table_with_technical_repeats_reaches_a_linear_regression(project):
    projects, root, datasets = project
    analyses = service_for(REngine(Path(REAL_RSCRIPT)))
    experiments = services.create_experiment_service()
    with projects.open_project(root) as session:
        (table,) = [d for d in datasets.list_datasets(session) if d.dataset_name == "Dose readings"]
        version = datasets.get_version(session, table.dataset_version_id)
        layout = version.transformation["typed_table"]
        assert layout["replicate_sets"] == {"Y": ["Y 1", "Y 2", "Y 3"]}
        c = ids(version)
        summary = summarise(
            datasets, session, version, (RepeatSet("Y", (c["Y 1"], c["Y 2"], c["Y 3"])),)
        )
        s = ids(summary)
        made = datasets.transform(
            session,
            UnitsFromColumns(
                summary.dataset_version_id, (s["Y"],), ("Y",), (s["X"],),
                "Dose unit", None, "Response", "Doses",
            ),
        )  # fmt: skip
        assert made.row_count == 6
        m = ids(made)
        proposal = experiments.propose_measured_variables_design(
            session, made.dataset_version_id, m["Dose unit"], name="Doses", unit_type="dose"
        )
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        variables = (m["X"], m["Response"])
        mapping = DatasetMapping(made.dataset_version_id, m["Dose unit"], (), variables)
        experiment = experiments.create_experiment(session, design, mapping).experiment_id
        plan = analyses.plan_linear_regression(
            session, experiment, made.dataset_version_id, m["Response"], [m["X"]]
        )
        assert plan.ready, [i.code for i in plan.issues]
        run = analyses.run(session, plan)
        assert run.execution.status in DONE, run.execution
        assert run.result.n_units == 6  # six doses, not eighteen readings
        x = np.array([float(r[0]) for r in XY_ROWS])
        y = np.array([statistics.fmean(float(v) for v in r[1:]) for r in XY_ROWS])
        slope, intercept = np.polyfit(x, y, 1)
        by_term = {co.term: co.estimate for co in run.result.coefficients}
        assert math.isclose(by_term["X"], slope, rel_tol=REL), by_term
        assert math.isclose(by_term["(Intercept)"], intercept, rel_tol=REL), by_term
        kinds, records = lineage(datasets, session, made.dataset_version_id)
        assert kinds[:2] == [
            TransformationKind.UNITS_FROM_COLUMNS,
            TransformationKind.SUMMARISE_REPEATS,
        ]
        assert records[1].parameters["statistic"] == "mean"
