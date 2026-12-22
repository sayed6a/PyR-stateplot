"""Descriptive statistics of a design's outcome (M5 slice 5, ADR-024).

Standard library only; R does the calculation (``descriptives.R``).

* One series per group, condition, combination of levels or variable, as the design says;
  for paired designs also the within-pair differences (second - first) of complete pairs.
* n counts independent units (or pairs) with a value, never rows. Units without a value are
  counted and stated in every series; they never disappear silently.
* Mean, sample SD, t interval for the mean (its precision, not the spread), median, type 7
  quartiles and range. No standard error, p-value, test or outlier flag.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from statistics import NormalDist
from typing import Any

from pyr_stateplot.domain.analysis import AnalysisIssue, AnalysisMethod, outcome_number
from pyr_stateplot.domain.project import Severity

FAMILY = "descriptives"
DESCRIPTIVES_CONFIGURATION_VERSION = 1
DESCRIPTIVES_REFERENCES = ("lang-altman-2015-sampl", "weissgerber-2015", "lazic-2010")
METHOD_LABEL = "Descriptive statistics"
METHOD_DESCRIPTION = (
    "Units with and without a value, mean, sample standard deviation (SD, divisor n − 1), "
    "confidence interval of the mean (t distribution), median, quartiles (R type 7) and range, "
    "for each group, condition, combination of levels or variable of the design; one value per "
    "independent unit; no hypothesis test"
)
DESCRIPTIVES_NOTE = (
    "The SD, quartiles and range describe how the units vary; the confidence interval describes "
    "how precisely the mean is known and is not a measure of spread. With few units, show every "
    "value in a graph as well"
)
SHOWN = 5


class SeriesKind(StrEnum):
    GROUP = "group"
    CONDITION = "condition"
    DIFFERENCE = "difference"
    COMBINATION = "combination"
    VARIABLE = "variable"
    TIME = "time"  # one time (or condition) of a repeated-measures design, in one treatment


class Summary(StrEnum):
    """What the draft text reports; every statistic is stored either way."""

    MEAN_SD = "mean_sd"
    MEDIAN_QUARTILES = "median_quartiles"


@dataclass(frozen=True)
class DescriptivesConfiguration:
    """What is described and how it is reported; stored with every revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    design_type: str
    variables: tuple[tuple[str, str], ...]  # (column id, name) of each described column
    factors: tuple[tuple[str, str, tuple[str, ...]], ...] = ()  # (name, column id, levels)
    series: tuple[tuple[str, SeriesKind], ...] = ()  # expected labels, in display order
    pair_column_id: str | None = None
    independent_unit: str = "unit"  # "pair" for matched pairs
    alpha: float = 0.05  # the interval of the mean is at 1 - alpha
    summary: Summary = Summary.MEAN_SD

    @property
    def method(self) -> AnalysisMethod:  # recorded with every revision
        return AnalysisMethod.DESCRIPTIVES

    @property
    def welch(self) -> bool:  # read by views shared with one-way ANOVA; never true here
        return False

    @property
    def levels(self) -> tuple[str, ...]:
        return self.factors[0][2] if len(self.factors) == 1 else ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "configuration_version": DESCRIPTIVES_CONFIGURATION_VERSION,
            "method": str(AnalysisMethod.DESCRIPTIVES),
            "method_description": METHOD_DESCRIPTION,
            "alpha": self.alpha,
            "confidence_level": 1 - self.alpha,
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "design_type": self.design_type,
            "columns": {"experimental_unit": self.unit_column_id, "pair": self.pair_column_id},
            "variables": [{"column_id": c, "name": n} for c, n in self.variables],
            "factors": [
                {"name": n, "column_id": c, "levels": list(lv)} for n, c, lv in self.factors
            ],
            "series": [{"label": label, "kind": str(kind)} for label, kind in self.series],
            "independent_unit": self.independent_unit,
            "summary": str(self.summary),
            "missing_values": "counted in every series; statistics use the units with a value",
            "references": list(DESCRIPTIVES_REFERENCES),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DescriptivesConfiguration:
        return cls(
            experiment_id=data["experiment_id"],
            dataset_version_id=data["dataset_version_id"],
            mapping_id=data["mapping_id"],
            unit_column_id=data["columns"]["experimental_unit"],
            pair_column_id=data["columns"]["pair"],
            design_type=data["design_type"],
            variables=tuple((v["column_id"], v["name"]) for v in data["variables"]),
            factors=tuple((f["name"], f["column_id"], tuple(f["levels"])) for f in data["factors"]),
            series=tuple((s["label"], SeriesKind(s["kind"])) for s in data["series"]),
            independent_unit=data["independent_unit"],
            alpha=data["alpha"],
            summary=Summary(data["summary"]),
        )


