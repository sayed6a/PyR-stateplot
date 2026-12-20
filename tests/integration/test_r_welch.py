"""Real R: Welch's F test, Games-Howell and effect sizes.

Skipped (reported as not run) when Rscript is not on PATH. Tolerances were fixed before
the first comparison:

* Welch (1951, Biometrika 38:330-336, section 6), published to three figures from rounded
  intermediate values: F within 0.01 of 3.35, denominator df within 0.1 of 22.6.
* Two groups (exact identities, against SciPy's Welch t-test): F = t^2 and df relative
  1e-9; Games-Howell p absolute 1e-7 at 5 or more df and 2e-4 below. The tolerance declared
  first (1e-7 throughout) failed at 4.03 df: R gives 0.191651480 where the exact value is
  0.191651157. Scanned against the exact two-group case, R's ptukey is within 1e-7 at 5 or
  more df but off by up to 1.5e-4 between 2 and 5, and undefined below 2.
* Several groups against the formulas in Python: Welch F, df and p relative 1e-9;
  Games-Howell estimates and df relative 1e-9, p the larger of absolute 1e-10 and relative
  1e-6, limits 1e-4 standard errors (R documents qtukey as accurate to 4 decimals).
* Effect sizes: relative 1e-12. Eta-squared limits: tail areas under SciPy's noncentral F
  within 1e-6 of 0.025.
"""

from __future__ import annotations

import dataclasses
import statistics
from pathlib import Path

import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import (
    AnovaInput,
    ExecutionStatus,
    FailureKind,
    PostHocMethod,
    VarianceModel,
)
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.integration.test_r_reference import config, reference_input

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")

# Project-authored values with clearly unequal spreads and sizes.
UNEQUAL = {
    "A": [10.1, 9.8, 10.3, 10.0, 9.9, 10.2, 10.1, 9.7],
    "B": [12.0, 8.5, 14.9, 10.2, 13.3],
    "C": [11.0, 11.9, 10.4, 12.6, 11.3, 12.0, 10.8, 11.5, 12.2, 11.1],
}


@pytest.fixture(scope="module")
def engine():
    return REngine(Path(REAL_RSCRIPT))


def to_input(groups):
    labels = [g for g, v in groups.items() for _ in v]
    values = [float(x) for v in groups.values() for x in v]
    units = tuple(f"u{i}" for i in range(len(values)))
    return AnovaInput(units, tuple(labels), tuple(values))


def run(engine, tmp_path, groups, welch=True):
    cfg = config(levels=tuple(groups))
    if welch:
        cfg = dataclasses.replace(
            cfg, variance_model=VarianceModel.WELCH, posthoc=PostHocMethod.GAMES_HOWELL
        )
    work = tmp_path / f"work-{welch}"
    work.mkdir()
    return engine.run_one_way_anova(
        cfg, to_input(groups), work, request_id="req", analysis_id="an/1"
    )


def welch_by_formula(samples):
    k = len(samples)
    w = [len(s) / statistics.variance(s) for s in samples]
    means = [statistics.fmean(s) for s in samples]
    grand = sum(a * b for a, b in zip(w, means, strict=True)) / sum(w)
    lam = sum((1 - a / sum(w)) ** 2 / (len(s) - 1) for a, s in zip(w, samples, strict=True))
    between = sum(a * (m - grand) ** 2 for a, m in zip(w, means, strict=True)) / (k - 1)
    f = between / (1 + 2 * (k - 2) / (k**2 - 1) * lam)
    df2 = (k**2 - 1) / (3 * lam)
    return f, df2, stats.f.sf(f, k - 1, df2)


def with_summary(n, mean, variance):
    """n values having exactly this mean and variance (Welch's F depends on nothing else)."""
    base = [stats.norm.ppf((i + 0.5) / n) for i in range(n)]
    scale = (variance / statistics.variance(base)) ** 0.5
    centre = statistics.fmean(base)
    return [mean + scale * (x - centre) for x in base]


def test_welch_1951_published_example(engine, tmp_path):
    groups = {
        "T1": with_summary(20, 27.8, 60.1),
        "T2": with_summary(10, 24.1, 6.3),
        "T3": with_summary(10, 22.2, 15.4),
    }
    outcome = run(engine, tmp_path, groups)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    test = outcome.result.test
    assert test.test_name == "welch_f" and test.df_numerator == 2
    assert test.statistic == pytest.approx(3.35, abs=0.01)
    assert test.df_denominator == pytest.approx(22.6, abs=0.1)
    assert test.statistic < 3.43  # the paper: just fails to reach its 5% point


@pytest.mark.parametrize(("names", "p_tolerance"), [(("A", "C"), 1e-7), (("A", "B"), 2e-4)])
def test_two_groups_reduce_to_the_welch_t_test(engine, tmp_path, names, p_tolerance):
    groups = {k: UNEQUAL[k] for k in names}
    result = run(engine, tmp_path, groups).result
    t = stats.ttest_ind(groups[names[1]], groups[names[0]], equal_var=False)
    assert (t.df >= 5) == (p_tolerance == 1e-7)  # the tolerance matches the df
    assert result.test.statistic == pytest.approx(t.statistic**2, rel=1e-9)
    assert result.test.df_denominator == pytest.approx(t.df, rel=1e-9)
    assert result.test.p_value == pytest.approx(t.pvalue, rel=1e-9)
    [pair] = result.comparisons
    assert pair.df == pytest.approx(t.df, rel=1e-9)
    assert pair.p_adjusted == pytest.approx(t.pvalue, abs=p_tolerance)


