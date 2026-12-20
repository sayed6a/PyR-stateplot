"""Kruskal-Wallis family: configuration, input checks, records, consistency and the draft
text (M5 slice 3, ADR-022)."""

from __future__ import annotations

import dataclasses
import json

import pytest
from pydantic import ValidationError

from pyr_stateplot.domain.analysis import (
    AnalysisRun,
    AnovaInput,
    ExecutionRecord,
    ExecutionStatus,
    ReviewStatus,
)
from pyr_stateplot.domain.analysis_records import configuration_from_dict, result_from_dict
from pyr_stateplot.domain.kruskal_reporting import kruskal_manuscript_text, kruskal_tables
from pyr_stateplot.domain.kruskal_wallis import (
    EXACT_MAX_ASSIGNMENTS,
    KruskalWallisConfiguration,
    KruskalWallisResult,
    assignments,
    check_kw_consistency,
    check_kw_input,
    exact_p_available,
    holm,
    validate_kw_configuration,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.statistics.kruskal_schemas import (
    kruskal_wallis_response_from_json,
)
from tests.fixtures.analysis import kruskal_response

LEVELS = ("ctrl", "low", "high")
SIZES = {"ctrl": 6, "low": 5, "high": 7}
CONFIG = KruskalWallisConfiguration(
    experiment_id="e", dataset_version_id="v", mapping_id="m", unit_column_id="u",
    factor_name="dose", group_column_id="g", outcome_column_id="o", levels=LEVELS,
    reference_level="ctrl",
)  # fmt: skip


def data(sizes=SIZES) -> AnovaInput:
    groups = [lv for lv in LEVELS for _ in range(sizes[lv])]
    return AnovaInput(
        tuple(f"u{i}" for i in range(len(groups))), tuple(groups), tuple(range(len(groups)))
    )


def result(sizes=SIZES) -> KruskalWallisResult:
    return kruskal_wallis_response_from_json(kruskal_response(list(LEVELS), sizes)).to_result()


def make_run(review=ReviewStatus.NOT_REVIEWED, sizes=SIZES) -> AnalysisRun:
    execution = ExecutionRecord(
        "x", ExecutionStatus.COMPLETED, None, None, "R", "4.5.2", {}, 0, "t", "t", 0.1
    )
    return AnalysisRun("a", "n", 1, CONFIG, "t", review, None, execution, result(sizes))


def codes(issues):
    return [i.code for i in issues]


def test_holm_matches_the_step_down_definition():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.5, 0.5]) == [1.0, 1.0]
    assert holm([0.2, 0.001, 0.04, 0.9]) == pytest.approx([0.4, 0.004, 0.12, 0.9])


def test_two_levels_point_to_mann_whitney():
    two = dataclasses.replace(CONFIG, levels=("ctrl", "low"))
    issues = validate_kw_configuration(two)
    assert codes(issues) == ["two_levels"]
    assert "Mann–Whitney" in issues[0].user_action
    assert validate_kw_configuration(CONFIG) == []
    other = dataclasses.replace(CONFIG, p_adjustment="bonferroni")
    assert codes(validate_kw_configuration(other)) == ["invalid_posthoc"]


