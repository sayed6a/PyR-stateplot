"""Draft manuscript text from a stored analysis result (standard library only).

Nothing is recalculated here: every number comes from the stored result, rounded for
reading only. The wording states what was computed and leaves the interpretation to the
author: no result is called significant, and p-values are never reported without the
estimates and intervals (wasserstein-lazar-2016-asa, lang-altman-2015-sampl). What the
software cannot know is listed for the author to complete (percie-du-sert-2020-arrive2).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from pyr_stateplot.domain.analysis import Alternative, AnalysisRun, ReviewStatus

AUTHOR_ITEMS = (
    "How units were allocated to groups (randomisation method, or why there was none)",
    "Who was blinded to group, and at which stages",
    "How the sample size was decided",
    "Any units or values excluded before import, with reasons",
    "Whether this test and these comparisons were planned before the data were seen",
    "Whether other outcomes or analyses were run and are not reported here",
    "Units of measurement for the outcome, and where the data are available",
)


@dataclass(frozen=True)
class ManuscriptText:
    methods: str
    results: str
    author_items: tuple[str, ...]
    caution: str | None

    def as_text(self) -> str:
        parts = [] if self.caution is None else [f"[{self.caution}]"]
        parts += [f"Methods\n{self.methods}", f"Results\n{self.results}"]
        parts.append(
            "To complete before submission\n" + "\n".join(f"- {i}" for i in self.author_items)
        )
        return "\n\n".join(parts)


def format_p(p: float) -> str:
    """Two significant digits; 'p < 0.001' and 'p > 0.99' at the ends."""
    if p < 0.001:
        return "p < 0.001"
    if p > 0.99:
        return "p > 0.99"
    return f"p = {p:.2g}"


def format_number(value: float) -> str:
    """Four significant digits with a true minus sign."""
    return f"{value:.4g}".replace("-", "−")


def limits_text(
    low: float | None, high: float | None, fmt: Callable[[float], str] = format_number
) -> str:
    """An interval whose open side (``None``: one-sided Dunnett) is shown as infinite."""
    return f"{'−∞' if low is None else fmt(low)} to {'∞' if high is None else fmt(high)}"


def format_df(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


EFFECT_LABELS = {"eta_squared": "η² (eta squared)", "omega_squared": "ω² (omega squared)"}


def show_number(value: float | int | None, *, p_value: bool = False) -> str:
    """Display rounding only, for screens; stored values keep full precision."""
    if value is None:
        return "—"
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        return str(value)
    if p_value and value < 1e-4:
        return f"{value:.3e}"
    return f"{value:.6g}"


def manuscript_text(
    run: AnalysisRun, *, outcome: str, factor: str, unit_type: str, app_version: str
) -> ManuscriptText:
    """Draft methods and results. Raises ``ValueError`` for a run without a result."""
    result = run.result
    if result is None:
        raise ValueError("Only a completed analysis has text to report")
    welch = run.configuration.welch
    dunnett = getattr(run.configuration, "dunnett", False)
    level = f"{100 * (1 - run.configuration.alpha):g}%"
    groups = result.group_summaries
    sizes = ", ".join(f"{g.group} {g.n}" for g in groups)
    control = groups[0].group
    alternative = Alternative(getattr(run.configuration, "alternative", Alternative.TWO_SIDED))
    one_sided = dunnett and alternative != Alternative.TWO_SIDED
    if dunnett:
        test = (
            "a one-way analysis of variance (F test assuming equal variances), followed by "
            f"Dunnett's {'one' if one_sided else 'two'}-sided comparisons of each group with "
            f"the control group ({control})"
        )
        if one_sided:
            greater = alternative == Alternative.GREATER
            test += (
                f"; the alternative hypothesis, set before the run, was that a group mean is "
                f"{'greater' if greater else 'less'} than the control mean, so each confidence "
                f"interval has only {'a lower' if greater else 'an upper'} limit"
            )
        family = f"differences from {control}"
    elif welch:
        test = (
            "Welch's one-way analysis of variance, which does not assume equal variances, "
            "followed by Games–Howell comparisons of all pairs of groups"
        )
    else:
        test = (
            "a one-way analysis of variance (F test assuming equal variances), followed by "
            "Tukey's HSD comparisons of all pairs of groups"
        )
    if not dunnett:
        family = "pairwise differences"
    environment = result.environment
    methods = (
        f"Mean {outcome} was compared across {len(groups)} levels of {factor} "
        f"({', '.join(g.group for g in groups)}) with {test}. Confidence intervals and "
        f"p-values for the {family} are adjusted for all {len(result.comparisons)} "
        f"comparisons ({level} family-wise confidence level). The experimental unit was the "
        f"{unit_type}, with one value per unit (n = {result.experimental_units}: {sizes}). "
        "No values were transformed or excluded during the analysis. The Shapiro–Wilk and "
        "Brown–Forsythe statistics were computed for review; the software does not use them "
        f"to select a test. Analyses used R {environment.get('r_version', '?')} through "
        f"PyR stateplot {app_version}."
    )
    means = "; ".join(
        f"{g.group} {format_number(g.mean)} ({format_number(g.sd)}), n = {g.n}" for g in groups
    )
    f_name = "Welch's F" if welch else "F"
    f_text = (
        f"{f_name}({result.test.df_numerator}, {format_df(result.test.df_denominator)}) = "
        f"{format_number(result.test.statistic)}, {format_p(result.test.p_value)}"
    )
    effects = []
    for name, symbol in (("eta_squared", "η²"), ("omega_squared", "ω²")):
        effect = result.effect(name)
        if effect is None:
            continue
        text = f"{symbol} = {format_number(effect.value)}"
        if effect.ci_lower is not None and effect.ci_upper is not None:
            text += (
                f" ({100 * effect.conf_level:g}% CI {format_number(effect.ci_lower)} to "
                f"{format_number(effect.ci_upper)})"
            )
        effects.append(text)
    pairs = "; ".join(
        f"{c.group_b} − {c.group_a}: {format_number(c.estimate)} ({level} "
        f"{_limits_phrase(c.ci_lower, c.ci_upper)}), adjusted {format_p(c.p_adjusted)}"
        for c in result.comparisons
    )
    results = f"Mean (SD) {outcome}: {means}. {f_text}"
    if effects:
        results += f"; {', '.join(effects)}"
    heading = f"Differences from {control}" if dunnett else "Differences between group means"
    results += f". {heading}: {pairs}."
    caution = None
    if run.review_status is not ReviewStatus.ACCEPTED:
        caution = "Draft: this result has not been scientifically reviewed"
    return ManuscriptText(methods, results, AUTHOR_ITEMS, caution)


def _limits_phrase(low: float | None, high: float | None) -> str:
    if high is None and low is not None:
        return f"one-sided lower confidence limit {format_number(low)}"
    if low is None and high is not None:
        return f"one-sided upper confidence limit {format_number(high)}"
    return f"CI {limits_text(low, high)}"
