"""Real R: Pearson and Spearman correlation (M5 slice 4, ADR-023).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References, written independently of the R script:

* Pearson's r, two-sided p and Fisher z interval: SciPy ``stats.pearsonr``; t from r by the
  textbook formula;
* Spearman's rho: SciPy ``stats.spearmanr``;
* exact Spearman p (n <= 9): every ordering listed with ``itertools.permutations`` and rho
  compared in whole-number arithmetic on doubled ranks;
* AS 89 (n >= 10, no ties): the exact null distribution of the sum of squared rank
  differences, counted over subsets (a different algorithm). The series is an approximation,
  so it must agree only to the error recorded in ADR-023: 0.0012 at n = 10, less for larger n;
* t approximation (ties, n >= 10): SciPy ``stats.t``;
* Shapiro-Wilk: SciPy ``stats.shapiro`` (its own translation of AS R94).

Tolerances, fixed before any comparison: r, rho, t, p and interval relative 1e-10; exact p as
a count of orderings exact; Shapiro-Wilk W relative 1e-6 and p relative 1e-4 (single-precision
constants in the published algorithm).
"""

from __future__ import annotations

import dataclasses
import itertools
import json
import math
import random
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import AnalysisMethod, ExecutionStatus, FailureKind
from pyr_stateplot.domain.correlation import (
    CorrelationConfiguration,
    check_correlation_consistency,
)
from pyr_stateplot.domain.measured_variables import VariablesInput
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")
REL = 1e-10
PEARSON, SPEARMAN = AnalysisMethod.PEARSON, AnalysisMethod.SPEARMAN


def _pairs(seed, n, slope, *, digits=6, offset=0.0):
    rng = random.Random(seed)
    x = [round(offset + rng.gauss(0, 1), digits) for _ in range(n)]
    return x, [round(slope * (v - offset) + rng.gauss(0, 1), digits) for v in x]


DATA = {
    "n4": _pairs(1, 4, 1.0),
    "n9": _pairs(2, 9, 0.8),
    "n9_ties": _pairs(3, 9, 0.8, digits=0),
    "n7_ties": _pairs(13, 7, -1.5, digits=0),
    "n10": _pairs(4, 10, 0.6),
    "n12_negative": _pairs(5, 12, -0.7),
    "n30_ties": _pairs(6, 30, 0.4, digits=0),
    "n60": _pairs(7, 60, 0.2),
    "large_offset": _pairs(8, 25, 0.5, offset=1.0e6),
}


def _config(method, alpha=0.05):
    return CorrelationConfiguration(
        "e", "d", "m", "cu", "cx", "cy", "dose, mg", "yield “t/ha”", method, alpha
    )


def _run(tmp_path, x, y, method, *, alpha=0.05, excluded=()):
    config = _config(method, alpha)
    units = tuple(f"u{i}" for i in range(len(x)))
    data = VariablesInput(
        units, ((config.x_name, tuple(x)), (config.y_name, tuple(y))), tuple(excluded)
    )
    engine = REngine(Path(REAL_RSCRIPT))
    outcome = engine.run_correlation(config, data, tmp_path, request_id="r", analysis_id="a/1")
    return config, data, outcome


def _completed(tmp_path, x, y, method, **kw):
    config, data, outcome = _run(tmp_path, x, y, method, **kw)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    return config, data, outcome.result


