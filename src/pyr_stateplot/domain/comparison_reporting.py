"""Draft manuscript text for a stored two-group comparison (standard library only).

Same rules as ``reporting``: every number comes from the stored result, nothing is
called significant, and p-values always come with the estimate and its interval.
"""

from __future__ import annotations

from dataclasses import dataclass

from pyr_stateplot.domain.analysis import AnalysisMethod, AnalysisRun, ReviewStatus
from pyr_stateplot.domain.comparisons import (
    METHOD_LABELS,
    ComparisonConfiguration,
    ComparisonResult,
)
from pyr_stateplot.domain.reporting import (
    AUTHOR_ITEMS,
    ManuscriptText,
    format_df,
    format_number,
    format_p,
    show_number,
)

_TESTS = {
    AnalysisMethod.WELCH_T: "Welch's t-test, which does not assume equal variances",
    AnalysisMethod.STUDENT_T: "Student's t-test, which assumes equal variances",
    AnalysisMethod.MANN_WHITNEY: (
        "the Mann–Whitney (Wilcoxon rank-sum) test, with the Hodges–Lehmann estimate of the "
        "shift in location"
    ),
    AnalysisMethod.PAIRED_T: "a paired t-test on the within-pair differences",
    AnalysisMethod.WILCOXON_SIGNED_RANK: (
        "the Wilcoxon signed-rank test on the within-pair differences, with the pseudomedian "
        "of the differences (Hodges–Lehmann); zero differences were left out of the ranks"
    ),
}
_ESTIMATES = {
    "mean_difference": "Difference in means",
    "location_shift": "Hodges–Lehmann shift",
    "mean_of_differences": "Mean within-pair difference",
    "pseudomedian": "Pseudomedian of the within-pair differences",
}
_EFFECTS = {
    "cohens_d": "Cohen's d_s",
    "hedges_g": "Hedges' g_s",
    "cohens_dz": "Cohen's d_z",
    "rank_biserial": "rank-biserial r",
}


def comparison_manuscript_text(
    run: AnalysisRun, *, outcome: str, factor: str, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    result = run.result
    config = run.configuration
    if result is None or not isinstance(result, ComparisonResult):
        raise ValueError("Only a completed comparison has text to report")
    assert isinstance(config, ComparisonConfiguration)
    first, second = config.levels
    level = f"{100 * (1 - config.alpha):g}%"
    groups = result.group_summaries
    rank = config.method in (AnalysisMethod.MANN_WHITNEY, AnalysisMethod.WILCOXON_SIGNED_RANK)
    if config.paired:
        kind = "matched pair" if config.pairing == "matched_units" else unit_type
        design = (
            f"Each {unit_type} was measured under both conditions"
            if config.pairing == "same_unit"
            else f"{unit_type.capitalize()}s were matched into pairs, one per condition"
        )
        counted = (
            f"n = {result.pairs} pairs, {result.experimental_units} {unit_type}s"
            if config.pairing == "matched_units"
            else f"n = {result.pairs}"
        )
        sample = f"{design}; the independent unit was the {kind} ({counted})."
        excluded = len(result.excluded_pairs)
        if excluded:
            sample += (
                f" {excluded} pair(s) without a value under both conditions were left out, as "
                "chosen before the analysis."
            )
        else:
            sample += " No values were excluded during the analysis."
    else:
        sizes = ", ".join(f"{g.group} {g.n}" for g in groups)
        sample = (
            f"The experimental unit was the {unit_type}, with one value per unit "
            f"(n = {result.experimental_units}: {sizes}). No values were transformed or "
            "excluded during the analysis."
        )
    test = result.test
    p_method = "" if test.p_value_method == "t distribution" else f" ({test.p_value_method})"
    environment = result.environment
    methods = (
        f"{outcome[:1].upper() + outcome[1:]} was compared between {first} and {second} "
        f"({factor}) with {_TESTS[config.method]}, two-sided. Differences are {second} − "
        f"{first}, with {level} confidence intervals. {sample} Diagnostics were computed for "
        "review; the software does not use them to select a test. Analyses used R "
        f"{environment.get('r_version', '?')} through PyR stateplot {app_version}."
    )
    centre = "Median" if rank else "Mean (SD)"
    summaries = "; ".join(
        (
            f"{g.group} {format_number(g.median)}"
            if rank and g.median is not None
            else f"{g.group} {format_number(g.mean)} ({format_number(g.sd)})"
        )
        + f", n = {g.n}"
        for g in groups
    )
    statistic = f"{test.statistic_name}"
    if test.df is not None:
        statistic += f"({format_df(test.df)})"
    statistic += f" = {format_number(test.statistic)}, {format_p(test.p_value)}{p_method}"
    estimate = result.estimate
    results = (
        f"{centre} {outcome}: {summaries}. {_ESTIMATES.get(estimate.name, estimate.name)} "
        f"({second} − {first}): {format_number(estimate.value)} ({level} CI "
        f"{format_number(estimate.ci_lower)} to {format_number(estimate.ci_upper)}); "
        f"{statistic}"
    )
    effects = []
    for effect in result.effect_sizes:
        text = f"{_EFFECTS.get(effect.name, effect.name)} = {format_number(effect.value)}"
        if effect.ci_lower is not None and effect.ci_upper is not None:
            text += (
                f" ({100 * effect.conf_level:g}% CI {format_number(effect.ci_lower)} to "
                f"{format_number(effect.ci_upper)})"
            )
        effects.append(text)
    if effects:
        results += f"; {', '.join(effects)}"
    results += "."
    items = AUTHOR_ITEMS
    if result.excluded_pairs:
        items = (
            *AUTHOR_ITEMS,
            f"Why the {len(result.excluded_pairs)} pair(s) left out have no value under both "
            "conditions, and whether that could be related to the outcome (leaving them out "
            "is a complete-case analysis)",
        )
    caution = None
    if run.review_status is not ReviewStatus.ACCEPTED:
        caution = "Draft: this result has not been scientifically reviewed"
    return ManuscriptText(methods, results, items, caution)


# ------------------------------------------------------------------ result tables
Cell = tuple[str, str | None]  # (display text, exact stored value for a tooltip)


@dataclass(frozen=True)
class ResultTable:
    key: str
    title: str
    headers: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]


