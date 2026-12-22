"""Descriptive statistics without R: input checks, consistency, records and text (ADR-024)."""

from __future__ import annotations

import dataclasses
import math

import pytest

from pyr_stateplot.domain.analysis_records import configuration_from_dict, result_from_dict
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    SeriesKind,
    Summary,
    check_descriptives_consistency,
    combination_labels,
    describe_groups,
    describe_pairs,
    describe_repeated,
    describe_variables,
    quantile_type7,
    repeated_labels,
)
from pyr_stateplot.infrastructure.statistics.descriptives_schemas import (
    descriptives_response_from_json,
)
from tests.fixtures.analysis import descriptives_response

GROUP, CONDITION = SeriesKind.GROUP, SeriesKind.CONDITION


def config(series=(("a", GROUP), ("b", GROUP)), **changes) -> DescriptivesConfiguration:
    base = DescriptivesConfiguration(
        "e", "v", "m", "c0", "independent_groups", (("c2", "response"),),
        (("group", "c1", ("a", "b")),), series,
    )  # fmt: skip
    return dataclasses.replace(base, **changes)


PAIRED = config(
    (("a", CONDITION), ("b", CONDITION), ("b − a", SeriesKind.DIFFERENCE)), design_type="paired"
)


def codes(issues):
    return [i.code for i in issues]


def test_missing_values_are_counted_in_their_group_and_never_dropped():
    issues, data = describe_groups(
        config(), ["u1", "u2", "u3", "u4"], ["a", "a", "b", "b"], [1.0, None, 3, 5.0]
    )
    assert codes(issues) == ["missing_values_stated"] and "a: 1 of 2" in issues[0].message
    assert data.independent_units == 4
    assert [(s.present, s.missing) for s in data.series] == [((1.0,), 1), ((3.0, 5.0), 0)]


def test_a_group_without_units_is_shown_as_empty():
    issues, data = describe_groups(config(), ["u1"], ["a"], [1.0])
    assert issues == [] and data.series[1].values == ()


@pytest.mark.parametrize(
    ("units", "labels", "values", "code"),
    [
        (["u1", "u1"], ["a", "b"], [1, 2], "duplicate_unit_rows"),
        (["u1", " "], ["a", "b"], [1, 2], "missing_unit_id"),
        (["u1", "u2"], ["a", None], [1, 2], "unknown_group"),
        (["u1", "u2"], ["a", "b"], [1, "x"], "invalid_value"),
        (["u1", "u2"], ["a", "b"], [1, math.inf], "invalid_value"),
        (["u1", "u2"], ["a", "b"], [1, 2**53 + 1], "invalid_value"),
        (["u1", "u2"], ["a", "b"], [None, None], "no_values"),
    ],
)
def test_unusable_rows_are_refused(units, labels, values, code):
    issues, data = describe_groups(config(), units, labels, values)
    assert code in codes(issues) and data is None


def test_settings_are_checked():
    for bad, code in (({"alpha": 0.0}, "invalid_alpha"), ({"summary": "mode"}, "invalid_summary")):
        issues, data = describe_groups(config(**bad), ["u1"], ["a"], [1.0])
        assert code in codes(issues) and data is None


def test_differences_use_complete_pairs_and_keep_the_others_visible():
    issues, data = describe_pairs(
        PAIRED,
        ["m1", "m1", "m2", "m2", "m3"],
        ["b", "a", "a", "b", "a"],  # rows in any order; m3 has no second row at all
        [5.0, 3.0, 4.0, None, 7.0],
    )
    first, second, difference = data.series
    assert data.independent_units == 3
    assert (first.present, first.missing) == ((3.0, 4.0, 7.0), 0)
    assert (second.present, second.missing) == ((5.0,), 2)
    assert (difference.values, difference.missing) == ((2.0, None, None), 2)
    assert "missing_values_stated" in codes(issues)


def test_matched_pairs_count_pairs_and_need_one_unit_per_condition():
    units, conditions = ["u1", "u2", "u3", "u4"], ["a", "b", "a", "b"]
    _, data = describe_pairs(PAIRED, units, conditions, [1, 2, 3, 5], ["p1", "p1", "p2", "p2"])
    assert data.independent_units == 2 and data.series[2].present == (1.0, 2.0)
    issues, data = describe_pairs(
        PAIRED, units, ["a", "a", "a", "b"], [1, 2, 3, 5], ["p1", "p1", "p2", "p2"]
    )
    assert "duplicate_unit_rows" in codes(issues) and data is None
    issues, data = describe_pairs(PAIRED, units, conditions, [1, 2, 3, 5], ["p1", None, "p2", "p2"])
    assert "missing_pair" in codes(issues) and data is None


def test_a_unit_measured_twice_under_a_condition_is_refused():
    issues, data = describe_pairs(PAIRED, ["m1", "m1"], ["a", "a"], [1, 2])
    assert "under a condition" in issues[0].message and data is None
    issues, _ = describe_pairs(PAIRED, ["m1", "m1"], ["a", "c"], [1, 2])
    assert "unknown_group" in codes(issues)


def repeated_config(treatments=("A", "B")):
    times = ("0", "7")
    factors = (("day", "c1", times),) + ((("diet", "c2", treatments),) if treatments else ())
    labels = repeated_labels(times, treatments)
    return config(
        tuple((label, SeriesKind.TIME) for label in labels.values()),
        design_type="repeated_measures", factors=factors,
    )  # fmt: skip


