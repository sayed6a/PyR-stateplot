"""Two-group comparisons without R: configuration, input checks, records, protocol schema,
consistency checks and draft text (M5, ADR-020)."""

from __future__ import annotations

import dataclasses
import math

import pytest
from pydantic import ValidationError

from pyr_stateplot.domain.analysis import (
    AnalysisConfiguration,
    AnalysisMethod,
    AnalysisResult,
    AnalysisRun,
    AnovaInput,
    ExecutionRecord,
    ExecutionStatus,
    ReviewStatus,
)
from pyr_stateplot.domain.analysis_records import configuration_from_dict, result_from_dict
from pyr_stateplot.domain.comparison_reporting import comparison_manuscript_text
from pyr_stateplot.domain.comparisons import (
    COMPARISON_REFERENCES,
    EFFECT_SIZE_DESCRIPTIONS,
    METHOD_DESCRIPTIONS,
    METHOD_LABELS,
    ComparisonConfiguration,
    MissingOutcomePolicy,
    PairedInput,
    check_comparison_consistency,
    check_paired_input,
    check_two_sample_input,
    validate_comparison_configuration,
)
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.infrastructure.statistics.comparison_schemas import (
    comparison_response_from_json,
)
from tests.fixtures.analysis import comparison_response
from tests.fixtures.data_files import REPO_ROOT

LEVELS = ("before", "after")


def config(method=AnalysisMethod.WELCH_T, **changes) -> ComparisonConfiguration:
    paired = method in (AnalysisMethod.PAIRED_T, AnalysisMethod.WILCOXON_SIGNED_RANK)
    base = ComparisonConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_name="time",
        group_column_id="cg",
        outcome_column_id="co",
        levels=LEVELS,
        method=method,
        reference_level="before",
        pairing="same_unit" if paired else None,
    )
    return dataclasses.replace(base, **changes)


def codes(issues) -> list[str]:
    return [i.code for i in issues]


# --------------------------------------------------------------- configuration
def test_every_method_is_described_and_cited_from_the_catalogue():
    import json

    catalogue = json.loads(
        (REPO_ROOT / "docs" / "research" / "open_access_sources.json").read_text("utf-8")
    )
    text = json.dumps(catalogue)
    for key in COMPARISON_REFERENCES:
        assert f'"{key}"' in text, key
    for method in METHOD_LABELS:
        assert method in METHOD_DESCRIPTIONS and method in EFFECT_SIZE_DESCRIPTIONS


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"alpha": 0.0}, "invalid_alpha"),
        ({"alpha": 0.6}, "invalid_alpha"),
        ({"levels": ("a", "b", "c")}, "invalid_levels"),
        ({"levels": ("a", "a")}, "invalid_levels"),
        ({"reference_level": "x"}, "invalid_reference"),
        ({"pairing": "same_unit"}, "invalid_pairing"),
        (
            {"missing_outcome_policy": MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS},
            "unsupported_missing_policy",
        ),
        ({"method": AnalysisMethod.ONE_WAY_ANOVA}, "invalid_method"),
    ],
)
def test_invalid_two_sample_configurations_are_refused(changes, expected):
    assert expected in codes(validate_comparison_configuration(config(**changes)))


def test_paired_configurations_need_a_consistent_pairing():
    assert codes(validate_comparison_configuration(config(AnalysisMethod.PAIRED_T))) == []
    assert codes(
        validate_comparison_configuration(config(AnalysisMethod.PAIRED_T, pairing=None))
    ) == ["invalid_pairing"]
    matched = config(AnalysisMethod.PAIRED_T, pairing="matched_units")
    assert codes(validate_comparison_configuration(matched)) == ["invalid_pairing"]
    matched = dataclasses.replace(matched, pair_column_id="cp")
    assert codes(validate_comparison_configuration(matched)) == []