def test_several_groups_match_the_formulas(engine, tmp_path):
    result = run(engine, tmp_path, UNEQUAL).result
    f, df2, p = welch_by_formula(list(UNEQUAL.values()))
    assert result.test.statistic == pytest.approx(f, rel=1e-9)
    assert result.test.df_denominator == pytest.approx(df2, rel=1e-9)
    assert result.test.p_value == pytest.approx(p, rel=1e-9)
    assert [(c.group_a, c.group_b) for c in result.comparisons] == [
        ("A", "B"), ("A", "C"), ("B", "C")
    ]  # fmt: skip
    for c in result.comparisons:
        a, b = UNEQUAL[c.group_a], UNEQUAL[c.group_b]
        va, vb = statistics.variance(a) / len(a), statistics.variance(b) / len(b)
        df = (va + vb) ** 2 / (va**2 / (len(a) - 1) + vb**2 / (len(b) - 1))
        estimate, se = statistics.fmean(b) - statistics.fmean(a), ((va + vb) / 2) ** 0.5
        assert c.estimate == pytest.approx(estimate, rel=1e-9)
        assert c.df == pytest.approx(df, rel=1e-9)
        expected_p = stats.studentized_range.sf(abs(estimate) / se, 3, df)
        assert c.p_adjusted == pytest.approx(expected_p, rel=1e-6, abs=1e-10)
        margin = stats.studentized_range.ppf(0.95, 3, df) * se
        assert c.ci_lower == pytest.approx(estimate - margin, abs=1e-4 * se)
        assert c.ci_upper == pytest.approx(estimate + margin, abs=1e-4 * se)


SEPARATED = {"A": [1.0, 2.0, 3.0, 2.0], "B": [5.0, 6.0, 4.0, 6.5], "C": [9.0, 8.0, 9.5, 7.0]}


@pytest.mark.parametrize("groups", [UNEQUAL, SEPARATED], ids=["limit-at-zero", "limit-above-zero"])
def test_effect_sizes_and_interval(engine, tmp_path, groups):
    result = run(engine, tmp_path, groups, welch=False).result
    samples = list(groups.values())
    flat = [x for s in samples for x in s]
    n, k, grand = len(flat), len(samples), statistics.fmean(flat)
    ssb = sum(len(s) * (statistics.fmean(s) - grand) ** 2 for s in samples)
    ssw = sum((x - statistics.fmean(s)) ** 2 for s in samples for x in s)
    msw = ssw / (n - k)
    eta, omega = result.effect("eta_squared"), result.effect("omega_squared")
    assert eta.value == pytest.approx(ssb / (ssb + ssw), rel=1e-12)
    assert omega.value == pytest.approx((ssb - (k - 1) * msw) / (ssb + ssw + msw), rel=1e-12)
    f = result.test.statistic
    lam = [c * n / (1 - c) for c in (eta.ci_lower, eta.ci_upper)]
    if groups is UNEQUAL:  # F is too small to exclude zero: the limit is exactly zero
        assert lam[0] == 0 and stats.f.sf(f, k - 1, n - k) > 0.025
    else:
        assert 1 - stats.ncf.cdf(f, k - 1, n - k, lam[0]) == pytest.approx(0.025, abs=1e-6)
    assert stats.ncf.cdf(f, k - 1, n - k, lam[1]) == pytest.approx(0.025, abs=1e-6)
    # Under Welch the values are descriptive: the interval would assume equal variances.
    welch = run(engine, tmp_path, groups).result
    assert welch.effect("eta_squared").value == eta.value
    assert welch.effect("eta_squared").ci_lower is None


def test_nearly_equal_means_complete(engine, tmp_path):
    """A very small F collapses the eta-squared interval to zero; it is not an error."""
    groups = {"A": [1.0, 2.0, 3.0, 4.0], "B": [1.01, 2.0, 3.0, 4.0], "C": [1.0, 2.01, 3.0, 4.0]}
    outcome = run(engine, tmp_path, groups, welch=False)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    eta = outcome.result.effect("eta_squared")
    assert eta.ci_lower == eta.ci_upper == 0.0 and eta.value > 0


def test_welch_refuses_a_group_without_variation(engine, tmp_path):
    groups = {"A": [5.0, 5.0, 5.0], "B": [1.0, 2.0, 3.0], "C": [2.0, 4.0, 9.0]}
    outcome = run(engine, tmp_path, groups)
    assert outcome.status is ExecutionStatus.FAILED
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "variation within every group" in outcome.message and "A" in outcome.message


def test_games_howell_refuses_too_few_units(engine, tmp_path):
    groups = {"A": [1.0, 1.1], "B": [5.0, 9.0], "C": [3.0, 3.2]}
    outcome = run(engine, tmp_path, groups)
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED and outcome.result is None
    assert "too few units" in outcome.message and "equal-variance" in outcome.message


def test_reference_fixture_under_welch(engine, tmp_path):
    data = reference_input()
    samples = [
        [v for v, g in zip(data.values, data.groups, strict=True) if g == lv]
        for lv in ("Control", "Treatment_A", "Treatment_B")
    ]
    groups = dict(zip(("Control", "Treatment_A", "Treatment_B"), samples, strict=True))
    result = run(engine, tmp_path, groups).result
    f, df2, _ = welch_by_formula(samples)
    assert result.test.statistic == pytest.approx(f, rel=1e-9)
    assert result.test.df_denominator == pytest.approx(df2, rel=1e-9)