@dataclass(frozen=True)
class Series:
    """One value (or None: missing) for each independent unit of the series."""

    label: str
    kind: SeriesKind
    unit_ids: tuple[str, ...]
    values: tuple[float | None, ...]

    @property
    def present(self) -> tuple[float, ...]:
        return tuple(v for v in self.values if v is not None)

    @property
    def missing(self) -> int:
        return len(self.values) - len(self.present)


@dataclass(frozen=True)
class DescriptivesInput:
    series: tuple[Series, ...]
    independent_units: int  # units, or pairs in a matched design


# ------------------------------------------------------------------------- input
def combination_labels(
    levels_a: Sequence[str], levels_b: Sequence[str]
) -> dict[tuple[str, str], str]:
    """A distinct label for every combination of levels, in design order."""
    labels: dict[tuple[str, str], str] = {}
    for a in levels_a:
        for b in levels_b:
            label = f"{a} × {b}"
            while label in labels.values():  # levels that themselves contain " × "
                label += "′"
            labels[(a, b)] = label
    return labels


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


def _shown(items: Sequence[object]) -> str:
    head = ", ".join(str(i) for i in items[:SHOWN])
    return head + (f" and {len(items) - SHOWN} more" if len(items) > SHOWN else "")


def _text(value: object) -> str | None:
    text = None if value is None else str(value)
    return text if text and text.strip() else None


def _identified(
    unit_values: Sequence[object], issues: list[AnalysisIssue]
) -> list[tuple[int, str]]:
    units = [_text(v) for v in unit_values]
    missing = [i + 1 for i, u in enumerate(units) if u is None]
    if missing:
        issues.append(
            _error("missing_unit_id", f"Rows without a unit identifier: {_shown(missing)}")
        )
    return [(i, u) for i, u in enumerate(units) if u is not None]


def _duplicates(keys: Sequence[str], issues: list[AnalysisIssue], where: str = "") -> None:
    repeated = sorted(k for k, n in Counter(keys).items() if n > 1)
    if repeated:
        issues.append(
            _error(
                "duplicate_unit_rows",
                f"More than one row{where} for: {_shown(repeated)}; counting the rows would "
                "overstate the number of independent units",
                "Correct the data, or reduce repeated readings to one value per unit first.",
            )
        )


def _numbers(
    labels: Sequence[str], values: Sequence[object], issues: list[AnalysisIssue]
) -> list[float | None]:
    numbers = [outcome_number(v) for v in values]
    invalid = [
        u for u, v, n in zip(labels, values, numbers, strict=True) if v is not None and n is None
    ]
    if invalid:
        issues.append(
            _error(
                "invalid_value",
                f"Values that are not finite numbers for {_shown(invalid)}",
                "Import the outcome as a numeric column.",
            )
        )
    return numbers


def _finished(
    series: Sequence[Series], independent_units: int, issues: list[AnalysisIssue]
) -> tuple[list[AnalysisIssue], DescriptivesInput | None]:
    if not any(s.present for s in series):
        issues.append(_error("no_values", "There is no value to describe"))
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    lacking = [s for s in series if s.missing]
    if lacking:
        what = "; ".join(f"{s.label}: {s.missing} of {len(s.values)}" for s in lacking[:SHOWN])
        more = f"; and {len(lacking) - SHOWN} more" if len(lacking) > SHOWN else ""
        issues.append(
            AnalysisIssue(
                Severity.WARNING,
                "missing_values_stated",
                f"Without a value: {what}{more}. They are counted in the table, and the "
                "statistics describe the others",
                "Report how many values are missing, and why.",
            )
        )
    return issues, DescriptivesInput(tuple(series), independent_units)


