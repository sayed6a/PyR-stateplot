"""Values over time: each unit's curve and the stored means at each time (M11 slice 3, ADR-030).

The means and error-bar ends drawn must be the numbers stored with the descriptive result;
they are compared exactly, and with NumPy on the raw values (relative 1e-12, fixed before
comparing). Each unit's line must hold its own raw values, with a gap where one is missing.
"""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.descriptives import DescriptivesResult
from pyr_stateplot.domain.errors import InvalidGraphicError
from pyr_stateplot.domain.graph import (
    Centre,
    ErrorBar,
    GraphSpec,
    GraphType,
    build_drawing,
    validate_spec,
)
from pyr_stateplot.domain.graphics import ExportFormat
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.integration.test_repeated_measures_design import create, growth, growth_rows, propose

needs_r = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
pytestmark = needs_r
REL = 1e-12
DAYS = (0, 2, 4, 10)


def weight(chick, day):  # the formula of growth_rows, written out again
    return 40 + chick + day * (3 if chick <= 3 else 4)


class Course:
    """A growth table, its repeated-measures design and a stored description."""

    def __init__(self, session, tmp_path, *, treatment=True, rows=None, name="growth"):
        self.session = session
        rows = rows or growth_rows(drop={(2, 4)})
        self.version, self.ids = growth(session, tmp_path, rows, name)
        proposal = propose(session, self.version, self.ids, treatment=treatment)
        info, _ = create(session, self.version, self.ids, proposal, treatment=treatment)
        self.analyses = services.create_analysis_service()
        self.graphs = services.create_graph_service()
        plan = self.analyses.plan_descriptives(
            session, info.experiment_id, self.version.dataset_version_id
        )
        assert plan.ready, [i.message for i in plan.issues]
        self.run = self.analyses.run(session, plan)
        assert isinstance(self.run.result, DescriptivesResult)

    def spec(self):
        return self.graphs.spec_from_analysis(
            self.session, self.run.analysis_id, self.run.revision, GraphType.TIME_COURSE
        )

    def resolve(self, spec=None):
        return self.graphs.resolve(self.session, spec or self.spec())


@pytest.fixture
def opened(tmp_path):
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Growth", "Growth")
    with projects.open_project(tmp_path / "Growth") as session:
        yield session, tmp_path


@pytest.fixture
def course(opened):
    return Course(*opened)


def test_each_unit_s_curve_and_the_stored_means_are_drawn(course):
    spec = course.spec()
    ids = course.ids
    assert (spec.x_column_id, spec.y_column_id, spec.unit_column_id, spec.series_column_id) == (
        ids["day"], ids["weight"], ids["chick"], ids["diet"],
    )  # fmt: skip
    assert (spec.levels, spec.series_levels) == (("0", "2", "4", "10"), ("A", "B"))
    assert (spec.centre, spec.error_bar) == (Centre.MEAN, ErrorBar.CI) and spec.show_points
    assert spec.axes.x_label == "day" and validate_spec(spec) == []
    resolved = course.resolve(spec)
    assert resolved.result.errors == [] and resolved.result.warnings == []
    drawing = resolved.result.drawing
    assert drawing.ticks == spec.levels and drawing.tick_positions == (0.0, 2.0, 4.0, 10.0)
    assert (drawing.series_names, drawing.series_label) == (("A", "B"), "diet")

    curves = {c.y[0] - 40: c for c in drawing.series}  # day 0 weighs 40 + chick
    assert sorted(curves) == [1, 2, 3, 4, 5, 6]
    for chick, curve in curves.items():
        days = [d for d in DAYS if (chick, d) != (2, 4)]
        assert curve.x == tuple(float(d) for d in days)
        assert curve.y == tuple(float(weight(chick, d)) for d in days)
        assert curve.level == ("A" if chick <= 3 else "B")
    assert curves[2].runs == ((0, 2), (2, 3))  # broken at day 4, never bridged
    assert curves[1].runs == ((0, 4),)

    stored = {s.label: s for s in course.run.result.series}
    assert [g.level for g in drawing.groups] == list(stored)
    for group in drawing.groups:
        summary = stored[group.level]
        diet, day = group.level.split(" × ")
        chicks = [c for c in ((1, 2, 3) if diet == "A" else (4, 5, 6)) if (c, int(day)) != (2, 4)]
        raw = [weight(c, int(day)) for c in chicks]
        assert group.values == tuple(float(v) for v in raw)
        assert (group.centre, group.lower, group.upper) == (
            summary.mean, summary.ci_lower, summary.ci_upper,
        )  # fmt: skip
        assert math.isclose(group.centre, np.mean(raw), rel_tol=REL)
        dodge = 0.012 * 10 * (-0.5 if diet == "A" else 0.5)  # means of diets stand apart
        assert math.isclose(group.position, int(day) + dodge, rel_tol=REL)
        assert group.series == (0 if diet == "A" else 1)

    legend = resolved.legend
    assert "Thin lines: each chick's values joined in order of time (6 chicks)" in legend
    assert "a missing value leaves a gap and is not filled in" in legend
    assert "A × 4 n = 2" in legend and "95% confidence interval of each mean" in legend
    assert "means at different times are not independent; no test is shown" in legend
    assert resolved.result.notes == ("The linked result has not been scientifically reviewed",)


