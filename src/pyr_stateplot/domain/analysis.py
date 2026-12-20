"""One-way ANOVA with Tukey HSD, Games-Howell or Dunnett: configuration, input checks,
results (standard library only).

Statistical definitions (ADR-009). The calculation itself is done by R; nothing
here computes a test statistic.

* Model: fixed-effects one-way ANOVA, ``response ~ group``, ordinary least
  squares (``stats::aov``), classical F test that assumes equal variances.
  One row per experimental unit; group levels in the design's order with the
  reference level first.
* Post hoc: Tukey HSD (``stats::TukeyHSD``) over all k(k-1)/2 pairwise
  differences of group means, family-wise confidence level 1 - alpha. With
  unequal group sizes R applies the Tukey-Kramer adjustment (kramer-1956;
  conservative per hayter-1984). Each comparison reports
  ``estimate = mean(group_b) - mean(group_a)``.
* Or Dunnett (dunnett-1955, ADR-022): each of the k - 1 other groups against the
  control (the design's reference level), two-sided, with simultaneous intervals at
  1 - alpha; ``group_a`` is the control.
* Diagnostics, shown for review and never used to choose a method
  (rasch-2011, zimmerman-2004): Shapiro-Wilk on the model residuals
  (shapiro-wilk-1965), Brown-Forsythe test (one-way ANOVA on absolute
  deviations from group medians, brown-forsythe-1974) and the largest/smallest
  group standard-deviation ratio.

Citation keys refer to ``docs/research/open_access_sources.json``.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pyr_stateplot.domain.project import Severity

if TYPE_CHECKING:  # every method family imports this module
    from pyr_stateplot.domain.analysis_records import AnyConfiguration, AnyResult

CONFIGURATION_VERSION = 2  # 2 adds variance_model (Welch / Games-Howell)
PROTOCOL_VERSION = "1.0"
MAX_EXACT_INTEGER = 2**53
METHOD_REFERENCES = (
    "kramer-1956",
    "hayter-1984",
    "dunnett-1955",
    "brown-forsythe-1974",
    "shapiro-wilk-1965",
    "rasch-2011",
    "zimmerman-2004",
    "lazic-2010",
    "welch-1951",
    "delacre-2019-welch-anova",
    "games-howell-1976",
    "lakens-2013-effect-sizes",
    "olejnik-algina-2003",
    "steiger-2004",
    "lang-altman-2015-sampl",
    "wasserstein-lazar-2016-asa",
)
MODEL_DESCRIPTION = (
    "Fixed-effects one-way ANOVA (response ~ group) fitted by ordinary least squares with "
    "R stats::aov; classical F test assuming equal variances; one row per experimental unit; "
    "the response is centred on its mean before fitting for numerical accuracy only"
)
POSTHOC_DESCRIPTION = (
    "Tukey HSD with R stats::TukeyHSD: all pairwise differences of group means, family-wise "
    "confidence level 1 - alpha (Tukey-Kramer adjustment when group sizes differ); "
    "estimate = mean(group_b) - mean(group_a)"
)
WELCH_DESCRIPTION = (
    "One-way ANOVA without assuming equal variances: Welch's F test (welch-1951) with R "
    "stats::oneway.test(var.equal = FALSE), recommended as the default when comparing means "
    "(delacre-2019-welch-anova); one row per experimental unit; fractional denominator df"
)
DUNNETT_DESCRIPTION = (
    "Dunnett's comparisons with a control (dunnett-1955): each other group against the "
    "control group (the design's reference level), two-sided or one-sided as chosen before "
    "the run, with simultaneous confidence limits at the family-wise level 1 - alpha over "
    "the k - 1 comparisons (one-sided: a lower limit when testing whether groups exceed the "
    "control, an upper limit when testing whether they fall below it); pooled variance on "
    "N - k df (equal variances assumed); estimate = mean(group) - mean(control)"
)
DUNNETT_PRECISION_NOTE = (
    "Dunnett probabilities and the critical value are computed deterministically from the "
    "multivariate t distribution by a double integral (R stats::integrate, relative "
    "tolerance 1e-10); every run is cross-checked against R mvtnorm::pmvt (Genz-Bretz, "
    "absolute error about 1e-4) and stops if the two disagree"
)
GAMES_HOWELL_DESCRIPTION = (
    "Games-Howell (games-howell-1976): all pairwise differences of group means with Welch-type "
    "standard errors and degrees of freedom per pair, studentized range for k groups, "
    "family-wise confidence level 1 - alpha; estimate = mean(group_b) - mean(group_a)"
)
EFFECT_SIZE_DESCRIPTION = (
    "eta squared = SS_between / SS_total, with an interval from the noncentral F distribution "
    "(steiger-2004) for the equal-variance analysis only, because that interval assumes equal "
    "variances; omega squared = (SS_between - "
    "df_between x MS_within) / (SS_total + MS_within), less biased (olejnik-algina-2003, "
    "lakens-2013-effect-sizes); both describe the classical sums of squares"
)
POSTHOC_PRECISION_NOTE = (
    "R documents that qtukey, used for the Tukey intervals, is accurate to the 4th decimal "
    "place; for the reference data the interval bounds differ from a more precise quantile by "
    "about 2e-8 (coverage 0.9499999977 instead of 0.95)"
)
GAMES_HOWELL_PRECISION_NOTE = (
    "R's ptukey, used for the Games-Howell p-values, was measured against the exact two-group "
    "case: error below 1e-7 at 5 or more degrees of freedom and up to 1.5e-4 between 2 and 5; "
    "it is undefined below 2, where the analysis is refused"
)
DIAGNOSTICS_NOTE = (
    "Diagnostics are for review only. They are not tests that decide whether the analysis "
    "is valid, and the method is never switched automatically on their results."
)


class AnalysisMethod(StrEnum):
    ONE_WAY_ANOVA = "one_way_anova"
    # two-group comparisons (M5, ADR-020; domain/comparisons.py)
    STUDENT_T = "student_t"
    WELCH_T = "welch_t"
    MANN_WHITNEY = "mann_whitney"
    PAIRED_T = "paired_t"
    WILCOXON_SIGNED_RANK = "wilcoxon_signed_rank"
    # two crossed between-unit factors (M5, ADR-021; domain/two_way.py)
    TWO_WAY_ANOVA = "two_way_anova"
    # rank-based one-way comparison (M5, ADR-022; domain/kruskal_wallis.py)
    KRUSKAL_WALLIS = "kruskal_wallis"
    # measured variables (M5, ADR-023; domain/correlation.py, domain/regression.py)
    PEARSON = "pearson"
    SPEARMAN = "spearman"
    LINEAR_REGRESSION = "linear_regression"
    # any design, no test (M5, ADR-024; domain/descriptives.py)
    DESCRIPTIVES = "descriptives"


class PostHocMethod(StrEnum):
    TUKEY_HSD = "tukey_hsd"
    GAMES_HOWELL = "games_howell"
    DUNNETT = "dunnett"  # each group against the control (reference level), ADR-022


class Alternative(StrEnum):
    """Direction of Dunnett's comparisons, chosen before the run (dunnett-1955 gives both)."""

    TWO_SIDED = "two_sided"
    GREATER = "greater"  # each group above the control: lower simultaneous limits
    LESS = "less"  # each group below the control: upper simultaneous limits