def test_input_rules_and_the_small_group_warning():
    units = [f"u{i}" for i in range(18)]
    groups = [lv for lv in LEVELS for _ in range(SIZES[lv])]
    values = [float(i) for i in range(18)]
    issues, accepted = check_kw_input(CONFIG, units, groups, values)
    assert accepted is not None
    assert codes(issues) == []
    # one group below five units, sizes 2, 5, 7: the exact p-value applies, so no warning
    small = groups[:2] + groups[6:]
    issues, accepted = check_kw_input(CONFIG, units[4:], small, values[4:])
    assert accepted is not None and codes(issues) == []
    # sizes 4, 8, 8 (62,355,150 assignments): the chi-squared p only, so a warning
    sizes = {"ctrl": 4, "low": 8, "high": 8}
    many = [lv for lv in LEVELS for _ in range(sizes[lv])]
    issues, accepted = check_kw_input(CONFIG, units + ["u18", "u19"], many, values + [18, 19])
    assert accepted is not None and codes(issues) == ["small_groups"]
    assert issues[0].severity is Severity.WARNING and "'ctrl'" in issues[0].message
    assert "6.24e+07" in issues[0].message and "10,000,000" in issues[0].message
    # missing outcome: refused, never dropped
    issues, accepted = check_kw_input(CONFIG, units, groups, [None, *values[1:]])
    assert accepted is None and "missing_outcome" in codes(issues)
    # a group of one: refused, with wording about ranks rather than variances
    issues, accepted = check_kw_input(CONFIG, units[5:], groups[5:], values[5:])
    single = next(i for i in issues if i.code == "insufficient_observations")
    assert accepted is None and "estimate within-group variation" not in single.message


def test_the_exact_rule_counts_assignments_exactly():
    assert assignments([5, 3, 4]) == 27720  # Kruskal and Wallis (1952), Table 2.1 sizes
    assert assignments([2] * 6) == 7484400 and exact_p_available([2] * 6)
    assert assignments([6, 6, 5]) == 5717712 and exact_p_available([6, 6, 5])
    assert assignments([6, 6, 6]) == 17153136 and not exact_p_available([6, 6, 6])
    assert assignments([2] * 7) == 681080400 and not exact_p_available([2] * 7)
    assert assignments([3, 4]) == assignments([4, 3]) == 35
    assert EXACT_MAX_ASSIGNMENTS == 10_000_000


def test_records_round_trip_and_dispatch_on_the_family():
    stored = json.loads(json.dumps(CONFIG.to_dict()))
    assert stored["family"] == "kruskal_wallis" and "kruskal-wallis-1952" in stored["references"]
    assert configuration_from_dict(stored) == CONFIG
    value = result()
    assert result_from_dict(json.loads(json.dumps(value.to_dict()))) == value


def test_consistency_accepts_a_coherent_result_and_refuses_tampering():
    assert check_kw_consistency(CONFIG, data(), result()) == []
    good = result()
    unadjusted = dataclasses.replace(
        good,
        comparisons=tuple(
            dataclasses.replace(c, p_adjusted=c.p_unadjusted) for c in good.comparisons
        ),
    )
    assert any("Holm" in p for p in check_kw_consistency(CONFIG, data(), unadjusted))
    other_sizes = check_kw_consistency(CONFIG, data({"ctrl": 5, "low": 6, "high": 7}), good)
    assert any("sizes" in p or "sample information" in p for p in other_sizes)
    disordered = dataclasses.replace(good, comparisons=good.comparisons[::-1])
    assert any("pair" in p for p in check_kw_consistency(CONFIG, data(), disordered))


def test_consistency_holds_the_exact_rule():
    small = {"ctrl": 4, "low": 5, "high": 7}  # 1,441,440 assignments: exact
    exact = result(small)
    assert exact.test.p_method == "exact_permutation"
    assert check_kw_consistency(CONFIG, data(small), exact) == []

    def problems(**changes):
        tampered = dataclasses.replace(exact, test=dataclasses.replace(exact.test, **changes))
        return check_kw_consistency(CONFIG, data(small), tampered)

    chi = exact.test.p_chi_squared
    assert problems(p_method="chi_squared_approximation", p_exact=None, p_value=chi)
    assert problems(p_value=chi)
    assert problems(exact_assignments=1441439)
    assert problems(p_exact=exact.test.p_exact * 1.5, p_value=exact.test.p_exact * 1.5)
    assert problems(p_chi_squared=None)
    # too many assignments for an exact p-value (SIZES: 14,702,688): claiming one is refused
    big = result()
    assert big.test.p_method == "chi_squared_approximation"
    claimed = dataclasses.replace(
        big.test, p_method="exact_permutation", p_exact=big.test.p_value, exact_assignments=1
    )
    assert check_kw_consistency(CONFIG, data(), dataclasses.replace(big, test=claimed))


