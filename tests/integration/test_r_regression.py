"""Real R: linear regression with an intercept (M5 slice 4, ADR-023).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References, written independently of the R script (which uses ``stats::lm``):

* coefficients: NumPy ``lstsq`` (SVD) on centred, scaled predictors, converted back;
* standard errors, t, p, intervals, F, R squared: textbook formulas from the same fit with
  SciPy's t and F distributions;
* leverage: the diagonal of the hat matrix from a thin QR of the design matrix;
* externally studentized residuals and Cook's distance: **by refitting without each unit**,
  not from the closed formulas;
* variance inflation: the diagonal of the inverse correlation matrix of the predictors;
* Shapiro-Wilk of the residuals: SciPy.

Tolerances, fixed before any comparison: coefficients and everything derived from them
relative 1e-8 (the intercept relative to the size of its terms); deleted-unit quantities
relative 1e-7; units named exact; Shapiro-Wilk W 1e-6 and p 1e-4 relative.
"""

from __future__ import annotations

import dataclasses
import json
import random
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import ExecutionStatus, FailureKind
from pyr_stateplot.domain.linear_regression import (
    RegressionConfiguration,
    check_regression_consistency,
)
from pyr_stateplot.domain.measured_variables import VariablesInput
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
REL = 1e-8


def _simulate(seed, n, slopes, *, offsets=None, scales=None, shared=0.0, noise=1.0):
    rng = random.Random(seed)
    p = len(slopes)
    offsets, scales = offsets or [0.0] * p, scales or [1.0] * p
    rows, y = [], []
    for _ in range(n):
        common = rng.gauss(0, 1)
        z = [shared * common + (1 - shared) * rng.gauss(0, 1) for _ in range(p)]
        rows.append([round(o + s * v, 8) for o, s, v in zip(offsets, scales, z, strict=True)])
        y.append(
            round(3 + sum(b * v for b, v in zip(slopes, z, strict=True)) + rng.gauss(0, noise), 8)
        )
    return np.array(rows), np.array(y)


DATA = {
    "simple": _simulate(1, 20, [1.5]),
    "fewest_units": _simulate(2, 5, [1.0, -1.0, 0.5]),  # one residual df
    "three_predictors": _simulate(3, 40, [1.0, 0.0, -2.0]),
    "related_predictors": _simulate(4, 60, [1.0, 1.0], shared=0.9),
    "mixed_scales": _simulate(
        5, 50, [1.0, 2.0, 0.5], offsets=[2000.0, 0.0, -5.0], scales=[5.0, 1e-4, 1e4]
    ),
    "no_association": _simulate(6, 30, [0.0, 0.0]),
    "close_fit": _simulate(7, 25, [4.0, -3.0], noise=1e-4),
}


def _config(p, alpha=0.05):
    names = [("c1", "water (kg/m³)"), ("c2", "x1"), ("c3", "response"), ("c4", "b d")][:p]
    return RegressionConfiguration("e", "d", "m", "cu", "cy", "strength", tuple(names), alpha)


def _run(tmp_path, x, y, *, alpha=0.05, excluded=()):
    config = _config(x.shape[1], alpha)
    columns = [(config.response_name, tuple(float(v) for v in y))]
    columns += [
        (name, tuple(float(v) for v in x[:, j])) for j, name in enumerate(config.predictor_names)
    ]
    units = tuple(f"u{i}" for i in range(len(y)))
    data = VariablesInput(units, tuple(columns), tuple(excluded))
    engine = REngine(Path(REAL_RSCRIPT))
    outcome = engine.run_linear_regression(
        config, data, tmp_path, request_id="r", analysis_id="a/1"
    )
    return config, data, outcome


def _completed(tmp_path, x, y, **kw):
    config, data, outcome = _run(tmp_path, x, y, **kw)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    return config, data, outcome.result


def _fit(x, y):
    """Coefficients (intercept first), residual sum of squares and (X'X)^-1 diagonal."""
    n, p = x.shape
    mean, sd = x.mean(axis=0), x.std(axis=0)
    z = (x - mean) / sd
    g = np.linalg.lstsq(z, y - y.mean(), rcond=None)[0]
    slopes = g / sd
    residual = (y - y.mean()) - z @ g
    inverse = np.linalg.inv(z.T @ z) / np.outer(sd, sd)
    diagonal = [1 / n + mean @ inverse @ mean, *np.diag(inverse)]
    return np.array([y.mean() - mean @ slopes, *slopes]), residual, np.array(diagonal)