@pytest.mark.parametrize("name", DATA)
@pytest.mark.parametrize("alpha", [0.05, 0.01])
def test_pearson_matches_scipy(tmp_path, name, alpha):
    x, y = DATA[name]
    _, _, result = _completed(tmp_path, x, y, PEARSON, alpha=alpha)
    expected = stats.pearsonr(x, y)
    interval = expected.confidence_interval(1 - alpha)
    n, r = len(x), expected.statistic
    assert result.estimate.value == pytest.approx(r, rel=REL)
    assert result.test.p_value == pytest.approx(expected.pvalue, rel=REL)
    assert result.test.statistic == pytest.approx(r * math.sqrt((n - 2) / (1 - r * r)), rel=REL)
    assert result.test.df == n - 2 and result.test.p_method == "t_distribution"
    assert result.estimate.ci_lower == pytest.approx(interval.low, rel=REL)
    assert result.estimate.ci_upper == pytest.approx(interval.high, rel=REL)
    assert result.r_squared == pytest.approx(r * r, rel=REL)
    for values, summary, diagnostic in zip(
        (x, y), result.variable_summaries, result.diagnostics, strict=True
    ):
        w = stats.shapiro(values)
        assert diagnostic.statistic == pytest.approx(w.statistic, rel=1e-6)
        assert diagnostic.p_value == pytest.approx(w.pvalue, rel=1e-4)
        assert summary.mean == pytest.approx(np.mean(values), rel=REL, abs=1e-12)
        assert summary.sd == pytest.approx(np.std(values, ddof=1), rel=REL)
        assert summary.median == pytest.approx(np.median(values), rel=REL, abs=1e-12)


def _exact_count(x, y):
    """Orderings whose |rho| is at least the observed, in whole numbers."""
    dx = [int(v) for v in 2 * stats.rankdata(x)]
    dy = [int(v) for v in 2 * stats.rankdata(y)]
    centre = len(x) * (len(x) + 1) ** 2
    observed = abs(sum(a * b for a, b in zip(dx, dy, strict=True)) - centre)
    return sum(
        abs(sum(a * b for a, b in zip(dx, p, strict=True)) - centre) >= observed
        for p in itertools.permutations(dy)
    )


@pytest.mark.parametrize("name", ["n4", "n7_ties", "n9", "n9_ties"])
def test_spearman_exact_counts_every_ordering(tmp_path, name):
    x, y = DATA[name]
    _, _, result = _completed(tmp_path, x, y, SPEARMAN)
    assert result.estimate.value == pytest.approx(stats.spearmanr(x, y).statistic, rel=REL)
    test = result.test
    assert test.p_method == "exact_permutation" and test.exact_orderings == math.factorial(len(x))
    assert round(test.p_value * test.exact_orderings) == _exact_count(x, y)
    assert test.p_less_than is None
    tied = "ties" in name
    assert (result.model["cross_check"] is None) is tied
    if not tied:
        assert result.model["cross_check"]["max_abs_difference"] <= 1e-10


def _null_cumulative(n):
    """Number of orderings with sum of squared rank differences <= s, for every s."""
    size = (n**3 - n) // 3 + 1
    current = {0: np.eye(1, size, dtype=np.int64)[0]}
    for i in range(n):
        following: dict[int, np.ndarray] = {}
        for used, counts in current.items():
            for j in range(n):
                if used >> j & 1:
                    continue
                d = (i - j) ** 2
                moved = np.zeros(size, dtype=np.int64)
                moved[d:] = counts[: size - d]
                key = used | 1 << j
                following[key] = following[key] + moved if key in following else moved
        current = following
    total = current[(1 << n) - 1]
    assert total.sum() == math.factorial(n)
    return np.cumsum(total)


