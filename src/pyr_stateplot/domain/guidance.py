"""Guided choice of a method: documented, deterministic rules (M5 slice 5, ADR-024).

Standard library only. The rules see the declared design, the user's answers and counts of
units. They never see a measured value, a diagnostic or a p-value: testing assumptions on the
data and then choosing a method distorts its error rates (rasch-2011, zimmerman-2004).

``RULES`` is checked in order and the first rule that applies decides. Every rule is listed
in ADR-024 under the same identifier; change both, and ``RULES_VERSION``, together.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum

from pyr_stateplot.domain.dataset import MeasurementLevel
from pyr_stateplot.domain.experiment import DesignType

RULES_VERSION = 3  # 2 (M10): G08, one variable; 3 (M11): G00, repeated measures
USUAL_ALPHA = 0.05
SHOWN = 5


class Aim(StrEnum):
    DESCRIBE = "describe"
    COMPARE = "compare"
    COMPARE_WITH_CONTROL = "compare_with_control"
    ASSOCIATION = "association"
    PREDICT = "predict"


class OutcomeKind(StrEnum):
    QUANTITY = "quantity"
    ORDERED = "ordered"
    COUNT_OR_CATEGORY = "count_or_category"
    TIME_TO_EVENT = "time_to_event"


class Feature(StrEnum):
    """Structure in the data that no Release 1 method or design represents."""

    CLUSTERED = "clustered"
    REPEATED = "repeated"
    BLOCKED = "blocked"


class Method(StrEnum):
    DESCRIPTIVES = "descriptives"
    WELCH_T = "welch_t"
    STUDENT_T = "student_t"
    MANN_WHITNEY = "mann_whitney"
    PAIRED_T = "paired_t"
    WILCOXON = "wilcoxon_signed_rank"
    WELCH_ANOVA = "welch_anova"
    CLASSICAL_ANOVA = "classical_anova"
    DUNNETT = "dunnett"
    KRUSKAL_WALLIS = "kruskal_wallis"
    TWO_WAY_ANOVA = "two_way_anova"
    PEARSON = "pearson"
    SPEARMAN = "spearman"
    REGRESSION = "linear_regression"


AIM_LABELS = {
    Aim.DESCRIBE: "Describe the data, without a test",
    Aim.COMPARE: "Find out whether groups or conditions differ",
    Aim.COMPARE_WITH_CONTROL: "Compare each group with the control only",
    Aim.ASSOCIATION: "Find out how strongly two variables go together",
    Aim.PREDICT: "Describe how a response changes with other variables",
}
OUTCOME_LABELS = {
    OutcomeKind.QUANTITY: "A measured quantity (differences between values have a meaning)",
    OutcomeKind.ORDERED: "An ordered score or rank (only the order has a meaning)",
    OutcomeKind.COUNT_OR_CATEGORY: "Counts, yes/no or categories",
    OutcomeKind.TIME_TO_EVENT: "A time until an event, which some units may not have reached",
}
FEATURE_LABELS = {
    Feature.CLUSTERED: "Units come in clusters (cages, litters, plates, sites), or one unit gave "
    "several measurements",
    Feature.REPEATED: "The same units were measured under more than two conditions or times",
    Feature.BLOCKED: "Units were assigned within blocks (batch, day, operator)",
}


@dataclass(frozen=True)
class MethodInfo:
    label: str
    limits: str
    sources: tuple[str, ...] = ()


METHODS = {
    Method.DESCRIPTIVES: MethodInfo(
        "Descriptive statistics",
        "Describes these units only; it does not say whether groups differ beyond chance.",
        ("lang-altman-2015-sampl", "weissgerber-2015"),
    ),
    Method.WELCH_T: MethodInfo(
        "Welch's t-test",
        "Compares means. Assumes independent units and means that are close to normally "
        "distributed, which is least safe for small, skewed groups.",
        ("delacre-2017-welch-default",),
    ),
    Method.STUDENT_T: MethodInfo(
        "Student's t-test",
        "Compares means and assumes equal variances; misleading when variances and group sizes "
        "both differ.",
        ("delacre-2017-welch-default", "zimmerman-2004"),
    ),
    Method.MANN_WHITNEY: MethodInfo(
        "Mann–Whitney test",
        "Compares whether values in one group tend to be larger, not means; it speaks of a "
        "shift only if the two distributions have the same shape.",
        ("mann-whitney-1947",),
    ),
    Method.PAIRED_T: MethodInfo(
        "Paired t-test",
        "Compares the mean within-pair difference with zero. Assumes independent pairs and a "
        "mean difference that is close to normally distributed.",
        ("lazic-2010",),
    ),
    Method.WILCOXON: MethodInfo(
        "Wilcoxon signed-rank test",
        "Ranks the sizes of the differences, so the differences themselves must be orderable; "
        "assumes they are symmetric about their centre.",
    ),
    Method.WELCH_ANOVA: MethodInfo(
        "Welch's F test with Games–Howell comparisons",
        "Compares means, then every pair of groups. Assumes independent units; approximate "
        "for very small groups.",
        ("delacre-2019-welch-anova",),
    ),
    Method.CLASSICAL_ANOVA: MethodInfo(
        "Classical F test with Tukey HSD",
        "Compares means, then every pair of groups, and assumes equal variances.",
        ("delacre-2019-welch-anova",),
    ),
    Method.DUNNETT: MethodInfo(
        "Classical F test with Dunnett's comparisons",
        "Compares each group with the control only, and assumes equal variances. A one-sided "
        "direction must be chosen before the data are seen.",
        ("dunnett-1955",),
    ),
    Method.KRUSKAL_WALLIS: MethodInfo(
        "Kruskal–Wallis test with Dunn's comparisons",
        "Compares the groups' distributions by ranks, not means; every pair is compared, with "
        "Holm's adjustment.",
        ("kruskal-wallis-1952",),
    ),
    Method.TWO_WAY_ANOVA: MethodInfo(
        "Two-way ANOVA",
        "Tests both factors and their interaction; assumes equal variances and needs at least "
        "two units in every combination. No pairwise comparisons.",
        ("lazic-2010",),
    ),
    Method.PEARSON: MethodInfo(
        "Pearson correlation",
        "Measures linear association only, and is sensitive to single outlying units. An "
        "association is not a cause.",
        ("lang-altman-2015-sampl",),
    ),
    Method.SPEARMAN: MethodInfo(
        "Spearman rank correlation",
        "Measures whether two variables rise or fall together, not by how much; no confidence "
        "interval. An association is not a cause.",
    ),
    Method.REGRESSION: MethodInfo(
        "Linear regression",
        "Assumes straight-line relations, independent units and equal scatter around the line. "
        "Numeric predictors only.",
        ("lang-altman-2015-sampl",),
    ),
}


# ------------------------------------------------------------------------- input
@dataclass(frozen=True)
class GroupCount:
    label: str
    with_value: int
    missing: int
    difference: bool = False  # the within-pair differences of a paired design


@dataclass(frozen=True)
class DesignFacts:
    """Everything the rules may know about the stored design and dataset."""

    name: str
    design_type: DesignType
    outcome: str
    levels: int  # of the single factor; 0 without one
    control: str | None
    independent_units: int
    unit_kind: str  # "unit" or "pair"
    counts: tuple[GroupCount, ...] = ()
    declared_outcome: OutcomeKind | None = None
    nominal: bool = False  # an outcome is declared nominal: its numbers are labels
    problems: tuple[str, ...] = ()  # why no analysis of this design can run yet
    variables: int = 1  # mapped variables; a measured-variables design may have one (ADR-029)

    @property
    def grouped(self) -> bool:
        return self.design_type is not DesignType.MEASURED_VARIABLES

    @property
    def two_groups(self) -> bool:
        return self.design_type is DesignType.INDEPENDENT_GROUPS and self.levels == 2

    @property
    def many_groups(self) -> bool:
        return self.design_type is DesignType.INDEPENDENT_GROUPS and self.levels > 2


@dataclass(frozen=True)
class Answers:
    aim: Aim
    outcome: OutcomeKind | None = None
    features: frozenset[Feature] = frozenset()


def outcome_kind_for(levels: Iterable[MeasurementLevel | None]) -> OutcomeKind | None:
    """The answer that declared measurement levels already give; None when the user must say."""
    declared = list(levels)
    if not declared or any(level is None for level in declared):
        return None
    if MeasurementLevel.NOMINAL in declared:
        return OutcomeKind.COUNT_OR_CATEGORY
    if MeasurementLevel.ORDINAL in declared:
        return OutcomeKind.ORDERED
    return OutcomeKind.QUANTITY


# ------------------------------------------------------------------------- rules
@dataclass(frozen=True)
class Rule:
    rule_id: str
    applies: Callable[[DesignFacts, Answers], bool]
    reason: str  # why this method, or why none
    recommended: Method | None = None
    alternatives: tuple[tuple[Method, str], ...] = ()  # (method, when it is the better choice)
    next_step: str | None = None  # what to do when nothing is recommended


_COMPARING = (Aim.COMPARE, Aim.COMPARE_WITH_CONTROL)
_RELATING = (Aim.ASSOCIATION, Aim.PREDICT)
_DESCRIBE = ((Method.DESCRIPTIVES, "to report the data without a test"),)


def _compares(a: Answers) -> bool:
    return a.aim in _COMPARING


def _quantity(a: Answers) -> bool:
    return a.outcome is OutcomeKind.QUANTITY


def _ordered(a: Answers) -> bool:
    return a.outcome is OutcomeKind.ORDERED


def _paired(f: DesignFacts) -> bool:
    return f.design_type is DesignType.PAIRED


def _two_factor(f: DesignFacts) -> bool:
    return f.design_type is DesignType.TWO_FACTOR


RULES: tuple[Rule, ...] = (
    Rule(
        "G00",
        lambda f, a: f.design_type is DesignType.REPEATED_MEASURES and a.aim is not Aim.DESCRIBE,
        "Each unit was measured at several times or conditions, so its measurements are not "
        "independent. The available tests would count each measurement as a separate unit "
        "and overstate the evidence.",
        alternatives=((Method.DESCRIPTIVES, "to describe each time without a test"),),
        next_step="Reduce each unit's measurements to one value with a summary measure (such as "
        "the area under the curve), make a design from that dataset, and analyse it. Mixed "
        "models for repeated measures are planned for a later version.",
    ),
    Rule(
        "G01",
        lambda f, a: a.aim is Aim.DESCRIBE and a.outcome is not OutcomeKind.TIME_TO_EVENT,
        "You want to describe the data. Any design can be described, and no test is needed.",
        Method.DESCRIPTIVES,
    ),
    Rule(
        "G02",
        lambda f, a: bool(a.features),
        "Clusters, blocks and more than two repeated conditions need a model with that "
        "structure, such as a mixed model, which is not available yet. The available tests "
        "would treat related measurements as independent and overstate the evidence.",
        alternatives=_DESCRIBE,
        next_step="If one unit gave several measurements of the same condition, reduce them to "
        "one value per independent unit (for example the mean per animal) and make a design "
        "from those. Otherwise ask a statistician, or use a tool that fits mixed models.",
    ),
    Rule(
        "G03",
        lambda f, a: a.outcome is None,
        "The method depends on what the outcome measures, and the dataset does not say.",
        alternatives=_DESCRIBE,
        next_step="Answer “What is the outcome?” above. You can also declare the measurement "
        "level in the dataset's column details.",
    ),
    Rule(
        "G04",
        lambda f, a: a.outcome is OutcomeKind.TIME_TO_EVENT,
        "Units that had not reached the event have an incomplete time. Means, tests and ranks "
        "of such times mislead; survival methods are needed and are not available yet.",
        next_step="Use a tool with survival analysis (Kaplan–Meier, log-rank, Cox).",
    ),
    Rule(
        "G05",
        lambda f, a: a.outcome is OutcomeKind.COUNT_OR_CATEGORY,
        "Counts and categories need methods made for them, such as contingency tables or "
        "logistic and count models, which are not available yet.",
        alternatives=_DESCRIBE,
        next_step="Use a tool with those methods.",
    ),
    Rule(
        "G06",
        lambda f, a: a.aim in _RELATING and f.grouped,
        "This design has groups or conditions. Relating variables across pooled groups can "
        "create or hide an association.",
        alternatives=_DESCRIBE,
        next_step="If each unit was simply measured on several variables, make a new design "
        "from the dataset and choose “Measured variables”.",
    ),
    Rule(
        "G07",
        lambda f, a: _compares(a) and not f.grouped,
        "This design has no groups or conditions to compare.",
        alternatives=_DESCRIBE,
        next_step="If the units belong to groups, make a new design from the dataset and choose "
        "the group column.",
    ),
    Rule(
        "G08",
        lambda f, a: a.aim in _RELATING and not f.grouped and f.variables < 2,
        "This design has one variable. Relating variables needs two or more.",
        alternatives=_DESCRIBE,
        next_step="Make a new design from the dataset and choose two or more variables.",
    ),
    Rule(
        "G10",
        lambda f, a: _compares(a) and f.two_groups and _quantity(a),
        "Two independent groups and a measured quantity. Welch's test compares the means "
        "without assuming equal variances, and loses little when they are equal.",
        Method.WELCH_T,
        (
            (Method.STUDENT_T, "if equal variances are known from the design, not from this data"),
            (Method.MANN_WHITNEY, "if the question is which group tends to have larger values"),
        ),
    ),
    Rule(
        "G11",
        lambda f, a: _compares(a) and f.two_groups and _ordered(a),
        "Two independent groups and an ordered score. A rank test uses only the order.",
        Method.MANN_WHITNEY,
        ((Method.WELCH_T, "if you can defend equal steps between the scores"),),
    ),
    Rule(
        "G12",
        lambda f, a: a.aim is Aim.COMPARE and f.many_groups and _quantity(a),
        "Three or more independent groups and a measured quantity. Welch's F compares the "
        "means without assuming equal variances, and Games–Howell then compares every pair.",
        Method.WELCH_ANOVA,
        (
            (
                Method.CLASSICAL_ANOVA,
                "if equal variances are known from the design, not from this data",
            ),
            (
                Method.KRUSKAL_WALLIS,
                "if the question is which groups tend to have larger values",
            ),
        ),
    ),
    Rule(
        "G13",
        lambda f, a: a.aim is Aim.COMPARE and f.many_groups and _ordered(a),
        "Three or more independent groups and an ordered score. A rank test uses only the order.",
        Method.KRUSKAL_WALLIS,
        ((Method.WELCH_ANOVA, "if you can defend equal steps between the scores"),),
    ),
    Rule(
        "G14",
        lambda f, a: a.aim is Aim.COMPARE_WITH_CONTROL and f.many_groups and _quantity(a),
        "Each group is compared with the control only. Dunnett's procedure is made for these "
        "comparisons and makes fewer of them than comparing every pair.",
        Method.DUNNETT,
        (
            (
                Method.WELCH_ANOVA,
                "if variances may differ; it compares every pair, the control included",
            ),
        ),
    ),
    Rule(
        "G15",
        lambda f, a: a.aim is Aim.COMPARE_WITH_CONTROL and f.many_groups and _ordered(a),
        "A rank test that compares each group with the control only is not available yet.",
        alternatives=(
            (Method.KRUSKAL_WALLIS, "to compare every pair, the control included, by ranks"),
        ),
        next_step="Kruskal–Wallis with Dunn's comparisons answers the question, adjusted for "
        "every pair and not only those with the control.",
    ),
    Rule(
        "G20",
        lambda f, a: _compares(a) and _paired(f) and _quantity(a),
        "Two conditions on the same units or matched pairs, and a measured quantity. The "
        "paired test uses the difference within each pair.",
        Method.PAIRED_T,
        (
            (
                Method.WILCOXON,
                "if the ranks of the differences describe the question better than their mean",
            ),
        ),
    ),
    Rule(
        "G21",
        lambda f, a: _compares(a) and _paired(f) and _ordered(a),
        "For paired scores, only the direction of each change is sure to have a meaning. The "
        "test for that (the sign test) is not available yet.",
        alternatives=(
            (
                Method.WILCOXON,
                "only if you can defend that a larger difference in scores is a larger change",
            ),
        ),
        next_step="Use the signed-rank test only if the differences can be ordered.",
    ),
    Rule(
        "G30",
        lambda f, a: a.aim is Aim.COMPARE and _two_factor(f) and _quantity(a),
        "Two crossed factors and a measured quantity. One analysis tests both factors and "
        "whether the effect of one depends on the other.",
        Method.TWO_WAY_ANOVA,
    ),
    Rule(
        "G31",
        lambda f, a: a.aim is Aim.COMPARE and _two_factor(f) and _ordered(a),
        "A rank-based analysis of two crossed factors is not available.",
        alternatives=_DESCRIBE,
        next_step="Ask a statistician about an ordinal regression model.",
    ),
    Rule(
        "G32",
        lambda f, a: a.aim is Aim.COMPARE_WITH_CONTROL and _two_factor(f),
        "Comparisons of single groups with a control are not available for two crossed factors.",
        alternatives=(
            (Method.TWO_WAY_ANOVA, "to test both factors and their interaction instead"),
        ),
        next_step="Two-way ANOVA tests the factors and their interaction, not single groups.",
    ),
    Rule(
        "G40",
        lambda f, a: a.aim is Aim.ASSOCIATION and _quantity(a),
        "Two measured quantities on the same units. Pearson's r describes how close they are "
        "to a straight line.",
        Method.PEARSON,
        (
            (
                Method.SPEARMAN,
                "if you expect them to rise or fall together but not in a straight line",
            ),
        ),
    ),
    Rule(
        "G41",
        lambda f, a: a.aim is Aim.ASSOCIATION and _ordered(a),
        "At least one variable is an ordered score. Spearman's ρ uses only the order.",
        Method.SPEARMAN,
    ),
    Rule(
        "G42",
        lambda f, a: a.aim is Aim.PREDICT and _quantity(a),
        "A measured response and one or more numeric variables. Linear regression estimates "
        "how much the response changes with each of them, the others held fixed.",
        Method.REGRESSION,
        ((Method.SPEARMAN, "if you only need to know whether two variables go together"),),
    ),
    Rule(
        "G43",
        lambda f, a: a.aim is Aim.PREDICT and _ordered(a),
        "An ordered response needs ordinal regression, which is not available yet.",
        alternatives=(
            (Method.SPEARMAN, "to describe whether the score goes together with one variable"),
        ),
        next_step="Ask a statistician about an ordinal regression model.",
    ),
)


# ------------------------------------------------------------------------ advice
@dataclass(frozen=True)
class Suggestion:
    method: Method
    recommended: bool
    reason: str

    @property
    def info(self) -> MethodInfo:
        return METHODS[self.method]


@dataclass(frozen=True)
class Advice:
    rule_id: str
    rules_version: int
    reason: str
    recommended: Suggestion | None
    alternatives: tuple[Suggestion, ...]
    next_step: str | None
    cautions: tuple[str, ...]

    @property
    def suggestions(self) -> tuple[Suggestion, ...]:
        return (*(() if self.recommended is None else (self.recommended,)), *self.alternatives)


_NOMINAL = (
    "The outcome is declared nominal: its numbers are labels, so a mean or median has no meaning"
)


def advise(facts: DesignFacts, answers: Answers) -> Advice:
    """Apply the first rule that fits. Every combination of answers has one."""
    rule = next(r for r in RULES if r.applies(facts, answers))
    recommended = rule.recommended
    alternatives = rule.alternatives
    reason, next_step = rule.reason, rule.next_step
    if facts.nominal:  # the planner refuses to describe labels with numbers
        alternatives = tuple(a for a in alternatives if a[0] is not Method.DESCRIPTIVES)
        if recommended is Method.DESCRIPTIVES:
            recommended, reason = None, f"{_NOMINAL}."
            next_step = "Change the measurement level if the declaration is wrong."
    if facts.design_type is DesignType.TWO_FACTOR and not _quantity(answers):
        alternatives = tuple(a for a in alternatives if a[0] is not Method.TWO_WAY_ANOVA)
        if rule.rule_id == "G32":
            next_step = "Ask a statistician about an ordinal regression model."
    chosen = None if recommended is None else Suggestion(recommended, True, reason)
    others = tuple(Suggestion(m, False, f"Better {when}.") for m, when in alternatives)
    methods = {s.method for s in (*(() if chosen is None else (chosen,)), *others)}
    return Advice(
        rule.rule_id,
        RULES_VERSION,
        reason,
        chosen,
        others,
        next_step,
        _cautions(facts, answers, methods),
    )


def smallest_p_mann_whitney(n1: int, n2: int) -> float:
    """The smallest two-sided exact p-value for these group sizes, without ties."""
    return min(1.0, 2 / math.comb(n1 + n2, n1))


def smallest_p_signed_rank(pairs: int) -> float:
    """The same for the signed-rank test with this many nonzero, untied differences."""
    return min(1.0, 2.0 ** (1 - pairs))


def _named(items: list[str]) -> str:
    more = f" and {len(items) - SHOWN} more" if len(items) > SHOWN else ""
    return ", ".join(items[:SHOWN]) + more


def _cautions(facts: DesignFacts, answers: Answers, methods: set[Method]) -> tuple[str, ...]:
    """Facts about the design that limit the listed methods; from counts, never from values."""
    cautions = [f"No analysis can run yet: {p}." for p in facts.problems]
    testing = bool(methods - {Method.DESCRIPTIVES})
    groups = [c for c in facts.counts if not c.difference]
    if answers.features and Method.DESCRIPTIVES in methods:
        cautions.append(
            "The confidence interval of a mean assumes independent units, so it is too narrow "
            "for clustered or repeated measurements."
        )
    missing = sum(c.missing for c in groups)
    if missing:
        text = f"{missing} value(s) are missing. "
        if not testing:
            text += "Descriptive statistics state how many."
        elif facts.design_type in (DesignType.PAIRED, DesignType.MEASURED_VARIABLES):
            text += (
                "The tests refuse incomplete units unless you choose, before the run, to leave "
                "them out; they are then listed with the result."
            )
        else:
            text += "These tests do not run until every unit has a value."
        cautions.append(text)
    if Method.DUNNETT in methods and facts.control is None:
        cautions.append(
            "Dunnett's comparisons need a control. This design does not name one: make a design "
            "with a reference level."
        )
    if testing and facts.design_type in (DesignType.INDEPENDENT_GROUPS, DesignType.TWO_FACTOR):
        small = [c.label for c in groups if c.with_value < 2]
        if small:
            cautions.append(f"At least two units with a value are needed in: {_named(small)}.")
    cautions += _rank_limits(facts, methods)
    return tuple(cautions)


def _rank_limits(facts: DesignFacts, methods: set[Method]) -> list[str]:
    """Whether a rank test of two conditions could fall below 0.05 at all at these sizes."""
    name, smallest = "", 0.0
    if Method.MANN_WHITNEY in methods and len(facts.counts) == 2:
        one, two = (c.with_value for c in facts.counts)
        if one and two:
            name, smallest = "Mann–Whitney", smallest_p_mann_whitney(one, two)
    if Method.WILCOXON in methods:
        pairs = next((c.with_value for c in facts.counts if c.difference), 0)
        if pairs:
            name, smallest = "Wilcoxon signed-rank", smallest_p_signed_rank(pairs)
    if smallest <= USUAL_ALPHA:
        return []
    return [
        f"With this few units the {name} test cannot give a p-value below {smallest:.2g}, "
        "whatever the data."
    ]