@pytest.mark.parametrize("name", DATA)
@pytest.mark.parametrize("alpha", [0.05, 0.1])
def test_coefficients_and_fit(tmp_path, name, alpha):
    x, y = DATA[name]
    n, p = x.shape
    df = n - p - 1
    _, _, result = _completed(tmp_path, x, y, alpha=alpha)
    b, residual, diagonal = _fit(x, y)
    rss, tss = residual @ residual, ((y - y.mean()) ** 2).sum()
    se = np.sqrt(rss / df * diagonal)
    size = max(abs(y).max(), *(abs(b[1:]) * abs(x).max(axis=0)))
    margin = stats.t.ppf(1 - alpha / 2, df) * se
    for i, c in enumerate(result.coefficients):
        absolute = 1e-9 * size if i == 0 else 0.0
        assert c.estimate == pytest.approx(b[i], rel=REL, abs=absolute)
        assert c.standard_error == pytest.approx(se[i], rel=REL)
        assert c.t == pytest.approx(b[i] / se[i], rel=1e-7, abs=1e-9)
        assert c.p_value == pytest.approx(2 * stats.t.sf(abs(b[i] / se[i]), df), rel=1e-6)
        assert c.ci_lower == pytest.approx(b[i] - margin[i], rel=1e-7, abs=1e-9 * size)
        assert c.ci_upper == pytest.approx(b[i] + margin[i], rel=1e-7, abs=1e-9 * size)
        assert c.df == df
    r2 = 1 - rss / tss
    f = ((tss - rss) / p) / (rss / df)
    fit = result.fit
    assert fit.r_squared == pytest.approx(r2, rel=REL)
    assert fit.adjusted_r_squared == pytest.approx(1 - (1 - r2) * (n - 1) / df, rel=REL, abs=1e-9)
    assert fit.residual_standard_error == pytest.approx(np.sqrt(rss / df), rel=REL)
    assert fit.f_statistic == pytest.approx(f, rel=1e-7)
    assert (fit.df_model, fit.df_residual) == (p, df)
    assert fit.p_value == pytest.approx(stats.f.sf(f, p, df), rel=1e-6)


def _line_reference(x, y, at, alpha):
    """Fitted mean and interval at ``at``, by moving the origin there: the intercept of the
    shifted fit and its standard error."""
    out = []
    for point in at:
        b, residual, diagonal = _fit(x - point, y)
        df = len(y) - 2
        margin = stats.t.ppf(1 - alpha / 2, df) * np.sqrt(residual @ residual / df * diagonal[0])
        out.append((b[0], b[0] - margin, b[0] + margin))
    return np.array(out)


@pytest.mark.parametrize(("offset", "alpha"), [(0.0, 0.05), (50.0, 0.1)])
def test_fitted_line_and_band(tmp_path, offset, alpha):
    """ADR-025: the stored line covers the observed range and equals refits moved to each point."""
    x, y = DATA["simple"]
    x = x + offset
    _, _, result = _completed(tmp_path, x, y, alpha=alpha)
    line = result.fitted_line
    assert (line.x[0], line.x[-1]) == (x.min(), x.max()) and line.conf_level == 1 - alpha
    assert len(line.x) == (101 if x.min() <= 0 else 200)
    expected = _line_reference(x, y, line.x, alpha)
    found = np.column_stack([line.estimate, line.ci_lower, line.ci_upper])
    assert found == pytest.approx(expected, rel=REL, abs=1e-9 * abs(y).max())