def test_each_unit_counts_once_at_each_time_and_a_missing_time_is_missing():
    units = ["u1", "u1", "u2", "u3", "u3"]
    issues, data = describe_repeated(
        repeated_config(), units, ["0", "7", "0", "0", "7"], [1, 2, 3, 5, 8],
        ["A", "A", "A", "B", "B"],
    )  # fmt: skip
    assert codes(issues) == ["missing_values_stated"] and data.independent_units == 3
    found = [(s.label, s.unit_ids, s.values) for s in data.series]
    assert found == [
        ("A × 0", ("u1", "u2"), (1.0, 3.0)), ("A × 7", ("u1", "u2"), (2.0, None)),
        ("B × 0", ("u3",), (5.0,)), ("B × 7", ("u3",), (8.0,)),
    ]  # fmt: skip
    issues, data = describe_repeated(repeated_config(()), ["u1", "u2"], ["7", "0"], [4, 6])
    assert [(s.label, s.values) for s in data.series] == [("0", (None, 6.0)), ("7", (4.0, None))]


@pytest.mark.parametrize(
    "units, times, treatments, code",
    [
        (["u1", "u1"], ["0", "0"], ["A", "A"], "duplicate_unit_rows"),
        (["u1", "u1"], ["0", "7"], ["A", "B"], "unknown_group"),  # two treatments
        (["u1"], ["3"], ["A"], "unknown_group"),  # a time outside the design
        (["u1"], ["0"], ["C"], "unknown_group"),  # a treatment outside the design
        ([None], ["0"], ["A"], "missing_unit_id"),
    ],
)
def test_rows_that_do_not_fit_a_repeated_measures_design_are_refused(
    units, times, treatments, code
):
    issues, data = describe_repeated(repeated_config(), units, times, [1] * len(units), treatments)
    assert code in codes(issues) and data is None


def test_combination_labels_never_collide():
    labels = combination_labels(["x", "x × y"], ["y × z", "z"])
    assert len(set(labels.values())) == 4 and labels[("x", "z")] == "x × z"


@pytest.mark.parametrize(
    ("values", "expected"),
    [([1.0], 1.0), ([4.0, 1.0], 1.75), ([1, 2, 3, 4], 1.75), ([1, 2, 3, 4, 5], 2.0)],
)
def test_lower_quartile_is_type_7(values, expected):
    assert quantile_type7(values, 0.25) == expected


def described(values=(1.0, 2.0, 4.0, 8.0), conf=None):
    conf = conf or config((("a", GROUP),), alpha=0.1)
    _, data = describe_groups(conf, [f"u{i}" for i in range(len(values))], ["a"] * len(values),
                              values)  # fmt: skip
    response = descriptives_response_from_json(descriptives_response(data, conf.alpha))
    return conf, data, response.to_result(data.independent_units)


def test_a_faithful_result_passes_and_every_altered_number_is_caught():
    conf, data, result = described()
    assert check_descriptives_consistency(conf, data, result) == []
    series = result.series[0]
    for name in ("mean", "sd", "median", "q1", "q3", "minimum", "maximum", "ci_lower", "ci_upper"):
        for value in (getattr(series, name) + 0.01, None):
            altered = dataclasses.replace(series, **{name: value})
            bad = dataclasses.replace(result, series=(altered,))
            assert check_descriptives_consistency(conf, data, bad), (name, value)
    for changes in ({"n": 3}, {"missing": 1}, {"label": "b"}, {"kind": CONDITION}):
        bad = dataclasses.replace(result, series=(dataclasses.replace(series, **changes),))
        assert check_descriptives_consistency(conf, data, bad), changes
    for changes in ({"independent_units": 5}, {"conf_level": 0.95}, {"series": ()}):
        assert check_descriptives_consistency(conf, data, dataclasses.replace(result, **changes))


def test_an_interval_made_from_the_normal_distribution_or_one_se_is_caught():
    conf, data, result = described()
    series = result.series[0]
    for half in (series.sd / 2, 1.6 * series.sd / 2):  # SE, and less than z = 1.645
        altered = dataclasses.replace(
            series, ci_lower=series.mean - half, ci_upper=series.mean + half
        )
        bad = dataclasses.replace(result, series=(altered,))
        assert any("SD" in p for p in check_descriptives_consistency(conf, data, bad))


def test_one_value_has_no_sd_or_interval_and_equal_values_have_zero_spread():
    conf, data, result = described((3.0,))
    assert result.series[0].sd is None and result.series[0].ci_lower is None
    assert check_descriptives_consistency(conf, data, result) == []
    conf, data, result = described((3.0, 3.0, 3.0))
    assert result.series[0].sd == 0.0 and check_descriptives_consistency(conf, data, result) == []


def test_records_round_trip():
    conf, _, result = described()
    conf = dataclasses.replace(conf, summary=Summary.MEDIAN_QUARTILES, pair_column_id="c9")
    assert configuration_from_dict(conf.to_dict()) == conf
    assert result_from_dict(result.to_dict()) == result


def test_variables_share_their_units():
    conf = config(
        (("x", SeriesKind.VARIABLE), ("y", SeriesKind.VARIABLE)), factors=(),
        variables=(("c1", "x"), ("c2", "y")),
    )  # fmt: skip
    issues, data = describe_variables(conf, ["u1", "u2"], [[1, 2], [3, None]])
    assert data.independent_units == 2 and [s.missing for s in data.series] == [0, 1]
    assert conf.levels == ()
