"""Typed data tables: kinds, checks, the preserved CSV and the column types (ADR-029)."""

from __future__ import annotations

import csv
import dataclasses
import io

import pytest

from pyr_stateplot.domain.data_tables import (
    KINDS,
    MAX_CELL_LENGTH,
    ColumnKind,
    DataTableDraft,
    InvalidDataTableError,
    ReplicateKind,
    TableColumn,
    TableKind,
    add_column,
    group_names,
    lost_cells,
    rename_group,
    with_repeats,
)
from pyr_stateplot.domain.dataset import DataType


def table(kind: TableKind, rows, names=None) -> DataTableDraft:
    start = DataTableDraft.starting(kind)
    columns = start.columns
    if names is not None:
        columns = tuple(TableColumn(n, k) for n, k in names)
    return DataTableDraft(kind, columns, tuple(tuple(r) for r in rows))


@pytest.mark.parametrize("kind", list(TableKind))
def test_every_kind_starts_with_named_columns_and_empty_rows(kind):
    draft = DataTableDraft.starting(kind, rows=4)
    assert [c.name for c in draft.columns] == [n for n, _ in KINDS[kind].starting_columns]
    assert draft.rows == (("",) * len(draft.columns),) * 4
    ask = "Say whether the replicate columns are separate units or technical repeats of one unit"
    # an X–Y table starts with two Y columns, which are replicates of one another
    assert draft.problems() == ([ask] if kind is TableKind.XY else []) + [
        "The table has no values yet"
    ]
    assert KINDS[kind].title and KINDS[kind].description


def test_spare_empty_rows_at_the_end_are_not_part_of_the_table():
    draft = table(TableKind.GROUPS, [("1", "2", "3"), ("", "4", ""), ("", "", ""), ("", "", "")])
    assert draft.problems() == []
    assert draft.validated().rows == (("1", "2", "3"), ("", "4", ""))


def test_an_empty_row_inside_the_table_is_refused_not_dropped():
    draft = table(TableKind.GROUPS, [("1", "2", "3"), ("", "", ""), ("4", "", "")])
    assert draft.problems() == ["Row 2 is empty: delete it or fill it in"]


@pytest.mark.parametrize(
    ("cell", "ok"),
    [
        ("12", True),
        ("-0.5", True),
        ("+3.", True),
        (".25", True),
        ("1e-3", True),
        ("6.02E23", True),
        ("1,5", False),  # a decimal comma
        ("1 000", False),
        ("NaN", False),
        ("inf", False),
        ("n/a", False),
        ("5 mg", False),
    ],
)
def test_a_value_cell_must_be_a_number_with_a_point(cell, ok):
    draft = table(TableKind.GROUPS, [(cell, "1", "2")])
    problems = draft.problems()
    if ok:
        assert problems == []
    else:
        assert problems == [
            f"Row 1, 'Group A': {cell!r} is not a number "
            "(use a point for decimals; leave the cell empty for a missing value)"
        ]


def test_cells_are_not_trimmed_or_cleaned_silently():
    draft = table(TableKind.GROUPS, [(" 1", "2", "3")])
    assert draft.problems() == ["Row 1, 'Group A': ' 1' starts or ends with a space"]
    draft = table(TableKind.PAIRED, [("a\tb", "1", "2")])
    assert draft.problems() == ["Row 1, 'Unit': line breaks and tabs cannot be stored in a cell"]
    draft = table(TableKind.PAIRED, [("x" * (MAX_CELL_LENGTH + 1), "1", "2")])
    assert draft.problems() == [f"Row 1, 'Unit': at most {MAX_CELL_LENGTH} characters in a cell"]


def test_a_row_with_values_must_name_its_unit_or_levels():
    draft = table(TableKind.PAIRED, [("P1", "1", "2"), ("", "3", "4"), ("P3", "", "")])
    assert draft.problems() == ["Row 2 has values but no 'Unit'"]
    draft = table(TableKind.TWO_FACTORS, [("low", "", "4.2")])
    assert draft.problems() == ["Row 1 has values but no 'Factor B'"]


