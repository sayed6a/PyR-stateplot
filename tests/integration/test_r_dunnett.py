"""Real R: Dunnett's comparisons with a control (M5 slice 3, ADR-022).

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

References, written independently of the R script:

* ``tests/fixtures/dunnett_reference.py``: the coverage probability integrated with SciPy
  ``quad`` over the whole z line and SciPy's chi distribution, critical value by ``brentq``
  (the R script integrates the exceedance probability, over half the z line, with its own
  density of S);
* with one treatment, the pooled two-sample t-test (SciPy ``ttest_ind``, ``t``), exactly;
* SciPy ``stats.dunnett`` (randomised quasi-Monte Carlo), as a loose check by a third
  algorithm.

Tolerances, fixed before any comparison:

* Group sizes, degrees of freedom and the order of the comparisons: exact.
* Estimates: relative 1e-12, with an absolute floor of 1e-9 times the largest |value|.
* Adjusted p-values against the reference integral: absolute 1e-9 (both quadratures are
  accurate to about 1e-11). With one treatment: relative 1e-10 against the t-test.
* Critical value: absolute 1e-8 (R's uniroot stops at 1e-10, brentq at 1e-13); interval
  limits: absolute 1e-8 standard errors.
* SciPy ``stats.dunnett``: p-values absolute 1e-3 and limits 1e-2 standard errors (its own
  Monte Carlo error is of the order of 1e-4).
* One-sided comparisons: the same tolerances, against the reference's one-sided coverage
  integral, the one-sided pooled t-test and SciPy ``stats.dunnett(alternative=...)``; the
  open side must be absent (null), never an infinite number.
* The F test is the one the Tukey analysis reports for the same data: identical.
"""

from __future__ import annotations

import dataclasses
import math
import random
import subprocess
from importlib import resources
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import (
    Alternative,
    AnovaInput,
    ExecutionStatus,
    FailureKind,
    PostHocMethod,
)
from pyr_stateplot.infrastructure.statistics.r_engine import (
    ONE_WAY_ANOVA_SCRIPT,
    SCRIPT_PACKAGE,
    REngine,
)
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.dunnett_reference import DunnettReference, dunnett_reference
from tests.integration.test_r_reference import config

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")

P_ABS = 1e-9
CRITICAL_ABS = 1e-8


def _groups(seed: int, sizes: dict[str, int], shifts: dict[str, float], offset: float = 10.0):
    rng = random.Random(seed)
    return {
        g: [round(offset + shifts.get(g, 0.0) + rng.gauss(0, 1.0), 6) for _ in range(n)]
        for g, n in sizes.items()
    }


DATA = {
    "equal_4": (_groups(1, dict.fromkeys(("ctrl", "a", "b", "c"), 5), {"b": 1.5}), 0.05),
    "unequal_4": (
        _groups(2, {"ctrl": 6, "a": 4, "b": 5, "c": 7}, {"a": 0.4, "c": -1.2}),
        0.05,
    ),
    "ten_groups_alpha_10": (
        _groups(3, {"ctrl": 8} | {f"t{i}": 4 for i in range(1, 10)}, {"t3": 1.0, "t7": -1.4}),
        0.10,
    ),
    "strong_effect": (_groups(4, {"ctrl": 6, "x": 6, "y": 6}, {"x": 4.0, "y": 0.2}), 0.05),
    "large_offset": (_groups(5, {"ctrl": 5, "p": 4, "q": 6}, {"q": 0.8}, offset=1.0e6), 0.05),
}


@pytest.fixture(scope="module")
def engine():
    engine = REngine(Path(REAL_RSCRIPT))
    check = engine.runtime_check()
    assert check.ok, check.message
    if check.runtime.packages.get("mvtnorm", "MISSING") == "MISSING":
        pytest.skip("R package mvtnorm not installed: NOT RUN")
    return engine


def to_input(groups):
    labels = [g for g, v in groups.items() for _ in v]
    values = [float(x) for v in groups.values() for x in v]
    return AnovaInput(tuple(f"u{i}" for i in range(len(values))), tuple(labels), tuple(values))


def run(
    engine,
    tmp_path,
    groups,
    *,
    alpha=0.05,
    posthoc=PostHocMethod.DUNNETT,
    alternative=Alternative.TWO_SIDED,
):
    cfg = dataclasses.replace(
        config(levels=tuple(groups), alpha=alpha), posthoc=posthoc, alternative=alternative
    )
    work = tmp_path / f"work-{posthoc}-{len(list(tmp_path.iterdir()))}"
    work.mkdir()
    return engine.run_one_way_anova(
        cfg, to_input(groups), work, request_id="req", analysis_id="an/1"
    )