@pytest.mark.parametrize("bar", [ErrorBar.SD, ErrorBar.SEM, ErrorBar.NONE])
def test_sd_and_sem_bars_come_from_the_stored_sd_and_n(course, bar):
    spec = dataclasses.replace(course.spec(), error_bar=bar)
    drawing = course.resolve(spec).result.drawing
    stored = {s.label: s for s in course.run.result.series}
    for group in drawing.groups:
        summary = stored[group.level]
        if bar is ErrorBar.NONE:
            assert (group.lower, group.upper) == (None, None)
            continue
        half = summary.sd if bar is ErrorBar.SD else summary.sd / math.sqrt(summary.n)
        assert (group.lower, group.upper) == (summary.mean - half, summary.mean + half)
        sample = np.std(group.values, ddof=1)
        expected = sample if bar is ErrorBar.SD else sample / math.sqrt(len(group.values))
        assert math.isclose(group.upper - group.centre, expected, rel_tol=1e-9)
    words = {ErrorBar.SD: "± 1 standard deviation", ErrorBar.SEM: "standard error"}
    if bar in words:
        assert words[bar] in course.resolve(spec).legend


def test_curves_alone_or_means_alone(course):
    curves = dataclasses.replace(course.spec(), centre=Centre.NONE, error_bar=ErrorBar.NONE)
    drawing = course.resolve(curves).result.drawing
    assert len(drawing.series) == 6 and all(g.centre is None for g in drawing.groups)
    assert "Larger symbols" not in course.resolve(curves).legend
    means = dataclasses.replace(course.spec(), show_points=False)
    resolved = course.resolve(means)
    assert resolved.result.drawing.series == ()
    assert any("not shown" in n for n in resolved.result.notes)
    assert "Thin lines" not in resolved.legend


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"show_points": False, "centre": Centre.NONE, "error_bar": ErrorBar.NONE},
         "nothing_drawn"),
        ({"centre": Centre.MEDIAN, "error_bar": ErrorBar.NONE}, "summary_not_available"),
        ({"centre": Centre.NONE}, "error_bar_without_mean"),
        ({"analysis": None}, "time_without_analysis"),
        ({"levels": ("0",)}, "invalid_levels"),
        ({"series_levels": ("A", "B", "C", "D", "E")}, "too_many_series"),
        ({"unit_column_id": None}, "missing_mapping"),
    ],
)  # fmt: skip
def test_settings_that_cannot_be_drawn_are_refused(course, changes, code):
    spec = dataclasses.replace(course.spec(), **changes)
    assert code in [i.code for i in validate_spec(spec)]
    assert course.resolve(spec).result.drawing is None


@pytest.mark.parametrize(
    "changes, code",
    [
        ({"levels": ("0", "2", "4")}, "level_mismatch"),  # a time left out
        ({"levels": ("2", "0", "4", "10")}, "level_mismatch"),  # times out of order
        ({"series_levels": ("B", "A")}, "level_mismatch"),
        ({"series_column_id": None, "series_levels": ()}, "column_mismatch"),
    ],
)
def test_the_graph_must_show_what_the_result_described(course, changes, code):
    resolved = course.resolve(dataclasses.replace(course.spec(), **changes))
    assert code in [i.code for i in resolved.result.errors] and resolved.result.drawing is None