def test_several_predictors_have_no_fitted_line(tmp_path):
    _, _, result = _completed(tmp_path, *DATA["three_predictors"])
    assert result.fitted_line is None


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda v: None, "belongs to a model with one predictor"),
        (lambda v: dataclasses.replace(v, predictor="other"), "another predictor"),
        (lambda v: dataclasses.replace(v, conf_level=0.9), "confidence level"),
        (lambda v: dataclasses.replace(v, estimate=v.estimate[1:]), "incomplete"),
        (lambda v: dataclasses.replace(v, x=(v.x[1], v.x[0], *v.x[2:])), "ascending"),
        (lambda v: dataclasses.replace(v, x=(v.x[0] - 1, *v.x[1:])), "observed range"),
        (lambda v: dataclasses.replace(v, ci_upper=(np.inf, *v.ci_upper[1:])), "non-finite"),
        (
            lambda v: dataclasses.replace(v, estimate=tuple(e + 1e-3 for e in v.estimate)),
            "follow from the coefficients",
        ),
        (
            lambda v: dataclasses.replace(
                v,
                ci_lower=tuple(
                    e - 1.01 * (e - a) for e, a in zip(v.estimate, v.ci_lower, strict=True)
                ),
            ),
            "follow from the fit",
        ),
    ],
)  # fmt: skip
def test_a_wrong_fitted_line_is_never_accepted(simple_fit, change, problem):
    config, data, result = simple_fit
    wrong = dataclasses.replace(result, fitted_line=change(result.fitted_line))
    [found] = check_regression_consistency(config, data, wrong)
    assert problem in found


@pytest.fixture(scope="module")
def simple_fit(tmp_path_factory):
    return _completed(tmp_path_factory.mktemp("simple"), *DATA["simple"])


@pytest.mark.parametrize("name", [n for n in DATA if n != "fewest_units"])
def test_influence_by_leaving_out_each_unit(tmp_path, name):
    x, y = DATA[name]
    n, p = x.shape
    _, _, result = _completed(tmp_path, x, y)
    b, residual, _ = _fit(x, y)
    s2 = residual @ residual / (n - p - 1)
    design = np.column_stack([np.ones(n), (x - x.mean(axis=0)) / x.std(axis=0)])
    q = np.linalg.qr(design)[0]
    leverage = (q**2).sum(axis=1)
    studentized, cook = [], []
    for i in range(n):
        keep = np.arange(n) != i
        bi, ri, _ = _fit(x[keep], y[keep])
        s2i = ri @ ri / (n - 1 - p - 1)
        studentized.append(abs(residual[i]) / np.sqrt(s2i * (1 - leverage[i])))
        moved = (b[0] - bi[0]) + x @ (b[1:] - bi[1:])
        cook.append(moved @ moved / ((p + 1) * s2))
    for record, values in zip(result.influence, (studentized, leverage, cook), strict=True):
        i = int(np.argmax(values))
        assert record.unit_id == f"u{i}"
        assert record.value == pytest.approx(values[i], rel=1e-7)
    if p > 1:
        vif = np.diag(np.linalg.inv(np.corrcoef(x, rowvar=False)))
        assert [c.vif for c in result.coefficients[1:]] == pytest.approx(list(vif), rel=REL)
    else:
        assert all(c.vif is None for c in result.coefficients)
    w = stats.shapiro(residual)
    assert result.diagnostics[0].statistic == pytest.approx(w.statistic, rel=1e-6)
    assert result.diagnostics[0].p_value == pytest.approx(w.pvalue, rel=1e-4)


def test_one_residual_df_has_no_studentized_residual(tmp_path):
    x, y = DATA["fewest_units"]
    _, _, result = _completed(tmp_path, x, y)
    assert result.influence[0].value is None and result.influence[0].unit_id is None
    assert "too few residual" in result.influence[0].note
    assert result.influence[1].value is not None


def test_a_unit_the_fit_passes_through(tmp_path):
    """Leverage 1: only one unit has x2 different from 0."""
    rng = random.Random(9)
    x = np.array([[rng.gauss(0, 1), 0.0] for _ in range(12)])
    x[4, 1] = 1.0
    y = np.array([rng.gauss(0, 1) for _ in range(12)])
    _, _, result = _completed(tmp_path, x, y)
    studentized, leverage, cook = result.influence
    assert leverage.unit_id == "u4" and leverage.value == pytest.approx(1.0)
    assert studentized.unit_id != "u4" and cook.unit_id != "u4"
    assert "undefined for 1 unit" in studentized.note


