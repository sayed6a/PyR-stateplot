"""Real R: reference ANOVA and Tukey results, independent cross-checks, R-side refusals.

Skipped (reported as not run, never as passed) when Rscript is not on PATH.

Tolerances are fixed here before any comparison (prompts/P4):

* Expected values: ``prototype_data/reference_groups_expected.json`` (PRD v1.1
  section 12, reproduced on R 4.5.2 in the environment audit) and the Tukey
  95% half-width 2.120825561 from the same audit.
* Counts and degrees of freedom: exact.
* F, means, SDs, differences, mean squares: absolute 1e-10 (the JSON's
  ``estimate_absolute``).
* p-values: absolute 1e-12 (the JSON's ``p_value_absolute``).
* Tukey interval half-width: absolute 1e-9 (the audit printed 10 significant digits).
* Independent SciPy cross-checks (different implementations of the same methods):
  F and its p-value relative 1e-9; Shapiro-Wilk W absolute 1e-6 and p absolute
  1e-4; Brown-Forsythe F and p absolute 1e-9.
* Tukey adjusted p-values against SciPy: the larger of absolute 1e-10 and
  relative 1e-6. The tolerance declared first (relative 1e-6 alone) failed on
  2026-11-16 for the smallest p-value: R 3.926658231900859e-08 against SciPy
  3.925637870327847e-08, an absolute difference of 1.0e-11 (relative 2.6e-4).
  Both libraries integrate the studentized range numerically and neither is a
  high-precision reference, so which is closer in this far tail is not
  established; the larger p-values agree within relative 1e-6.
* Tukey intervals against SciPy: absolute 1e-7. The tolerance declared first
  (1e-8) failed on 2026-11-16: R's interval bound 2.879174439385847 against
  SciPy's 2.8791744198006035. R documents that ``qtukey`` "will be accurate to
  the 4th decimal place"; R's quantile 3.6733776249744579 has a coverage of
  0.94999999773 under both R's ``ptukey`` and SciPy's CDF (which agree to about
  5e-13), while SciPy's quantile 3.6733776588970977 has a coverage of 0.95.
  The intervals are therefore checked at 1e-7, and their implied coverage is
  checked directly against 0.95 at 1e-8 (``test_tukey_interval_coverage``).
"""

from __future__ import annotations

import dataclasses
import json
import math
import subprocess
from importlib import resources
from pathlib import Path

import pytest
from scipy import stats

from pyr_stateplot.domain.analysis import (
    POSTHOC_FOR,
    AnalysisConfiguration,
    AnovaInput,
    ExecutionStatus,
    FailureKind,
    VarianceModel,
)
from pyr_stateplot.infrastructure.statistics.r_engine import (
    ONE_WAY_ANOVA_SCRIPT,
    SCRIPT_PACKAGE,
    REngine,
    write_staged_input,
)
from tests.fixtures.analysis import REAL_RSCRIPT
from tests.fixtures.data_files import REPO_ROOT, reference_rows

pytestmark = pytest.mark.skipif(REAL_RSCRIPT is None, reason="Rscript not on PATH: NOT RUN")

EXPECTED = json.loads(
    (REPO_ROOT / "prototype_data" / "reference_groups_expected.json").read_text(encoding="utf-8")
)
ESTIMATE_ABS = EXPECTED["tolerances"]["estimate_absolute"]  # 1e-10
P_ABS = EXPECTED["tolerances"]["p_value_absolute"]  # 1e-12
TUKEY_HALF_WIDTH = 2.120825561
HALF_WIDTH_ABS = 1e-9
LEVELS = ("Control", "Treatment_A", "Treatment_B")


def config(levels=LEVELS, alpha=0.05) -> AnalysisConfiguration:
    return AnalysisConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_name="group",
        group_column_id="cg",
        outcome_column_id="co",
        levels=tuple(levels),
        reference_level=levels[0],
        alpha=alpha,
    )


def reference_input(rows=None) -> AnovaInput:
    rows = rows if rows is not None else reference_rows()[1:]
    return AnovaInput(
        tuple(r[0] for r in rows), tuple(r[1] for r in rows), tuple(float(r[2]) for r in rows)
    )


@pytest.fixture(scope="module")
def engine():
    engine = REngine(Path(REAL_RSCRIPT))
    check = engine.runtime_check()
    assert check.ok, check.message
    return engine


def run(engine, tmp_path, data, cfg=None):
    work = tmp_path / "work"
    work.mkdir()
    return engine.run_one_way_anova(
        cfg or config(), data, work, request_id="req", analysis_id="an/1"
    )


def by_group(values, groups):
    return [[v for v, g in zip(values, groups, strict=True) if g == level] for level in LEVELS]


