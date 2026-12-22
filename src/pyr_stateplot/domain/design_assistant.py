"""The design assistant: questions in words that lead to a design (ADR-030, slice 4).

Standard library only. The assistant decides nothing on its own: it reads the answers and a
profile of the data (how many rows each unit has, and whether a column stays the same within
a unit), and says which design fits, which columns it uses and why, or which recorded data
step must come first. New Design then proposes the design from those columns, and the user
confirms it there. The answers and the data are never changed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from pyr_stateplot.domain.experiment import DesignType, PairingKind

SHOWN = 3
_LEVELS_KEPT = 50


class RowsDiffer(StrEnum):
    """What tells apart the rows of one unit, when a unit has several."""

    TIMES = "times"  # a time or condition at which the unit was measured
    REPEATS = "repeats"  # nothing: repeated readings of the same thing (technical repeats)
    VARIABLES = "variables"  # different measurements stored one per row


@dataclass(frozen=True)
class ColumnProfile:
    column_id: str
    name: str
    levels: tuple[str, ...]  # distinct values in order of appearance (at most 50 kept)
    distinct: int
    units_where_it_varies: int  # units with more than one value of this column
    units_with_a_repeated_value: int  # units with two rows holding the same value
    rows_without_value: int


@dataclass(frozen=True)
class TableProfile:
    rows: int
    units: int
    rows_without_unit: int
    most_rows_per_unit: int
    units_with_several_rows: int
    columns: tuple[ColumnProfile, ...] = ()

    def column(self, column_id: str | None) -> ColumnProfile | None:
        return next((c for c in self.columns if c.column_id == column_id), None)


@dataclass(frozen=True)
class AssistantAnswers:
    unit_column_id: str | None  # None: no column names the units
    rows: RowsDiffer | None = None  # asked only when a unit has several rows
    time_column_id: str | None = None  # the time or condition (rows: times)
    group_column_id: str | None = None  # the treatment or group of each unit
    second_column_id: str | None = None  # a second factor, crossed with the first
    pair_column_id: str | None = None  # matched units, one per condition


@dataclass(frozen=True)
class Advice:
    design_type: DesignType | None = None
    pairing: PairingKind | None = None
    factor_column_ids: tuple[str, ...] = ()  # in the order of New Design's factor boxes
    pair_column_id: str | None = None
    reasons: tuple[str, ...] = ()  # why this design, in words
    problems: tuple[str, ...] = ()  # what in the data contradicts the answers
    question: str | None = None  # the question that must be answered next
    next_step: str | None = None  # the data step that comes before any design

    @property
    def ready(self) -> bool:
        return self.design_type is not None and not self.problems


def _shown(names: Sequence[str]) -> str:
    more = f" and {len(names) - SHOWN} more" if len(names) > SHOWN else ""
    return ", ".join(names[:SHOWN]) + more


def profile_table(
    unit_values: Sequence[object],
    columns: Sequence[tuple[str, str, Sequence[object]]],
) -> TableProfile:
    """Rows per unit, and for each (column id, name, values) how it behaves within units."""

    def text(value: object) -> str | None:
        if value is None:
            return None
        shown = str(value)
        return shown if shown.strip() else None

    units = [text(u) for u in unit_values]
    counts: dict[str, int] = {}
    for unit in units:
        if unit is not None:
            counts[unit] = counts.get(unit, 0) + 1
    profiles = []
    for column_id, name, values in columns:
        seen: dict[str, set[str]] = {}
        repeated: set[str] = set()
        levels: dict[str, None] = {}
        missing = 0
        for unit, value in zip(units, values, strict=True):
            shown = text(value)
            if shown is None:
                missing += 1
                continue
            levels.setdefault(shown)
            if unit is None:
                continue
            values_of_unit = seen.setdefault(unit, set())
            if shown in values_of_unit:
                repeated.add(unit)
            values_of_unit.add(shown)
        profiles.append(
            ColumnProfile(
                column_id,
                name,
                tuple(levels)[:_LEVELS_KEPT],
                len(levels),
                sum(1 for v in seen.values() if len(v) > 1),
                len(repeated),
                missing,
            )  # fmt: skip
        )
    return TableProfile(
        rows=len(units),
        units=len(counts),
        rows_without_unit=sum(1 for u in units if u is None),
        most_rows_per_unit=max(counts.values(), default=0),
        units_with_several_rows=sum(1 for n in counts.values() if n > 1),
        columns=tuple(profiles),
    )


def _treatment_problems(column: ColumnProfile | None, profile: TableProfile) -> list[str]:
    if column is None or not column.units_where_it_varies:
        return []
    return [
        f"{column.name} changes between the rows of {column.units_where_it_varies} of "
        f"{profile.units} units. A treatment or group stays the same for each unit; a column "
        "that changes within a unit may be the time or condition instead."
    ]


def advise(answers: AssistantAnswers, profile: TableProfile | None) -> Advice:
    """The design that the answers and the data describe, or what must come first."""
    if answers.unit_column_id is None:
        return Advice(
            next_step="A design counts units, so it needs a column that names each unit. "
            "If each cell of the value columns is a separate unit (a Groups table: one column "
            "per group), use Data › One Row per Unit with each filled cell as one unit. If each "
            "column is one unit measured on every row (one row per time, one column per "
            "culture), use Data › One Row per Unit with each column as one unit, keeping the "
            "time column; treating each cell as a unit would count every reading as a unit. "
            "Wells of one culture are technical repeats, not units: summarise them first with "
            "Data › Summarise Technical Repeats. Then use this assistant again on the new "
            "dataset.",
        )
    if profile is None:
        return Advice(question="Reading the data…")
    problems = []
    if profile.rows_without_unit:
        problems.append(
            f"{profile.rows_without_unit} row(s) have no unit name, so they cannot be counted. "
            "Correct them, or filter them out with a reason."
        )
    if profile.units == 0:
        return Advice(problems=("The unit column is empty.",))
    chosen = (
        answers.time_column_id,
        answers.group_column_id,
        answers.second_column_id,
        answers.pair_column_id,
    )
    if answers.unit_column_id in chosen:
        return Advice(
            problems=(
                "The column that names the units cannot also be the time, the group or the "
                "pair: choose another column.",
            ),
        )
    group = profile.column(answers.group_column_id)
    if profile.most_rows_per_unit > 1:
        return _several_rows(answers, profile, group, problems)
    return _one_row(answers, profile, group, problems)


def _one_row(
    answers: AssistantAnswers,
    profile: TableProfile,
    group: ColumnProfile | None,
    problems: list[str],
) -> Advice:
    counted = f"Each of the {profile.units} units has one row, so each row is one unit."
    if group is None:
        if answers.second_column_id or answers.pair_column_id:
            problems.append("Choose the first factor (the group column) before a second one.")
        return Advice(
            DesignType.MEASURED_VARIABLES,
            reasons=(
                counted,
                "No column says a group, so the units' measured values are described, "
                "correlated or used in a regression: Measured variables.",
            ),
            problems=tuple(problems),
        )
    if group.distinct < 2:
        problems.append(f"{group.name} holds one value only, so it does not form groups.")
    pair = profile.column(answers.pair_column_id)
    if pair is not None:
        if group.distinct != 2:
            problems.append(
                f"Matched pairs compare exactly two conditions; {group.name} has {group.distinct}."
            )
        return Advice(
            DesignType.PAIRED, PairingKind.MATCHED_UNITS, (group.column_id,), pair.column_id,
            reasons=(
                counted,
                f"The units were matched in pairs ({pair.name}), one unit under each condition "
                f"of {group.name}: Paired, matched units. The n is the number of pairs.",
            ),
            problems=tuple(problems),
        )  # fmt: skip
    second = profile.column(answers.second_column_id)
    if second is not None:
        if second.column_id == group.column_id:
            problems.append("The two factors must be different columns.")
        elif second.distinct < 2:
            problems.append(f"{second.name} holds one value only, so it is not a factor.")
        return Advice(
            DesignType.TWO_FACTOR,
            factor_column_ids=(group.column_id, second.column_id),
            reasons=(
                counted,
                f"Each unit has one level of {group.name} and one of {second.name}: Two "
                "crossed factors.",
            ),
            problems=tuple(problems),
        )
    return Advice(
        DesignType.INDEPENDENT_GROUPS,
        factor_column_ids=(group.column_id,),
        reasons=(
            counted,
            f"Each unit belongs to one group of {group.name} ({_shown(group.levels)}): "
            "Independent groups.",
        ),
        problems=tuple(problems),
    )


def _several_rows(
    answers: AssistantAnswers,
    profile: TableProfile,
    group: ColumnProfile | None,
    problems: list[str],
) -> Advice:
    counted = (
        f"{profile.units_with_several_rows} of the {profile.units} units have several rows "
        f"(up to {profile.most_rows_per_unit}), so rows are not units."
    )
    if answers.rows is None:
        return Advice(
            reasons=(counted,),
            problems=tuple(problems),
            question="What differs between the rows of one unit?",
        )
    if answers.rows is RowsDiffer.REPEATS:
        return Advice(
            reasons=(counted,),
            problems=tuple(problems),
            next_step="Repeated readings of the same thing on one unit are technical repeats, "
            "not more units. They become one value per unit by a recorded step before any "
            "design: number the readings of each unit in a column (1, 2, 3 …), use Data › "
            "Reshape to put each unit's readings in one row, then Data › Summarise Technical "
            "Repeats.",
        )
    if answers.rows is RowsDiffer.VARIABLES:
        return Advice(
            reasons=(counted,),
            problems=tuple(problems),
            next_step="Different measurements stored one per row become columns with Data › "
            "Reshape (long to wide): one row per unit, one column per measurement. Then use "
            "this assistant again on the new dataset.",
        )
    time = profile.column(answers.time_column_id)
    if time is None:
        return Advice(
            reasons=(counted,),
            problems=tuple(problems),
            question="Which column says the time or condition of each row?",
        )
    if group is not None and group.column_id == time.column_id:
        problems.append("The treatment and the time must be different columns.")
    if not time.units_where_it_varies:
        problems.append(
            f"{time.name} is the same on every row of a unit, so it does not tell the rows apart."
        )
    if time.units_with_a_repeated_value:
        problems.append(
            f"{time.units_with_a_repeated_value} unit(s) have two or more rows at one value of "
            f"{time.name}. Those rows are repeated readings: summarise them first, because "
            "they are never counted as more units or times."
        )
    if time.distinct < 2:
        problems.append(f"{time.name} holds one value only.")
    problems += _treatment_problems(group, profile)
    if time.distinct == 2 and group is None:
        return Advice(
            DesignType.PAIRED, PairingKind.SAME_UNIT, (time.column_id,),
            reasons=(
                counted,
                f"Each unit was measured under both conditions of {time.name} "
                f"({_shown(time.levels)}): Paired, the same unit under both conditions.",
            ),
            problems=tuple(problems),
        )  # fmt: skip
    factors = (time.column_id,) + ((group.column_id,) if group is not None else ())
    treated = f", and keeps one treatment of {group.name} throughout" if group is not None else ""
    return Advice(
        DesignType.REPEATED_MEASURES,
        factor_column_ids=factors,
        reasons=(
            counted,
            f"Each unit was measured at several values of {time.name} ({_shown(time.levels)})"
            f"{treated}: Repeated measures. Each unit counts once. Describe it at each time, "
            "draw it over time, or reduce each unit to one value with Data › Summary Measures "
            "before a test.",
        ),
        problems=tuple(problems),
    )
