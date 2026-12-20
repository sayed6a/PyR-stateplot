"""Correlation and linear regression without R: configurations, input checks, records and
draft text (M5 slice 4, ADR-023). Numbers come from a canned response, never checked here."""

from __future__ import annotations

import dataclasses
import json

import pytest

from pyr_stateplot.domain.analysis import (
    AnalysisMethod,
    AnalysisRun,
    ExecutionRecord,
    ExecutionStatus,
    ReviewStatus,
)
from pyr_stateplot.domain.analysis_records import configuration_from_dict, result_from_dict
from pyr_stateplot.domain.correlation import (
    CorrelationConfiguration,
    check_correlation_input,
    mid_ranks,
    pearson_r,
    spearman_p_method,
    validate_correlation_configuration,
)
from pyr_stateplot.domain.linear_regression import (
    RegressionConfiguration,
    check_regression_input,
    validate_regression_configuration,
)
from pyr_stateplot.domain.measured_variables import MissingValuePolicy
from pyr_stateplot.domain.result_tables import family_tables
from pyr_stateplot.domain.variables_reporting import (
    correlation_manuscript_text,
    regression_manuscript_text,
)
from pyr_stateplot.infrastructure.statistics.variables_schemas import (
    correlation_response_from_json,
    regression_response_from_json,
)
from tests.fixtures.analysis import correlation_response, regression_response

PEARSON, SPEARMAN = AnalysisMethod.PEARSON, AnalysisMethod.SPEARMAN
EXCLUDE = MissingValuePolicy.EXCLUDE_INCOMPLETE_UNITS


def corr(**changes):
    base = CorrelationConfiguration("e", "d", "m", "cu", "cx", "cy", "dose", "yield")
    return dataclasses.replace(base, **changes)


def regr(**changes):
    base = RegressionConfiguration(
        "e", "d", "m", "cu", "cy", "yield", (("c1", "dose"), ("c2", "depth"))
    )
    return dataclasses.replace(base, **changes)


def codes(issues):
    return [i.code for i in issues]


# ---------------------------------------------------------------- configurations
@pytest.mark.parametrize(
    "config",
    [corr(), corr(method=SPEARMAN, alpha=0.1, missing_value_policy=EXCLUDE), regr(alpha=0.01)],
)
def test_configurations_survive_storage(config):
    stored = json.loads(json.dumps(config.to_dict()))
    assert configuration_from_dict(stored) == config
    assert config.levels == () and config.welch is False


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"method": AnalysisMethod.WELCH_T}, "invalid_method"),
        ({"alpha": 0.0}, "invalid_alpha"),
        ({"y_column_id": "cx", "y_name": "dose"}, "same_variable"),
        ({"missing_value_policy": "guess"}, "invalid_missing_policy"),
    ],
)
def test_invalid_correlations(changes, code):
    assert codes(validate_correlation_configuration(corr(**changes))) == [code]
    issues, data = check_correlation_input(corr(**changes), ["a"], [1], [2])
    assert data is None and codes(issues) == [code]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"alpha": 0.6}, "invalid_alpha"),
        ({"predictors": ()}, "no_predictors"),
        ({"predictors": (("cy", "yield"),)}, "response_is_predictor"),
        ({"predictors": (("c1", "dose"), ("c1", "dose"))}, "repeated_predictor"),
        ({"missing_value_policy": "guess"}, "invalid_missing_policy"),
    ],
)
def test_invalid_regressions(changes, code):
    assert codes(validate_regression_configuration(regr(**changes))) == [code]
    issues, data = check_regression_input(regr(**changes), ["a"], [1], [[1]])
    assert data is None and codes(issues) == [code]


# ------------------------------------------------------------------ input checks
UNITS = [f"u{i}" for i in range(6)]
X = [1, 2, 3, 4, 5, 6]
Y = [2.0, 1.0, 4.0, 3.0, 6.0, 5.0]


def test_complete_rows_are_used_as_they_are():
    issues, data = check_correlation_input(corr(), UNITS, X, Y)
    assert issues == []
    assert data.unit_ids == tuple(UNITS) and data.values("dose") == tuple(map(float, X))
    assert data.excluded_units == ()


