"""Draft manuscript text and display tables for correlation and linear regression (ADR-023).

Same rules as ``reporting``: every number comes from the stored result, nothing is called
significant, and the text says how each p-value was computed, that coefficients are not
adjusted for their number, and that an association is not a cause.
"""

from __future__ import annotations

from pyr_stateplot.domain.analysis import AnalysisMethod, AnalysisRun, Diagnostic, ReviewStatus
from pyr_stateplot.domain.comparison_reporting import Cell, ResultTable
from pyr_stateplot.domain.correlation import (
    ASSOCIATION_NOTE,
    METHOD_LABELS,
    P_EDGEWORTH,
    P_EXACT,
    P_METHOD_LABELS,
    CorrelationConfiguration,
    CorrelationResult,
    CorrelationTest,
    VariableSummary,
)
from pyr_stateplot.domain.linear_regression import (
    INFLUENCE_LABELS,
    INTERCEPT,
    REGRESSION_NOTE,
    RegressionConfiguration,
    RegressionResult,
)
from pyr_stateplot.domain.reporting import ManuscriptText, format_number, format_p, show_number

VARIABLES_AUTHOR_ITEMS = (
    "How the units were selected, and the population they represent",
    "How the sample size was decided",
    "Any units or values excluded before import, with reasons",
    "Whether these variables and this analysis were chosen before the data were seen",
    "Whether other variables or analyses were tried and are not reported here",
    "Units of measurement for every variable, and where the data are available",
)
CORRELATION_AUTHOR_ITEMS = (
    *VARIABLES_AUTHOR_ITEMS,
    "Whether a scatter plot shows the form of association the coefficient measures (linear "
    "for Pearson, monotonic for Spearman), and any outlying units",
)
REGRESSION_AUTHOR_ITEMS = (
    *VARIABLES_AUTHOR_ITEMS,
    "Whether plots of the residuals support a linear relation and equal variance, and any "
    "influential units",
)
MAX_UNITS_NAMED = 10


def _n(value: float | None, *, p_value: bool = False) -> Cell:
    return show_number(value, p_value=p_value), None if value is None else repr(value)


def _caution(run: AnalysisRun) -> str | None:
    if run.review_status is ReviewStatus.ACCEPTED:
        return None
    return "Draft: this result has not been scientifically reviewed"


def _percent(level: float) -> str:
    return f"{100 * level:g}%"


def _left_out(units: tuple[str, ...], unit_type: str) -> str:
    if not units:
        return "No values were transformed or excluded during the analysis."
    named = ", ".join(units[:MAX_UNITS_NAMED])
    if len(units) > MAX_UNITS_NAMED:
        named += f" and {len(units) - MAX_UNITS_NAMED} more"
    return (
        f"{len(units)} {unit_type}(s) without a value of every variable were left out, as "
        f"chosen before the analysis ({named}); no values were transformed."
    )


def _engine(result: CorrelationResult | RegressionResult, app_version: str) -> str:
    version = result.environment.get("r_version", "?")
    return f"Analyses used R {version} through PyR stateplot {app_version}."


def correlation_p_text(test: CorrelationTest) -> str:
    """The p-value for reading; an approximate one is not given digits it does not have."""
    if test.p_less_than is not None:
        return f"p < {test.p_less_than:g}"
    return format_p(test.p_value)


def _p_cell(test: CorrelationTest) -> Cell:
    """An approximate p-value below its limit is never shown with digits it does not have."""
    if test.p_less_than is not None:
        return (
            f"< {test.p_less_than:g}",
            f"The approximation gives {test.p_value!r}, which is not accurate this far in the tail",
        )
    return _n(test.p_value, p_value=True)


# ------------------------------------------------------------------ correlation
def _spearman_p_sentence(result: CorrelationResult) -> str:
    test = result.test
    if test.p_method == P_EXACT:
        tied = any(v.tied_values for v in result.variable_summaries)
        return (
            f"the two-sided p-value is exact: the proportion of all {test.exact_orderings:,} "
            "orderings of the ranks whose |ρ| is at least the one observed"
            + (" (given the tied values)" if tied else "")
        )
    if test.p_method == P_EDGEWORTH:
        return "the two-sided p-value comes from an Edgeworth series approximation (AS 89)"
    return "the two-sided p-value comes from the t approximation"


