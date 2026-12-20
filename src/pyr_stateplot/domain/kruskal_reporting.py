"""Draft manuscript text and display tables for a stored Kruskal-Wallis test (ADR-022).

Same rules as ``reporting``: every number comes from the stored result, nothing is called
significant, and the text says what H tests: whether the groups come from the same
distribution, which reads as a difference in location only if their shapes are alike
(kruskal-wallis-1952). Dunn's comparisons are reported with both p-values, as Holm's
procedure asks (holm-1979).
"""

from __future__ import annotations

from pyr_stateplot.domain.analysis import AnalysisRun, ReviewStatus
from pyr_stateplot.domain.comparison_reporting import Cell, ResultTable
from pyr_stateplot.domain.kruskal_wallis import (
    EXACT_MAX_ASSIGNMENTS,
    P_EXACT,
    SMALL_GROUP,
    KruskalWallisConfiguration,
    KruskalWallisResult,
    KruskalWallisTest,
    assignments,
)
from pyr_stateplot.domain.reporting import (
    AUTHOR_ITEMS,
    ManuscriptText,
    format_number,
    format_p,
    show_number,
)

KW_AUTHOR_ITEMS = (
    *AUTHOR_ITEMS,
    "Whether the groups' distributions have a similar shape, if a difference is to be read "
    "as a shift in location (median)",
)


def _parts(run: AnalysisRun) -> tuple[KruskalWallisConfiguration, KruskalWallisResult]:
    result, config = run.result, run.configuration
    if not isinstance(result, KruskalWallisResult) or not isinstance(
        config, KruskalWallisConfiguration
    ):
        raise ValueError("Only a completed Kruskal–Wallis test has text to report")
    return config, result


def _p_method_sentence(test: KruskalWallisTest, sizes: list[int]) -> str:
    if test.p_chi_squared is None:  # stored before exact p-values (2026-12-13)
        return (
            f"the p-value comes from the chi-squared approximation with {test.df} degrees of "
            "freedom"
        )
    count = assignments(sizes)
    if test.p_method == P_EXACT:
        return (
            f"the p-value is exact: the proportion of all {count:,} ways to assign the ranks "
            "to groups of these sizes that give an H at least as large as the one observed"
            + (" (given the tied values)" if test.tied_values else "")
            + f"; the chi-squared approximation with {test.df} degrees of freedom is also "
            "reported"
        )
    return (
        f"the p-value comes from the chi-squared approximation with {test.df} degrees of "
        f"freedom (no exact p-value: the group sizes allow {count:.3g} assignments, more "
        f"than the {EXACT_MAX_ASSIGNMENTS:,} that are enumerated)"
    )


def _p_text(test: KruskalWallisTest) -> str:
    if test.p_method == P_EXACT and test.p_exact is not None and test.p_chi_squared is not None:
        return (
            f"exact {format_p(test.p_exact)} (chi-squared approximation "
            f"{format_p(test.p_chi_squared)})"
        )
    return f"{format_p(test.p_value)} (chi-squared approximation)"