def test_missing_values_are_refused_unless_leaving_out_was_chosen():
    y = [None, *Y[1:]]
    issues, data = check_correlation_input(corr(), UNITS, X, y)
    assert data is None and codes(issues) == ["incomplete_units"]
    assert "u0" in issues[0].message
    issues, data = check_correlation_input(corr(missing_value_policy=EXCLUDE), UNITS, X, y)
    assert codes(issues) == ["incomplete_units_excluded"]
    assert data.excluded_units == ("u0",) and data.unit_ids == tuple(UNITS[1:])
    assert data.values("dose") == (2.0, 3.0, 4.0, 5.0, 6.0)


@pytest.mark.parametrize(
    ("units", "x", "y", "code"),
    [
        ([None, *UNITS[1:]], X, Y, "missing_unit_id"),
        (["u1", *UNITS[1:]], X, Y, "duplicate_unit_rows"),
        (UNITS, ["a", *X[1:]], Y, "invalid_value"),
        (UNITS, [float("inf"), *X[1:]], Y, "invalid_value"),
        (UNITS[:3], X[:3], Y[:3], "insufficient_observations"),
        (UNITS, [7] * 6, Y, "constant_variable"),
    ],
)
def test_rows_that_cannot_be_analysed(units, x, y, code):
    issues, data = check_correlation_input(corr(), units, x, y)
    assert data is None and codes(issues) == [code]


def test_a_unit_left_out_can_make_the_rest_too_few():
    config = corr(missing_value_policy=EXCLUDE)
    issues, data = check_correlation_input(config, UNITS[:4], X[:4], [None, *Y[1:4]])
    assert data is None
    assert codes(issues) == ["incomplete_units_excluded", "insufficient_observations"]


def test_regression_needs_a_residual_degree_of_freedom():
    z = [3, 1, 4, 1, 5, 9]
    assert check_regression_input(regr(), UNITS[:4], Y[:4], [X[:4], z[:4]])[1] is not None
    issues, data = check_regression_input(regr(), UNITS[:3], Y[:3], [X[:3], z[:3]])
    assert data is None and codes(issues) == ["insufficient_observations"]
    assert "at least 4" in issues[0].message


# ----------------------------------------------------------------------- helpers
def test_ranks_and_r():
    assert mid_ranks([3, 1, 3, 2]) == [3.5, 1.0, 3.5, 2.0]
    assert pearson_r([1, 2, 3], [2, 4, 6]) == pytest.approx(1.0)
    assert pearson_r([1, 2, 3, 4], [1, -1, -1, 1]) == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("n", "tied", "expected"),
    [
        (9, False, "exact_permutation"), (9, True, "exact_permutation"),
        (10, False, "edgeworth_as89"), (10, True, "t_approximation"),
        (1289, False, "edgeworth_as89"), (1290, False, "t_approximation"),
    ],
)  # fmt: skip
def test_how_the_spearman_p_value_is_computed(n, tied, expected):
    assert spearman_p_method(n, tied) == expected


# ---------------------------------------------------------------- records and text
def run_of(config, result):
    execution = ExecutionRecord(
        "x", ExecutionStatus.COMPLETED, None, None, "R", "4.5.2", {}, 0, "t", "t", 0.1
    )
    return AnalysisRun(
        "a", "name", 1, config, "t", ReviewStatus.NOT_REVIEWED, None, execution, result, "res"
    )


def correlation_run(config, n=8, excluded=()):
    result = correlation_response_from_json(correlation_response(config, n)).to_result()
    return run_of(config, dataclasses.replace(result, excluded_units=excluded))


def regression_run(config, n=12, excluded=()):
    units = [f"u{i}" for i in range(n)]
    result = regression_response_from_json(regression_response(config, units)).to_result()
    return run_of(config, dataclasses.replace(result, excluded_units=excluded))