def validate_descriptives_configuration(config: DescriptivesConfiguration) -> list[AnalysisIssue]:
    issues = []
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(_error("invalid_alpha", "alpha must be between 0 and 0.5"))
    if config.summary not in tuple(Summary):
        issues.append(_error("invalid_summary", "Unknown choice of summary for the draft text"))
    return issues


def describe_groups(
    config: DescriptivesConfiguration,
    unit_values: Sequence[object],
    labels: Sequence[str | None],
    outcome_values: Sequence[object],
) -> tuple[list[AnalysisIssue], DescriptivesInput | None]:
    """Independent units, one row each, in declared groups or combinations of levels.
    ``labels`` holds each row's series label, or None when the row has no declared group."""
    issues = validate_descriptives_configuration(config)
    rows = _identified(unit_values, issues)
    _duplicates([u for _, u in rows], issues)
    expected = [label for label, _ in config.series]
    stray = [u for i, u in rows if labels[i] not in expected]
    if stray:
        issues.append(
            _error("unknown_group", f"Units outside the design's groups: {_shown(stray)}")
        )
    numbers = _numbers([u for _, u in rows], [outcome_values[i] for i, _ in rows], issues)
    series = []
    for label, kind in config.series:
        members = [(u, n) for (i, u), n in zip(rows, numbers, strict=True) if labels[i] == label]
        series.append(
            Series(label, kind, tuple(u for u, _ in members), tuple(n for _, n in members))
        )
    return _finished(series, len(rows), issues)


def describe_pairs(
    config: DescriptivesConfiguration,
    unit_values: Sequence[object],
    condition_values: Sequence[object],
    outcome_values: Sequence[object],
    pair_values: Sequence[object] | None = None,
) -> tuple[list[AnalysisIssue], DescriptivesInput | None]:
    """Two conditions and the differences second - first. Each unit (or matched pair) counts
    once per condition; one without a row or value under a condition is missing there."""
    issues = validate_descriptives_configuration(config)
    rows = _identified(unit_values, issues)
    first, second = config.levels
    if pair_values is not None:
        _duplicates([u for _, u in rows], issues)
        no_pair = [u for i, u in rows if _text(pair_values[i]) is None]
        if no_pair:
            issues.append(
                _error("missing_pair", f"Units without a pair identifier: {_shown(no_pair)}")
            )
    keys = [_text(pair_values[i]) or u if pair_values is not None else u for i, u in rows]
    conditions = [_text(condition_values[i]) for i, _ in rows]
    stray = [u for (_, u), c in zip(rows, conditions, strict=True) if c not in (first, second)]
    if stray:
        issues.append(
            _error("unknown_group", f"Units outside the design's conditions: {_shown(stray)}")
        )
    _duplicates(
        [f"{k} ({c})" for k, c in zip(keys, conditions, strict=True)], issues, " under a condition"
    )
    numbers = _numbers([u for _, u in rows], [outcome_values[i] for i, _ in rows], issues)
    found = {(k, c): n for k, c, n in zip(keys, conditions, numbers, strict=True)}
    units = tuple(dict.fromkeys(keys))
    one = tuple(found.get((u, first)) for u in units)
    two = tuple(found.get((u, second)) for u in units)
    differences = tuple(
        None if a is None or b is None else b - a for a, b in zip(one, two, strict=True)
    )
    series = [
        Series(label, kind, units, values)
        for (label, kind), values in zip(config.series, (one, two, differences), strict=True)
    ]
    return _finished(series, len(units), issues)


def repeated_labels(
    times: Sequence[str], treatments: Sequence[str] = ()
) -> dict[tuple[str | None, str], str]:
    """A distinct label for every time, or every treatment and time, in design order
    (treatment first, then the times in their order)."""
    if not treatments:
        return {(None, t): t for t in times}
    return dict(combination_labels(treatments, times))  # type: ignore[arg-type]