@pytest.fixture(scope="module")
def references() -> dict[str, DunnettReference]:
    return {name: dunnett_reference(groups, alpha) for name, (groups, alpha) in DATA.items()}


@pytest.mark.parametrize("name", list(DATA))
def test_matches_the_independent_integral(engine, tmp_path, references, name):
    groups, alpha = DATA[name]
    ref = references[name]
    outcome = run(engine, tmp_path, groups, alpha=alpha)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    result = outcome.result
    comparisons = result.comparisons
    assert [(c.group_a, c.group_b) for c in comparisons] == [
        (ref.control, t) for t in ref.treatments
    ]
    details = result.model["dunnett"]
    assert details["control"] == ref.control and details["alternative"] == "two_sided"
    assert details["critical_value"] == pytest.approx(ref.critical_value, abs=CRITICAL_ABS)
    scale = max(abs(x) for v in groups.values() for x in v)
    for c, est, se, _t, p in zip(
        comparisons, ref.estimates, ref.standard_errors, ref.statistics, ref.p_values, strict=True
    ):
        assert c.df == ref.df
        assert c.conf_level == pytest.approx(1 - alpha, abs=1e-15)
        assert math.isclose(c.estimate, est, rel_tol=1e-12, abs_tol=1e-9 * scale)
        assert c.p_adjusted == pytest.approx(p, abs=P_ABS)
        half = ref.critical_value * se
        assert c.ci_lower == pytest.approx(est - half, abs=1e-8 * se + 1e-9 * scale)
        assert c.ci_upper == pytest.approx(est + half, abs=1e-8 * se + 1e-9 * scale)
    assert [pytest.approx(x, rel=1e-9) for x in details["statistics"]] == list(ref.statistics)
    check = details["cross_check"]
    assert check["engine"] == "mvtnorm::pmvt" and check["mvtnorm_version"]
    assert check["max_abs_difference"] <= 3 * check["max_error_estimate"] + 1e-6
    assert result.environment["packages"]["mvtnorm"] == check["mvtnorm_version"]


@pytest.mark.parametrize("name", ["equal_4", "unequal_4", "ten_groups_alpha_10"])
def test_agrees_loosely_with_scipy_dunnett(engine, tmp_path, name):
    groups, alpha = DATA[name]
    outcome = run(engine, tmp_path, groups, alpha=alpha)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    samples = list(groups.values())
    scipy = stats.dunnett(*samples[1:], control=samples[0], rng=np.random.default_rng(7))
    interval = scipy.confidence_interval(1 - alpha)
    for i, c in enumerate(outcome.result.comparisons):
        se = (c.ci_upper - c.ci_lower) / (2 * outcome.result.model["dunnett"]["critical_value"])
        assert c.p_adjusted == pytest.approx(scipy.pvalue[i], abs=1e-3)
        assert c.ci_lower == pytest.approx(interval.low[i], abs=1e-2 * se)
        assert c.ci_upper == pytest.approx(interval.high[i], abs=1e-2 * se)


def test_one_treatment_is_the_pooled_t_test(engine, tmp_path):
    groups = _groups(6, {"ctrl": 7, "drug": 5}, {"drug": 1.1})
    outcome = run(engine, tmp_path, groups)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    (c,) = outcome.result.comparisons
    ctrl, drug = groups["ctrl"], groups["drug"]
    t = stats.ttest_ind(drug, ctrl, equal_var=True)
    df = len(ctrl) + len(drug) - 2
    assert c.p_adjusted == pytest.approx(t.pvalue, rel=1e-10)
    interval = t.confidence_interval(0.95)
    assert c.ci_lower == pytest.approx(interval.low, rel=1e-10)
    assert c.ci_upper == pytest.approx(interval.high, rel=1e-10)
    critical = outcome.result.model["dunnett"]["critical_value"]
    assert critical == pytest.approx(stats.t.ppf(0.975, df), rel=1e-12)


ONE_SIDED = [
    ("equal_4", Alternative.GREATER),
    ("unequal_4", Alternative.LESS),
    ("ten_groups_alpha_10", Alternative.GREATER),
    ("large_offset", Alternative.LESS),
]