@pytest.mark.parametrize(
    "run", [correlation_run(corr()), correlation_run(corr(method=SPEARMAN)), regression_run(regr())]
)
def test_results_survive_storage(run):
    stored = json.loads(json.dumps(run.result.to_dict()))
    assert result_from_dict(stored) == run.result
    assert run.result.experimental_units == run.result.n_units
    assert family_tables(run) and family_tables(dataclasses.replace(run, result=None)) is None


def test_pearson_text():
    text = correlation_manuscript_text(
        correlation_run(corr(), excluded=("p1", "p2")), unit_type="plot", app_version="9"
    )
    assert "linear association" in text.methods and "bivariate normal" in text.methods
    assert "2 plot(s) without a value of every variable were left out" in text.methods
    assert "(p1, p2)" in text.methods
    assert "r = 0.6 (95% CI 0.1 to 0.9)" in text.results and "n = 8" in text.results
    assert "not that one causes the other" in text.results
    assert "significant" not in text.methods + text.results
    assert text.caution is not None
    assert not any("groups" in item for item in text.author_items)


def test_spearman_text_says_how_p_was_computed():
    exact = correlation_manuscript_text(
        correlation_run(corr(method=SPEARMAN)), unit_type="plot", app_version="9"
    )
    assert "all 40,320 orderings" in exact.methods and "monotonic" in exact.methods
    assert "CI" not in exact.results
    run = correlation_run(corr(method=SPEARMAN), n=20)
    series = correlation_manuscript_text(run, unit_type="plot", app_version="9")
    assert "Edgeworth" in series.methods and "p < 0.001" in series.results
    cells = dict(zip(*[family_tables(run)[0].headers, family_tables(run)[0].rows[0]], strict=True))
    assert cells["p"][0] == "< 0.001" and "not accurate" in cells["p"][1]


def test_regression_text():
    text = regression_manuscript_text(regression_run(regr()), unit_type="plot", app_version="9")
    assert "yield was regressed on dose and depth" in text.methods
    assert "not adjusted for the number of coefficients" in text.methods
    assert "dose 2 (95% CI 1 to 3), t(9) = 4, p = 0.01" in text.results
    assert "with the others held fixed" in text.results
    one = regr(predictors=(("c1", "dose"),))
    single = regression_manuscript_text(regression_run(one), unit_type="plot", app_version="9")
    assert "entered together" not in single.methods
    assert "VIF" not in family_tables(regression_run(one))[0].headers
    assert "VIF" in family_tables(regression_run(regr()))[0].headers


def test_left_out_units_are_listed_in_full():
    units = tuple(f"p{i}" for i in range(14))
    run = regression_run(regr(), excluded=units)
    table = next(t for t in family_tables(run) if t.key == "excluded")
    assert len(table.rows) == 14
    text = regression_manuscript_text(run, unit_type="plot", app_version="9")
    assert "p9 and 4 more" in text.methods


def test_text_needs_a_matching_result():
    with pytest.raises(ValueError, match="completed correlation"):
        correlation_manuscript_text(regression_run(regr()), unit_type="u", app_version="9")
    with pytest.raises(ValueError, match="completed linear regression"):
        regression_manuscript_text(correlation_run(corr()), unit_type="u", app_version="9")


# ------------------------------------------------------------------------ schemas
@pytest.mark.parametrize("missing", ["model", "test", "estimate", "n_units", "diagnostics"])
def test_incomplete_correlation_responses_are_rejected(missing):
    response = correlation_response(corr(), 8)
    del response[missing]
    with pytest.raises(ValueError, match="missing parts"):
        correlation_response_from_json(response)


@pytest.mark.parametrize("missing", ["model", "fit", "coefficients", "influence", "n_units"])
def test_incomplete_regression_responses_are_rejected(missing):
    response = regression_response(regr(), [f"u{i}" for i in range(9)])
    del response[missing]
    with pytest.raises(ValueError, match=r"missing parts|influence measures"):
        regression_response_from_json(response)


def test_a_different_exact_limit_in_r_is_rejected():
    response = correlation_response(corr(), 8)
    response["model"]["spearman_exact_max_n"] = 8
    with pytest.raises(ValueError, match="different limit"):
        correlation_response_from_json(response)