def test_configuration_round_trip_and_dispatch():
    for method in METHOD_LABELS:
        original = config(method)
        data = original.to_dict()
        assert data["family"] == "two_group_comparison"
        assert configuration_from_dict(data) == original
    anova = AnalysisConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_name="g",
        group_column_id="cg",
        outcome_column_id="co",
        levels=("a", "b", "c"),
    )
    assert configuration_from_dict(anova.to_dict()) == anova


# ------------------------------------------------------------------ two sample
def test_two_sample_input_follows_the_anova_rules():
    issues, data = check_two_sample_input(
        config(), ["U1", "U2", "U3", "U4"], ["before", "before", "after", "after"], [1, 2, 3, 4.5]
    )
    assert issues == [] and data == AnovaInput(
        ("U1", "U2", "U3", "U4"), ("before", "before", "after", "after"), (1.0, 2.0, 3.0, 4.5)
    )
    issues, data = check_two_sample_input(
        config(), ["U1", "U1", "U3", "U4"], ["before", "before", "after", "after"], [1, 2, 3, None]
    )
    assert data is None
    assert {"duplicate_unit_rows", "missing_outcome"} <= set(codes(issues))


# ----------------------------------------------------------------------- paired
SAME_UNIT = {
    "units": ["S1", "S1", "S2", "S2", "S3", "S3"],
    "conditions": ["before", "after"] * 3,
    "outcomes": [1.0, 2.0, 3.0, 5.0, 4.0, 4.5],
}


def test_same_unit_pairs_are_built_in_level_order():
    rows = SAME_UNIT
    shuffled = [5, 4, 3, 2, 1, 0]
    issues, data = check_paired_input(
        config(AnalysisMethod.PAIRED_T),
        [rows["units"][i] for i in shuffled],
        [rows["conditions"][i] for i in shuffled],
        [rows["outcomes"][i] for i in shuffled],
    )
    assert issues == []
    assert sorted(zip(data.pair_ids, data.first, data.second, strict=True)) == [
        ("S1", 1.0, 2.0),
        ("S2", 3.0, 5.0),
        ("S3", 4.0, 4.5),
    ]
    assert data.first_units == data.pair_ids == data.second_units
    assert data.excluded_pairs == ()


def test_incomplete_pairs_are_refused_unless_leaving_them_out_was_chosen():
    units = [*SAME_UNIT["units"], "S4", "S5", "S5"]
    conditions = [*SAME_UNIT["conditions"], "before", "before", "after"]
    outcomes = [*SAME_UNIT["outcomes"], 7.0, 1.0, None]
    issues, data = check_paired_input(config(AnalysisMethod.PAIRED_T), units, conditions, outcomes)
    assert data is None and codes(issues) == ["incomplete_pairs"]
    assert "S4, S5" in issues[0].message and "never dropped silently" in issues[0].message

    chosen = config(
        AnalysisMethod.WILCOXON_SIGNED_RANK,
        missing_outcome_policy=MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS,
    )
    issues, data = check_paired_input(chosen, units, conditions, outcomes)
    assert codes(issues) == ["incomplete_pairs_excluded"]
    assert issues[0].severity is Severity.WARNING
    assert data.excluded_pairs == ("S4", "S5") and len(data.pair_ids) == 3


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda u, c, o: (u + ["S1"], c + ["after"], o + [9.0]), "duplicate_measurement"),
        (lambda u, c, o: (u + [None], c + ["after"], o + [9.0]), "missing_unit_id"),
        (lambda u, c, o: (u + ["S9"], c + [None], o + [9.0]), "missing_group"),
        (lambda u, c, o: (u + ["S9"], c + ["later"], o + [9.0]), "unknown_group"),
        (lambda u, c, o: (u, c, o[:-1] + [math.inf]), "invalid_outcome"),
        (lambda u, c, o: (u[:2], c[:2], o[:2]), "insufficient_observations"),
    ],
)
def test_paired_input_refusals(change, expected):
    units, conditions, outcomes = change(
        list(SAME_UNIT["units"]), list(SAME_UNIT["conditions"]), list(SAME_UNIT["outcomes"])
    )
    issues, data = check_paired_input(config(AnalysisMethod.PAIRED_T), units, conditions, outcomes)
    assert data is None and expected in codes(issues)


