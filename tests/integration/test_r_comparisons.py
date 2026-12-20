"""Real R: the two-group comparisons against independent references (M5, ADR-020).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References, chosen to be independent of the R script:

* SciPy 1.18 (dev dependency): ``ttest_ind`` (equal_var True/False) and ``ttest_rel`` with
  their confidence intervals, ``mannwhitneyu`` and ``wilcoxon`` (statistic and p-value),
  ``shapiro``, and ``nct`` for the noncentral t distribution.
* The exact null distributions of the Mann-Whitney U and the signed-rank statistic, counted
  here by recursion, give the exact Hodges-Lehmann intervals: the order statistics of the
  pairwise differences (two samples) or the Walsh averages (paired) at the distribution's
  alpha/2 quantile, as described in R's ``?wilcox.test``. The point estimates are the medians
  of the same sets.
* Effect sizes from their standard definitions: Cohen's d_s with the pooled SD, Hedges' g_s
  with the exact correction J(df), d_z, and the rank-biserial correlations (no reviewed
  source is cited for them yet; ADR-020 records the gap). The d intervals invert the
  noncentral t (SciPy ``nct`` and ``brentq``).

Tolerances, fixed before any comparison:

* Counts and Student/paired degrees of freedom: exact.
* Means, SDs, medians, mean differences, t, d, g and their t intervals: relative 1e-10.
* Welch degrees of freedom and every p-value from a t distribution: relative 1e-9.
* Rank statistics (W, V): exact (they are sums of ranks, halves at most).
* Rank-test p-values: exact distribution relative 1e-9; normal approximation relative 1e-9.
* Exact Hodges-Lehmann estimates and interval bounds: exact (they are elements or medians of
  the same finite set of differences, computed from the same doubles).
* Noncentral-t intervals for d: absolute 1e-7 (two root-finders, each to about 1e-12 in the
  noncentrality parameter, then scaled).
* Shapiro-Wilk: W absolute 1e-6, p absolute 1e-4 (as for the ANOVA diagnostics).

Not independently checked: the Hodges-Lehmann estimate and interval when R uses the normal
approximation (ties, zeros or at least 50 units). R then finds them by root-finding on the
normal-approximation statistic; they are checked here only for order (lower <= estimate <=
upper) and for lying within the range of the differences. ADR-020 records this.
"""

from __future__ import annotations

import json
import math
import random
import statistics
import subprocess
from functools import cache
from importlib import resources
from pathlib import Path

import pytest
from scipy import optimize, stats

from pyr_stateplot.domain.analysis import AnalysisMethod, AnovaInput, ExecutionStatus, FailureKind
from pyr_stateplot.domain.comparisons import ComparisonConfiguration, PairedInput
from pyr_stateplot.infrastructure.statistics.r_engine import (
    SCRIPT_PACKAGE,
    TWO_GROUP_SCRIPT,
    REngine,
)
from tests.fixtures.analysis import REAL_RSCRIPT

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")

REL = 1e-10
REL_P = 1e-9
NCT_ABS = 1e-7
LEVELS = ("Control", "Treated")


def close(a: float, b: float, rel: float = REL) -> bool:
    return math.isclose(a, b, rel_tol=rel, abs_tol=rel * 1e-3)


# --------------------------------------------------------------------- fixtures
def _sample(seed: int, n: int, mean: float, sd: float, digits: int = 6) -> list[float]:
    rng = random.Random(seed)
    return [round(rng.gauss(mean, sd), digits) for _ in range(n)]


TWO_SAMPLE = {
    # unequal sizes and spreads, no ties: exact rank test
    "no_ties": (_sample(1, 8, 10.0, 1.0), _sample(2, 13, 11.2, 2.5)),
    # integers: ties, so the rank test uses the normal approximation
    "ties": (_sample(3, 11, 20.0, 3.0, 0), _sample(4, 9, 23.0, 3.0, 0)),
    # 50 or more units per group: normal approximation without ties
    "large": (_sample(5, 60, 0.0, 1.0), _sample(6, 55, 0.4, 1.3)),
}


def _pairs(seed: int, n: int, integers: bool = False) -> tuple[list[float], list[float]]:
    first = _sample(seed, n, 5.0, 2.0 if integers else 1.0, 0 if integers else 6)
    rng = random.Random(seed + 100)
    if integers:  # differences with zeros and ties
        return first, [v + rng.choice([-1.0, 0.0, 0.0, 1.0, 2.0]) for v in first]
    return first, [round(v + rng.gauss(0.6, 1.0), 6) for v in first]


