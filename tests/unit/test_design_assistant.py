"""The design assistant's questions and rules (ADR-030, slice 4): standard library only."""

from __future__ import annotations

from pyr_stateplot.domain.design_assistant import (
    AssistantAnswers,
    RowsDiffer,
    advise,
    profile_table,
)
from pyr_stateplot.domain.experiment import DesignType, PairingKind


def growth_profile(*, repeat_at_one_time: bool = False, diet_changes: bool = False):
    units, days, diets = [], [], []
    for chick in ("c1", "c2", "c3", "c4"):
        for day in ("0", "2", "4"):
            units.append(chick)
            days.append(day)
            diets.append("A" if chick in ("c1", "c2") else "B")
    if repeat_at_one_time:
        days[1] = "0"
    if diet_changes:
        diets[2] = "B"
    return profile_table(units, [("day", "day", days), ("diet", "diet", diets)])


def one_row_profile():
    return profile_table(
        ["m1", "m2", "m3", "m4"],
        [
            ("dose", "dose", ["low", "high", "low", "high"]),
            ("sex", "sex", ["F", "F", "M", "M"]),
            ("litter", "litter", ["L1", "L1", "L2", "L2"]),
        ],
    )


def test_the_profile_counts_rows_per_unit_and_how_each_column_behaves_within_units():
    profile = growth_profile()
    assert (profile.rows, profile.units, profile.most_rows_per_unit) == (12, 4, 3)
    assert profile.units_with_several_rows == 4
    day, diet = profile.column("day"), profile.column("diet")
    assert day.levels == ("0", "2", "4") and day.units_where_it_varies == 4
    assert day.units_with_a_repeated_value == 0
    assert diet.units_where_it_varies == 0 and diet.distinct == 2


def test_rows_without_a_unit_are_counted_not_dropped():
    profile = profile_table(["a", None, " ", "b"], [("g", "g", ["x", "y", None, "y"])])
    assert profile.rows == 4 and profile.rows_without_unit == 2 and profile.units == 2
    assert profile.column("g").rows_without_value == 1
    advice = advise(AssistantAnswers("unit", group_column_id="g"), profile)
    assert not advice.ready
    assert "2 row(s) have no unit name" in advice.problems[0]


def test_without_a_unit_column_the_next_step_comes_before_any_design():
    advice = advise(AssistantAnswers(None), None)
    assert advice.design_type is None and "One Row per Unit" in advice.next_step
    assert "with each column as one unit, keeping the time column" in advice.next_step
    assert "would count every reading as a unit" in advice.next_step
    assert "Summarise Technical Repeats" in advice.next_step


def test_one_row_per_unit_gives_the_design_from_the_columns_named():
    profile = one_row_profile()
    groups = advise(AssistantAnswers("u", group_column_id="dose"), profile)
    assert groups.design_type is DesignType.INDEPENDENT_GROUPS and groups.ready
    assert groups.factor_column_ids == ("dose",)
    assert "Each of the 4 units has one row" in groups.reasons[0]
    crossed = advise(AssistantAnswers("u", group_column_id="dose", second_column_id="sex"), profile)
    assert crossed.design_type is DesignType.TWO_FACTOR
    assert crossed.factor_column_ids == ("dose", "sex")
    matched = advise(
        AssistantAnswers("u", group_column_id="dose", pair_column_id="litter"), profile
    )
    assert (matched.design_type, matched.pairing) == (
        DesignType.PAIRED,
        PairingKind.MATCHED_UNITS,
    )
    assert matched.pair_column_id == "litter" and matched.ready
    measured = advise(AssistantAnswers("u"), profile)
    assert measured.design_type is DesignType.MEASURED_VARIABLES and measured.ready


