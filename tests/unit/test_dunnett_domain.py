"""Dunnett's comparisons with a control in the one-way family (M5 slice 3, ADR-022)."""

from __future__ import annotations

import copy
import dataclasses

import pytest
from pydantic import ValidationError

from pyr_stateplot.domain.analysis import (
    Alternative,
    AnalysisConfiguration,
    AnovaInput,
    PostHocMethod,
    VarianceModel,
    check_result_consistency,
    comparisons_heading,
    one_way_method_label,
    validate_configuration,
)
from pyr_stateplot.domain.graph import AnnotationKind, AnnotationSpec, build_drawing, legend_text
from pyr_stateplot.domain.reporting import limits_text, show_number
from pyr_stateplot.infrastructure.statistics.schemas import response_from_json
from pyr_stateplot.interfaces.jsonl.views import run_view
from tests.fixtures.analysis import reference_response
from tests.unit.test_graph_domain import MEANS, OVERALL, REFERENCE, X, Y, linked_run
from tests.unit.test_reporting import CONFIG, text

DUNNETT = dataclasses.replace(CONFIG, reference_level="Control", posthoc=PostHocMethod.DUNNETT)
DETAILS = {
    "control": "Control",
    "alternative": "two_sided",
    "critical_value": 2.4401,
    "statistics": [5.0, 9.0],
    "probability_method": "product-correlation double integral",
    "cross_check": {
        "engine": "mvtnorm::pmvt",
        "mvtnorm_version": "1.5-0",
        "algorithm": "GenzBretz(maxpts = 1e6, abseps = 1e-04)",
        "seed": 20261213,
        "max_abs_difference": 1e-6,
        "max_error_estimate": 1e-5,
    },
}


def dunnett_response() -> dict:
    """The reference fixture's response with Dunnett's two comparisons with Control."""
    raw = copy.deepcopy(reference_response())
    raw["model"]["posthoc"] = "Dunnett"
    raw["model"]["dunnett"] = DETAILS
    raw["comparisons"] = [c | {"df": 15} for c in raw["comparisons"] if c["group_a"] == "Control"]
    return raw


def data() -> AnovaInput:
    groups = [g for g in CONFIG.levels for _ in range(6)]
    return AnovaInput(tuple(f"u{i}" for i in range(18)), tuple(groups), (1.0,) * 18)


def codes(issues):
    return [i.code for i in issues]


def test_dunnett_needs_the_equal_variance_model_and_a_control_first():
    assert validate_configuration(DUNNETT) == []
    assert codes(validate_configuration(dataclasses.replace(DUNNETT, reference_level=None))) == [
        "no_control"
    ]
    # a reference level that is not first: never relabelled, refused
    assert codes(
        validate_configuration(dataclasses.replace(DUNNETT, reference_level="Treatment_A"))
    ) == ["no_control"]
    welch = dataclasses.replace(DUNNETT, variance_model=VarianceModel.WELCH)
    assert codes(validate_configuration(welch)) == ["invalid_posthoc"]
    issue = validate_configuration(dataclasses.replace(DUNNETT, reference_level=None))[0]
    assert "reference level" in issue.user_action and "Tukey" in issue.user_action


def test_configuration_round_trip_and_descriptions():
    stored = DUNNETT.to_dict()
    assert stored["posthoc"] == "dunnett"
    assert (
        "control" in stored["posthoc_description"]
        and "1 - alpha" in (stored["posthoc_description"])
    )
    assert "mvtnorm" in stored["posthoc_precision_note"]
    assert "dunnett-1955" in stored["references"]
    assert AnalysisConfiguration.from_dict(stored) == DUNNETT
    assert comparisons_heading(DUNNETT) == "Dunnett comparisons with the control (Control)"
    assert comparisons_heading(CONFIG) == "Tukey HSD comparisons"
    assert one_way_method_label(DUNNETT) == "Classical F test with Dunnett (control: Control)"