PAIRS = {
    "no_ties": _pairs(7, 12),
    "zeros_and_ties": _pairs(8, 15, integers=True),
    "large": _pairs(9, 60),
}


def two_sample_input(a: list[float], b: list[float]) -> AnovaInput:
    units = tuple(f"U{i}" for i in range(len(a) + len(b)))
    groups = (LEVELS[0],) * len(a) + (LEVELS[1],) * len(b)
    return AnovaInput(units, groups, tuple(a + b))


def paired_input(first: list[float], second: list[float]) -> PairedInput:
    ids = tuple(f"S{i}" for i in range(len(first)))
    return PairedInput(ids, ids, ids, tuple(first), tuple(second))


def configuration(method: AnalysisMethod, alpha: float = 0.05) -> ComparisonConfiguration:
    paired = method in (AnalysisMethod.PAIRED_T, AnalysisMethod.WILCOXON_SIGNED_RANK)
    return ComparisonConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_name="treatment",
        group_column_id="cg",
        outcome_column_id="co",
        levels=LEVELS,
        method=method,
        alpha=alpha,
        pairing="same_unit" if paired else None,
    )


def run(tmp_path, method, data, alpha=0.05):
    work = tmp_path / f"{method}-{len(list(tmp_path.iterdir()))}"
    work.mkdir()
    outcome = REngine(Path(REAL_RSCRIPT)).run_comparison(
        configuration(method, alpha), data, work, request_id="r", analysis_id="a"
    )
    return outcome


def completed(outcome):
    assert outcome.status in (ExecutionStatus.COMPLETED, ExecutionStatus.COMPLETED_WITH_WARNINGS), (
        outcome.message
    )
    return outcome.result


# ------------------------------------------------------- exact null distributions
@cache
def _mw_counts(m: int, n: int) -> tuple[int, ...]:
    """Number of orderings giving each U (counts the x values above each y)."""
    if m == 0 or n == 0:
        return (1,)
    with_x_last = _mw_counts(m - 1, n)  # largest value is an x: it beats all n y values
    with_y_last = _mw_counts(m, n - 1)
    size = m * n + 1
    counts = [0] * size
    for u, c in enumerate(with_x_last):
        counts[u + n] += c
    for u, c in enumerate(with_y_last):
        counts[u] += c
    return tuple(counts)