def describe_repeated(
    config: DescriptivesConfiguration,
    unit_values: Sequence[object],
    time_values: Sequence[object],
    outcome_values: Sequence[object],
    treatment_values: Sequence[object] | None = None,
) -> tuple[list[AnalysisIssue], DescriptivesInput | None]:
    """Each time, or each treatment and time, of a repeated-measures design (ADR-030). Every
    unit counts once per time; a unit without a row or a value at a time is missing there,
    never filled in. The series are not independent of one another: the same units recur."""
    issues = validate_descriptives_configuration(config)
    rows = _identified(unit_values, issues)
    times = config.factors[0][2]
    treatments = config.factors[1][2] if len(config.factors) > 1 else ()
    found_times = [_text(time_values[i]) for i, _ in rows]
    stray = sorted({u for (_, u), t in zip(rows, found_times, strict=True) if t not in times})
    if stray:
        issues.append(
            _error("unknown_group", f"Units at times outside the design: {_shown(stray)}")
        )
    _duplicates([f"{u} at {t}" for (_, u), t in zip(rows, found_times, strict=True)], issues, "")
    treatment_of: dict[str, str | None] = {}
    if treatment_values is not None:
        conflicting = set()
        for i, u in rows:
            level = _text(treatment_values[i])
            if treatment_of.setdefault(u, level) != level:
                conflicting.add(u)
        outside = sorted(u for u, level in treatment_of.items() if level not in treatments)
        if conflicting or outside:
            issues.append(
                _error(
                    "unknown_group",
                    "Each unit must keep one of the design's treatments on every row: "
                    f"{_shown(sorted(conflicting) or outside)}",
                )
            )
    numbers = _numbers([u for _, u in rows], [outcome_values[i] for i, _ in rows], issues)
    found = {(u, t): n for (_, u), t, n in zip(rows, found_times, numbers, strict=True)}
    units = tuple(dict.fromkeys(u for _, u in rows))
    labels = repeated_labels(times, treatments)
    series = []
    for (treatment, time), label in labels.items():
        members = tuple(u for u in units if treatment_of.get(u) == treatment)
        values = tuple(found.get((u, time)) for u in members)
        series.append(Series(label, SeriesKind.TIME, members, values))
    return _finished(series, len(units), issues)


def describe_variables(
    config: DescriptivesConfiguration,
    unit_values: Sequence[object],
    variable_values: Sequence[Sequence[object]],
) -> tuple[list[AnalysisIssue], DescriptivesInput | None]:
    """Each measured variable over the same independent units, one row per unit."""
    issues = validate_descriptives_configuration(config)
    rows = _identified(unit_values, issues)
    _duplicates([u for _, u in rows], issues)
    units = tuple(u for _, u in rows)
    series = [
        Series(label, kind, units, tuple(_numbers(units, [values[i] for i, _ in rows], issues)))
        for (label, kind), values in zip(config.series, variable_values, strict=True)
    ]
    return _finished(series, len(units), issues)


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class SeriesSummary:
    label: str
    kind: SeriesKind
    n: int  # units with a value
    missing: int  # units without one
    mean: float | None
    sd: float | None
    ci_lower: float | None
    ci_upper: float | None
    median: float | None
    q1: float | None
    q3: float | None
    minimum: float | None
    maximum: float | None

    def to_dict(self) -> dict[str, Any]:
        return {**self.__dict__, "kind": str(self.kind)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SeriesSummary:
        return cls(**{**data, "kind": SeriesKind(data["kind"])})


@dataclass(frozen=True)
class DescriptivesResult:
    independent_units: int
    conf_level: float
    series: tuple[SeriesSummary, ...]
    warnings: tuple[str, ...]
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)
    method: AnalysisMethod = AnalysisMethod.DESCRIPTIVES

    @property
    def experimental_units(self) -> int:
        return self.independent_units

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": FAMILY,
            "method": str(self.method),
            "independent_units": self.independent_units,
            "conf_level": self.conf_level,
            "series": [s.to_dict() for s in self.series],
            "warnings": list(self.warnings),
            "environment": self.environment,
            "model": self.model,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DescriptivesResult:
        return cls(
            independent_units=data["independent_units"],
            conf_level=data["conf_level"],
            series=tuple(SeriesSummary.from_dict(s) for s in data["series"]),
            warnings=tuple(data["warnings"]),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
        )