def _n(value: float | None, *, p_value: bool = False) -> Cell:
    return show_number(value, p_value=p_value), None if value is None else repr(value)


def _between(low: float | None, high: float | None) -> Cell:
    if low is None or high is None:
        return "not given", None
    return f"{show_number(low)} to {show_number(high)}", f"{low!r} to {high!r}"


def comparison_tables(run: AnalysisRun) -> list[ResultTable]:
    """Display tables for a stored comparison; numbers rounded for reading, exact in tips."""
    result = run.result
    config = run.configuration
    if not isinstance(result, ComparisonResult) or not isinstance(config, ComparisonConfiguration):
        return []
    first, second = config.levels
    test = result.test
    if result.pairs is None:
        units = str(result.experimental_units)
    elif config.pairing == "matched_units":
        units = f"{result.pairs} pairs ({result.experimental_units} units)"
    else:
        units = f"{result.pairs} (each measured under both conditions)"
    statistic: Cell = (
        f"{test.statistic_name} = {show_number(test.statistic)}",
        repr(test.statistic),
    )
    tables = [
        ResultTable(
            "test",
            METHOD_LABELS[config.method],
            ("Statistic", "df", "p", "p-value from", "Independent units"),
            (
                (
                    statistic,
                    _n(test.df) if test.df is not None else ("—", None),
                    _n(test.p_value, p_value=True),
                    (test.p_value_method, None),
                    (units, None),
                ),
            ),
        ),
    ]
    estimate = result.estimate
    tables.append(
        ResultTable(
            "estimate",
            f"Estimate ({second} − {first})",
            ("Estimate", "Value", f"{show_number(100 * estimate.conf_level)}% CI", "Meaning"),
            (
                (
                    (_ESTIMATES.get(estimate.name, estimate.name), None),
                    _n(estimate.value),
                    _between(estimate.ci_lower, estimate.ci_upper),
                    (estimate.description, None),
                ),
            ),
        )
    )
    tables.append(
        ResultTable(
            "effects",
            "Effect size",
            ("Effect size", "Value", "Interval", "Basis"),
            tuple(
                (
                    (_EFFECTS.get(e.name, e.name), None),
                    _n(e.value),
                    _between(e.ci_lower, e.ci_upper),
                    (e.basis, None),
                )
                for e in result.effect_sizes
            ),
        )
    )
    tables.append(
        ResultTable(
            "groups",
            "Conditions" if config.paired else "Groups (experimental units)",
            ("Group", "n", "Mean", "SD", "Median"),
            tuple(
                ((g.group, None), (str(g.n), None), _n(g.mean), _n(g.sd), _n(g.median))
                for g in result.group_summaries
            ),
        )
    )
    diff = result.difference_summary
    if diff is not None:
        tables.append(
            ResultTable(
                "differences",
                f"Within-pair differences ({second} − {first})",
                ("Pairs", "Mean", "SD", "Median", "Zero differences"),
                (
                    (
                        (str(diff.n), None),
                        _n(diff.mean),
                        _n(diff.sd),
                        _n(diff.median),
                        (str(diff.zero_differences), None),
                    ),
                ),
            )
        )
    if result.excluded_pairs:
        tables.append(
            ResultTable(
                "excluded",
                "Pairs left out (chosen before the run: no value under both conditions)",
                ("Pair",),
                tuple(((p, None),) for p in result.excluded_pairs),
            )
        )
    tables.append(
        ResultTable(
            "diagnostics",
            "Diagnostics (for review only)",
            ("Diagnostic", "Statistic", "p", "Note"),
            tuple(
                (
                    (d.label, None),
                    (
                        f"{d.statistic_name} = {show_number(d.statistic)}"
                        if d.computed
                        else "not computed",
                        repr(d.statistic),
                    ),
                    _n(d.p_value, p_value=True),
                    (d.note, None),
                )
                for d in result.diagnostics
            ),
        )
    )
    return tables
