"""Two-way ANOVA without R: configuration, input checks, records, protocol schema,
consistency checks, draft text and display tables (M5 slice 2, ADR-021)."""

from __future__ import annotations

import dataclasses
import json
from collections import Counter

import pytest
from pydantic import ValidationError

from pyr_stateplot.domain.analysis import (
    AnalysisRun,
    ExecutionRecord,
    ExecutionStatus,
    ReviewStatus,
)
from pyr_stateplot.domain.analysis_records import configuration_from_dict, result_from_dict
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.two_way import (
    TWO_WAY_REFERENCES,
    SumsOfSquares,
    TwoWayConfiguration,
    TwoWayInput,
    check_two_way_consistency,
    check_two_way_input,
    validate_two_way_configuration,
)
from pyr_stateplot.domain.two_way_reporting import two_way_manuscript_text, two_way_tables
from pyr_stateplot.infrastructure.statistics.two_way_schemas import two_way_response_from_json
from tests.fixtures.analysis import two_way_response
from tests.fixtures.data_files import REPO_ROOT

A = ("ctrl", "drug")
B = ("dark", "light")


def config(**changes) -> TwoWayConfiguration:
    base = TwoWayConfiguration(
        experiment_id="e",
        dataset_version_id="v",
        mapping_id="m",
        unit_column_id="cu",
        factor_a="drug",
        factor_a_column_id="ca",
        levels_a=A,
        factor_b="light",
        factor_b_column_id="cb",
        levels_b=B,
        outcome_column_id="co",
        reference_a="ctrl",
        reference_b="dark",
    )
    return dataclasses.replace(base, **changes)


def codes(issues) -> list[str]:
    return [i.code for i in issues]


def rows(sizes=(2, 3, 2, 2)):
    units, a, b, y = [], [], [], []
    for (la, lb), n in zip(((x, z) for x in A for z in B), sizes, strict=True):
        for i in range(n):
            units.append(f"{la}-{lb}-{i}")
            a.append(la)
            b.append(lb)
            y.append(float(len(y)))
    return units, a, b, y


# --------------------------------------------------------------- configuration
def test_every_reference_is_in_the_catalogue():
    text = (REPO_ROOT / "docs" / "research" / "open_access_sources.json").read_text("utf-8")
    for key in TWO_WAY_REFERENCES:
        assert f'"{key}"' in text, key


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"alpha": 0.0}, "invalid_alpha"),
        ({"alpha": 0.7}, "invalid_alpha"),
        ({"levels_a": ("ctrl",)}, "invalid_levels"),
        ({"levels_b": ("dark", "dark")}, "invalid_levels"),
        ({"reference_b": "night"}, "invalid_reference"),
        ({"factor_b": "drug"}, "invalid_factors"),
        ({"levels_a": ("x", "x × y"), "levels_b": ("y × z", "z")}, "ambiguous_cells"),
    ],
)
def test_invalid_configurations_are_refused(changes, expected):
    assert expected in codes(validate_two_way_configuration(config(**changes)))


def test_configuration_round_trip_and_dispatch():
    cfg = config(sums_of_squares=SumsOfSquares.TYPE_III, alpha=0.1)
    stored = cfg.to_dict()
    assert stored["family"] == "two_way_anova"
    assert configuration_from_dict(json.loads(json.dumps(stored))) == cfg
    assert cfg.levels == ("ctrl × dark", "ctrl × light", "drug × dark", "drug × light")
    assert cfg.term_label("interaction") == "drug × light" and not cfg.welch
    with pytest.raises(ValueError, match="family"):
        configuration_from_dict({**stored, "family": "mystery"})


# ----------------------------------------------------------------- input checks
def test_valid_rows_become_the_staged_input():
    issues, data = check_two_way_input(config(), *rows())
    assert not [i for i in issues if i.severity is Severity.ERROR]
    assert isinstance(data, TwoWayInput) and len(data.values) == 9
    assert Counter(zip(data.levels_a, data.levels_b, strict=True))[("ctrl", "light")] == 3


