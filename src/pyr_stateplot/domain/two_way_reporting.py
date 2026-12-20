"""Draft manuscript text and display tables for a stored two-way ANOVA (standard library).

Same rules as ``reporting``: every number comes from the stored result, nothing is
called significant, and F tests are reported with the cell means and partial eta squared
with its interval (wasserstein-lazar-2016-asa). No pairwise comparisons are computed in
this release, so none are reported.
"""

from __future__ import annotations

from pyr_stateplot.domain.analysis import AnalysisRun, ReviewStatus
from pyr_stateplot.domain.comparison_reporting import Cell, ResultTable
from pyr_stateplot.domain.reporting import (
    AUTHOR_ITEMS,
    ManuscriptText,
    format_df,
    format_number,
    format_p,
    show_number,
)
from pyr_stateplot.domain.two_way import (
    INTERACTION_NOTE,
    SS_LABELS,
    TERMS,
    SumsOfSquares,
    TwoWayConfiguration,
    TwoWayResult,
)

_SS_TEXT = {
    SumsOfSquares.TYPE_II: (
        "Type II sums of squares (each main effect adjusted for the other, the interaction "
        "for both)"
    ),
    SumsOfSquares.TYPE_III: (
        "Type III sums of squares (each term adjusted for all others, with sum-to-zero coding)"
    ),
}

TWO_WAY_AUTHOR_ITEMS = (
    *AUTHOR_ITEMS,
    "Why this type of sums of squares was chosen, if the design is unbalanced",
    "Which follow-up comparisons, if any, were planned (none were computed here)",
)


def _parts(run: AnalysisRun) -> tuple[TwoWayConfiguration, TwoWayResult]:
    result, config = run.result, run.configuration
    if not isinstance(result, TwoWayResult) or not isinstance(config, TwoWayConfiguration):
        raise ValueError("Only a completed two-way ANOVA has text to report")
    return config, result


def two_way_manuscript_text(
    run: AnalysisRun, *, outcome: str, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    config, result = _parts(run)
    level = f"{100 * (1 - config.alpha):g}%"
    cells = result.cell_summaries
    sizes = ", ".join(f"{c.group} {c.n}" for c in cells)
    balance = "balanced" if result.balanced else "unbalanced"
    environment = result.environment
    methods = (
        f"{outcome[:1].upper() + outcome[1:]} was analysed with a two-way analysis of variance "
        f"with factors {config.factor_a} ({', '.join(config.levels_a)}) and {config.factor_b} "
        f"({', '.join(config.levels_b)}) and their interaction, using "
        f"{_SS_TEXT[config.sums_of_squares]}. F tests assume equal variances in all "
        f"combinations of levels. The experimental unit was the {unit_type}, with one value "
        f"per unit (n = {result.experimental_units}; {balance}: {sizes}). No values were "
        "transformed or excluded during the analysis. Partial η² is reported for each term "
        f"with a {level} confidence interval. The Shapiro–Wilk and Brown–Forsythe statistics "
        "were computed for review; the software does not use them to select a test. No "
        "pairwise comparisons were computed. Analyses used R "
        f"{environment.get('r_version', '?')} through PyR stateplot {app_version}."
    )
    means = "; ".join(
        f"{c.group} {format_number(c.mean)} ({format_number(c.sd)}), n = {c.n}" for c in cells
    )
    residual_df = format_df(result.residual.df)
    tests = []
    for name in TERMS:
        term = result.term(name)
        if term is None:
            continue
        text = (
            f"{config.term_label(name)}: F({term.df}, {residual_df}) = "
            f"{format_number(term.f)}, {format_p(term.p_value)}"
        )
        effect = result.effect(name)
        if effect is not None:
            text += f", partial η² = {format_number(effect.value)}"
            if effect.ci_lower is not None and effect.ci_upper is not None:
                text += (
                    f" ({100 * effect.conf_level:g}% CI {format_number(effect.ci_lower)} to "
                    f"{format_number(effect.ci_upper)})"
                )
        tests.append(text)
    results = f"Mean (SD) {outcome}: {means}. " + "; ".join(tests) + "."
    caution = None
    if run.review_status is not ReviewStatus.ACCEPTED:
        caution = "Draft: this result has not been scientifically reviewed"
    return ManuscriptText(methods, f"{results} {INTERACTION_NOTE}", TWO_WAY_AUTHOR_ITEMS, caution)


def _n(value: float | None, *, p_value: bool = False) -> Cell:
    return show_number(value, p_value=p_value), None if value is None else repr(value)


def _between(low: float | None, high: float | None) -> Cell:
    if low is None or high is None:
        return "not given", None
    return f"{show_number(low)} to {show_number(high)}", f"{low!r} to {high!r}"


def two_way_tables(run: AnalysisRun) -> list[ResultTable]:
    """Display tables for a stored two-way ANOVA; rounded for reading, exact in tips."""
    result, config = run.result, run.configuration
    if not isinstance(result, TwoWayResult) or not isinstance(config, TwoWayConfiguration):
        return []
    residual = result.residual
    rows: list[tuple[Cell, ...]] = [
        (
            (config.term_label(t.term), None),
            (str(t.df), None),
            _n(t.sum_sq),
            _n(t.mean_sq),
            _n(t.f),
            _n(t.p_value, p_value=True),
        )
        for t in result.terms
    ]
    rows.append(
        (
            ("Residual", None),
            (str(residual.df), None),
            _n(residual.sum_sq),
            _n(residual.mean_sq),
            ("", None),
            ("", None),
        )
    )
    balance = "balanced" if result.balanced else "unbalanced"
    tables = [
        ResultTable(
            "anova",
            f"Two-way ANOVA ({SS_LABELS[result.sums_of_squares]} sums of squares, {balance}, "
            f"{result.experimental_units} independent units)",
            ("Term", "df", "Sum of squares", "Mean square", "F", "p"),
            tuple(rows),
        ),
        ResultTable(
            "effects",
            "Effect sizes",
            ("Term", "Partial η²", "Interval", "Basis"),
            tuple(
                (
                    (config.term_label(e.term), None),
                    _n(e.value),
                    _between(e.ci_lower, e.ci_upper),
                    (e.basis, None),
                )
                for e in result.effect_sizes
            ),
        ),
    ]
    level = show_number(100 * result.cell_summaries[0].conf_level) if result.cell_summaries else ""
    tables.append(
        ResultTable(
            "cells",
            "Combinations of levels (experimental units)",
            (config.factor_a, config.factor_b, "n", "Mean", "SD", f"{level}% CI of mean"),
            tuple(
                (
                    (c.level_a, None),
                    (c.level_b, None),
                    (str(c.n), None),
                    _n(c.mean),
                    _n(c.sd),
                    _between(c.ci_lower, c.ci_upper),
                )
                for c in result.cell_summaries
            ),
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