def test_reference_anova_and_tukey_match_within_tolerances(engine, tmp_path):
    outcome = run(engine, tmp_path, reference_input())
    assert outcome.status is ExecutionStatus.COMPLETED, outcome.message
    result = outcome.result
    expected_anova = EXPECTED["anova"]

    # Counts and degrees of freedom: exact.
    assert (result.n_total, result.experimental_units, result.group_count) == (18, 18, 3)
    assert result.test.df_numerator == expected_anova["df_between"] == 2
    assert result.test.df_denominator == expected_anova["df_within"] == 15
    assert [(g.group, g.n) for g in result.group_summaries] == [(lv, 6) for lv in LEVELS]

    assert result.test.statistic == pytest.approx(expected_anova["f_statistic"], abs=ESTIMATE_ABS)
    assert result.test.p_value == pytest.approx(expected_anova["p_value"], abs=P_ABS)
    assert result.test.mean_sq_within == pytest.approx(
        expected_anova["within_group_mean_square"], abs=ESTIMATE_ABS
    )
    for summary, expected in zip(result.group_summaries, EXPECTED["group_summaries"], strict=True):
        assert summary.group == expected["group"] and summary.n == expected["n"]
        assert summary.mean == pytest.approx(expected["mean"], abs=ESTIMATE_ABS)
        assert summary.sd == pytest.approx(expected["sample_sd"], abs=ESTIMATE_ABS)

    # Tukey family: all three pairwise differences, mean(group_b) - mean(group_a).
    assert [(c.group_a, c.group_b) for c in result.comparisons] == [
        (e["group_a"], e["group_b"]) for e in EXPECTED["tukey_hsd"]
    ]
    for comparison, expected in zip(result.comparisons, EXPECTED["tukey_hsd"], strict=True):
        assert comparison.estimate == pytest.approx(expected["mean_difference"], abs=ESTIMATE_ABS)
        assert comparison.p_adjusted == pytest.approx(expected["adjusted_p_value"], abs=P_ABS)
        assert comparison.conf_level == 0.95
        half = (comparison.ci_upper - comparison.ci_lower) / 2
        assert half == pytest.approx(TUKEY_HALF_WIDTH, abs=HALF_WIDTH_ABS)
        assert comparison.ci_lower + half == pytest.approx(comparison.estimate, abs=ESTIMATE_ABS)

    env = result.environment
    assert env["engine"] == "R" and env["r_version"].startswith("4.")
    assert set(env["packages"]) == {"stats", "jsonlite"}
    assert outcome.exit_code == 0 and result.warnings == ()


def test_independent_cross_check_with_scipy(engine, tmp_path):
    data = reference_input()
    result = run(engine, tmp_path, data).result
    samples = by_group(data.values, data.groups)
    anova = stats.f_oneway(*samples)
    assert result.test.statistic == pytest.approx(anova.statistic, rel=1e-9)
    assert result.test.p_value == pytest.approx(anova.pvalue, rel=1e-9)
    tukey = stats.tukey_hsd(*samples)
    interval = tukey.confidence_interval(confidence_level=0.95)
    pairs = {("Control", "Treatment_A"): (1, 0), ("Control", "Treatment_B"): (2, 0)}
    pairs[("Treatment_A", "Treatment_B")] = (2, 1)
    for c in result.comparisons:
        i, j = pairs[(c.group_a, c.group_b)]
        assert c.estimate == pytest.approx(tukey.statistic[i, j], abs=1e-10)
        assert c.p_adjusted == pytest.approx(tukey.pvalue[i, j], rel=1e-6, abs=1e-10)
        assert c.ci_lower == pytest.approx(interval.low[i, j], abs=1e-7)
        assert c.ci_upper == pytest.approx(interval.high[i, j], abs=1e-7)
    diagnostics = {d.diagnostic_id: d for d in result.diagnostics}
    residuals = [v - sum(s) / len(s) for s in samples for v in s]
    shapiro = stats.shapiro(residuals)
    assert diagnostics["shapiro_wilk_residuals"].statistic == pytest.approx(
        shapiro.statistic, abs=1e-6
    )
    assert diagnostics["shapiro_wilk_residuals"].p_value == pytest.approx(shapiro.pvalue, abs=1e-4)
    levene = stats.levene(*samples, center="median")
    bf = diagnostics["brown_forsythe"]
    assert bf.statistic == pytest.approx(levene.statistic, abs=1e-9)
    assert bf.p_value == pytest.approx(levene.pvalue, abs=1e-9)
    assert bf.df == (2.0, 15.0)
    assert diagnostics["group_sd_ratio"].statistic == pytest.approx(1.0, abs=1e-12)