def test_matched_pairs_use_the_pair_column():
    matched = config(AnalysisMethod.PAIRED_T, pairing="matched_units", pair_column_id="cp")
    units = ["A1", "B1", "A2", "B2", "A3", "B3"]
    conditions = ["before", "after"] * 3
    pairs = ["M1", "M1", "M2", "M2", "M3", "M3"]
    issues, data = check_paired_input(matched, units, conditions, [1, 2, 3, 4, 5, 7], pairs)
    assert issues == [] and data.pair_ids == ("M1", "M2", "M3")
    assert data.first_units == ("A1", "A2", "A3") and data.second_units == ("B1", "B2", "B3")

    issues, data = check_paired_input(matched, units, conditions, [1, 2, 3, 4, 5, 7], None)
    assert codes(issues) == ["missing_pair_column"]
    issues, _ = check_paired_input(
        matched, ["A1", "A1", *units[2:]], conditions, [1, 2, 3, 4, 5, 7], pairs
    )
    assert "duplicate_unit_rows" in codes(issues)
    issues, _ = check_paired_input(
        matched, units, conditions, [1, 2, 3, 4, 5, 7], ["M1", None, *pairs[2:]]
    )
    assert "missing_pair" in codes(issues)


# ----------------------------------------------------------- schema and records
def response(method="welch_t", paired=False, sizes=None):
    sizes = sizes or {"before": 3, "after": 3}
    return comparison_response(method, list(LEVELS), sizes, paired)


def test_records_round_trip_and_dispatch():
    for method, paired in [("welch_t", False), ("wilcoxon_signed_rank", True)]:
        result = comparison_response_from_json(response(method, paired)).to_result()
        stored = result.to_dict()
        assert stored["family"] == "two_group_comparison"
        assert result_from_dict(stored) == result
    assert isinstance(result_from_dict(_anova_result_dict()), AnalysisResult)


def _anova_result_dict():
    from pyr_stateplot.infrastructure.statistics.schemas import response_from_json
    from tests.fixtures.analysis import reference_response

    return response_from_json(reference_response()).to_result().to_dict()


@pytest.mark.parametrize(
    "spoil",
    [
        lambda r: r.pop("estimate"),
        lambda r: r.update(group_summaries=r["group_summaries"][:1]),
        lambda r: r.update(
            difference_summary={"n": 3, "mean": 1, "sd": 1, "median": 1, "zero_differences": 0}
        ),  # fmt: skip
        lambda r: r["test"].update(df=None),
        lambda r: r["test"].update(p_value=1.5),
        lambda r: r["test"].update(p_value_method="bootstrap"),
        lambda r: r["effect_sizes"][0].update(name="eta_squared"),
        lambda r: r.update(unexpected=True),
        lambda r: r.update(status="failed"),
    ],
)
def test_the_schema_rejects_incomplete_or_unknown_responses(spoil):
    raw = response()
    spoil(raw)
    with pytest.raises(ValidationError):
        comparison_response_from_json(raw)


def test_a_failed_response_carries_its_error():
    raw = {
        key: value
        for key, value in response().items()
        if key in ("protocol_version", "request_id", "analysis_id", "method_id", "environment")
    }
    raw.update(status="failed", error={"type": "simpleError", "message": "constant data"})
    assert comparison_response_from_json(raw).error.message == "constant data"


# ----------------------------------------------------------- consistency checks
def two_sample_data():
    return AnovaInput(("U1", "U2", "U3", "U4", "U5", "U6"), ("before",) * 3 + ("after",) * 3,
                      (1.0, 2.0, 3.0, 4.0, 5.0, 6.0))  # fmt: skip