def test_a_residual_that_is_only_rounding_error_is_not_reported(tmp_path):
    """One unit so far out that 1 - leverage is about 1e-13: R still returns a studentized
    residual and a Cook's distance for it, but they are rounding noise."""
    rng = random.Random(10)
    x = np.array([[rng.gauss(0, 1)] for _ in range(12)])
    x[4, 0] = 1.0e7
    y = np.array([rng.gauss(0, 1) for _ in range(12)])
    _, _, result = _completed(tmp_path, x, y)
    studentized, leverage, cook = result.influence
    assert leverage.unit_id == "u4" and 0 < 1 - leverage.value < 1e-12
    for record in (studentized, cook):
        assert record.unit_id != "u4" and "undefined for 1 unit" in record.note


def test_simple_regression_agrees_with_pearson(tmp_path):
    x, y = DATA["simple"]
    _, _, result = _completed(tmp_path, x, y)
    expected = stats.pearsonr(x[:, 0], y)
    assert result.fit.r_squared == pytest.approx(expected.statistic**2, rel=REL)
    assert result.coefficients[1].p_value == pytest.approx(expected.pvalue, rel=1e-7)
    assert result.fit.p_value == pytest.approx(expected.pvalue, rel=1e-7)


def test_dependent_predictors_stop_the_run_and_are_named(tmp_path):
    x, y = DATA["three_predictors"]
    x = x.copy()
    x[:, 2] = 2 * x[:, 0] - x[:, 1] + 1
    _, _, outcome = _run(tmp_path, x, y)
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert outcome.message.startswith("Linearly dependent predictors: response can be")
    assert "none is dropped automatically" in outcome.message


def test_an_exact_fit_stops_the_run(tmp_path):
    x, _ = DATA["three_predictors"]
    _, _, outcome = _run(tmp_path, x, 5 + x @ np.array([1.0, 2.0, 3.0]))
    assert outcome.status is ExecutionStatus.FAILED
    assert "fit the response exactly" in outcome.message


def test_names_and_exact_staging(tmp_path):
    x, y = DATA["three_predictors"]
    config, _, result = _completed(tmp_path, x, y, excluded=("z1",))
    assert [c.term for c in result.coefficients] == ["(Intercept)", *config.predictor_names]
    assert result.excluded_units == ("z1",)
    staged = (tmp_path / "input.csv").read_text(encoding="utf-8").splitlines()
    assert staged[0] == "unit_id,response,x1,x2,x3"
    assert [float.fromhex(v) for v in staged[1].split(",")[1:]] == [y[0], *x[0]]
    request = json.loads((tmp_path / "request.json").read_text(encoding="utf-8"))
    assert request["settings"]["predictors"] == list(config.predictor_names)


def test_altered_results_are_caught(tmp_path):
    x, y = DATA["three_predictors"]
    config, data, good = _completed(tmp_path, x, y)
    assert check_regression_consistency(config, data, good) == []

    def problems(**changes):
        return check_regression_consistency(config, data, dataclasses.replace(good, **changes))

    def coefficient(i, **changes):
        c = list(good.coefficients)
        c[i] = dataclasses.replace(c[i], **changes)
        return problems(coefficients=tuple(c))

    second = good.coefficients[2]
    # a whole coefficient moved consistently is caught only by refitting the residuals
    moved = second.estimate + 1e-4
    assert "not the least-squares fit" in str(
        coefficient(2, estimate=moved, t=moved / second.standard_error)
    )
    assert coefficient(2, t=second.t * 1.001)
    assert coefficient(2, ci_upper=second.estimate - 1)
    assert coefficient(2, vif=None)
    assert coefficient(2, vif=0.5)
    assert coefficient(2, df=3)
    assert coefficient(0, conf_level=0.9)
    assert problems(coefficients=good.coefficients[:1] + good.coefficients[:0:-1])
    fit = good.fit
    for changes in (
        {"r_squared": fit.r_squared * 0.99},
        {"adjusted_r_squared": fit.adjusted_r_squared * 0.99},
        {"f_statistic": fit.f_statistic * 1.01},
        {"residual_standard_error": fit.residual_standard_error * 1.01},
        {"df_residual": 35},
    ):
        assert problems(fit=dataclasses.replace(fit, **changes)), changes
    unknown = dataclasses.replace(good.influence[0], unit_id="nobody")
    assert problems(influence=(unknown, *good.influence[1:]))
    assert problems(n_units=41)
    assert problems(variable_summaries=good.variable_summaries[::-1])