def test_consistency_expects_each_group_against_the_control():
    result = response_from_json(dunnett_response()).to_result()
    assert check_result_consistency(DUNNETT, data(), result) == []
    # the same result read as Tukey: wrong procedure and missing pairs
    problems = check_result_consistency(CONFIG, data(), result)
    assert any("Dunnett, not stats::TukeyHSD" in p for p in problems)
    assert any("differ from the expected" in p for p in problems)
    tukey = response_from_json(reference_response()).to_result()
    problems = check_result_consistency(DUNNETT, data(), tukey)
    assert any("differ from the expected" in p for p in problems)
    wrong_df = dataclasses.replace(
        result, comparisons=tuple(dataclasses.replace(c, df=14) for c in result.comparisons)
    )
    assert any("15 df" in p for p in check_result_consistency(DUNNETT, data(), wrong_df))


def test_schema_ties_the_details_to_dunnett():
    raw = dunnett_response()
    del raw["model"]["dunnett"]
    with pytest.raises(ValidationError, match="Dunnett details"):
        response_from_json(raw)
    tukey = reference_response()
    tukey["model"]["dunnett"] = DETAILS
    with pytest.raises(ValidationError, match="Dunnett details"):
        response_from_json(tukey)
    stored = response_from_json(reference_response()).to_result().model
    assert "dunnett" not in stored  # Tukey results keep their stored shape


def test_draft_text_names_the_control_and_the_family():
    run = dataclasses.replace(
        linked_run(DUNNETT), result=response_from_json(dunnett_response()).to_result()
    )
    draft = text(run)
    assert "Dunnett's two-sided comparisons of each group with the control group (Control)" in (
        draft.methods
    )
    assert "differences from Control are adjusted for all 2 comparisons" in draft.methods
    assert "Tukey" not in draft.methods
    assert "Differences from Control: Treatment_A − Control" in draft.results
    assert "signific" not in draft.as_text().lower()


def test_legend_names_dunnett_and_the_control():
    run = dataclasses.replace(
        linked_run(DUNNETT), result=response_from_json(dunnett_response()).to_result()
    )
    pairs = tuple(
        AnnotationSpec(AnnotationKind.PAIRWISE_P, REFERENCE, "Control", level)
        for level in ("Treatment_A", "Treatment_B")
    )
    spec = dataclasses.replace(MEANS, annotations=(OVERALL, *pairs))
    drawing = build_drawing(spec, X, Y, run, 1).drawing
    legend = legend_text(spec, drawing, run, "plant")
    assert "Dunnett, adjusted for the 2 comparisons with the control (Control)" in legend
    assert "pairwise" not in legend


# ------------------------------------------------------------- one-sided (dunnett-1955)
GREATER = dataclasses.replace(DUNNETT, alternative=Alternative.GREATER)
LESS = dataclasses.replace(DUNNETT, alternative=Alternative.LESS)


def one_sided_response(alternative: str) -> dict:
    """Dunnett's response with the open side of every interval null, as R writes it."""
    raw = dunnett_response()
    raw["model"]["dunnett"] = DETAILS | {"alternative": alternative}
    open_side = "ci_upper" if alternative == "greater" else "ci_lower"
    for c in raw["comparisons"]:
        c[open_side] = None
    return raw


def one_sided_run(config, alternative):
    result = response_from_json(one_sided_response(alternative)).to_result()
    return dataclasses.replace(linked_run(config), result=result)


def test_a_direction_is_checked_and_needs_dunnett():
    assert validate_configuration(GREATER) == validate_configuration(LESS) == []
    tukey = dataclasses.replace(CONFIG, alternative=Alternative.GREATER)
    assert codes(validate_configuration(tukey)) == ["one_sided_needs_dunnett"]
    unknown = dataclasses.replace(DUNNETT, alternative="sideways")
    assert codes(validate_configuration(unknown)) == ["invalid_alternative"]