def test_tukey_interval_coverage(engine, tmp_path):
    """The quantile implied by R's interval gives 95% coverage to within 1e-8 (SciPy CDF)."""
    result = run(engine, tmp_path, reference_input()).result
    k, df = result.group_count, result.test.df_denominator
    for c in result.comparisons:
        n_a = next(g.n for g in result.group_summaries if g.group == c.group_a)
        n_b = next(g.n for g in result.group_summaries if g.group == c.group_b)
        standard_error = (result.test.mean_sq_within / 2 * (1 / n_a + 1 / n_b)) ** 0.5
        quantile = (c.ci_upper - c.ci_lower) / 2 / standard_error
        coverage = stats.studentized_range.cdf(quantile, k, df)
        assert coverage == pytest.approx(0.95, abs=1e-8)


def test_unequal_groups_use_tukey_kramer(engine, tmp_path):
    rows = [r for r in reference_rows()[1:] if r[0] not in ("U05", "U06")]
    data = reference_input(rows)
    result = run(engine, tmp_path, data).result
    assert [g.n for g in result.group_summaries] == [4, 6, 6]
    assert (result.test.df_numerator, result.test.df_denominator) == (2, 13)
    samples = by_group(data.values, data.groups)
    assert result.test.statistic == pytest.approx(stats.f_oneway(*samples).statistic, rel=1e-9)
    tukey = stats.tukey_hsd(*samples)  # Tukey-Kramer for unequal sizes
    assert result.comparisons[0].p_adjusted == pytest.approx(
        tukey.pvalue[1, 0], rel=1e-6, abs=1e-10
    )
    assert result.comparisons[2].p_adjusted == pytest.approx(
        tukey.pvalue[2, 1], rel=1e-6, abs=1e-10
    )


def test_r_receives_exactly_the_stored_values(engine, tmp_path):
    values = (0.1, 1 / 3, -2.5e-300, 5e-324, 1.7976931348623157e308, -0.0)
    data = AnovaInput(tuple(f"U{i}" for i in range(6)), ("A",) * 3 + ("B",) * 3, values)
    path = tmp_path / "input.csv"
    write_staged_input(data, path)
    code = (
        f'd <- utils::read.csv("{path.as_posix()}", colClasses = "character"); '
        'cat(sprintf("%a", as.numeric(d$response)), sep = "\\n")'
    )
    completed = subprocess.run(  # noqa: S603
        [REAL_RSCRIPT, "--vanilla", "-e", code], capture_output=True, text=True, check=True
    )
    parsed = [float.fromhex(line) for line in completed.stdout.split()]
    assert [v.hex() for v in parsed] == [v.hex() for v in values]


def direct(tmp_path, rows, levels=LEVELS, request_text=None):
    """Run the R script directly to test its own refusals (defence in depth)."""
    work = tmp_path / "direct"
    work.mkdir()
    data = AnovaInput(
        tuple(r[0] for r in rows), tuple(r[1] for r in rows), tuple(r[2] for r in rows)
    )
    write_staged_input(data, work / "input.csv")
    request = {
        "protocol_version": "1.0",
        "request_id": "r",
        "analysis_id": "a",
        "operation": "one_way_anova",
        "input_data_path": str(work / "input.csv"),
        "output_path": str(work / "response.json"),
        "columns": {"unit_id": "unit_id", "group": "group", "response": "response"},
        "settings": {
            "alpha": 0.05,
            "posthoc": "tukey_hsd",
            "reference_level": None,
            "levels": list(levels),
        },
    }
    (work / "request.json").write_text(request_text or json.dumps(request), encoding="utf-8")
    with resources.as_file(resources.files(SCRIPT_PACKAGE) / ONE_WAY_ANOVA_SCRIPT) as script:
        completed = subprocess.run(  # noqa: S603
            [REAL_RSCRIPT, "--vanilla", str(script), str(work / "request.json")],
            capture_output=True,
            text=True,
            cwd=work,
            check=False,
        )
    output = work / "response.json"
    return completed, json.loads(output.read_text()) if output.exists() else None


REF = [(r[0], r[1], float(r[2])) for r in reference_rows()[1:]]


@pytest.mark.parametrize(
    ("rows", "levels", "fragment"),
    [
        ([("U01", "", 10.0), *REF[1:]], LEVELS, "Missing group values"),
        (REF[:12], LEVELS, "Empty group(s): Treatment_B"),
        ([REF[0], REF[6], REF[12], REF[13]], LEVELS, "at least two experimental units"),
        ([(u, g, 5.0) for u, g, _ in REF], LEVELS, "No within-group variation"),
        ([REF[0], *REF], LEVELS, "Duplicated experimental-unit identifiers"),
        (REF, LEVELS[:2], "not among the declared levels"),
    ],
)
def test_r_script_refuses_unanalysable_input(tmp_path, rows, levels, fragment):
    completed, response = direct(tmp_path, rows, levels)
    assert completed.returncode == 1
    assert response["status"] == "failed" and fragment in response["error"]["message"]