@cache
def _signrank_counts(n: int) -> tuple[int, ...]:
    counts = [1] + [0] * (n * (n + 1) // 2)
    for k in range(1, n + 1):
        for total in range(len(counts) - 1, k - 1, -1):
            counts[total] += counts[total - k]
    return tuple(counts)


def _lower_quantile(counts: tuple[int, ...], p: float) -> int:
    total = sum(counts)
    running = 0
    for q, c in enumerate(counts):
        running += c
        if running / total >= p - 10 * 2.220446049250313e-16:
            return q
    raise AssertionError("quantile not found")


def exact_shift_interval(a, b, alpha):
    diffs = sorted(x - y for x in b for y in a)
    qu = _lower_quantile(_mw_counts(len(b), len(a)), alpha / 2) or 1
    ql = len(a) * len(b) - qu
    return statistics.median(diffs), diffs[qu - 1], diffs[ql]


def exact_pseudomedian_interval(d, alpha):
    n = len(d)
    walsh = sorted((d[i] + d[j]) / 2 for i in range(n) for j in range(i, n))
    qu = _lower_quantile(_signrank_counts(n), alpha / 2) or 1
    ql = n * (n + 1) // 2 - qu
    return statistics.median(walsh), walsh[qu - 1], walsh[ql]


def ncp_bounds(t: float, df: float, conf: float) -> tuple[float, float]:
    tail = (1 - conf) / 2

    def root(prob):
        f = lambda ncp: stats.nct.cdf(t, df, ncp) - prob  # noqa: E731
        return optimize.brentq(f, t - 50, t + 50, xtol=1e-13, rtol=1e-13)

    return root(1 - tail), root(tail)


def summary_checks(result, groups):
    for summary, values in zip(result.group_summaries, groups, strict=True):
        n = len(values)
        mean, sd = statistics.fmean(values), statistics.stdev(values)
        half = stats.t.ppf(0.975, n - 1) * sd / math.sqrt(n)
        assert summary.n == n
        assert close(summary.mean, mean) and close(summary.sd, sd)
        assert close(summary.median, statistics.median(values))
        assert close(summary.ci_lower, mean - half) and close(summary.ci_upper, mean + half)


# ------------------------------------------------------------------ two samples
@pytest.mark.parametrize("name", sorted(TWO_SAMPLE))
@pytest.mark.parametrize("equal_var", [False, True])
def test_t_tests_match_scipy_and_the_effect_size_definitions(tmp_path, name, equal_var):
    a, b = TWO_SAMPLE[name]
    method = AnalysisMethod.STUDENT_T if equal_var else AnalysisMethod.WELCH_T
    result = completed(run(tmp_path, method, two_sample_input(a, b)))
    ref = stats.ttest_ind(b, a, equal_var=equal_var)
    ci = ref.confidence_interval(0.95)
    assert result.test.statistic_name == "t" and close(result.test.statistic, ref.statistic)
    assert close(result.test.p_value, ref.pvalue, REL_P)
    if equal_var:
        assert result.test.df == len(a) + len(b) - 2
    else:
        assert close(result.test.df, ref.df, REL_P)
    est = result.estimate
    assert est.name == "mean_difference"
    assert close(est.value, statistics.fmean(b) - statistics.fmean(a))
    assert close(est.ci_lower, ci.low) and close(est.ci_upper, ci.high)
    summary_checks(result, (a, b))

    na, nb = len(a), len(b)
    pooled = math.sqrt(
        ((na - 1) * statistics.variance(a) + (nb - 1) * statistics.variance(b)) / (na + nb - 2)
    )
    d = (statistics.fmean(b) - statistics.fmean(a)) / pooled
    effect = result.effect("cohens_d")
    assert close(effect.value, d)
    if equal_var:
        df = na + nb - 2
        j = math.exp(math.lgamma(df / 2) - math.log(math.sqrt(df / 2)) - math.lgamma((df - 1) / 2))
        assert close(result.effect("hedges_g").value, d * j)
        assert result.effect("hedges_g").ci_lower is None
        lo, hi = ncp_bounds(ref.statistic, df, 0.95)
        scale = math.sqrt(1 / na + 1 / nb)
        assert abs(effect.ci_lower - lo * scale) < NCT_ABS
        assert abs(effect.ci_upper - hi * scale) < NCT_ABS
    else:
        assert effect.ci_lower is None and result.effect("hedges_g") is None

    residuals = [v - statistics.fmean(a) for v in a] + [v - statistics.fmean(b) for v in b]
    sw = stats.shapiro(residuals)
    diag = {d.diagnostic_id: d for d in result.diagnostics}
    assert abs(diag["shapiro_wilk_residuals"].statistic - sw.statistic) < 1e-6
    assert abs(diag["shapiro_wilk_residuals"].p_value - sw.pvalue) < 1e-4
    sds = (statistics.stdev(a), statistics.stdev(b))
    assert close(diag["group_sd_ratio"].statistic, max(sds) / min(sds))


@pytest.mark.parametrize("name", sorted(TWO_SAMPLE))
def test_mann_whitney_matches_scipy_and_the_exact_distribution(tmp_path, name):
    a, b = TWO_SAMPLE[name]
    result = completed(run(tmp_path, AnalysisMethod.MANN_WHITNEY, two_sample_input(a, b)))
    ties = len(set(a + b)) < len(a + b)
    exact = not ties and len(a) < 50 and len(b) < 50
    ref = stats.mannwhitneyu(
        b,
        a,
        alternative="two-sided",
        use_continuity=True,
        method="exact" if exact else "asymptotic",
    )
    u = sum((x > y) + 0.5 * (x == y) for x in b for y in a)
    assert result.test.statistic_name == "W" and result.test.statistic == u == ref.statistic
    assert close(result.test.p_value, ref.pvalue, REL_P)
    assert result.test.p_value_method == (
        "exact" if exact else "normal approximation with continuity correction"
    )
    assert close(result.effect("rank_biserial").value, 2 * u / (len(a) * len(b)) - 1)
    est = result.estimate
    assert est.name == "location_shift"
    if exact:
        assert (est.value, est.ci_lower, est.ci_upper) == exact_shift_interval(a, b, 0.05)
        assert result.warnings == ()
    else:
        diffs = [x - y for x in b for y in a]
        assert min(diffs) <= est.ci_lower <= est.value <= est.ci_upper <= max(diffs)
        if ties:  # R's own warnings are kept with the result
            assert any("ties" in w for w in result.warnings)
    tied = {d.diagnostic_id: d for d in result.diagnostics}["tied_values"].statistic
    counts = {v: (a + b).count(v) for v in set(a + b)}
    assert tied == sum(c for c in counts.values() if c > 1)
    summary_checks(result, (a, b))


# ----------------------------------------------------------------------- paired
@pytest.mark.parametrize("name", sorted(PAIRS))
def test_paired_t_matches_scipy_and_d_z(tmp_path, name):
    first, second = PAIRS[name]
    result = completed(run(tmp_path, AnalysisMethod.PAIRED_T, paired_input(first, second)))
    ref = stats.ttest_rel(second, first)
    ci = ref.confidence_interval(0.95)
    d = [y - x for x, y in zip(first, second, strict=True)]
    n = len(d)
    assert (result.n_total, result.experimental_units, result.pairs) == (2 * n, n, n)
    assert result.test.df == n - 1 and close(result.test.statistic, ref.statistic)
    assert close(result.test.p_value, ref.pvalue, REL_P)
    assert close(result.estimate.value, statistics.fmean(d))
    assert close(result.estimate.ci_lower, ci.low) and close(result.estimate.ci_upper, ci.high)
    dz = statistics.fmean(d) / statistics.stdev(d)
    effect = result.effect("cohens_dz")
    lo, hi = ncp_bounds(ref.statistic, n - 1, 0.95)
    assert close(effect.value, dz)
    assert abs(effect.ci_lower - lo / math.sqrt(n)) < NCT_ABS
    assert abs(effect.ci_upper - hi / math.sqrt(n)) < NCT_ABS
    diff = result.difference_summary
    assert (
        diff.n == n
        and close(diff.mean, statistics.fmean(d))
        and close(diff.sd, statistics.stdev(d))
    )
    assert close(diff.median, statistics.median(d)) and diff.zero_differences == d.count(0.0)
    sw = stats.shapiro(d)
    diag = {x.diagnostic_id: x for x in result.diagnostics}["shapiro_wilk_differences"]
    assert abs(diag.statistic - sw.statistic) < 1e-6 and abs(diag.p_value - sw.pvalue) < 1e-4
    summary_checks(result, (first, second))


@pytest.mark.parametrize("name", sorted(PAIRS))
def test_wilcoxon_signed_rank_matches_scipy_and_the_exact_distribution(tmp_path, name):
    first, second = PAIRS[name]
    result = completed(
        run(tmp_path, AnalysisMethod.WILCOXON_SIGNED_RANK, paired_input(first, second))
    )
    d = [y - x for x, y in zip(first, second, strict=True)]
    nonzero = [v for v in d if v != 0]
    ranks = stats.rankdata([abs(v) for v in nonzero])
    plus = sum(r for r, v in zip(ranks, nonzero, strict=True) if v > 0)
    minus = sum(r for r, v in zip(ranks, nonzero, strict=True) if v < 0)
    ties = len(set(abs(v) for v in nonzero)) < len(nonzero)
    zeros = len(d) - len(nonzero)
    exact = len(nonzero) < 50 and not ties and zeros == 0
    ref = stats.wilcoxon(
        second,
        first,
        zero_method="wilcox",
        correction=True,
        method="exact" if exact else "asymptotic",
    )
    assert result.test.statistic_name == "V" and result.test.statistic == plus
    assert ref.statistic == min(plus, minus)  # SciPy reports the smaller sum
    assert close(result.test.p_value, ref.pvalue, REL_P)
    assert close(result.effect("rank_biserial").value, (plus - minus) / (plus + minus))
    assert result.difference_summary.zero_differences == zeros
    diag = {x.diagnostic_id: x for x in result.diagnostics}
    assert diag["zero_differences"].statistic == zeros
    est = result.estimate
    assert est.name == "pseudomedian"
    if exact:
        assert (est.value, est.ci_lower, est.ci_upper) == exact_pseudomedian_interval(d, 0.05)
    else:
        assert min(d) <= est.ci_lower <= est.value <= est.ci_upper <= max(d)
        assert bool(result.warnings) == (ties or zeros > 0)  # R's own warnings are kept


def test_alpha_sets_every_interval(tmp_path):
    a, b = TWO_SAMPLE["no_ties"]
    result = completed(run(tmp_path, AnalysisMethod.STUDENT_T, two_sample_input(a, b), 0.1))
    ci = stats.ttest_ind(b, a).confidence_interval(0.9)
    assert result.estimate.conf_level == pytest.approx(0.9)
    assert close(result.estimate.ci_lower, ci.low) and close(result.estimate.ci_upper, ci.high)
    assert all(e.conf_level == pytest.approx(0.9) for e in result.effect_sizes)
    shift = completed(run(tmp_path, AnalysisMethod.MANN_WHITNEY, two_sample_input(a, b), 0.1))
    assert (shift.estimate.value, shift.estimate.ci_lower, shift.estimate.ci_upper) == (
        exact_shift_interval(a, b, 0.1)
    )


def test_the_order_of_levels_sets_the_sign(tmp_path):
    a, b = TWO_SAMPLE["no_ties"]
    forward = completed(run(tmp_path, AnalysisMethod.WELCH_T, two_sample_input(a, b)))
    swapped = AnovaInput(
        tuple(f"U{i}" for i in range(len(a) + len(b))),
        (LEVELS[1],) * len(a) + (LEVELS[0],) * len(b),
        tuple(a + b),
    )
    backward = completed(run(tmp_path, AnalysisMethod.WELCH_T, swapped))
    assert close(forward.estimate.value, -backward.estimate.value)
    assert close(forward.test.p_value, backward.test.p_value)


# ------------------------------------------------------------- R-side refusals
@pytest.mark.parametrize(
    ("method", "data", "needle"),
    [
        (
            AnalysisMethod.WELCH_T,
            two_sample_input([1.0, 1.0, 1.0], [2.0, 2.0, 2.0]),
            "constant",
        ),
        (
            AnalysisMethod.PAIRED_T,
            paired_input([1.0, 2.0, 3.0], [2.0, 3.0, 4.0]),
            "do not vary",
        ),
        (
            AnalysisMethod.WILCOXON_SIGNED_RANK,
            paired_input([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]),
            "Every difference is zero",
        ),
        (AnalysisMethod.STUDENT_T, two_sample_input([1.0], [2.0, 3.0, 4.0]), "at least two"),
    ],
)
def test_undefined_analyses_fail_with_r_s_reason(tmp_path, method, data, needle):
    outcome = run(tmp_path, method, data)
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert needle in outcome.message
    assert outcome.exit_code == 1 and "response" in outcome.artifacts


def test_a_mismatched_input_is_refused_before_r_runs(tmp_path):
    first, second = PAIRS["no_ties"]
    work = tmp_path / "w"
    work.mkdir()
    outcome = REngine(Path(REAL_RSCRIPT)).run_comparison(
        configuration(AnalysisMethod.WELCH_T),
        paired_input(first, second),
        work,
        request_id="r",
        analysis_id="a",
    )
    assert outcome.failure_kind is FailureKind.INVALID_DATASET
    assert not (work / "request.json").exists()


def test_an_unusable_request_exits_with_status_2(tmp_path):
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"protocol_version": "2.0"}), encoding="utf-8")
    with resources.as_file(resources.files(SCRIPT_PACKAGE) / TWO_GROUP_SCRIPT) as script:
        completed_process = subprocess.run(  # noqa: S603
            [REAL_RSCRIPT, "--vanilla", str(script), str(request)],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    assert completed_process.returncode == 2
    assert "Unusable request" in completed_process.stderr


def test_a_result_inconsistent_with_the_input_is_not_trusted(tmp_path, monkeypatch):
    from pyr_stateplot.infrastructure.statistics import r_engine

    original = r_engine.comparison_response_from_json

    def tampered(raw):
        raw["test"]["df"] = 99.0  # not n1 + n2 - 2
        return original(raw)

    monkeypatch.setattr(r_engine, "comparison_response_from_json", tampered)
    a, b = TWO_SAMPLE["no_ties"]
    outcome = run(tmp_path, AnalysisMethod.STUDENT_T, two_sample_input(a, b))
    assert outcome.status is ExecutionStatus.FAILED and outcome.result is None
    assert outcome.failure_kind is FailureKind.SCHEMA_INVALID
    assert "degrees of freedom should be 19" in outcome.message