def test_the_direction_is_stored_for_dunnett_only():
    stored = GREATER.to_dict()
    assert stored["alternative"] == "greater"
    assert AnalysisConfiguration.from_dict(stored) == GREATER
    assert "alternative" not in CONFIG.to_dict()  # other stored configurations unchanged
    assert DUNNETT.to_dict()["alternative"] == "two_sided"
    older = {k: v for k, v in DUNNETT.to_dict().items() if k != "alternative"}
    assert AnalysisConfiguration.from_dict(older).alternative is Alternative.TWO_SIDED
    assert comparisons_heading(LESS) == (
        "Dunnett comparisons with the control (Control, one-sided, less than the control)"
    )
    assert one_way_method_label(GREATER) == (
        "Classical F test with Dunnett (control: Control; one-sided, greater than the control)"
    )


@pytest.mark.parametrize(("config", "side"), [(GREATER, "greater"), (LESS, "less")])
def test_one_sided_limits_are_null_on_the_open_side(config, side):
    result = response_from_json(one_sided_response(side)).to_result()
    assert check_result_consistency(config, data(), result) == []
    for c in result.comparisons:
        assert (c.ci_lower is None) is (side == "less")
        assert (c.ci_upper is None) is (side == "greater")
    # the same result read under another direction is refused
    problems = check_result_consistency(DUNNETT, data(), result)
    assert any(f"are {side}, not two_sided" in p for p in problems)
    assert any("limits do not match the direction" in p for p in problems)


def test_the_schema_refuses_limits_that_do_not_match_the_direction():
    two_sided = dunnett_response()
    two_sided["comparisons"][0]["ci_upper"] = None
    with pytest.raises(ValidationError, match="do not match two_sided"):
        response_from_json(two_sided)
    wrong_side = one_sided_response("greater")
    wrong_side["comparisons"][1]["ci_upper"], wrong_side["comparisons"][1]["ci_lower"] = 1.0, None
    with pytest.raises(ValidationError, match="do not match greater"):
        response_from_json(wrong_side)
    tukey = reference_response()
    tukey["comparisons"][0]["ci_lower"] = None
    with pytest.raises(ValidationError, match="do not match two_sided"):
        response_from_json(tukey)


def test_an_open_limit_is_shown_as_infinite_and_never_as_a_number():
    assert limits_text(None, 2.5) == "−∞ to 2.5"
    assert limits_text(1.25, None, show_number) == "1.25 to ∞"
    assert limits_text(-1.0, 2.0) == "−1 to 2"
    run = one_sided_run(GREATER, "greater")
    table = next(t for t in run_view(run)["tables"] if t["title"].startswith("Dunnett"))
    assert all(row[2].endswith(" to ∞") for row in table["rows"])
    assert "one-sided, greater than the control" in table["title"]


@pytest.mark.parametrize(
    ("config", "side", "limit"),
    [(GREATER, "greater", "one-sided lower confidence limit"), (LESS, "less", "upper")],
)
def test_draft_text_states_the_direction_and_the_one_limit(config, side, limit):
    draft = text(one_sided_run(config, side))
    assert "Dunnett's one-sided comparisons of each group with the control group" in (draft.methods)
    assert f"set before the run, was that a group mean is {side} than the control mean" in (
        draft.methods
    )
    assert limit in draft.results
    assert " to " not in draft.results.split("Differences from Control:")[1]
    assert "None" not in draft.as_text() and "inf" not in draft.as_text()


def test_legend_states_the_direction():
    run = one_sided_run(LESS, "less")
    pairs = tuple(
        AnnotationSpec(AnnotationKind.PAIRWISE_P, REFERENCE, "Control", level)
        for level in ("Treatment_A", "Treatment_B")
    )
    spec = dataclasses.replace(MEANS, annotations=(OVERALL, *pairs))
    drawing = build_drawing(spec, X, Y, run, 1).drawing
    legend = legend_text(spec, drawing, run, "plant")
    assert "Dunnett (one-sided, less than the control), adjusted for the 2 comparisons" in legend