@pytest.mark.parametrize(
    ("spoil", "code", "words"),
    [
        (lambda u, a, b, y: a.__setitem__(0, ""), "missing_group", "value for drug or light"),
        (lambda u, a, b, y: b.__setitem__(0, "dusk"), "unknown_group", "Combinations not in"),
        (lambda u, a, b, y: y.__setitem__(0, None), None, None),
        (lambda u, a, b, y: u.__setitem__(1, u[0]), None, None),
    ],
)
def test_bad_rows_are_refused_never_dropped(spoil, code, words):
    values = [list(x) for x in rows()]
    spoil(*values)
    issues, data = check_two_way_input(config(), *values)
    assert data is None
    errors = [i for i in issues if i.severity is Severity.ERROR]
    assert errors
    if code is not None:
        issue = next(i for i in errors if i.code == code)
        assert words in issue.message


def test_a_single_unit_combination_is_named_as_a_combination():
    issues, data = check_two_way_input(config(), *rows((2, 1, 2, 2)))
    assert data is None
    issue = next(i for i in issues if i.code == "insufficient_observations")
    assert "Combination(s) of levels with a single unit" in issue.message
    assert "ctrl × light" in issue.message


def test_an_undeclared_pair_never_takes_a_declared_combination_s_label():
    cfg = config(levels_a=("x", "w"), levels_b=("y × z", "v"), reference_a=None, reference_b=None)
    units = [f"U{i}" for i in range(9)]
    a = ["x", "x", "x", "x", "w", "w", "w", "w", "x × y"]
    b = ["y × z", "y × z", "v", "v", "y × z", "y × z", "v", "v", "z"]
    issues, data = check_two_way_input(cfg, units, a, b, [float(i) for i in range(9)])
    assert data is None and "unknown_group" in codes(issues)


# -------------------------------------------------------- schema and records
def response(sizes=None, ss="type_ii"):
    cells = [(x, z) for x in A for z in B]
    sizes = sizes or dict(zip(cells, (2, 3, 2, 2), strict=True))
    return two_way_response(list(A), list(B), sizes, ss)


def test_records_round_trip_and_dispatch():
    result = two_way_response_from_json(response()).to_result()
    stored = result.to_dict()
    assert stored["family"] == "two_way_anova"
    assert result_from_dict(json.loads(json.dumps(stored))) == result


@pytest.mark.parametrize(
    "spoil",
    [
        lambda r: r.update(terms=r["terms"][:2]),
        lambda r: r.update(effect_sizes=r["effect_sizes"][:2]),
        lambda r: r.update(cell_summaries=r["cell_summaries"][:3]),
        lambda r: r["terms"][0].update(p_value=1.2),
        lambda r: r["terms"][0].update(term="factor_c"),
        lambda r: r["cell_summaries"][0].update(n=1),
        lambda r: r["model"].update(formula="response ~ A"),
        lambda r: r.update(sums_of_squares="type_i"),
        lambda r: r.update(unexpected=True),
        lambda r: r.update(status="failed"),
    ],
)
def test_the_schema_rejects_incomplete_or_unknown_responses(spoil):
    raw = response()
    spoil(raw)
    with pytest.raises(ValidationError):
        two_way_response_from_json(raw)


def test_a_failed_response_carries_its_error():
    keep = ("protocol_version", "request_id", "analysis_id", "method_id", "environment")
    raw = {k: v for k, v in response().items() if k in keep}
    raw.update(status="failed", error={"type": "simpleError", "message": "no variation"})
    assert two_way_response_from_json(raw).error.message == "no variation"


# ----------------------------------------------------------- consistency checks
def staged():
    issues, data = check_two_way_input(config(), *rows())
    assert data is not None, issues
    return data