def test_column_names_must_be_present_distinct_and_clean():
    names = [("Dose", ColumnKind.X), ("y", ColumnKind.VALUE), ("Y", ColumnKind.VALUE)]
    assert table(TableKind.XY, [("1", "2", "3")], names).problems() == ["Two columns are named 'Y'"]
    names = [("", ColumnKind.VALUE), (" b", ColumnKind.VALUE)]
    assert table(TableKind.GROUPS, [("1", "2")], names).problems() == [
        "Column 1 has no name",
        "Column name ' b' starts or ends with a space",
    ]


def test_columns_must_fit_the_kind():
    fixed = [("Unit", ColumnKind.LABEL), ("Before", ColumnKind.VALUE)]
    assert table(TableKind.PAIRED, [("a", "1")], fixed).problems() == [
        "A Paired / before–after table has fixed columns"
    ]
    only_x = [("X", ColumnKind.X)]
    assert table(TableKind.XY, [("1",)], only_x).problems() == ["Add at least one y column"]
    wrong = [("X", ColumnKind.VALUE), ("Y", ColumnKind.X)]
    assert table(TableKind.XY, [("1", "2")], wrong).problems() == [
        "The columns do not fit a X–Y and time course table"
    ]


def test_added_columns_get_free_names():
    draft = add_column(DataTableDraft.starting(TableKind.GROUPS, rows=2))
    assert [c.name for c in draft.columns][-1] == "Group D"
    assert all(len(row) == 4 for row in draft.rows)
    draft = add_column(DataTableDraft.starting(TableKind.XY))
    assert draft.columns[-1] == TableColumn("Y 3", ColumnKind.VALUE, "Y")
    blank = add_column(DataTableDraft.starting(TableKind.BLANK), "Notes")
    assert blank.columns[-1] == TableColumn("Notes", ColumnKind.FREE)
    with pytest.raises(InvalidDataTableError, match="fixed columns"):
        add_column(DataTableDraft.starting(TableKind.PAIRED))


def test_the_original_is_the_cells_as_typed_with_the_same_bytes_every_time():
    draft = table(
        TableKind.MEASURED_VARIABLES,
        [("plot, north", "1.50", ""), ('say "hi"', "2", "3e2"), ("", "", "")],
    )
    data = draft.to_csv_bytes()
    assert data == draft.to_csv_bytes()
    assert data == (b'Unit,Variable 1,Variable 2\n"plot, north",1.50,\n"say ""hi""",2,3e2\n')
    assert list(csv.reader(io.StringIO(data.decode("utf-8")))) == [
        ["Unit", "Variable 1", "Variable 2"],
        ["plot, north", "1.50", ""],
        ['say "hi"', "2", "3e2"],
    ]
    assert not data.startswith(b"\xef\xbb\xbf")


def test_an_invalid_table_gives_no_original():
    with pytest.raises(InvalidDataTableError) as caught:
        table(TableKind.GROUPS, [("x", "y", "")]).to_csv_bytes()
    assert caught.value.problems[0].startswith("Row 1, 'Group A'")
    assert "(and 1 more)" in str(caught.value)


def test_storage_types_follow_the_kind_and_blank_columns_follow_their_cells():
    draft = table(TableKind.TWO_FACTORS, [("low", "a", "1")])
    assert draft.storage_types() == (DataType.STRING, DataType.STRING, DataType.FLOAT64)
    blank = table(TableKind.BLANK, [("1", "a", ""), ("2.5", "3", "")])
    # an all-empty column has no number in it, so it is text
    assert blank.storage_types() == (DataType.FLOAT64, DataType.STRING, DataType.STRING)
    specs = blank.column_specs()
    assert [(s.source_position, s.name, s.role) for s in specs] == [
        (0, "Column 1", None),
        (1, "Column 2", None),
        (2, "Column 3", None),
    ]


def test_reading_back_counts_only_blank_cells_as_missing():
    options = table(TableKind.GROUPS, [("1", "2", "3")]).import_options()
    assert options.missing_tokens == ()
    assert options.trim_whitespace is False
    assert options.decimal_separator == "."


