"""Analysis configuration, input checks, result consistency and protocol schemas."""

from __future__ import annotations

import csv
import dataclasses
import math

import pytest
from pydantic import ValidationError

from pyr_stateplot.domain.analysis import (
    AnalysisConfiguration,
    AnalysisResult,
    AnovaInput,
    check_anova_input,
    check_result_consistency,
    ordered_levels,
    validate_configuration,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.statistics.r_engine import write_staged_input
from pyr_stateplot.infrastructure.statistics.schemas import response_from_json
from tests.fixtures.analysis import reference_response
from tests.fixtures.data_files import reference_rows

LEVELS = ("Control", "Treatment_A", "Treatment_B")


def config(**changes) -> AnalysisConfiguration:
    base = AnalysisConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_name="group",
        group_column_id="cg",
        outcome_column_id="co",
        levels=LEVELS,
        reference_level="Control",
    )
    return dataclasses.replace(base, **changes)


def reference_columns():
    rows = reference_rows()[1:]
    return [r[0] for r in rows], [r[1] for r in rows], [int(r[2]) for r in rows]


def codes(issues):
    return sorted(i.code for i in issues if i.severity is Severity.ERROR)


def test_reference_input_is_accepted_unchanged():
    units, groups, values = reference_columns()
    issues, data = check_anova_input(config(), units, groups, values)
    assert issues == [] and data is not None
    assert data.unit_ids == tuple(units) and data.groups == tuple(groups)
    assert data.values == tuple(float(v) for v in values)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda u, g, v: (u, g, [None, *v[1:]]), "missing_outcome"),
        (lambda u, g, v: (u, g, ["10", *v[1:]]), "invalid_outcome"),
        (lambda u, g, v: (u, g, [True, *v[1:]]), "invalid_outcome"),
        (lambda u, g, v: (u, g, [math.inf, *v[1:]]), "invalid_outcome"),
        (lambda u, g, v: (u, g, [2**53 + 1, *v[1:]]), "invalid_outcome"),
        (lambda u, g, v: (u, [None, *g[1:]], v), "missing_group"),
        (lambda u, g, v: (u, ["Other", *g[1:]], v), "unknown_group"),
        (lambda u, g, v: ([None, *u[1:]], g, v), "missing_unit_id"),
        (lambda u, g, v: (["U02", *u[1:]], g, v), "duplicate_unit_rows"),
        (lambda u, g, v: (u[:12], g[:12], v[:12]), "empty_group"),
        (lambda u, g, v: (u[:13], g[:13], v[:13]), "insufficient_observations"),
    ],
)
def test_inputs_the_method_cannot_analyse_are_refused(change, expected):
    issues, data = check_anova_input(config(), *change(*reference_columns()))
    assert expected in codes(issues) and data is None


def test_configuration_rules():
    assert validate_configuration(config()) == []
    assert codes(validate_configuration(config(alpha=0.0))) == ["invalid_alpha"]
    assert codes(validate_configuration(config(alpha=0.6))) == ["invalid_alpha"]
    assert codes(validate_configuration(config(levels=("A",), reference_level=None))) == [
        "invalid_levels"
    ]
    assert codes(validate_configuration(config(reference_level="X"))) == ["invalid_reference"]
    assert codes(validate_configuration(config(missing_outcome_policy="drop"))) == [
        "unsupported_missing_policy"
    ]
    assert ordered_levels(["A", "B", "C"], "C") == ("C", "A", "B")
    assert ordered_levels(["A", "B"], None) == ("A", "B")
    stored = config().to_dict()
    assert stored["confidence_level"] == 0.95 and "kramer-1956" in stored["references"]
    assert AnalysisConfiguration.from_dict(stored) == config()


def test_reference_response_validates_and_is_consistent():
    response = response_from_json(reference_response())
    result = response.to_result()
    units, groups, values = reference_columns()
    data = AnovaInput(tuple(units), tuple(groups), tuple(float(v) for v in values))
    assert check_result_consistency(config(), data, result) == []
    assert AnalysisResult.from_dict(result.to_dict()) == result


@pytest.mark.parametrize(
    ("damage", "fragment"),
    [
        (lambda r: r["test"].update(df_denominator=14), "degrees of freedom"),
        (lambda r: r["sample_information"].update(n_total=17), "sample information"),
        (lambda r: r["comparisons"].reverse(), "comparisons"),
        (lambda r: r["group_summaries"][0].update(n=5), "group sizes"),
        (lambda r: r["comparisons"][0].update(ci_lower=6.0), "outside its interval"),
        (lambda r: r["comparisons"][0].update(conf_level=0.9), "confidence level"),
    ],
)
def test_inconsistent_results_are_detected(damage, fragment):
    raw = reference_response()
    damage(raw)
    result = response_from_json(raw).to_result()
    units, groups, values = reference_columns()
    data = AnovaInput(tuple(units), tuple(groups), tuple(float(v) for v in values))
    problems = check_result_consistency(config(), data, result)
    assert any(fragment in p for p in problems), problems


@pytest.mark.parametrize(
    "damage",
    [
        lambda r: r.pop("test"),
        lambda r: r.update(comparisons=[]),
        lambda r: r.update(status="failed"),
        lambda r: r["test"].update(p_value=1.5),
        lambda r: r["test"].update(statistic=None),
        lambda r: r.update(unexpected="field"),
        lambda r: r.update(protocol_version="2.0"),
        lambda r: r["environment"].update(engine="Python"),
        lambda r: r.update(error={"type": "x", "message": "y"}),
    ],
)
def test_schema_rejects_bad_responses(damage):
    raw = reference_response()
    damage(raw)
    with pytest.raises(ValidationError):
        response_from_json(raw)


def test_staged_input_is_exact_and_quoted(tmp_path):
    values = (0.1, 1 / 3, -2.5e-300, 5e-324, 1.7976931348623157e308)
    data = AnovaInput(("U1", 'U"2', "U,3", "U\n4", "Ü5"), ("A", "A", "B", "B", "B"), values)
    path = tmp_path / "input.csv"
    write_staged_input(data, path)
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["unit_id", "group", "response"]
    assert [r[0] for r in rows[1:]] == list(data.unit_ids)
    assert [float.fromhex(r[2]) for r in rows[1:]] == list(values)