@pytest.mark.parametrize(
    ("spoil", "needle"),
    [
        (lambda r: r["sample_information"].update(n_total=8), "sample information"),
        (lambda r: r["sample_information"].update(balanced=True), "balance"),
        (lambda r: r.update(sums_of_squares="type_iii"), "not the type chosen"),
        (lambda r: r["terms"][2].update(df=2), "term degrees of freedom"),
        (lambda r: r["residual"].update(df=6), "residual degrees of freedom"),
        (lambda r: r["cell_summaries"].reverse(), "do not follow the configured levels"),
        (lambda r: r["cell_summaries"][1].update(n=2), "cell sizes"),
        (lambda r: r["terms"][1].update(f=9.0), "F of factor_b"),
        (lambda r: r["terms"][0].update(sum_sq=-1.0), "negative sum of squares"),
        (lambda r: r["effect_sizes"][0].update(value=1.5), "outside [0, 1]"),
        (lambda r: r["effect_sizes"][0].update(term="interaction"), "one partial eta squared"),
        (lambda r: r["effect_sizes"][0].update(conf_level=0.9), "confidence level"),
    ],
)
def test_spoiled_results_are_named(spoil, needle):
    raw = response()
    assert (
        check_two_way_consistency(config(), staged(), two_way_response_from_json(raw).to_result())
        == []
    )
    spoil(raw)
    problems = check_two_way_consistency(
        config(), staged(), two_way_response_from_json(raw).to_result()
    )
    assert any(needle in p for p in problems), problems


# ------------------------------------------------------------ text and tables
def run_for(result, cfg, review=ReviewStatus.NOT_REVIEWED) -> AnalysisRun:
    execution = ExecutionRecord(
        "x", ExecutionStatus.COMPLETED, None, None, "R", "4.5.2", {}, 0, "t", "t", 0.1
    )
    return AnalysisRun("a", "n", 1, cfg, "t", review, None, execution, result)


def test_draft_text_reports_every_term_with_its_effect_size_and_no_verdict():
    result = two_way_response_from_json(response()).to_result()
    text = two_way_manuscript_text(
        run_for(result, config()), outcome="height", unit_type="plant", app_version="0.test"
    )
    assert "factors drug (ctrl, drug) and light (dark, light)" in text.methods
    assert "Type II sums of squares" in text.methods
    assert "n = 9; unbalanced: ctrl × dark 2, ctrl × light 3" in text.methods
    assert "No pairwise comparisons were computed" in text.methods
    assert "drug: F(1, 5) = 2, p = 0.2, partial η² = " in text.results
    assert "drug × light: F(1, 5)" in text.results
    assert "averages over the levels of the other factor" in text.results
    assert "significant" not in text.as_text().lower()
    assert text.caution is not None
    assert any("sums of squares" in item for item in text.author_items)
    accepted = two_way_manuscript_text(
        run_for(result, config(), ReviewStatus.ACCEPTED), outcome="height", unit_type="plant",
        app_version="0.test",
    )  # fmt: skip
    assert accepted.caution is None


def test_tables_show_the_anova_effects_cells_and_diagnostics():
    raw = response(ss="type_iii")
    raw["diagnostics"] = [
        {
            "diagnostic_id": "brown_forsythe",
            "label": "Brown-Forsythe",
            "computed": False,
            "statistic_name": None,
            "statistic": None,
            "df": [],
            "p_value": None,
            "note": "Not computed: two units",
        }
    ]
    result = two_way_response_from_json(raw).to_result()
    cfg = config(sums_of_squares=SumsOfSquares.TYPE_III)
    tables = {t.key: t for t in two_way_tables(run_for(result, cfg))}
    assert list(tables) == ["anova", "effects", "cells", "diagnostics"]
    assert tables["anova"].title.startswith("Two-way ANOVA (Type III sums of squares, unbalanced")
    assert [r[0][0] for r in tables["anova"].rows] == ["drug", "light", "drug × light", "Residual"]
    assert tables["anova"].rows[0][4] == ("2", "2.0")  # rounded text, exact value in the tip
    assert tables["cells"].headers[:2] == ("drug", "light")
    assert tables["diagnostics"].rows[0][1][0] == "not computed"
    assert two_way_tables(dataclasses.replace(run_for(result, cfg), result=None)) == []
    with pytest.raises(ValueError, match="two-way"):
        two_way_manuscript_text(
            dataclasses.replace(run_for(result, cfg), result=None),
            outcome="x", unit_type="plant", app_version="0",
        )  # fmt: skip
