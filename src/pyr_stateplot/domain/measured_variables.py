"""Rows of a measured-variables design for correlation and regression (ADR-023).

Standard library only. One row per experimental unit; every chosen variable must hold a
finite number for every unit used. Units with a missing value are refused, unless the
user chose before the run to leave incomplete units out: then they are listed in the plan
and stored with the result. Nothing is imputed, transformed or dropped silently.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from pyr_stateplot.domain.analysis import AnalysisIssue, outcome_number
from pyr_stateplot.domain.project import Severity

SHOWN = 5


class MissingValuePolicy(StrEnum):
    """How units with a missing value are handled; chosen before the run and recorded."""

    REFUSE = "refuse"
    # units missing any of the analysis's variables are left out and listed with the result
    EXCLUDE_INCOMPLETE_UNITS = "exclude_incomplete_units"


MISSING_POLICY_LABELS = {
    MissingValuePolicy.REFUSE: "refuse units with a missing value",
    MissingValuePolicy.EXCLUDE_INCOMPLETE_UNITS: "leave out units with a missing value",
}


@dataclass(frozen=True)
class VariablesInput:
    """The units used, in dataset order, and each variable's values for them."""

    unit_ids: tuple[str, ...]
    variables: tuple[tuple[str, tuple[float, ...]], ...]  # (variable name, values)
    excluded_units: tuple[str, ...] = ()  # left out under the recorded policy

    def values(self, name: str) -> tuple[float, ...]:
        return dict(self.variables)[name]


def _shown(items: Sequence[str]) -> str:
    head = ", ".join(items[:SHOWN])
    return head + (f" and {len(items) - SHOWN} more" if len(items) > SHOWN else "")


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


def check_variable_rows(
    unit_values: Sequence[object],
    variables: Sequence[tuple[str, Sequence[object]]],
    policy: MissingValuePolicy | str,
    *,
    minimum_units: int,
    issues: list[AnalysisIssue] | None = None,
) -> tuple[list[AnalysisIssue], VariablesInput | None]:
    """One row per unit, finite numbers, at least ``minimum_units`` complete units, and no
    variable that is the same for every unit used."""
    issues = [] if issues is None else issues
    units = [None if v is None else str(v) for v in unit_values]
    missing_ids = [i + 1 for i, u in enumerate(units) if not u or not u.strip()]
    if missing_ids:
        issues.append(
            _error("missing_unit_id", f"Rows without a unit identifier: {missing_ids[:5]}")
        )
    repeated = sorted(u for u, n in Counter(u for u in units if u).items() if n > 1)
    if repeated:
        issues.append(
            _error(
                "duplicate_unit_rows",
                f"Units with more than one row: {_shown(repeated)}; this analysis needs exactly "
                "one row per experimental unit",
                "Correct the data or use a design that represents repeated measurements.",
            )
        )
    invalid: list[str] = []
    incomplete: list[str] = []
    for row, unit in enumerate(units):
        label = unit or f"row {row + 1}"
        raw = [values[row] for _, values in variables]
        if any(v is not None and outcome_number(v) is None for v in raw):
            invalid.append(label)
        elif any(v is None for v in raw):
            incomplete.append(label)
    if invalid:
        issues.append(
            _error(
                "invalid_value",
                f"Values that are not finite numbers for {_shown(invalid)}",
                "Import the variables as numeric columns.",
            )
        )
    excluded: tuple[str, ...] = ()
    if incomplete:
        text = f"{len(incomplete)} unit(s) lack a value of a chosen variable: {_shown(incomplete)}"
        if MissingValuePolicy(policy) is MissingValuePolicy.EXCLUDE_INCOMPLETE_UNITS:
            excluded = tuple(incomplete)
            issues.append(
                AnalysisIssue(
                    Severity.WARNING,
                    "incomplete_units_excluded",
                    f"{text}. As chosen, they are left out of this analysis and listed with the "
                    "result",
                    "Report how many units were left out and why their values are missing.",
                )
            )
        else:
            issues.append(
                _error(
                    "incomplete_units",
                    f"{text}. Units are never dropped silently",
                    "Record why the values are missing, then choose to leave incomplete units "
                    "out (recorded with the analysis) or correct the data.",
                )
            )
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    keep = [r for r, u in enumerate(units) if u not in set(excluded)]
    used = {name: tuple(outcome_number(values[r]) for r in keep) for name, values in variables}
    if len(keep) < minimum_units:
        issues.append(
            _error(
                "insufficient_observations",
                f"{len(keep)} complete unit(s); at least {minimum_units} are needed",
            )
        )
        return issues, None
    constant = [name for name, values in used.items() if len(set(values)) == 1]
    if constant:
        issues.append(
            _error(
                "constant_variable",
                f"Every unit has the same value of {_shown(constant)}; a variable that does "
                "not vary cannot be related to another",
            )
        )
        return issues, None
    return issues, VariablesInput(
        tuple(units[r] for r in keep),  # type: ignore[misc]
        tuple((name, values) for name, values in used.items()),  # type: ignore[misc]
        excluded,
    )