def kruskal_manuscript_text(
    run: AnalysisRun, *, outcome: str, factor: str, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    config, result = _parts(run)
    groups = result.group_summaries
    sizes = ", ".join(f"{g.group} {g.n}" for g in groups)
    environment = result.environment
    pairs = len(result.comparisons)
    p_method = _p_method_sentence(result.test, [g.n for g in groups])
    methods = (
        f"{outcome[:1].upper() + outcome[1:]} was compared across {len(groups)} levels of "
        f"{factor} ({', '.join(config.levels)}) with the Kruskal–Wallis test: all values were "
        "ranked together, tied values were given their mean rank and H was corrected for "
        f"ties; {p_method}. All pairs of groups were then compared with Dunn's test (mean "
        "ranks from the same ranking), with p-values adjusted for all "
        f"{pairs} comparisons by Holm's procedure. The test compares the distributions of the "
        "groups; a difference reads as a shift in location only if the distributions have a "
        f"similar shape. The experimental unit was the {unit_type}, with one value per unit "
        f"(n = {result.experimental_units}: {sizes}). No values were transformed or excluded "
        f"during the analysis. Analyses used R {environment.get('r_version', '?')} through "
        f"PyR stateplot {app_version}."
    )
    medians = "; ".join(
        f"{g.group} {format_number(g.median)} ({format_number(g.q1)} to "
        f"{format_number(g.q3)}), n = {g.n}"
        for g in groups
    )
    test = result.test
    text = f"H({test.df}) = {format_number(test.statistic)}, {_p_text(test)}"
    epsilon = result.effect("epsilon_squared")
    if epsilon is not None:
        text += f"; ε² = {format_number(epsilon.value)}"
    comparisons = "; ".join(
        f"{c.group_b} − {c.group_a}: mean-rank difference {format_number(c.mean_rank_difference)}"
        f", z = {format_number(c.z)}, unadjusted {format_p(c.p_unadjusted)}, Holm-adjusted "
        f"{format_p(c.p_adjusted)}"
        for c in result.comparisons
    )
    results = (
        f"Median (lower to upper quartile) {outcome}: {medians}. {text}. Dunn's comparisons: "
        f"{comparisons}."
    )
    if min(g.n for g in groups) < SMALL_GROUP and test.p_method != P_EXACT:
        results += (
            f" At least one group has fewer than {SMALL_GROUP} units, so the chi-squared "
            "p-value is an approximation that can be inaccurate, and the group sizes allow too "
            "many assignments for an exact p-value."
        )
    caution = None
    if run.review_status is not ReviewStatus.ACCEPTED:
        caution = "Draft: this result has not been scientifically reviewed"
    return ManuscriptText(methods, results, KW_AUTHOR_ITEMS, caution)


def _n(value: float | None, *, p_value: bool = False) -> Cell:
    return show_number(value, p_value=p_value), None if value is None else repr(value)


def kruskal_tables(run: AnalysisRun) -> list[ResultTable]:
    """Display tables for a stored Kruskal-Wallis test; rounded for reading, exact in tips."""
    result, config = run.result, run.configuration
    if not isinstance(result, KruskalWallisResult) or not isinstance(
        config, KruskalWallisConfiguration
    ):
        return []
    test = result.test
    exact = test.p_method == P_EXACT
    if exact:
        exact_cell: Cell = _n(test.p_exact, p_value=True)
    elif test.p_chi_squared is None:
        exact_cell = ("not computed", None)
    else:
        sizes = [g.n for g in result.group_summaries]
        exact_cell = (
            "not computed",
            f"{assignments(sizes):.3g} assignments; at most {EXACT_MAX_ASSIGNMENTS:,} are "
            "enumerated",
        )
    chi = test.p_chi_squared if test.p_chi_squared is not None else test.p_value
    return [
        ResultTable(
            "test",
            "Kruskal–Wallis test (corrected for ties; "
            + ("exact p-value reported" if exact else "chi-squared approximation reported")
            + ")",
            ("Statistic", "df", "Exact p", "Chi-squared p", "Tie correction", "Units", "Groups"),
            (
                (
                    (f"H = {show_number(test.statistic)}", repr(test.statistic)),
                    (str(test.df), None),
                    exact_cell,
                    _n(chi, p_value=True),
                    _n(test.tie_correction),
                    (str(result.experimental_units), None),
                    (str(result.group_count), None),
                ),
            ),
        ),
        ResultTable(
            "effects",
            "Effect size",
            ("Effect size", "Value", "Basis"),
            tuple(
                (("ε² (epsilon squared)", None), _n(e.value), (e.basis, None))
                for e in result.effect_sizes
            ),
        ),
        ResultTable(
            "groups",
            "Groups (experimental units)",
            ("Group", "n", "Median", "Lower quartile", "Upper quartile", "Range", "Mean rank"),
            tuple(
                (
                    (g.group, None),
                    (str(g.n), None),
                    _n(g.median),
                    _n(g.q1),
                    _n(g.q3),
                    (
                        f"{show_number(g.minimum)} to {show_number(g.maximum)}",
                        f"{g.minimum!r} to {g.maximum!r}",
                    ),
                    _n(g.mean_rank),
                )
                for g in result.group_summaries
            ),
        ),
        ResultTable(
            "comparisons",
            f"Dunn's comparisons, Holm-adjusted for all {len(result.comparisons)} pairs",
            ("Comparison", "Mean-rank difference", "z", "Unadjusted p", "Holm-adjusted p"),
            tuple(
                (
                    (f"{c.group_b} − {c.group_a}", None),
                    _n(c.mean_rank_difference),
                    _n(c.z),
                    _n(c.p_unadjusted, p_value=True),
                    _n(c.p_adjusted, p_value=True),
                )
                for c in result.comparisons
            ),
        ),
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
        ),
    ]