ALTERNATIVE_LABELS = {
    Alternative.TWO_SIDED: "two-sided",
    Alternative.GREATER: "one-sided, greater than the control",
    Alternative.LESS: "one-sided, less than the control",
}


class VarianceModel(StrEnum):
    """Chosen before the analysis and recorded; never switched on a diagnostic result."""

    EQUAL = "equal"  # classical F test + Tukey HSD
    WELCH = "welch"  # Welch's F test + Games-Howell


POSTHOC_FOR = {  # the procedure each variance model uses unless another is chosen
    VarianceModel.EQUAL: PostHocMethod.TUKEY_HSD,
    VarianceModel.WELCH: PostHocMethod.GAMES_HOWELL,
}
ALLOWED_POSTHOC = {
    VarianceModel.EQUAL: (PostHocMethod.TUKEY_HSD, PostHocMethod.DUNNETT),
    VarianceModel.WELCH: (PostHocMethod.GAMES_HOWELL,),
}
POSTHOC_LABELS = {
    PostHocMethod.TUKEY_HSD: "Tukey HSD",
    PostHocMethod.GAMES_HOWELL: "Games–Howell",
    PostHocMethod.DUNNETT: "Dunnett",
}
POSTHOC_DESCRIPTIONS = {
    PostHocMethod.TUKEY_HSD: POSTHOC_DESCRIPTION,
    PostHocMethod.GAMES_HOWELL: GAMES_HOWELL_DESCRIPTION,
    PostHocMethod.DUNNETT: DUNNETT_DESCRIPTION,
}
POSTHOC_PRECISION_NOTES = {
    PostHocMethod.TUKEY_HSD: POSTHOC_PRECISION_NOTE,
    PostHocMethod.GAMES_HOWELL: GAMES_HOWELL_PRECISION_NOTE,
    PostHocMethod.DUNNETT: DUNNETT_PRECISION_NOTE,
}


class ExecutionStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"


class FailureKind(StrEnum):
    """PRD v1.1 section 13.4 failure states, plus cancellation and interruption."""

    R_NOT_FOUND = "r_not_found"
    UNSUPPORTED_R_VERSION = "unsupported_r_version"
    PACKAGE_MISSING = "package_missing"
    INPUT_MISSING = "input_missing"
    INVALID_DATASET = "invalid_dataset"
    INVALID_CONFIGURATION = "invalid_configuration"
    TIMEOUT = "timeout"
    PROCESS_FAILED = "process_failed"
    OUTPUT_MISSING = "output_missing"
    OUTPUT_MALFORMED = "output_malformed"
    SCHEMA_INVALID = "schema_invalid"
    ANALYSIS_FAILED = "analysis_failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class ReviewStatus(StrEnum):
    NOT_REVIEWED = "not_reviewed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


DIAGNOSTIC_IDS = ("shapiro_wilk_residuals", "brown_forsythe", "group_sd_ratio")


@dataclass(frozen=True)
class AnalysisIssue:
    severity: Severity
    code: str
    message: str
    user_action: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "user_action": self.user_action,
        }


@dataclass(frozen=True)
class AnalysisConfiguration:
    """Everything that defines what is analysed and how. Stored with each revision."""

    experiment_id: str
    dataset_version_id: str
    mapping_id: str
    unit_column_id: str
    factor_name: str
    group_column_id: str
    outcome_column_id: str
    levels: tuple[str, ...]  # analysis order, reference level first
    reference_level: str | None = None
    alpha: float = 0.05
    method: AnalysisMethod = AnalysisMethod.ONE_WAY_ANOVA
    posthoc: PostHocMethod = PostHocMethod.TUKEY_HSD
    missing_outcome_policy: str = "refuse"
    diagnostics: tuple[str, ...] = DIAGNOSTIC_IDS
    variance_model: VarianceModel = VarianceModel.EQUAL
    alternative: Alternative = Alternative.TWO_SIDED  # Dunnett only

    @property
    def welch(self) -> bool:
        return self.variance_model is VarianceModel.WELCH

    @property
    def dunnett(self) -> bool:
        return self.posthoc is PostHocMethod.DUNNETT

    def to_dict(self) -> dict[str, Any]:
        posthoc = PostHocMethod(self.posthoc)
        # the direction is stored for Dunnett only, so other configurations are unchanged
        direction = {"alternative": str(self.alternative)} if self.dunnett else {}
        return direction | {
            "configuration_version": CONFIGURATION_VERSION,
            "method": str(self.method),
            "variance_model": str(self.variance_model),
            "model": WELCH_DESCRIPTION if self.welch else MODEL_DESCRIPTION,
            "posthoc": str(self.posthoc),
            "posthoc_description": POSTHOC_DESCRIPTIONS[posthoc],
            "posthoc_precision_note": POSTHOC_PRECISION_NOTES[posthoc],
            "effect_sizes": EFFECT_SIZE_DESCRIPTION,
            "alpha": self.alpha,
            "confidence_level": 1 - self.alpha,
            "experiment_id": self.experiment_id,
            "dataset_version_id": self.dataset_version_id,
            "mapping_id": self.mapping_id,
            "columns": {
                "experimental_unit": self.unit_column_id,
                "group": self.group_column_id,
                "outcome": self.outcome_column_id,
            },
            "factor_name": self.factor_name,
            "levels": list(self.levels),
            "reference_level": self.reference_level,
            "missing_outcome_policy": self.missing_outcome_policy,
            "diagnostics": list(self.diagnostics),
            "references": list(METHOD_REFERENCES),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AnalysisConfiguration:
        columns = data["columns"]
        return cls(
            experiment_id=data["experiment_id"],
            dataset_version_id=data["dataset_version_id"],
            mapping_id=data["mapping_id"],
            unit_column_id=columns["experimental_unit"],
            factor_name=data["factor_name"],
            group_column_id=columns["group"],
            outcome_column_id=columns["outcome"],
            levels=tuple(data["levels"]),
            reference_level=data.get("reference_level"),
            alpha=data["alpha"],
            method=AnalysisMethod(data["method"]),
            posthoc=PostHocMethod(data["posthoc"]),
            missing_outcome_policy=data["missing_outcome_policy"],
            diagnostics=tuple(data["diagnostics"]),
            # configuration version 1 (before Welch) always meant the classical F test
            variance_model=VarianceModel(data.get("variance_model", VarianceModel.EQUAL)),
            alternative=Alternative(data.get("alternative", Alternative.TWO_SIDED)),
        )


def comparisons_heading(config: AnalysisConfiguration) -> str:
    """How the one-way comparisons are titled in every view."""
    if config.posthoc == PostHocMethod.DUNNETT:
        side = (
            ""
            if config.alternative == Alternative.TWO_SIDED
            else ", " + (ALTERNATIVE_LABELS[Alternative(config.alternative)])
        )
        return f"Dunnett comparisons with the control ({config.levels[0]}{side})"
    return f"{POSTHOC_LABELS[PostHocMethod(config.posthoc)]} comparisons"


def one_way_method_label(config: AnalysisConfiguration) -> str:
    """The test and its comparison procedure, as named in the inspector."""
    if config.welch:
        return "Welch's F test with Games–Howell"
    if config.posthoc == PostHocMethod.DUNNETT:
        side = (
            ""
            if config.alternative == Alternative.TWO_SIDED
            else "; " + (ALTERNATIVE_LABELS[Alternative(config.alternative)])
        )
        return f"Classical F test with Dunnett (control: {config.levels[0]}{side})"
    return "Classical F test with Tukey HSD"


def ordered_levels(levels: Sequence[str], reference: str | None) -> tuple[str, ...]:
    """Design order with the reference level moved first."""
    if reference is None or reference not in levels:
        return tuple(levels)
    return (reference, *[lv for lv in levels if lv != reference])


def validate_configuration(config: AnalysisConfiguration) -> list[AnalysisIssue]:
    issues = []
    if not (isinstance(config.alpha, float | int) and 0 < float(config.alpha) <= 0.5):
        issues.append(
            AnalysisIssue(Severity.ERROR, "invalid_alpha", "alpha must be between 0 and 0.5")
        )
    if len(set(config.levels)) != len(config.levels) or len(config.levels) < 2:
        issues.append(
            AnalysisIssue(
                Severity.ERROR, "invalid_levels", "At least two distinct group levels are needed"
            )
        )
    if config.reference_level is not None and config.reference_level not in config.levels:
        issues.append(
            AnalysisIssue(Severity.ERROR, "invalid_reference", "The reference level is unknown")
        )
    if config.posthoc not in ALLOWED_POSTHOC.get(VarianceModel(config.variance_model), ()):
        issues.append(
            AnalysisIssue(
                Severity.ERROR,
                "invalid_posthoc",
                "The comparison procedure must match the variance model "
                "(equal variances: Tukey HSD or Dunnett; Welch: Games-Howell)",
            )
        )
    if config.posthoc == PostHocMethod.DUNNETT and (
        config.reference_level is None or config.levels[:1] != (config.reference_level,)
    ):
        issues.append(
            AnalysisIssue(
                Severity.ERROR,
                "no_control",
                "Dunnett's test compares every group with a control group, and the design "
                "names no control (reference level)",
                "Set the control group as the factor's reference level in the design, or "
                "choose Tukey HSD to compare all pairs of groups.",
            )
        )
    if config.alternative not in tuple(Alternative):
        issues.append(
            AnalysisIssue(Severity.ERROR, "invalid_alternative", "Unknown comparison direction")
        )
    elif config.alternative != Alternative.TWO_SIDED and config.posthoc != PostHocMethod.DUNNETT:
        issues.append(
            AnalysisIssue(
                Severity.ERROR,
                "one_sided_needs_dunnett",
                "Only Dunnett's comparisons with a control can be one-sided",
            )
        )
    if config.missing_outcome_policy != "refuse":
        issues.append(
            AnalysisIssue(
                Severity.ERROR,
                "unsupported_missing_policy",
                "Only refusing analyses with missing outcomes is supported",
            )
        )
    return issues


@dataclass(frozen=True)
class AnovaInput:
    """One row per experimental unit, as sent to R."""

    unit_ids: tuple[str, ...]
    groups: tuple[str, ...]
    values: tuple[float, ...]


def check_anova_input(
    config: AnalysisConfiguration,
    unit_values: Sequence[object],
    group_values: Sequence[object],
    outcome_values: Sequence[object],
) -> tuple[list[AnalysisIssue], AnovaInput | None]:
    """Refuse inputs the method cannot analyse; never drop or alter a value."""
    issues = validate_configuration(config)
    return check_grouped_rows(config.levels, unit_values, group_values, outcome_values, issues)


def outcome_number(value: object) -> float | None:
    """A finite number the engine receives exactly, or None (missing or not usable)."""
    if value is None or isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if isinstance(value, int) and abs(value) > MAX_EXACT_INTEGER:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return float(value)


def check_grouped_rows(
    levels: Sequence[str],
    unit_values: Sequence[object],
    group_values: Sequence[object],
    outcome_values: Sequence[object],
    issues: list[AnalysisIssue],
) -> tuple[list[AnalysisIssue], AnovaInput | None]:
    """One row per experimental unit in declared groups, each with a finite outcome; at least
    two units per group. Refuses, never drops or alters a value."""

    def error(code: str, message: str, action: str | None = None) -> None:
        issues.append(AnalysisIssue(Severity.ERROR, code, message, action))

    units = [None if v is None else str(v) for v in unit_values]
    groups = [None if v is None else str(v) for v in group_values]
    missing_units = [i + 1 for i, u in enumerate(units) if not u or not u.strip()]
    if missing_units:
        error("missing_unit_id", f"Rows without a unit identifier: {missing_units[:5]}")
    repeated = sorted(u for u, n in Counter(u for u in units if u).items() if n > 1)
    if repeated:
        error(
            "duplicate_unit_rows",
            f"Units with more than one row: {repeated[:5]}; this analysis needs exactly one "
            "row per experimental unit",
            "Correct the data or use a design that represents repeated measurements.",
        )
    missing_groups = [units[i] or f"row {i + 1}" for i, g in enumerate(groups) if not g]
    if missing_groups:
        error("missing_group", f"Units without a group value: {missing_groups[:5]}")
    unknown = sorted({g for g in groups if g and g not in levels})
    if unknown:
        error("unknown_group", f"Group values not in the design: {unknown[:5]}")

    values: list[float] = []
    missing_outcome: list[str] = []
    invalid: list[str] = []
    for i, value in enumerate(outcome_values):
        label = units[i] or f"row {i + 1}"
        number = outcome_number(value)
        if value is None:
            missing_outcome.append(label)
        elif number is None:
            invalid.append(label)
        else:
            values.append(number)
    if missing_outcome:
        error(
            "missing_outcome",
            f"{len(missing_outcome)} unit(s) have no outcome value: {missing_outcome[:5]}. "
            "Units are never dropped silently, and complete-case analysis is not implemented",
            "Record why the values are missing; the analysis cannot run until the dataset has "
            "a value for every unit.",
        )
    if invalid:
        error(
            "invalid_outcome",
            f"Outcome values that are not finite numbers: {invalid[:5]}",
            "Import the outcome as a numeric column.",
        )

    counts = Counter(g for g in groups if g in levels)
    empty = [lv for lv in levels if counts.get(lv, 0) == 0]
    if empty:
        error(
            "empty_group",
            f"Group(s) with no experimental units: {empty}",
            "Remove the level from the design or add the missing units.",
        )
    small = [lv for lv in levels if counts.get(lv, 0) == 1]
    if small:
        error(
            "insufficient_observations",
            f"Group(s) with a single experimental unit: {small}; at least two units per group "
            "are needed to estimate within-group variation",
        )
    if any(i.severity is Severity.ERROR for i in issues):
        return issues, None
    return issues, AnovaInput(tuple(units), tuple(groups), tuple(values))  # type: ignore[arg-type]


# ----------------------------------------------------------------------- results
@dataclass(frozen=True)
class TestStatistic:
    statistic_name: str
    statistic: float
    df_numerator: int
    df_denominator: float  # whole for the classical test, fractional for Welch
    p_value: float
    sum_sq_between: float
    sum_sq_within: float
    mean_sq_between: float
    mean_sq_within: float
    test_name: str = "classical_f"  # or "welch_f"


@dataclass(frozen=True)
class EffectSize:
    name: str  # "eta_squared" or "omega_squared"
    value: float
    ci_lower: float | None
    ci_upper: float | None
    conf_level: float
    basis: str


@dataclass(frozen=True)
class GroupSummary:
    group: str
    n: int
    mean: float
    sd: float
    # t interval for this group's own mean (own SD, n - 1 df, not adjusted for multiple
    # groups). None in results stored before P5.
    ci_lower: float | None = None
    ci_upper: float | None = None
    conf_level: float | None = None
    median: float | None = None  # reported by the two-group comparisons (M5)


@dataclass(frozen=True)
class Comparison:
    group_a: str
    group_b: str
    estimate: float  # mean(group_b) - mean(group_a)
    ci_lower: float | None  # None: no lower limit (one-sided Dunnett, "less")
    ci_upper: float | None  # None: no upper limit (one-sided Dunnett, "greater")
    p_adjusted: float
    conf_level: float
    df: float | None = None  # error df used (Games-Howell: per pair)


@dataclass(frozen=True)
class Diagnostic:
    diagnostic_id: str
    label: str
    computed: bool
    statistic_name: str | None = None
    statistic: float | None = None
    df: tuple[float, ...] = ()
    p_value: float | None = None
    note: str = ""


@dataclass(frozen=True)
class AnalysisResult:
    method: AnalysisMethod
    n_total: int
    experimental_units: int
    group_count: int
    test: TestStatistic
    group_summaries: tuple[GroupSummary, ...]
    comparisons: tuple[Comparison, ...]
    diagnostics: tuple[Diagnostic, ...]
    warnings: tuple[str, ...]
    environment: dict[str, Any] = field(default_factory=dict)
    model: dict[str, Any] = field(default_factory=dict)
    effect_sizes: tuple[EffectSize, ...] = ()

    def effect(self, name: str) -> EffectSize | None:
        return next((e for e in self.effect_sizes if e.name == name), None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": str(self.method),
            "sample_information": {
                "n_total": self.n_total,
                "experimental_units": self.experimental_units,
                "group_count": self.group_count,
            },
            "test": self.test.__dict__,
            "group_summaries": [g.__dict__ for g in self.group_summaries],
            "comparisons": [c.__dict__ for c in self.comparisons],
            "diagnostics": [{**d.__dict__, "df": list(d.df)} for d in self.diagnostics],
            "warnings": list(self.warnings),
            "environment": self.environment,
            "model": self.model,
            "effect_sizes": [e.__dict__ for e in self.effect_sizes],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AnalysisResult:
        sample = data["sample_information"]
        return cls(
            method=AnalysisMethod(data["method"]),
            n_total=sample["n_total"],
            experimental_units=sample["experimental_units"],
            group_count=sample["group_count"],
            test=TestStatistic(**data["test"]),
            group_summaries=tuple(GroupSummary(**g) for g in data["group_summaries"]),
            comparisons=tuple(Comparison(**c) for c in data["comparisons"]),
            diagnostics=tuple(
                Diagnostic(**{**d, "df": tuple(d["df"])}) for d in data["diagnostics"]
            ),
            warnings=tuple(data["warnings"]),
            environment=dict(data.get("environment", {})),
            model=dict(data.get("model", {})),
            effect_sizes=tuple(EffectSize(**e) for e in data.get("effect_sizes", [])),
        )


def check_result_consistency(
    config: AnalysisConfiguration, data: AnovaInput, result: AnalysisResult
) -> list[str]:
    """Problems in an engine result that would make it untrustworthy (never repaired)."""
    k, n = len(config.levels), len(data.values)
    problems = []
    if (result.n_total, result.experimental_units, result.group_count) != (n, n, k):
        problems.append(
            f"sample information {result.n_total}/{result.experimental_units}/"
            f"{result.group_count} does not match the {n} units in {k} groups sent"
        )
    expected_test = "welch_f" if config.welch else "classical_f"
    if result.test.test_name != expected_test:
        problems.append(f"the result is a {result.test.test_name} test, expected {expected_test}")
    engine_posthoc = {
        PostHocMethod.TUKEY_HSD: "stats::TukeyHSD",
        PostHocMethod.GAMES_HOWELL: "Games-Howell",
        PostHocMethod.DUNNETT: "Dunnett",
    }[PostHocMethod(config.posthoc)]
    if result.model.get("posthoc", engine_posthoc) != engine_posthoc:
        problems.append(f"the comparisons are {result.model.get('posthoc')}, not {engine_posthoc}")
    if config.posthoc == PostHocMethod.DUNNETT and any(c.df != n - k for c in result.comparisons):
        problems.append(f"Dunnett comparisons should use the pooled variance on {n - k} df")
    if config.posthoc == PostHocMethod.DUNNETT:
        side = (result.model.get("dunnett") or {}).get("alternative")
        if side != str(config.alternative):
            problems.append(f"the Dunnett comparisons are {side}, not {config.alternative}")
    if config.welch:
        if result.test.df_numerator != k - 1 or not (
            math.isfinite(result.test.df_denominator) and result.test.df_denominator > 0
        ):
            problems.append(f"Welch degrees of freedom should be {k - 1} and a positive number")
    elif (result.test.df_numerator, result.test.df_denominator) != (k - 1, n - k):
        problems.append(f"degrees of freedom should be {k - 1} and {n - k}")
    names = sorted(e.name for e in result.effect_sizes)
    if names != ["eta_squared", "omega_squared"]:
        problems.append(f"effect sizes {names} are incomplete")
    for effect in result.effect_sizes:
        # The sample value need not lie inside a noncentral-F interval (for a very small F
        # the interval collapses to zero), so only the ordering and range are checked.
        limits = (effect.ci_lower, effect.ci_upper)
        ordered = None in limits or 0 <= limits[0] <= limits[1] <= 1
        if not -1 <= effect.value <= 1 or not ordered:
            problems.append(f"effect size {effect.name} is out of range")
    counts = Counter(data.groups)
    summaries = {s.group: s.n for s in result.group_summaries}
    if summaries != {lv: counts[lv] for lv in config.levels}:
        problems.append("group sizes in the result do not match the input")
    if config.posthoc == PostHocMethod.DUNNETT:  # every group against the control
        expected_pairs = [(config.levels[0], level) for level in config.levels[1:]]
    else:
        expected_pairs = [
            (config.levels[j], config.levels[i]) for j in range(k) for i in range(j + 1, k)
        ]
    actual_pairs = [(c.group_a, c.group_b) for c in result.comparisons]
    if actual_pairs != expected_pairs:
        problems.append(f"comparisons {actual_pairs} differ from the expected {expected_pairs}")
    numbers = [result.test.statistic, result.test.p_value]
    numbers += [c.estimate for c in result.comparisons] + [c.p_adjusted for c in result.comparisons]
    for g in result.group_summaries:
        if g.ci_lower is None or g.ci_upper is None:
            continue
        if not g.ci_lower <= g.mean <= g.ci_upper:
            problems.append(f"{g.group}: mean outside its interval")
        if g.conf_level is None or abs(g.conf_level - (1 - config.alpha)) > 1e-12:
            problems.append(f"{g.group}: confidence level does not match alpha")
    if not all(math.isfinite(x) for x in numbers):
        problems.append("non-finite values in the result")
    if not 0 <= result.test.p_value <= 1 or any(
        not 0 <= c.p_adjusted <= 1 for c in result.comparisons
    ):
        problems.append("p-values outside [0, 1]")
    open_side = {
        Alternative.TWO_SIDED: (False, False),
        Alternative.GREATER: (False, True),  # (no lower limit, no upper limit)
        Alternative.LESS: (True, False),
    }[Alternative(config.alternative) if config.dunnett else Alternative.TWO_SIDED]
    for c in result.comparisons:
        if (c.ci_lower is None, c.ci_upper is None) != open_side:
            problems.append(f"{c.group_b} - {c.group_a}: limits do not match the direction")
            continue
        lower = -math.inf if c.ci_lower is None else c.ci_lower
        upper = math.inf if c.ci_upper is None else c.ci_upper
        if not lower <= c.estimate <= upper:
            problems.append(f"{c.group_b} - {c.group_a}: estimate outside its interval")
        if abs(c.conf_level - (1 - config.alpha)) > 1e-12:
            problems.append("confidence level does not match alpha")
    return problems


# ------------------------------------------------------------------ run records
@dataclass(frozen=True)
class RuntimeInfo:
    engine: str
    executable: str
    version: str
    version_string: str = ""
    platform: str = ""
    packages: dict[str, str] = field(default_factory=dict)
    library_paths: tuple[str, ...] = ()
    lock_status: str = "no lockfile"  # comparison with r-runtime/renv.lock
    script_sha256: str = ""  # the R script that produced the result

    def to_dict(self) -> dict[str, Any]:
        return {**self.__dict__, "library_paths": list(self.library_paths)}


@dataclass(frozen=True)
class RuntimeCheck:
    ok: bool
    failure_kind: FailureKind | None
    message: str
    runtime: RuntimeInfo | None = None


@dataclass(frozen=True)
class EngineOutcome:
    """What one engine run produced; ``artifacts`` are files in the run's work folder."""

    status: ExecutionStatus
    failure_kind: FailureKind | None
    message: str | None
    result: AnyResult | None
    runtime: RuntimeInfo | None
    exit_code: int | None
    duration_seconds: float | None
    artifacts: dict[str, Path] = field(default_factory=dict)


@dataclass(frozen=True)
class ArtifactRecord:
    kind: str
    relative_path: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class ExecutionRecord:
    execution_id: str
    status: ExecutionStatus
    failure_kind: FailureKind | None
    message: str | None
    engine: str
    engine_version: str | None
    runtime: dict[str, Any]
    exit_code: int | None
    started_at: str
    finished_at: str | None
    duration_seconds: float | None
    artifacts: tuple[ArtifactRecord, ...] = ()


@dataclass(frozen=True)
class AnalysisRun:
    analysis_id: str
    name: str
    revision: int
    configuration: AnyConfiguration
    created_at: str
    review_status: ReviewStatus
    design_validation_id: str | None
    execution: ExecutionRecord
    result: AnyResult | None
    result_id: str | None = None