def test_values_that_differ_from_the_described_ones_stop_the_drawing(course):
    """If the stored n does not match the data, nothing is drawn (never quietly redrawn)."""
    spec = course.spec()
    run = course.run
    series = tuple(
        dataclasses.replace(s, n=s.n + 1) if s.label == "B × 2" else s for s in run.result.series
    )
    altered = dataclasses.replace(run, result=dataclasses.replace(run.result, series=series))
    rows = growth_rows(drop={(2, 4)})
    cells = [r.split(",") for r in rows]
    result = build_drawing(
        spec, [c[1] for c in cells], [float(c[3]) for c in cells], altered, None,
        [c[2] for c in cells], None, [c[0] for c in cells],
    )  # fmt: skip
    assert [i.code for i in result.errors] == ["units_mismatch"]
    assert "B × 2: 3 drawn, 4 described" in result.errors[0].message
    # The mean drawn is the stored one, never recalculated from the values drawn.
    series = tuple(
        dataclasses.replace(s, mean=s.mean + 0.5, ci_lower=s.ci_lower + 0.5,
                            ci_upper=s.ci_upper + 0.5) if s.label == "A × 2" else s
        for s in run.result.series
    )  # fmt: skip
    shifted = dataclasses.replace(run, result=dataclasses.replace(run.result, series=series))
    drawn = build_drawing(
        spec, [c[1] for c in cells], [float(c[3]) for c in cells], shifted, None,
        [c[2] for c in cells], None, [c[0] for c in cells],
    ).drawing  # fmt: skip
    (group,) = [g for g in drawn.groups if g.level == "A × 2"]
    stored = next(s for s in series if s.label == "A × 2")
    assert (group.centre, group.lower, group.upper) == (
        stored.mean, stored.ci_lower, stored.ci_upper,
    )  # fmt: skip
    assert group.centre != sum(group.values) / len(group.values)
    duplicated = build_drawing(
        spec, [*(c[1] for c in cells), "0"], [*(float(c[3]) for c in cells), 41.0], run, None,
        [*(c[2] for c in cells), "A"], None, [*(c[0] for c in cells), "C1"],
    )  # fmt: skip
    assert "duplicate_unit_rows" in [i.code for i in duplicated.errors]


def test_other_graph_types_are_refused_for_a_time_course(course):
    with pytest.raises(InvalidGraphicError, match="drawn over time") as caught:
        course.graphs.spec_from_analysis(
            course.session, course.run.analysis_id, 1, GraphType.MEAN_CI
        )
    assert caught.value.user_action == "Choose Values over time."


def test_a_newer_revision_makes_the_graph_stale_and_the_graph_is_kept_and_exported(course):
    info = course.graphs.save(course.session, "Growth", course.spec())
    stored = course.graphs.store(course.session).get_graph(info.graph_id)
    assert (
        stored.spec == course.spec() and GraphSpec.from_dict(stored.spec.to_dict()) == stored.spec
    )
    assert stored.spec.to_dict()["aggregation"] == (
        "raw values; mean; error bars: ci; values of each unit joined in order of time, "
        "not averaged"
    )
    records = course.graphs.export(
        course.session, info.graph_id, [ExportFormat.PNG, ExportFormat.SVG]
    )
    svg = next(r for r in records if r.relative_path.endswith(".svg"))
    text = (course.session.root / svg.relative_path).read_text(encoding="utf-8")
    assert 'id="unit-curve' in text and 'id="means' in text
    again = course.analyses.rerun(course.session, course.run)
    assert again.revision == 2
    resolved = course.resolve(stored.spec)
    assert [i.code for i in resolved.result.warnings] == ["stale_analysis"]


def test_a_time_course_without_a_treatment_and_conditions_named_in_words(opened, tmp_path):
    session, _ = opened
    plain = Course(session, tmp_path, treatment=False)
    drawing = plain.resolve().result.drawing
    assert drawing.series_names == () and len(drawing.series) == 6
    assert [g.level for g in drawing.groups] == ["0", "2", "4", "10"]
    assert all(g.series is None for g in drawing.groups)
    assert [g.position for g in drawing.groups] == [0.0, 2.0, 4.0, 10.0]  # nothing to dodge
    assert "The key names" not in plain.resolve().legend

    rows = [
        f"P{p},{when},{'A' if p <= 2 else 'B'},{10 * p + i}"
        for p in range(1, 5)
        for i, when in enumerate(("rest", "exercise", "recovery"))
    ]
    projects = services.create_project_service()
    projects.create_project(tmp_path / "Words", "Words")
    with projects.open_project(tmp_path / "Words") as other:
        words = Course(other, tmp_path, rows=rows, name="conditions")
        resolved = words.resolve()
        drawing = resolved.result.drawing
        assert drawing.ticks == ("rest", "exercise", "recovery")
        assert drawing.tick_positions == (0.0, 1.0, 2.0)
        assert "The times are placed one step apart, in their order" in resolved.legend