@pytest.mark.parametrize("name", ["n10", "n12_negative"])
def test_spearman_series_is_close_to_the_exact_distribution(tmp_path, name):
    x, y = DATA[name]
    _, _, result = _completed(tmp_path, x, y, SPEARMAN)
    n = len(x)
    d = int(sum((a - b) ** 2 for a, b in zip(stats.rankdata(x), stats.rankdata(y), strict=True)))
    lower = min(d, (n**3 - n) // 3 - d)  # the null distribution is symmetric
    exact = min(1.0, 2 * int(_null_cumulative(n)[lower]) / math.factorial(n))
    assert result.test.p_method == "edgeworth_as89"
    assert result.test.p_value == pytest.approx(exact, abs=0.0012)
    assert result.test.statistic == pytest.approx(d, rel=REL)


def test_spearman_with_ties_uses_the_t_approximation(tmp_path):
    x, y = DATA["n30_ties"]
    _, _, result = _completed(tmp_path, x, y, SPEARMAN)
    rho = stats.spearmanr(x, y).statistic
    t = abs(rho) * math.sqrt(28 / (1 - rho * rho))
    assert result.test.p_method == "t_approximation"
    assert result.test.p_value == pytest.approx(2 * stats.t.sf(t, 28), rel=REL)
    assert result.estimate.ci_lower is None and result.r_squared is None


def test_a_p_value_of_zero_from_the_series_is_stored_with_its_limit(tmp_path):
    """AS 89 returns 0 for a strong correlation; the true p-value is not 0."""
    x = [float(i) for i in range(1, 11)]
    y = [2.0, 1.0, *x[2:]]
    _, _, result = _completed(tmp_path, x, y, SPEARMAN)
    assert result.test.p_value == 0.0
    assert result.test.p_less_than == 0.001
    exact = 2 * int(_null_cumulative(10)[2]) / math.factorial(10)
    assert 0 < exact < 0.001  # so "p < 0.001" is true where "p = 0" would be false


@pytest.mark.parametrize("method", [PEARSON, SPEARMAN])
def test_monotone_and_reversed_data(tmp_path, method):
    x = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0]
    _, _, up = _completed(tmp_path, x, [math.sqrt(v) for v in x], method)
    _, _, down = _completed(tmp_path, x, [-math.sqrt(v) for v in x], method)
    assert down.estimate.value == pytest.approx(-up.estimate.value, rel=REL)
    assert down.test.p_value == pytest.approx(up.test.p_value, rel=REL)
    if method is SPEARMAN:
        assert up.estimate.value == pytest.approx(1.0, rel=REL)
        assert round(up.test.p_value * 720) == 2  # only the two monotone orderings


def test_exact_straight_line_stops_pearson(tmp_path):
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    _, _, outcome = _run(tmp_path, x, [3 * v + 1 for v in x], PEARSON)
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "perfectly correlated" in outcome.message


def test_names_units_and_exclusions_are_kept(tmp_path):
    x, y = DATA["n9"]
    config, _, result = _completed(tmp_path, x, y, PEARSON, excluded=("u98", "u99"))
    assert [v.variable for v in result.variable_summaries] == [config.x_name, config.y_name]
    assert result.excluded_units == ("u98", "u99")
    staged = (tmp_path / "input.csv").read_text(encoding="utf-8").splitlines()
    assert staged[0] == "unit_id,x,y" and len(staged) == 10
    assert [float.fromhex(v) for v in staged[1].split(",")[1:]] == [x[0], y[0]]
    request = json.loads((tmp_path / "request.json").read_text(encoding="utf-8"))
    assert request["settings"]["x_name"] == "dose, mg"


def test_altered_results_are_caught(tmp_path):
    x, y = DATA["n9"]
    config, data, good = _completed(tmp_path, x, y, PEARSON)
    assert check_correlation_consistency(config, data, good) == []

    def problems(**changes):
        return check_correlation_consistency(config, data, dataclasses.replace(good, **changes))

    estimate, test = good.estimate, good.test
    assert problems(estimate=dataclasses.replace(estimate, value=estimate.value + 1e-6))
    assert problems(estimate=dataclasses.replace(estimate, ci_upper=estimate.value - 0.01))
    assert problems(estimate=dataclasses.replace(estimate, conf_level=0.9))
    assert problems(test=dataclasses.replace(test, df=8))
    assert problems(test=dataclasses.replace(test, statistic=test.statistic * 1.001))
    assert problems(test=dataclasses.replace(test, p_less_than=0.001))
    assert problems(r_squared=0.5)
    assert problems(n_units=10)
    assert problems(excluded_units=("u0",))
    assert problems(variable_summaries=good.variable_summaries[::-1])

    config, data, rank = _completed(tmp_path, x, y, SPEARMAN)

    def rank_problems(**changes):
        changed = dataclasses.replace(rank, test=dataclasses.replace(rank.test, **changes))
        return check_correlation_consistency(config, data, changed)

    assert rank_problems() == []
    assert rank_problems(p_value=rank.test.p_value + 1e-7)  # not a whole number of orderings
    assert rank_problems(p_value=0.0)
    assert rank_problems(exact_orderings=100)
    assert rank_problems(p_method="t_approximation")
    assert rank_problems(statistic=rank.test.statistic + 1)