def test_the_layout_records_kind_columns_rows_and_replicates():
    start = table(TableKind.XY, [("0", "1", "2"), ("1", "", "3"), ("", "", "")])
    draft = dataclasses.replace(start, replicates=ReplicateKind.TECHNICAL)
    assert draft.layout() == {
        "layout_version": 1,
        "kind": "xy",
        "columns": [
            {"name": "X", "kind": "x"},
            {"name": "Y 1", "kind": "value", "replicate_set": "Y"},
            {"name": "Y 2", "kind": "value", "replicate_set": "Y"},
        ],
        "rows": 2,
        "replicate_sets": {"Y": ["Y 1", "Y 2"]},
        "replicates": "technical",
    }
    plain = table(TableKind.GROUPS, [("1", "2", "3")]).layout()
    assert plain["replicate_sets"] == {} and plain["replicates"] is None


def names(draft):
    return [c.name for c in draft.columns]


def test_a_groups_table_can_have_replicate_columns_per_group():
    draft = DataTableDraft.starting(TableKind.GROUPS, rows=2, repeats=3)
    assert names(draft) == [f"Group {g} {i}" for g in "ABC" for i in (1, 2, 3)]
    assert draft.replicate_sets() == {
        f"Group {g}": [f"Group {g} {i}" for i in (1, 2, 3)] for g in "ABC"
    }
    assert draft.repeats_per_group() == 3
    filled = dataclasses.replace(draft, rows=(("1",) * 9,))
    assert filled.problems() == [
        "Say whether the replicate columns are separate units or technical repeats of one unit"
    ]
    declared = dataclasses.replace(filled, replicates=ReplicateKind.TECHNICAL)
    assert declared.problems() == []
    assert declared.validated().replicates is ReplicateKind.TECHNICAL


def test_changing_the_number_of_replicates_keeps_the_cells_that_still_have_a_column():
    one = table(TableKind.GROUPS, [("1", "2", "3"), ("4", "", "6")])
    two = with_repeats(one, 2)
    assert names(two) == [
        "Group A 1",
        "Group A 2",
        "Group B 1",
        "Group B 2",
        "Group C 1",
        "Group C 2",
    ]
    assert two.rows == (("1", "", "2", "", "3", ""), ("4", "", "", "", "6", ""))
    assert lost_cells(one, 2) == 0
    typed = dataclasses.replace(two, rows=(("1", "1.5", "2", "", "3", "3.5"),))
    assert lost_cells(typed, 1) == 2  # the second replicates of A and C
    back = with_repeats(typed, 1)
    assert names(back) == ["Group A", "Group B", "Group C"]
    assert back.rows == (("1", "2", "3"),)
    assert back.replicate_sets() == {}
    with pytest.raises(InvalidDataTableError, match="1 to 20"):
        with_repeats(one, 21)
    with pytest.raises(InvalidDataTableError, match="Only a Groups table"):
        with_repeats(DataTableDraft.starting(TableKind.XY), 2)


def test_a_group_of_replicates_is_added_and_renamed_together():
    draft = add_column(DataTableDraft.starting(TableKind.GROUPS, repeats=2))
    assert names(draft)[-2:] == ["Group D 1", "Group D 2"]
    assert draft.columns[-1].replicate_set == "Group D"
    renamed = rename_group(draft, 3, "Control")  # the second column of Group B
    assert names(renamed)[2:4] == ["Control 1", "Control 2"]
    assert group_names(renamed) == ["Group A", "Control", "Group C", "Group D"]
    single = rename_group(DataTableDraft.starting(TableKind.XY), 1, "Day 0")
    assert single.columns[1] == TableColumn("Day 0", ColumnKind.VALUE, "Y")


def test_one_y_column_needs_no_declaration():
    names_ = [("X", ColumnKind.X), ("Y", ColumnKind.VALUE)]
    draft = DataTableDraft(
        TableKind.XY,
        tuple(TableColumn(n, k, "Y" if k is ColumnKind.VALUE else None) for n, k in names_),
        (("1", "2"),),
    )
    assert draft.problems() == []
    assert draft.layout()["replicates"] is None