# ------------------------------------------------------------------- consistency
def quantile_type7(values: Sequence[float], probability: float) -> float:
    """Linear interpolation of the order statistics at 1 + (n - 1)p (R's default, type 7)."""
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    share = position - low
    return (1 - share) * ordered[low] + share * ordered[high]


def _expected(values: Sequence[float]) -> dict[str, float | None]:
    n = len(values)
    names = ("mean", "sd", "median", "q1", "q3", "minimum", "maximum")
    if n == 0:
        return dict.fromkeys(names)
    mean = math.fsum(values) / n
    squares = math.fsum((v - mean) * (v - mean) for v in values)
    return {
        "mean": mean,
        "sd": math.sqrt(squares / (n - 1)) if n > 1 else None,
        "median": quantile_type7(values, 0.5),
        "q1": quantile_type7(values, 0.25),
        "q3": quantile_type7(values, 0.75),
        "minimum": min(values),
        "maximum": max(values),
    }


def _plausible_half_width(alpha: float, n: int, summary: SeriesSummary, tolerance: float) -> bool:
    """The t interval is wider than the normal one with the same SD and n, and has no width
    when every value is the same. (The t quantile itself is checked in the reference tests.)"""
    assert summary.sd is not None and summary.ci_lower is not None and summary.ci_upper is not None
    half = (summary.ci_upper - summary.ci_lower) / 2
    if summary.sd == 0:
        return half <= tolerance
    normal = NormalDist().inv_cdf(1 - alpha / 2) * summary.sd / math.sqrt(n)
    return half >= normal * (1 - 1e-9) - tolerance


def check_descriptives_consistency(
    config: DescriptivesConfiguration, data: DescriptivesInput, result: DescriptivesResult
) -> list[str]:
    """Problems that make an engine result untrustworthy (never repaired)."""
    problems: list[str] = []
    if result.independent_units != data.independent_units:
        problems.append("the number of independent units does not match the plan")
    if abs(result.conf_level - (1 - config.alpha)) > 1e-12:
        problems.append("the confidence level does not match alpha")
    sent = [(s.label, s.kind, len(s.present), s.missing) for s in data.series]
    if [(s.label, s.kind, s.n, s.missing) for s in result.series] != sent:
        return [*problems, "the series or their counts of units do not match the data sent"]
    for summary, series in zip(result.series, data.series, strict=True):
        values = series.present
        tolerance = 1e-12 * max((abs(v) for v in values), default=0.0)
        for name, expected in _expected(values).items():
            got = getattr(summary, name)
            if (got is None) != (expected is None):
                problems.append(f"{summary.label}: {name} is missing or should not be given")
            elif expected is not None and not math.isclose(
                got, expected, rel_tol=1e-9, abs_tol=tolerance
            ):
                problems.append(f"{summary.label}: {name} does not match the data")
        lower, upper = summary.ci_lower, summary.ci_upper
        if (lower is None) != (len(values) < 2) or (upper is None) != (len(values) < 2):
            problems.append(f"{summary.label}: the interval needs at least two units")
        elif None not in (lower, upper, summary.mean, summary.sd):
            assert lower is not None and upper is not None and summary.mean is not None
            centre = (lower + upper) / 2
            if lower > upper or not math.isclose(
                centre, summary.mean, rel_tol=1e-9, abs_tol=tolerance + 1e-9 * (upper - lower)
            ):
                problems.append(f"{summary.label}: the interval is not centred on the mean")
            elif not _plausible_half_width(config.alpha, len(values), summary, tolerance):
                problems.append(f"{summary.label}: the interval does not follow from the SD")
    return problems