def test_a_consistent_result_passes_and_spoiled_ones_are_named():
    raw = response("student_t")
    raw["test"]["df"] = 4.0
    result = comparison_response_from_json(raw).to_result()
    cfg = config(AnalysisMethod.STUDENT_T)
    assert check_comparison_consistency(cfg, two_sample_data(), result) == []

    def problems(**changes):
        return " | ".join(
            check_comparison_consistency(
                cfg, two_sample_data(), dataclasses.replace(result, **changes)
            )
        )

    assert "degrees of freedom" in problems(test=dataclasses.replace(result.test, df=5.0))
    assert "outside its interval" in problems(
        estimate=dataclasses.replace(result.estimate, value=9.0)
    )
    assert "sample information" in problems(n_total=7)
    assert "follow the configured levels" in problems(
        group_summaries=tuple(reversed(result.group_summaries))
    )
    assert "effect sizes" in problems(effect_sizes=result.effect_sizes[:1])
    assert "expected student_t" in problems(
        test=dataclasses.replace(result.test, test_name="welch_t")
    )
    assert "confidence level" in problems(
        estimate=dataclasses.replace(result.estimate, conf_level=0.9)
    )


def test_paired_consistency_checks_the_pairs_and_the_exclusions():
    data = PairedInput(("S1", "S2", "S3"), ("S1", "S2", "S3"), ("S1", "S2", "S3"),
                       (1.0, 2.0, 3.0), (2.0, 2.5, 5.0), ("S4",))  # fmt: skip
    raw = response("paired_t", paired=True)
    raw["test"]["df"] = 2.0
    raw["sample_information"]["experimental_units"] = 3
    result = comparison_response_from_json(raw).to_result()
    cfg = config(AnalysisMethod.PAIRED_T)
    assert "left out do not match" in " ".join(check_comparison_consistency(cfg, data, result))
    result = dataclasses.replace(result, excluded_pairs=("S4",))
    assert check_comparison_consistency(cfg, data, result) == []
    spoiled = dataclasses.replace(result, pairs=4)
    assert "sample information" in " ".join(check_comparison_consistency(cfg, data, spoiled))


# -------------------------------------------------------------------- draft text
def run_for(result, cfg, review=ReviewStatus.NOT_REVIEWED) -> AnalysisRun:
    execution = ExecutionRecord(
        "x", ExecutionStatus.COMPLETED, None, None, "R", "4.5.2", {}, 0, "t", "t", 0.1
    )
    return AnalysisRun("a", "n", 1, cfg, "t", review, None, execution, result)


def test_draft_text_reports_the_estimate_interval_and_sample():
    raw = response("welch_t")
    result = comparison_response_from_json(raw).to_result()
    text = comparison_manuscript_text(
        run_for(result, config()), outcome="weight", factor="time", unit_type="mouse",
        app_version="0.test",
    )  # fmt: skip
    assert "Welch's t-test" in text.methods and "after − before" in text.methods
    assert "n = 6: before 3, after 3" in text.methods
    assert "95% CI 0.1 to 1.9" in text.results and "t(10) = 2.5, p = 0.03" in text.results
    assert text.caution is not None and "significant" not in text.as_text()

    raw = response("wilcoxon_signed_rank", paired=True)
    result = dataclasses.replace(
        comparison_response_from_json(raw).to_result(), excluded_pairs=("S9",)
    )
    paired = comparison_manuscript_text(
        run_for(result, config(AnalysisMethod.WILCOXON_SIGNED_RANK), ReviewStatus.ACCEPTED),
        outcome="weight", factor="time", unit_type="mouse", app_version="0.test",
    )  # fmt: skip
    assert "1 pair(s) without a value under both conditions were left out" in paired.methods
    assert "the independent unit was the mouse (n = 3)." in paired.methods
    assert "complete-case analysis" in paired.author_items[-1]
    assert len(text.author_items) == len(paired.author_items) - 1
    assert "Median weight" in paired.results and "V = 2.5, p = 0.03 (exact)" in paired.results
    assert paired.caution is None
