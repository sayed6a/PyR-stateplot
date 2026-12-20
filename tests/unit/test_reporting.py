"""Draft manuscript text: wording, formatting, and that it only repeats stored values."""

from __future__ import annotations

import dataclasses

import pytest

from pyr_stateplot.domain.analysis import (
    AnalysisConfiguration,
    AnalysisRun,
    ExecutionRecord,
    ExecutionStatus,
    PostHocMethod,
    ReviewStatus,
    VarianceModel,
    validate_configuration,
)
from pyr_stateplot.domain.reporting import format_df, format_number, format_p, manuscript_text
from pyr_stateplot.infrastructure.statistics.schemas import response_from_json
from tests.fixtures.analysis import reference_response

CONFIG = AnalysisConfiguration(
    experiment_id="e", dataset_version_id="v", mapping_id="m", unit_column_id="u",
    factor_name="group", group_column_id="g", outcome_column_id="o",
    levels=("Control", "Treatment_A", "Treatment_B"),
)  # fmt: skip
WELCH = dataclasses.replace(
    CONFIG, variance_model=VarianceModel.WELCH, posthoc=PostHocMethod.GAMES_HOWELL
)


def make_run(config=CONFIG, review=ReviewStatus.NOT_REVIEWED, with_result=True):
    result = response_from_json(reference_response()).to_result() if with_result else None
    execution = ExecutionRecord(
        "x", ExecutionStatus.COMPLETED, None, None, "R", "4.5.2", {}, 0, "t", "t", 0.1
    )
    return AnalysisRun("a", "n", 1, config, "t", review, None, execution, result)


def text(run):
    return manuscript_text(
        run, outcome="weight", factor="diet", unit_type="plant", app_version="0.1.0"
    )


@pytest.mark.parametrize(
    ("p", "expected"),
    [
        (0.0159, "p = 0.016"), (0.39, "p = 0.39"), (0.05, "p = 0.05"), (0.001, "p = 0.001"),
        (0.00099996, "p < 0.001"), (3.9e-8, "p < 0.001"), (0.0, "p < 0.001"),
        (0.996, "p > 0.99"), (1.0, "p > 0.99"),
    ],
)  # fmt: skip
def test_p_values(p, expected):
    assert format_p(p) == expected


def test_numbers():
    assert format_number(-0.3711) == "−0.3711" and format_number(10.0) == "10"
    assert format_df(15.0) == "15" and format_df(22.604) == "22.6"


def test_classical_text_repeats_the_stored_result():
    draft = text(make_run())
    assert "F test assuming equal variances" in draft.methods and "Tukey" in draft.methods
    assert "experimental unit was the plant" in draft.methods
    assert "n = 18: Control 6, Treatment_A 6, Treatment_B 6" in draft.methods
    assert "R 4.5.2 through PyR stateplot 0.1.0" in draft.methods
    assert "F(2, 15) = 61, p < 0.001" in draft.results
    assert "η² = 0.8905 (95% CI" in draft.results
    assert "Treatment_A − Control: 5 (95% CI 2.879 to 7.121), adjusted p < 0.001" in (draft.results)


def test_text_never_interprets():
    whole = text(make_run()).as_text().lower()
    assert "signific" not in whole and "proves" not in whole and "caused" not in whole


def test_welch_text_names_the_welch_procedures():
    draft = text(make_run(WELCH))
    assert "does not assume equal variances" in draft.methods
    assert "Games–Howell" in draft.methods and "Tukey" not in draft.methods
    assert "Welch's F(2, 15)" in draft.results


def test_review_status_and_author_items_are_visible():
    draft = text(make_run())
    assert "not been scientifically reviewed" in draft.as_text()
    assert "randomisation" in draft.as_text() and "blinded" in draft.as_text()
    assert text(make_run(review=ReviewStatus.ACCEPTED)).caution is None
    with pytest.raises(ValueError):
        text(make_run(with_result=False))


def test_stored_version_1_configurations_remain_classical():
    stored = CONFIG.to_dict()
    del stored["variance_model"]
    stored["configuration_version"] = 1
    assert AnalysisConfiguration.from_dict(stored) == CONFIG
    assert AnalysisConfiguration.from_dict(WELCH.to_dict()) == WELCH
    mixed = dataclasses.replace(CONFIG, variance_model=VarianceModel.WELCH)
    assert [i.code for i in validate_configuration(mixed)] == ["invalid_posthoc"]