@pytest.mark.parametrize(("name", "alternative"), ONE_SIDED)
def test_one_sided_matches_the_independent_integral(engine, tmp_path, name, alternative):
    groups, alpha = DATA[name]
    ref = dunnett_reference(groups, alpha, str(alternative))
    outcome = run(engine, tmp_path, groups, alpha=alpha, alternative=alternative)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    details = outcome.result.model["dunnett"]
    assert details["alternative"] == str(alternative)
    assert details["critical_value"] == pytest.approx(ref.critical_value, abs=CRITICAL_ABS)
    scale = max(abs(x) for v in groups.values() for x in v)
    for c, est, se, p in zip(
        outcome.result.comparisons, ref.estimates, ref.standard_errors, ref.p_values, strict=True
    ):
        assert math.isclose(c.estimate, est, rel_tol=1e-12, abs_tol=1e-9 * scale)
        assert c.p_adjusted == pytest.approx(p, abs=P_ABS)
        limit = ref.critical_value * se
        tolerance = 1e-8 * se + 1e-9 * scale
        if alternative is Alternative.GREATER:
            assert c.ci_upper is None
            assert c.ci_lower == pytest.approx(est - limit, abs=tolerance)
        else:
            assert c.ci_lower is None
            assert c.ci_upper == pytest.approx(est + limit, abs=tolerance)
    check = details["cross_check"]
    assert check["max_abs_difference"] <= 3 * check["max_error_estimate"] + 1e-6


@pytest.mark.parametrize(("name", "alternative"), ONE_SIDED[:3])
def test_one_sided_agrees_loosely_with_scipy_dunnett(engine, tmp_path, name, alternative):
    groups, alpha = DATA[name]
    outcome = run(engine, tmp_path, groups, alpha=alpha, alternative=alternative)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    samples = list(groups.values())
    scipy = stats.dunnett(
        *samples[1:],
        control=samples[0],
        alternative=str(alternative),
        rng=np.random.default_rng(7),
    )
    interval = scipy.confidence_interval(1 - alpha)
    critical = outcome.result.model["dunnett"]["critical_value"]
    for i, c in enumerate(outcome.result.comparisons):
        assert c.p_adjusted == pytest.approx(scipy.pvalue[i], abs=1e-3)
        if alternative is Alternative.GREATER:
            se = (c.estimate - c.ci_lower) / critical
            assert c.ci_lower == pytest.approx(interval.low[i], abs=1e-2 * se)
            assert interval.high[i] == math.inf
        else:
            se = (c.ci_upper - c.estimate) / critical
            assert c.ci_upper == pytest.approx(interval.high[i], abs=1e-2 * se)
            assert interval.low[i] == -math.inf


@pytest.mark.parametrize("alternative", [Alternative.GREATER, Alternative.LESS])
def test_one_sided_with_one_treatment_is_the_one_sided_t_test(engine, tmp_path, alternative):
    groups = _groups(6, {"ctrl": 7, "drug": 5}, {"drug": 1.1})
    outcome = run(engine, tmp_path, groups, alternative=alternative)
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    (c,) = outcome.result.comparisons
    ctrl, drug = groups["ctrl"], groups["drug"]
    t = stats.ttest_ind(drug, ctrl, equal_var=True, alternative=str(alternative))
    df = len(ctrl) + len(drug) - 2
    assert c.p_adjusted == pytest.approx(t.pvalue, rel=1e-10)
    interval = t.confidence_interval(0.95)
    if alternative is Alternative.GREATER:
        assert c.ci_upper is None and c.ci_lower == pytest.approx(interval.low, rel=1e-10)
    else:
        assert c.ci_lower is None and c.ci_upper == pytest.approx(interval.high, rel=1e-10)
    critical = outcome.result.model["dunnett"]["critical_value"]
    assert critical == pytest.approx(stats.t.ppf(0.95, df), rel=1e-12)


def test_the_direction_changes_only_the_comparisons(engine, tmp_path):
    groups, _ = DATA["unequal_4"]
    both = run(engine, tmp_path, groups)
    less = run(engine, tmp_path, groups, alternative=Alternative.LESS)
    assert both.status is less.status is ExecutionStatus.COMPLETED
    assert less.result.test == both.result.test
    assert less.result.group_summaries == both.result.group_summaries
    assert [c.estimate for c in less.result.comparisons] == [
        c.estimate for c in both.result.comparisons
    ]
    # a one-sided limit is closer to the estimate than the two-sided one
    for one, two in zip(less.result.comparisons, both.result.comparisons, strict=True):
        assert one.ci_upper < two.ci_upper