def correlation_manuscript_text(
    run: AnalysisRun, *, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    config, result = run.configuration, run.result
    if not isinstance(result, CorrelationResult) or not isinstance(
        config, CorrelationConfiguration
    ):
        raise ValueError("Only a completed correlation has text to report")
    x, y, n = config.x_name, config.y_name, result.n_units
    estimate, test = result.estimate, result.test
    pearson = result.method is AnalysisMethod.PEARSON
    if pearson:
        how = (
            "Pearson's correlation coefficient (r), which measures linear association; the "
            f"two-sided p-value comes from the t distribution with {test.df} degrees of freedom "
            f"and the {_percent(1 - config.alpha)} confidence interval from Fisher's z "
            "transformation (approximate), both of which assume that the two variables are "
            "bivariate normal"
        )
    else:
        how = (
            "Spearman's rank correlation coefficient (ρ; tied values given their mean rank), "
            f"which measures monotonic association; {_spearman_p_sentence(result)}"
        )
    methods = (
        f"The association between {x} and {y} was described by {how}. The experimental unit "
        f"was the {unit_type}, with one value of each variable per unit (n = {n}). "
        f"{_left_out(result.excluded_units, unit_type)} {_engine(result, app_version)}"
    )
    if pearson:
        assert estimate.ci_lower is not None and estimate.ci_upper is not None
        assert result.r_squared is not None
        found = (
            f"r = {format_number(estimate.value)} ({_percent(1 - config.alpha)} CI "
            f"{format_number(estimate.ci_lower)} to {format_number(estimate.ci_upper)}), "
            f"t({test.df}) = {format_number(test.statistic)}, {correlation_p_text(test)}, "
            f"r² = {format_number(result.r_squared)}"
        )
    else:
        found = f"ρ = {format_number(estimate.value)}, {correlation_p_text(test)}"
    results = f"{x} and {y}: {found}, n = {n}. {ASSOCIATION_NOTE}."
    return ManuscriptText(methods, results, CORRELATION_AUTHOR_ITEMS, _caution(run))


def _summary_table(summaries: tuple[VariableSummary, ...]) -> ResultTable:
    return ResultTable(
        "variables",
        "Variables (experimental units)",
        ("Variable", "n", "Mean", "SD", "Median", "Range", "Tied values"),
        tuple(
            (
                (v.variable, None),
                (str(v.n), None),
                _n(v.mean),
                _n(v.sd),
                _n(v.median),
                (
                    f"{show_number(v.minimum)} to {show_number(v.maximum)}",
                    f"{v.minimum!r} to {v.maximum!r}",
                ),
                (str(v.tied_values), None),
            )
            for v in summaries
        ),
    )


def _excluded_table(units: tuple[str, ...]) -> list[ResultTable]:
    if not units:
        return []
    return [
        ResultTable(
            "excluded",
            f"Left out: {len(units)} unit(s) without a value of every variable",
            ("Unit",),
            tuple(((u, None),) for u in units),
        )
    ]


def _diagnostics_table(diagnostics: tuple[Diagnostic, ...]) -> ResultTable:
    return ResultTable(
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
            for d in diagnostics
        ),
    )


def correlation_tables(run: AnalysisRun) -> list[ResultTable]:
    """Display tables for a stored correlation; rounded for reading, exact in tips."""
    result, config = run.result, run.configuration
    if not isinstance(result, CorrelationResult) or not isinstance(
        config, CorrelationConfiguration
    ):
        return []
    estimate, test = result.estimate, result.test
    units = (str(result.n_units), None)
    p_from = (P_METHOD_LABELS[test.p_method], None)
    title = f"{METHOD_LABELS[result.method]}: {config.x_name} and {config.y_name}"
    if result.method is AnalysisMethod.PEARSON:
        headers: tuple[str, ...] = (
            "r", f"{_percent(1 - config.alpha)} CI (Fisher z)", "r²", "t", "df", "p",
            "p-value from", "Units",
        )  # fmt: skip
        row: tuple[Cell, ...] = (
            _n(estimate.value),
            (
                f"{show_number(estimate.ci_lower)} to {show_number(estimate.ci_upper)}",
                f"{estimate.ci_lower!r} to {estimate.ci_upper!r}",
            ),
            _n(result.r_squared),
            _n(test.statistic),
            (str(test.df), None),
            _p_cell(test),
            p_from,
            units,
        )
    else:
        headers = ("ρ", "S", "p", "p-value from", "Units")
        row = (_n(estimate.value), _n(test.statistic), _p_cell(test), p_from, units)
    return [
        ResultTable("test", title, headers, (row,)),
        _summary_table(result.variable_summaries),
        *_excluded_table(result.excluded_units),
        _diagnostics_table(result.diagnostics),
    ]


