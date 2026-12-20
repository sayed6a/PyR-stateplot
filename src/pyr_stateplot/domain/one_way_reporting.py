"""Display tables of a stored one-way ANOVA; numbers rounded for reading, exact in tips."""

from __future__ import annotations

from pyr_stateplot.domain.analysis import (
    AnalysisConfiguration,
    AnalysisResult,
    AnalysisRun,
    comparisons_heading,
)
from pyr_stateplot.domain.comparison_reporting import Cell, ResultTable
from pyr_stateplot.domain.reporting import EFFECT_LABELS, limits_text, show_number


def _n(value: float | None, *, p_value: bool = False) -> Cell:
    return show_number(value, p_value=p_value), None if value is None else repr(value)


def one_way_tables(run: AnalysisRun) -> list[ResultTable]:
    result, config = run.result, run.configuration
    if not isinstance(result, AnalysisResult) or not isinstance(config, AnalysisConfiguration):
        return []
    test = result.test
    columns: list[tuple[str, Cell]] = [
        ("Statistic", (f"F = {show_number(test.statistic)}", repr(test.statistic))),
        ("df1", (str(test.df_numerator), None)),
        ("df2", _n(test.df_denominator)),
        ("p", _n(test.p_value, p_value=True)),
    ]
    if not config.welch:
        # Welch's F does not use a pooled variance, so showing one would mislead.
        columns.append(("Mean square within", _n(test.mean_sq_within)))
    columns += [
        ("Units", (str(result.experimental_units), None)),
        ("Groups", (str(result.group_count), None)),
    ]
    tables = [
        ResultTable(
            "test",
            "Welch's ANOVA (equal variances not assumed)"
            if config.welch
            else "One-way ANOVA (equal variances assumed)",
            tuple(header for header, _ in columns),
            (tuple(cell for _, cell in columns),),
        )
    ]
    if result.effect_sizes:
        tables.append(
            ResultTable(
                "effects",
                "Overall effect size",
                ("Effect size", "Value", "Interval", "Basis"),
                tuple(
                    (
                        (EFFECT_LABELS.get(e.name, e.name), None),
                        _n(e.value),
                        (
                            "not given"
                            if e.ci_lower is None
                            else f"{show_number(e.ci_lower)} to {show_number(e.ci_upper)}",
                            None,
                        ),
                        (e.basis, None),
                    )
                    for e in result.effect_sizes
                ),
            )
        )
    tables.append(
        ResultTable(
            "groups",
            "Groups (experimental units)",
            ("Group", "n", "Mean", "SD"),
            tuple(
                ((g.group, None), (str(g.n), None), _n(g.mean), _n(g.sd))
                for g in result.group_summaries
            ),
        )
    )
    level = f"{show_number(100 * result.comparisons[0].conf_level)}%" if result.comparisons else ""
    tables.append(
        ResultTable(
            "comparisons",
            comparisons_heading(config),
            ("Comparison", "Difference", f"{level} family-wise CI", "Adjusted p"),
            tuple(
                (
                    (f"{c.group_b} − {c.group_a}", None),
                    _n(c.estimate),
                    (
                        limits_text(c.ci_lower, c.ci_upper, show_number),
                        limits_text(c.ci_lower, c.ci_upper, repr),
                    ),
                    _n(c.p_adjusted, p_value=True),
                )
                for c in result.comparisons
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