def test_the_f_test_is_the_classical_one(engine, tmp_path):
    groups, _ = DATA["unequal_4"]
    dunnett = run(engine, tmp_path, groups)
    tukey = run(engine, tmp_path, groups, posthoc=PostHocMethod.TUKEY_HSD)
    assert dunnett.status is tukey.status is ExecutionStatus.COMPLETED
    assert dunnett.result.test == tukey.result.test
    assert dunnett.result.effect_sizes == tukey.result.effect_sizes
    assert dunnett.result.model["posthoc"] == "Dunnett"
    assert "dunnett" not in tukey.result.model  # Tukey results keep their stored shape
    assert "mvtnorm" not in tukey.result.environment["packages"]


def test_the_control_must_come_first(engine, tmp_path):
    groups, _ = DATA["equal_4"]
    cfg = dataclasses.replace(
        config(levels=tuple(groups)), posthoc=PostHocMethod.DUNNETT, reference_level="b"
    )
    work = tmp_path / "w"
    work.mkdir()
    outcome = engine.run_one_way_anova(
        cfg, to_input(groups), work, request_id="req", analysis_id="an/1"
    )
    assert outcome.status is ExecutionStatus.FAILED
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "control as the first level" in outcome.message


def test_dunnett_is_refused_without_mvtnorm(engine, tmp_path):
    check = engine.runtime_check()
    packages = dict(check.runtime.packages) | {"mvtnorm": "MISSING"}
    without = REngine(Path(REAL_RSCRIPT))
    without._check = dataclasses.replace(
        check, runtime=dataclasses.replace(check.runtime, packages=packages)
    )
    groups, _ = DATA["equal_4"]
    cfg = dataclasses.replace(config(levels=tuple(groups)), posthoc=PostHocMethod.DUNNETT)
    work = tmp_path / "w"
    work.mkdir()
    outcome = without.run_one_way_anova(
        cfg, to_input(groups), work, request_id="req", analysis_id="an/1"
    )
    assert outcome.status is ExecutionStatus.FAILED
    assert outcome.failure_kind is FailureKind.PACKAGE_MISSING
    assert "mvtnorm" in outcome.message
    assert list(work.iterdir()) == []  # R was never started


def test_a_tampered_comparison_list_is_refused(engine, tmp_path, monkeypatch):
    """A response with Tukey's all-pairs list under a Dunnett request is not accepted."""
    from pyr_stateplot.domain import analysis

    groups, _ = DATA["equal_4"]
    cfg = dataclasses.replace(config(levels=tuple(groups)), posthoc=PostHocMethod.DUNNETT)
    outcome = run(engine, tmp_path, groups)
    tampered = dataclasses.replace(
        outcome.result, comparisons=outcome.result.comparisons + outcome.result.comparisons[:1]
    )
    problems = analysis.check_result_consistency(cfg, to_input(groups), tampered)
    assert any("comparisons" in p for p in problems)


# The script's own functions, called directly: the cases below cannot be reached through
# data of a practical size (a residual df of 1e7) or need a deliberately wrong integral.
LOAD_FUNCTIONS = (
    "script <- commandArgs(trailingOnly = TRUE)[1L]; "
    "for (e in parse(script)) "
    'if (!(is.call(e) && identical(e[[1L]], as.name("main")))) eval(e, globalenv()); '
)


def r_functions(code: str) -> subprocess.CompletedProcess[str]:
    with resources.as_file(resources.files(SCRIPT_PACKAGE) / ONE_WAY_ANOVA_SCRIPT) as script:
        return subprocess.run(  # noqa: S603
            [REAL_RSCRIPT, "--vanilla", "-e", LOAD_FUNCTIONS + code, str(script)],
            capture_output=True,
            text=True,
            check=False,
        )


def test_the_integral_keeps_the_narrow_peak_at_large_df():
    """With one comparison the exceedance is exactly 2 * pt(-t, df) for any correlation.

    At df = 1e7 the density of S is a spike of width about 2e-4 at s = 1, and a single
    integral over [0, Inf) misses it (returns 0: relative error 1). Measured on macOS
    arm64 before this test was written: relative error 2e-16 to 2.4e-11 up to df 1e5 and
    2.6e-8 at df 1e7, so the tolerance is relative 1e-6 (set after measuring; it separates
    the split integral from the unsplit one by more than five orders of magnitude).
    """
    cases = [(df, t) for df in (30, 1e5, 1e7) for t in (0.5, 2.0, 5.0)]
    code = "cat(sprintf('%a %a', c({ours}), c({exact})), sep = '\\n')".format(
        ours=", ".join(f"dunnett_exceedance({t}, 0.7, {df:g})" for df, t in cases),
        exact=", ".join(f"2 * pt(-{t}, {df:g})" for df, t in cases),
    )
    completed = r_functions(code)
    assert completed.returncode == 0, completed.stderr
    pairs = [line.split() for line in completed.stdout.split("\n") if line.strip()]
    assert len(pairs) == len(cases)
    for (df, t), (ours, exact) in zip(cases, pairs, strict=True):
        assert float.fromhex(ours) == pytest.approx(float.fromhex(exact), rel=1e-6), (df, t)