def test_one_row_per_unit_refuses_what_does_not_form_a_design():
    profile = one_row_profile()
    same = advise(AssistantAnswers("u", group_column_id="dose", second_column_id="dose"), profile)
    assert "different columns" in same.problems[0]
    three = profile_table(
        ["a", "b", "c"], [("g", "g", ["x", "y", "z"]), ("p", "p", ["1", "1", "2"])]
    )
    matched = advise(AssistantAnswers("u", group_column_id="g", pair_column_id="p"), three)
    assert "exactly two conditions; g has 3" in matched.problems[0]
    single = profile_table(["a", "b"], [("g", "g", ["x", "x"])])
    assert (
        "one value only" in advise(AssistantAnswers("u", group_column_id="g"), single).problems[0]
    )
    second_only = advise(AssistantAnswers("u", second_column_id="sex"), one_row_profile())
    assert "first factor" in second_only.problems[0]


def test_several_rows_per_unit_asks_what_differs_before_any_design():
    advice = advise(AssistantAnswers("u", group_column_id="diet"), growth_profile())
    assert advice.design_type is None
    assert advice.question == "What differs between the rows of one unit?"
    assert "4 of the 4 units have several rows (up to 3)" in advice.reasons[0]
    asked = advise(AssistantAnswers("u", rows=RowsDiffer.TIMES), growth_profile())
    assert asked.question == "Which column says the time or condition of each row?"


def test_units_measured_at_several_times_are_repeated_measures():
    answers = AssistantAnswers(
        "u", rows=RowsDiffer.TIMES, time_column_id="day", group_column_id="diet"
    )
    advice = advise(answers, growth_profile())
    assert advice.design_type is DesignType.REPEATED_MEASURES and advice.ready
    assert advice.factor_column_ids == ("day", "diet")  # within first, as New Design wants
    assert "keeps one treatment of diet throughout" in advice.reasons[1]
    alone = advise(
        AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="day"), growth_profile()
    )
    assert alone.factor_column_ids == ("day",) and alone.ready


def test_two_conditions_on_the_same_unit_are_paired():
    profile = profile_table(
        ["a", "a", "b", "b"], [("when", "when", ["before", "after", "before", "after"])]
    )
    advice = advise(AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="when"), profile)
    assert (advice.design_type, advice.pairing) == (DesignType.PAIRED, PairingKind.SAME_UNIT)
    assert advice.factor_column_ids == ("when",) and advice.ready


def test_the_data_contradicting_the_answers_is_shown_not_corrected():
    repeated = advise(
        AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="day", group_column_id="diet"),
        growth_profile(repeat_at_one_time=True),
    )
    assert not repeated.ready
    assert any(
        "1 unit(s) have two or more rows at one value of day" in p for p in repeated.problems
    )
    changing = advise(
        AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="day", group_column_id="diet"),
        growth_profile(diet_changes=True),
    )
    assert any("diet changes between the rows of 1 of 4 units" in p for p in changing.problems)
    constant = advise(
        AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="diet"), growth_profile()
    )
    assert any("same on every row of a unit" in p for p in constant.problems)
    same = advise(
        AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="day", group_column_id="day"),
        growth_profile(),
    )
    assert any("different columns" in p for p in same.problems)


def test_repeats_and_variables_lead_to_a_recorded_step_first():
    repeats = advise(AssistantAnswers("u", rows=RowsDiffer.REPEATS), growth_profile())
    assert repeats.design_type is None and "Summarise Technical Repeats" in repeats.next_step
    variables = advise(AssistantAnswers("u", rows=RowsDiffer.VARIABLES), growth_profile())
    assert variables.design_type is None and "long to wide" in variables.next_step


def test_long_level_lists_are_shortened_in_the_reasons():
    profile = profile_table(list("abcde"), [("g", "g", list("vwxyz"))])
    advice = advise(AssistantAnswers("u", group_column_id="g"), profile)
    assert "(v, w, x and 2 more)" in advice.reasons[1]


def test_the_unit_column_cannot_answer_another_question():
    profile = one_row_profile()
    advice = advise(AssistantAnswers("u", group_column_id="u"), profile)
    assert not advice.ready and "cannot also be the time, the group" in advice.problems[0]
    timed = advise(AssistantAnswers("u", rows=RowsDiffer.TIMES, time_column_id="u"), profile)
    assert not timed.ready