# ------------------------------------------------------------ linear regression
def regression_manuscript_text(
    run: AnalysisRun, *, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    config, result = run.configuration, run.result
    if not isinstance(result, RegressionResult) or not isinstance(config, RegressionConfiguration):
        raise ValueError("Only a completed linear regression has text to report")
    names, y, fit = config.predictor_names, config.response_name, result.fit
    several = len(names) > 1
    level = _percent(1 - config.alpha)
    listed = names[0] if not several else ", ".join(names[:-1]) + f" and {names[-1]}"
    methods = (
        f"{y} was regressed on {listed} by ordinary least squares with an intercept"
        + (", all predictors entered together" if several else "")
        + f". Coefficients are given with {level} confidence intervals and two-sided t tests on "
        f"{fit.df_residual} residual degrees of freedom, not adjusted for the number of "
        "coefficients; the overall F test is of all slopes being zero. The tests and intervals "
        "assume independent units, a linear relation and normal errors of equal variance. The "
        f"experimental unit was the {unit_type}, with one value of each variable per unit "
        f"(n = {result.n_units}). {_left_out(result.excluded_units, unit_type)} "
        f"{_engine(result, app_version)}"
    )
    slopes = "; ".join(
        f"{'intercept' if c.term == INTERCEPT else c.term} {format_number(c.estimate)} "
        f"({level} CI {format_number(c.ci_lower)} to {format_number(c.ci_upper)}), "
        f"t({c.df}) = {format_number(c.t)}, {format_p(c.p_value)}"
        for c in (*result.coefficients[1:], result.coefficients[0])
    )
    results = (
        f"Coefficients for {y}: {slopes}. R² = {format_number(fit.r_squared)} (adjusted "
        f"{format_number(fit.adjusted_r_squared)}), residual standard error "
        f"{format_number(fit.residual_standard_error)}; overall F({fit.df_model}, "
        f"{fit.df_residual}) = {format_number(fit.f_statistic)}, {format_p(fit.p_value)}. "
        f"{REGRESSION_NOTE}."
    )
    return ManuscriptText(methods, results, REGRESSION_AUTHOR_ITEMS, _caution(run))


def regression_tables(run: AnalysisRun) -> list[ResultTable]:
    """Display tables for a stored regression; rounded for reading, exact in tips."""
    result, config = run.result, run.configuration
    if not isinstance(result, RegressionResult) or not isinstance(config, RegressionConfiguration):
        return []
    fit = result.fit
    several = len(config.predictors) > 1
    headers = ["Term", "Estimate", f"{_percent(1 - config.alpha)} CI", "SE", "t", "df", "p"]
    if several:
        headers.append("VIF")
    return [
        ResultTable(
            "coefficients",
            f"Coefficients for {config.response_name} (p-values and intervals not adjusted for "
            "the number of coefficients)",
            tuple(headers),
            tuple(
                (
                    ("Intercept" if c.term == INTERCEPT else c.term, None),
                    _n(c.estimate),
                    (
                        f"{show_number(c.ci_lower)} to {show_number(c.ci_upper)}",
                        f"{c.ci_lower!r} to {c.ci_upper!r}",
                    ),
                    _n(c.standard_error),
                    _n(c.t),
                    (str(c.df), None),
                    _n(c.p_value, p_value=True),
                    *((_n(c.vif),) if several else ()),
                )
                for c in result.coefficients
            ),
        ),
        ResultTable(
            "fit",
            "Overall fit (F test of all slopes being zero)",
            ("R²", "Adjusted R²", "Residual SE", "F", "df1", "df2", "p", "Units"),
            (
                (
                    _n(fit.r_squared),
                    _n(fit.adjusted_r_squared),
                    _n(fit.residual_standard_error),
                    _n(fit.f_statistic),
                    (str(fit.df_model), None),
                    (str(fit.df_residual), None),
                    _n(fit.p_value, p_value=True),
                    (str(result.n_units), None),
                ),
            ),
        ),
        _summary_table(result.variable_summaries),
        *_excluded_table(result.excluded_units),
        ResultTable(
            "influence",
            "Influence (for review only; no unit is removed)",
            ("Measure", "Value", "Unit", "Note"),
            tuple(
                (
                    (INFLUENCE_LABELS[i.name], None),
                    _n(i.value),
                    (i.unit_id or "—", None),
                    (i.note, None),
                )
                for i in result.influence
            ),
        ),
        _diagnostics_table(result.diagnostics),
    ]