def test_the_one_sided_integral_keeps_the_narrow_peak_at_large_df():
    """With one comparison the one-sided exceedance is exactly pt(-u, df), for any lambda.

    Same tolerance as the two-sided check above; measured on the prototype before wiring:
    about 1e-15 up to df 1e5 and 2.6e-8 at df 1e7.
    """
    cases = [(df, u) for df in (30, 1e5, 1e7) for u in (-1.0, 0.5, 2.0, 5.0)]
    code = "cat(sprintf('%a %a', c({ours}), c({exact})), sep = '\\n')".format(
        ours=", ".join(f"dunnett_exceedance_one_sided({u}, 0.6, {df:g})" for df, u in cases),
        exact=", ".join(f"stats::pt({u}, {df:g}, lower.tail = FALSE)" for df, u in cases),
    )
    completed = r_functions(code)
    assert completed.returncode == 0, completed.stderr
    pairs = [line.split() for line in completed.stdout.split("\n") if line.strip()]
    assert len(pairs) == len(cases)
    for (df, u), (ours, exact) in zip(cases, pairs, strict=True):
        assert float.fromhex(ours) == pytest.approx(float.fromhex(exact), rel=1e-6), (df, u)


def test_a_wrong_integral_is_stopped_by_the_mvtnorm_cross_check():
    """A 1% error in the integral stops the run; the same data pass with the real one."""
    groups, _ = DATA["equal_4"]
    values = ", ".join(repr(float(x)) for v in groups.values() for x in v)
    labels = ", ".join(f'"{g}"' for g, v in groups.items() for _ in v)
    levels = ", ".join(f'"{g}"' for g in groups)
    setup = (
        f"y <- c({values}); "
        f"g <- factor(c({labels}), levels = c({levels})); "
        "fit <- stats::lm(y ~ g); ms <- sum(residuals(fit)^2) / fit$df.residual; "
    )
    good = r_functions(
        setup + "invisible(dunnett(y, g, ms, fit$df.residual, 0.95, 'two_sided')); cat('ok')"
    )
    assert good.returncode == 0 and good.stdout.strip().endswith("ok"), good.stderr
    wrong = r_functions(
        setup
        + "real <- dunnett_exceedance; "
        + "dunnett_exceedance <- function(t, lambda, df) 1.01 * real(t, lambda, df); "
        + "dunnett(y, g, ms, fit$df.residual, 0.95, 'two_sided')"
    )
    assert wrong.returncode != 0
    assert "disagree with mvtnorm" in wrong.stderr
    assert "no result is reported" in wrong.stderr


def test_a_wrong_one_sided_integral_is_stopped_by_the_mvtnorm_cross_check():
    groups, _ = DATA["equal_4"]
    values = ", ".join(repr(float(x)) for v in groups.values() for x in v)
    labels = ", ".join(f'"{g}"' for g, v in groups.items() for _ in v)
    levels = ", ".join(f'"{g}"' for g in groups)
    setup = (
        f"y <- c({values}); "
        f"g <- factor(c({labels}), levels = c({levels})); "
        "fit <- stats::lm(y ~ g); ms <- sum(residuals(fit)^2) / fit$df.residual; "
    )
    for alternative in ("greater", "less"):
        call = f"dunnett(y, g, ms, fit$df.residual, 0.95, '{alternative}')"
        good = r_functions(setup + f"invisible({call}); cat('ok')")
        assert good.returncode == 0 and good.stdout.strip().endswith("ok"), good.stderr
        wrong = r_functions(
            setup
            + "real <- dunnett_exceedance_one_sided; "
            + "dunnett_exceedance_one_sided <- function(u, lambda, df) 1.01 * real(u, lambda, df); "
            + call
        )
        assert wrong.returncode != 0, alternative
        assert "disagree with mvtnorm" in wrong.stderr
