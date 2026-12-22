"""Draft manuscript text and display table for descriptive statistics (ADR-024).

Every number comes from the stored result. The text says what n counts, how many values are
missing and which summary was chosen before the run; it never offers the confidence interval
as a measure of spread.
"""

from __future__ import annotations

from pyr_stateplot.domain.analysis import AnalysisRun, ReviewStatus
from pyr_stateplot.domain.comparison_reporting import Cell, ResultTable
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    DescriptivesResult,
    SeriesKind,
    SeriesSummary,
    Summary,
)
from pyr_stateplot.domain.reporting import ManuscriptText, format_number, show_number

MAX_SERIES_IN_TEXT = 12
AUTHOR_ITEMS = (
    "How the units were selected, and the population they represent",
    "How the sample size was decided",
    "Why any value is missing, and any units or values excluded before import, with reasons",
    "Units of measurement for every outcome, and where the data are available",
    "A graph that shows the individual values, if the groups are small",
)
KIND_TITLES = {
    SeriesKind.GROUP: "Group",
    SeriesKind.CONDITION: "Condition",
    SeriesKind.COMBINATION: "Combination of levels",
    SeriesKind.VARIABLE: "Variable",
    SeriesKind.TIME: "Time",
}


def _limits(low: float | None, high: float | None) -> Cell:
    if low is None or high is None:
        return show_number(None), None
    return f"{show_number(low)} to {show_number(high)}", f"{low!r} to {high!r}"


def _value(value: float | None) -> Cell:
    return show_number(value), None if value is None else repr(value)


def _described(series: SeriesSummary, summary: Summary) -> str:
    name = "Within-pair difference" if series.kind is SeriesKind.DIFFERENCE else series.label
    if series.kind is SeriesKind.DIFFERENCE:
        name += f" ({series.label})"
    missing = f", {series.missing} missing" if series.missing else ""
    if series.n == 0 or series.mean is None or series.median is None:
        return f"{name}: no values{missing}"
    if summary is Summary.MEAN_SD:
        spread = "SD not defined" if series.sd is None else format_number(series.sd)
        found = f"{format_number(series.mean)} ({spread})"
    else:
        assert series.q1 is not None and series.q3 is not None
        found = (
            f"{format_number(series.median)} ({format_number(series.q1)} to "
            f"{format_number(series.q3)})"
        )
    return f"{name}: {found}, n = {series.n}{missing}"


def descriptives_manuscript_text(
    run: AnalysisRun, *, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    config, result = run.configuration, run.result
    if not isinstance(result, DescriptivesResult) or not isinstance(
        config, DescriptivesConfiguration
    ):
        raise ValueError("Only completed descriptive statistics have text to report")
    summary = Summary(config.summary)
    names = [name for _, name in config.variables]
    what = ", ".join(names) if len(names) <= 5 else f"{len(names)} variables"
    by = " and ".join(name for name, _, _ in config.factors)
    centre = (
        "the mean (sample standard deviation)"
        if summary is Summary.MEAN_SD
        else "the median (lower to upper quartile, R type 7)"
    )
    pairs = config.independent_unit == "pair"
    unit = f"matched pair of {unit_type}s" if pairs else unit_type
    methods = f"{what[:1].upper() + what[1:]} {'is' if len(names) == 1 else 'are'} described"
    methods += f" by {by}" if by else ""
    methods += (
        f" with {centre}. The independent unit was the {unit} ({result.independent_units} in "
        "all), and n is the number of units with a value."
    )
    if any(s.kind is SeriesKind.DIFFERENCE for s in result.series):
        methods += " Within-pair differences use the pairs with both values."
    if any(s.kind is SeriesKind.TIME for s in result.series):
        methods += (
            " The same units were measured at every time, so the summaries at different times "
            "are not independent of one another."
        )
    if any(s.missing for s in result.series):
        methods += " Missing values are stated and were not replaced."
    else:
        methods += " No values were missing."
    version = result.environment.get("r_version", "?")
    methods += (
        " No hypothesis was tested. Calculations used R "
        f"{version} through PyR stateplot {app_version}."
    )
    if len(result.series) <= MAX_SERIES_IN_TEXT:
        results = "; ".join(_described(s, summary) for s in result.series) + "."
    else:
        results = f"The {len(result.series)} summaries are given in the table."
    accepted = run.review_status is ReviewStatus.ACCEPTED
    caution = None if accepted else "Draft: this result has not been scientifically reviewed"
    return ManuscriptText(methods, results, AUTHOR_ITEMS, caution)


def descriptives_tables(run: AnalysisRun) -> list[ResultTable]:
    """One table; rounded for reading, exact in tips."""
    result = run.result
    if not isinstance(result, DescriptivesResult):
        return []
    title = KIND_TITLES.get(result.series[0].kind, "Series")
    config = run.configuration
    if result.series[0].kind is SeriesKind.TIME and isinstance(config, DescriptivesConfiguration):
        title = " × ".join(name for name, _, _ in reversed(config.factors))  # treatment × time
    level = f"{show_number(100 * result.conf_level)}%"
    counted = "pairs" if getattr(run.configuration, "independent_unit", "") == "pair" else "units"
    return [
        ResultTable(
            "descriptives",
            f"Descriptive statistics (n = {counted} with a value)",
            (title, "n", "Missing", "Mean", "SD", "Median", "Quartiles", "Range",
             f"{level} CI of the mean"),
            tuple(
                (
                    (
                        f"Difference: {s.label}" if s.kind is SeriesKind.DIFFERENCE else s.label,
                        None,
                    ),
                    (str(s.n), None),
                    (str(s.missing), None),
                    _value(s.mean),
                    _value(s.sd),
                    _value(s.median),
                    _limits(s.q1, s.q3),
                    _limits(s.minimum, s.maximum),
                    _limits(s.ci_lower, s.ci_upper),
                )
                for s in result.series
            ),
        )
    ]  # fmt: skip
