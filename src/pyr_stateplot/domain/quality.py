"""Data-quality checks of a stored dataset version (PRD v1.0 section 8.6, ADR-018).

Checks only report; they never change, drop or flag values. Each finding names the
columns and the rows it concerns (row numbers are 1-based in messages and 0-based in
``rows``), so the grid can show the affected records.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

MAX_LISTED_ROWS = 1000  # rows kept per finding; ``row_count`` gives the total


class QualityCheck(StrEnum):
    MISSING_VALUES = "missing_values"
    DUPLICATE_ROWS = "duplicate_rows"
    DUPLICATE_IDENTIFIERS = "duplicate_identifiers"
    UNIT_GROUP_CONFLICT = "unit_group_conflict"
    CATEGORY_VARIANTS = "category_variants"
    TEXT_IN_NUMBER_COLUMN = "text_in_number_column"
    OUTSIDE_LEVELS = "outside_levels"
    BELOW_DETECTION_LIMIT = "below_detection_limit"
    OUTSIDE_QUANTIFICATION_RANGE = "outside_quantification_range"
    MEASUREMENT_WITHOUT_UNIT = "measurement_without_unit"
    NO_UNIT_IDENTIFIER = "no_unit_identifier"
    CONSTANT_COLUMN = "constant_column"


class Concern(StrEnum):
    PROBLEM = "problem"  # the data contradict what is declared about them
    WARNING = "warning"  # likely to need attention before analysis
    NOTE = "note"  # worth knowing; may be expected in this design


CHECK_TITLES = {
    QualityCheck.MISSING_VALUES: "Missing values",
    QualityCheck.DUPLICATE_ROWS: "Duplicate rows",
    QualityCheck.DUPLICATE_IDENTIFIERS: "Repeated identifiers",
    QualityCheck.UNIT_GROUP_CONFLICT: "Unit in more than one group",
    QualityCheck.CATEGORY_VARIANTS: "Category spelt in more than one way",
    QualityCheck.TEXT_IN_NUMBER_COLUMN: "Text among numbers",
    QualityCheck.OUTSIDE_LEVELS: "Value outside the declared levels",
    QualityCheck.BELOW_DETECTION_LIMIT: "Below the detection limit",
    QualityCheck.OUTSIDE_QUANTIFICATION_RANGE: "Outside the quantification range",
    QualityCheck.MEASUREMENT_WITHOUT_UNIT: "Measurement without a unit",
    QualityCheck.NO_UNIT_IDENTIFIER: "No experimental-unit identifier",
    QualityCheck.CONSTANT_COLUMN: "Same value in every row",
}


@dataclass(frozen=True)
class QualityIssue:
    check: QualityCheck
    concern: Concern
    message: str
    columns: tuple[str, ...] = ()  # column names
    rows: tuple[int, ...] = ()  # 0-based, at most MAX_LISTED_ROWS
    row_count: int = 0  # affected rows in total
    user_action: str | None = None

    @property
    def title(self) -> str:
        return CHECK_TITLES[self.check]


@dataclass(frozen=True)
class QualityReport:
    dataset_version_id: str
    row_count: int
    issues: tuple[QualityIssue, ...]
    checks_run: tuple[QualityCheck, ...] = tuple(QualityCheck)

    def by_concern(self, concern: Concern) -> tuple[QualityIssue, ...]:
        return tuple(issue for issue in self.issues if issue.concern is concern)