def test_schema_requires_every_part():
    raw = kruskal_response(list(LEVELS), SIZES)
    raw["effect_sizes"] = []
    with pytest.raises(ValidationError, match="epsilon"):
        kruskal_wallis_response_from_json(raw)
    raw = kruskal_response(list(LEVELS), SIZES)
    raw["test"]["p_method"] = "exact"
    with pytest.raises(ValidationError):
        kruskal_wallis_response_from_json(raw)
    raw = kruskal_response(list(LEVELS), SIZES)
    raw["test"]["p_method"] = "exact_permutation"  # without its exact p-value
    with pytest.raises(ValidationError, match="exact p-value"):
        kruskal_wallis_response_from_json(raw)
    raw = kruskal_response(list(LEVELS), SIZES)
    raw["model"]["exact_max_assignments"] = 1e8
    with pytest.raises(ValidationError, match="different limit"):
        kruskal_wallis_response_from_json(raw)


def test_draft_text_states_what_h_tests_and_never_interprets():
    draft = kruskal_manuscript_text(
        make_run(), outcome="weight", factor="dose", unit_type="rat", app_version="0.1.0"
    )
    assert "Kruskal–Wallis test" in draft.methods and "chi-squared approximation" in draft.methods
    assert "no exact p-value: the group sizes allow 1.47e+07 assignments" in draft.methods
    assert "Holm's procedure" in draft.methods and "all 3 comparisons" in draft.methods
    assert "similar shape" in draft.methods
    assert "experimental unit was the rat" in draft.methods
    assert "H(2) = " in draft.results and "Holm-adjusted" in draft.results
    assert "unadjusted" in draft.results  # Holm asks for both p-values
    assert "fewer than" not in draft.results
    assert "signific" not in draft.as_text().lower()
    assert any("similar shape" in item for item in draft.author_items)
    small = kruskal_manuscript_text(
        make_run(sizes={"ctrl": 4, "low": 8, "high": 8}),
        outcome="weight", factor="dose", unit_type="rat", app_version="0.1.0",
    )  # fmt: skip
    assert "fewer than 5 units" in small.results and "too many assignments" in small.results
    exact = kruskal_manuscript_text(
        make_run(sizes={"ctrl": 4, "low": 5, "high": 7}),
        outcome="weight", factor="dose", unit_type="rat", app_version="0.1.0",
    )  # fmt: skip
    assert "the p-value is exact: the proportion of all 1,441,440 ways" in exact.methods
    assert "given the tied values" not in exact.methods  # the stub has no ties
    assert "exact p < 0.001 (chi-squared approximation p" in exact.results
    assert "fewer than" not in exact.results


def test_tables_show_both_p_values_and_no_intervals():
    tables = {t.key: t for t in kruskal_tables(make_run())}
    assert list(tables) == ["test", "effects", "groups", "comparisons", "diagnostics"]
    test = tables["test"]
    assert test.headers[2:4] == ("Exact p", "Chi-squared p")
    assert test.rows[0][2][0] == "not computed" and "1.47e+07" in test.rows[0][2][1]
    assert "chi-squared approximation reported" in test.title
    exact = {t.key: t for t in kruskal_tables(make_run(sizes={"ctrl": 4, "low": 5, "high": 7}))}
    assert "exact p-value reported" in exact["test"].title
    assert exact["test"].rows[0][2][0] != "not computed"
    comparisons = tables["comparisons"]
    assert comparisons.headers == (
        "Comparison", "Mean-rank difference", "z", "Unadjusted p", "Holm-adjusted p"
    )  # fmt: skip
    assert len(comparisons.rows) == 3 and comparisons.rows[0][0][0] == "low − ctrl"
    assert not any("CI" in h or "interval" in h.lower() for t in tables.values() for h in t.headers)