def test_unreadable_request_exits_without_a_result(engine, tmp_path):
    completed, response = direct(tmp_path, REF, request_text="{not json")
    assert completed.returncode == 2 and response is None
    assert "Unusable request" in completed.stderr


def test_engine_maps_r_refusals(engine, tmp_path):
    rows = REF[:12]
    data = AnovaInput(
        tuple(r[0] for r in rows), tuple(r[1] for r in rows), tuple(r[2] for r in rows)
    )
    outcome = run(engine, tmp_path, data)  # bypasses the Python pre-checks on purpose
    assert outcome.status is ExecutionStatus.FAILED
    assert outcome.failure_kind is FailureKind.ANALYSIS_FAILED
    assert "Empty group" in outcome.message and outcome.result is None


def test_installed_r_matches_the_repository_lockfile():
    """The runtime used for validation is the one recorded in r-runtime/renv.lock."""
    lockfile = REPO_ROOT / "r-runtime" / "renv.lock"
    check = REngine(Path(REAL_RSCRIPT), lockfile=lockfile).runtime_check(refresh=True)
    assert check.ok and check.runtime.lock_status == "matches renv.lock", check.message


def test_many_constant_leading_digits_keep_accuracy(engine, tmp_path):
    """Project-authored data shaped like NIST StRD SmLs07 (13 constant leading digits).

    The exact sums of squares of the stored doubles are computed with rational
    arithmetic; R must agree to at least 9 significant digits (declared before the
    comparison). On NIST SmLs07-09, the worst certified quantity agreed with the exact
    result for the stored doubles to 4.8-7.2 significant digits without numerical
    centring and 13.8-15 with it (docs/research/real_data_validation/).
    """
    from fractions import Fraction

    offsets = {
        "Control": ["0.4", "0.3", "0.5", "0.4", "0.3", "0.5"],
        "Treatment_A": ["0.2", "0.1", "0.3", "0.2", "0.1", "0.3"],
        "Treatment_B": ["0.6", "0.5", "0.7", "0.6", "0.5", "0.7"],
    }
    groups, values = [], []
    for level, items in offsets.items():
        for item in items:
            groups.append(level)
            values.append(float("1000000000000" + item[1:]))
    data = AnovaInput(tuple(f"U{i:02d}" for i in range(18)), tuple(groups), tuple(values))
    result = run(engine, tmp_path, data).result

    exact = [Fraction(v) for v in values]
    grand = sum(exact) / len(exact)
    means = {
        lv: sum(Fraction(v) for v, g in zip(values, groups, strict=True) if g == lv) / 6
        for lv in LEVELS
    }
    ss_between = sum(6 * (means[lv] - grand) ** 2 for lv in LEVELS)
    ss_within = sum((Fraction(v) - means[g]) ** 2 for v, g in zip(values, groups, strict=True))
    f_exact = (ss_between / 2) / (ss_within / 15)

    def lre(value, certified):
        certified = float(certified)
        return 15.0 if value == certified else -math.log10(abs(value - certified) / abs(certified))

    assert lre(result.test.sum_sq_between, ss_between) >= 9
    assert lre(result.test.sum_sq_within, ss_within) >= 9
    assert lre(result.test.statistic, f_exact) >= 9
    assert result.model["centring"] == pytest.approx(1e12 + 0.4, abs=1e-3)


def test_brown_forsythe_is_not_reported_when_every_group_has_two_units(engine, tmp_path):
    """Both deviations from a two-unit median are equal, so the within-group variation of the
    deviations is rounding noise. Before M5 slice 2 this produced F near 1e30 and p near
    1e-46; the diagnostic is now marked as not computed."""
    values = (1.3, 2.9, 4.1, 4.4, 7.7, 6.2)
    groups = tuple(level for level in LEVELS for _ in range(2))
    data = AnovaInput(tuple(f"U{i}" for i in range(6)), groups, values)
    cfg = dataclasses.replace(
        config(), variance_model=VarianceModel.EQUAL, posthoc=POSTHOC_FOR[VarianceModel.EQUAL]
    )
    result = run(engine, tmp_path, data, cfg).result
    bf = next(d for d in result.diagnostics if d.diagnostic_id == "brown_forsythe")
    assert not bf.computed and bf.statistic is None and bf.p_value is None
    assert "two units" in bf.note
