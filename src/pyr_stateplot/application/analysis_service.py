"""Statistical analysis use cases: plan, run, inspect and recover (P4, ADR-009).

An analysis runs only on a dataset mapped to an experiment whose latest stored
design validation is not ``invalid``. Every run creates a new immutable
revision. Execution status (did R finish?) and review status (has a person
accepted the result?) are separate; new results start ``not_reviewed``.
Temporary files are removed only after the run has been recorded in the project.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pyr_stateplot import __version__
from pyr_stateplot.application.ports import (
    AnalysisStore,
    AnalysisStoreFactory,
    CancelCheck,
    DatasetStore,
    DatasetStoreFactory,
    ExperimentStoreFactory,
    ProgressCallback,
    StatisticsEngine,
)
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import (
    POSTHOC_FOR,
    Alternative,
    AnalysisConfiguration,
    AnalysisIssue,
    AnalysisMethod,
    AnalysisRun,
    AnovaInput,
    EngineOutcome,
    ExecutionStatus,
    FailureKind,
    PostHocMethod,
    RuntimeCheck,
    VarianceModel,
    check_anova_input,
    ordered_levels,
)
from pyr_stateplot.domain.analysis_records import AnyConfiguration
from pyr_stateplot.domain.comparison_reporting import comparison_manuscript_text
from pyr_stateplot.domain.comparisons import (
    METHOD_LABELS,
    PAIRED_METHODS,
    TWO_SAMPLE_METHODS,
    ComparisonConfiguration,
    MissingOutcomePolicy,
    PairedInput,
    check_paired_input,
    check_two_sample_input,
)
from pyr_stateplot.domain.correlation import METHOD_LABELS as CORRELATION_LABELS
from pyr_stateplot.domain.correlation import (
    CorrelationConfiguration,
    check_correlation_input,
)
from pyr_stateplot.domain.dataset import ColumnInfo, MeasurementLevel
from pyr_stateplot.domain.descriptives import METHOD_LABEL as DESCRIPTIVES_LABEL
from pyr_stateplot.domain.descriptives import (
    DescriptivesConfiguration,
    DescriptivesInput,
    SeriesKind,
    Summary,
    combination_labels,
    describe_groups,
    describe_pairs,
    describe_variables,
)
from pyr_stateplot.domain.descriptives_reporting import descriptives_manuscript_text
from pyr_stateplot.domain.errors import (
    AnalysisUnavailableError,
    InvalidAnalysisError,
    OutOfMemoryError,
    ProjectError,
)
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignType,
    ExperimentInfo,
    ValidationStatus,
)
from pyr_stateplot.domain.guidance import DesignFacts, GroupCount, outcome_kind_for
from pyr_stateplot.domain.kruskal_reporting import kruskal_manuscript_text
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration, check_kw_input
from pyr_stateplot.domain.linear_regression import METHOD_LABEL as REGRESSION_LABEL
from pyr_stateplot.domain.linear_regression import (
    RegressionConfiguration,
    check_regression_input,
)
from pyr_stateplot.domain.measured_variables import MissingValuePolicy, VariablesInput
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.domain.reporting import ManuscriptText, manuscript_text
from pyr_stateplot.domain.two_way import (
    SS_LABELS,
    SumsOfSquares,
    TwoWayConfiguration,
    TwoWayInput,
    check_two_way_input,
)
from pyr_stateplot.domain.two_way_reporting import two_way_manuscript_text
from pyr_stateplot.domain.variables_reporting import (
    correlation_manuscript_text,
    regression_manuscript_text,
)

AnyInput = AnovaInput | PairedInput | TwoWayInput | VariablesInput | DescriptivesInput


@dataclass(frozen=True)
class AnalysisPlan:
    configuration: AnyConfiguration | None
    issues: tuple[AnalysisIssue, ...]
    data: AnyInput | None
    design_validation_id: str | None
    experiment_name: str
    dataset_label: str
    outcome_name: str

    @property
    def ready(self) -> bool:
        return self.data is not None and not any(i.severity is Severity.ERROR for i in self.issues)


def _error(code: str, message: str, action: str | None = None) -> AnalysisIssue:
    return AnalysisIssue(Severity.ERROR, code, message, action)


# One-way ANOVA treats every unit as independent and compares the levels of one factor.
# Running it on another design would be pseudoreplication or would ignore a factor.
_REPEATED = (
    "This is a repeated-measures design: each unit is measured at several times or "
    "conditions, so its measurements are not independent. {label} would treat each "
    "measurement as a separate unit (pseudoreplication)",
    "Reduce each unit's measurements to one value with a summary measure, then analyse that "
    "value. Mixed models for repeated measures are planned for a later version.",
)


def _repeated_refusal(label: str) -> AnalysisIssue:
    message, action = _REPEATED
    return _error("design_repeated_measures", message.format(label=label), action)


_NOT_ONE_WAY = {
    DesignType.REPEATED_MEASURES: (_REPEATED[0].format(label="One-way ANOVA"), _REPEATED[1]),
    DesignType.PAIRED: (
        "This is a paired design: each unit (or matched pair) is measured under both "
        "conditions, so the two groups are not independent. One-way ANOVA would ignore the "
        "pairing and misstate the uncertainty",
        "Use a paired method: the paired t-test or the Wilcoxon signed-rank test.",
    ),
    DesignType.TWO_FACTOR: (
        "This design crosses two factors. One-way ANOVA on one factor would ignore the "
        "other factor and their interaction",
        "Use Analysis › Run Two-way ANOVA.",
    ),
    DesignType.MEASURED_VARIABLES: (
        "This design has no groups: each unit is measured on several variables. One-way ANOVA "
        "compares groups of units",
        "Use Analysis › Run Correlation or Run Linear Regression to relate the variables.",
    ),
}


# The Kruskal-Wallis test treats every unit as independent and compares the levels of one
# factor; on other designs it would ignore the pairing or a factor.
_NOT_KRUSKAL_WALLIS = {
    DesignType.REPEATED_MEASURES: (
        _REPEATED[0].format(label="The Kruskal–Wallis test"),
        _REPEATED[1],
    ),
    DesignType.PAIRED: (
        "This is a paired design: each unit (or matched pair) is measured under every "
        "condition, so the groups are not independent. The Kruskal–Wallis test would ignore "
        "the pairing",
        "Use the Wilcoxon signed-rank test for two conditions. A rank test for more than two "
        "repeated conditions (Friedman) is not available yet.",
    ),
    DesignType.TWO_FACTOR: (
        "This design crosses two factors. The Kruskal–Wallis test on one factor would "
        "ignore the other factor and their interaction",
        "Use Analysis › Run Two-way ANOVA. No rank-based two-way analysis is available.",
    ),
    DesignType.MEASURED_VARIABLES: (
        "This design has no groups: each unit is measured on several variables. The "
        "Kruskal–Wallis test compares groups of units",
        "Use Analysis › Run Correlation or Run Linear Regression to relate the variables.",
    ),
}


@dataclass
class _Gathered:
    datasets: DatasetStore
    info: ExperimentInfo
    mapping: DatasetMapping
    mapping_id: str
    names: dict[str, str]
    columns: dict[str, ColumnInfo]
    outcome_id: str
    label: str
    issues: list[AnalysisIssue]
    validation_id: str | None


def _measured_refusal(label: str) -> AnalysisIssue:
    return _error(
        "design_has_no_groups",
        f"This design has no groups: each unit is measured on several variables. {label} "
        "compares groups or conditions",
        "Use Analysis › Run Correlation or Run Linear Regression to relate the variables.",
    )


_NOT_RELATABLE = ("design_not_measured_variables", "too_few_variables")


def _not_measured_variables(
    design_type: DesignType, label: str, variables: int
) -> list[AnalysisIssue]:
    """Correlation and regression relate variables measured on each unit. On a design with
    groups or conditions they would pool the groups, which can create or hide an association.
    A measured-variables design with one variable can only be described (ADR-029)."""
    if design_type is DesignType.MEASURED_VARIABLES:
        if variables >= 2:
            return []
        return [
            _error(
                "too_few_variables",
                f"{label} needs two or more variables. This design has one: it can be "
                "described, but there is nothing to relate it to",
                "Make a new design from the dataset and choose two or more variables.",
            )
        ]
    return [
        _error(
            "design_not_measured_variables",
            f"{label} needs a design in which each independent unit is measured once on two or "
            "more variables. This design has groups or conditions; pooling them can create or "
            "hide an association",
            "Make a new design from the dataset and choose “Measured variables”, if that "
            "describes how the data were collected.",
        )
    ]


def _design_issues(info: ExperimentInfo, method: AnalysisMethod) -> list[AnalysisIssue]:
    """Refuse a method that does not suit the declared design (never silently adapted)."""
    design = info.design
    label = METHOD_LABELS.get(method, str(method))
    if design.design_type is DesignType.REPEATED_MEASURES:
        return [_repeated_refusal(label)]
    if method in TWO_SAMPLE_METHODS:
        if design.design_type is DesignType.PAIRED:
            return [
                _error(
                    "design_not_independent",
                    f"This is a paired design, so the two groups are not independent. {label} "
                    "would ignore the pairing and misstate the uncertainty",
                    "Use the paired t-test or the Wilcoxon signed-rank test.",
                )
            ]
        if design.design_type is DesignType.MEASURED_VARIABLES:
            return [_measured_refusal(label)]
        if design.design_type is not DesignType.INDEPENDENT_GROUPS:
            return [
                _error(
                    "design_not_two_groups",
                    f"{label} compares two independent groups; this design crosses two factors",
                    "Use Analysis › Run Two-way ANOVA.",
                )
            ]
        levels = len(design.factors[0].levels)
        if levels != 2:
            return [
                _error(
                    "not_two_levels",
                    f"{label} compares exactly two groups; this factor has {levels} levels. "
                    "Testing pairs of groups one by one would not control the error rate",
                    "Use the Kruskal–Wallis test with Dunn's comparisons."
                    if method is AnalysisMethod.MANN_WHITNEY
                    else "Use one-way ANOVA with its pairwise comparisons.",
                )
            ]
        return []
    if method in PAIRED_METHODS:
        if design.design_type is DesignType.MEASURED_VARIABLES:
            return [_measured_refusal(label)]
        if design.design_type is not DesignType.PAIRED:
            return [
                _error(
                    "design_not_paired",
                    f"{label} needs a paired design (each unit measured under both "
                    "conditions, or matched pairs); this design is not paired",
                    "Choose Welch's t-test, Student's t-test or the Mann-Whitney test for two "
                    "independent groups, or declare the design as paired if it is.",
                )
            ]
        return []
    return [_error("invalid_method", f"{method} is not a two-group comparison")]


class AnalysisService:
    def __init__(
        self,
        analyses: AnalysisStoreFactory,
        experiments: ExperimentStoreFactory,
        datasets: DatasetStoreFactory,
        engine: StatisticsEngine,
    ) -> None:
        self._analyses = analyses
        self._experiments = experiments
        self._datasets = datasets
        self._engine = engine

    def _check_open(self, session: ProjectSession) -> None:
        if session.closed:
            raise ProjectError(
                "The project is closed", code="project_closed", user_action="Open the project."
            )

    def _store(self, session: ProjectSession) -> AnalysisStore:
        self._check_open(session)
        return self._analyses(session.root)

    def runtime_check(self, *, refresh: bool = False) -> RuntimeCheck:
        return self._engine.runtime_check(refresh=refresh)

    # -------------------------------------------------------------------- plan
    def _gather(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        outcome_column_id: str | None,
    ) -> _Gathered:
        """What every plan needs, with the checks on the stored design validation."""
        self._check_open(session)
        experiments = self._experiments(session.root)
        datasets = self._datasets(session.root)
        info = experiments.get_experiment(experiment_id)
        mapping_info = experiments.mapping_for(experiment_id, dataset_version_id)
        mapping = mapping_info.mapping
        version = datasets.get_version(dataset_version_id)
        names = {c.column_id: c.name for c in version.columns}
        outcome_id = outcome_column_id or mapping.outcome_column_ids[0]
        issues: list[AnalysisIssue] = []
        if outcome_id not in mapping.outcome_column_ids:
            issues.append(_error("unmapped_outcome", "The outcome is not mapped to the design"))
        stored = experiments.latest_validation(experiment_id, dataset_version_id)
        if stored is None:
            issues.append(
                _error(
                    "design_not_validated",
                    "The design has not been validated against this dataset",
                    "Validate the design first.",
                )
            )
        elif stored.validation.status is ValidationStatus.INVALID:
            issues.append(
                _error(
                    "design_invalid",
                    f"The latest design validation found {len(stored.validation.errors)} error(s)",
                    "Correct the data or the design and validate again.",
                )
            )
        elif stored.validation.warnings:
            issues.append(
                AnalysisIssue(
                    Severity.WARNING,
                    "design_warnings",
                    "The design validation reported warnings: "
                    + "; ".join(i.message for i in stored.validation.warnings[:3]),
                )
            )
        return _Gathered(
            datasets=datasets,
            info=info,
            mapping=mapping,
            mapping_id=mapping_info.mapping_id,
            names=names,
            columns={c.column_id: c for c in version.columns},
            outcome_id=outcome_id,
            label=f"{version.dataset_name} (v{version.version_number})",
            issues=issues,
            validation_id=stored.validation_id if stored else None,
        )

    def _read(self, gathered: _Gathered, column_ids: list[str]) -> list[list[object]]:
        names = gathered.names
        reader = gathered.datasets.open_reader(gathered.mapping.dataset_version_id)
        try:
            values = reader.column_values([names[c] for c in column_ids])
        finally:
            reader.close()
        return [list(values[names[c]]) for c in column_ids]

    def _plan(
        self,
        gathered: _Gathered,
        config: AnyConfiguration | None,
        data: AnyInput | None,
        *,
        outcome: str | None = None,
    ) -> AnalysisPlan:
        issues = gathered.issues
        return AnalysisPlan(
            configuration=config,
            issues=tuple(issues),
            data=data if not any(i.severity is Severity.ERROR for i in issues) else None,
            design_validation_id=gathered.validation_id,
            experiment_name=gathered.info.design.name,
            dataset_label=gathered.label,
            outcome_name=outcome or gathered.names.get(gathered.outcome_id, gathered.outcome_id),
        )

    def plan_one_way_anova(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        *,
        alpha: float = 0.05,
        outcome_column_id: str | None = None,
        variance_model: VarianceModel | str = VarianceModel.WELCH,
        posthoc: PostHocMethod | str | None = None,
        alternative: Alternative | str = Alternative.TWO_SIDED,
    ) -> AnalysisPlan:
        """Gather and check everything the analysis needs, without running anything.

        Welch's F test with Games-Howell is the default (delacre-2019-welch-anova): it does
        not assume equal variances and loses very little power when they are equal. The
        classical F test is followed by Tukey HSD, or by Dunnett's comparisons with the
        design's control (reference level) when those are the planned comparisons
        (ADR-022). The choice is made here, before the data are analysed, and recorded with
        the revision. Dunnett's comparisons may be one-sided (``alternative``); any other
        procedure with a one-sided direction is refused by the configuration check.
        """
        model = VarianceModel(variance_model)
        chosen_posthoc = POSTHOC_FOR[model] if posthoc is None else PostHocMethod(posthoc)
        gathered = self._gather(session, experiment_id, dataset_version_id, outcome_column_id)
        info, mapping, issues = gathered.info, gathered.mapping, gathered.issues
        if info.design.design_type in _NOT_ONE_WAY:
            message, action = _NOT_ONE_WAY[info.design.design_type]
            issues.append(_error("design_not_one_way", message, action))
            if not info.design.factors:
                return self._plan(gathered, None, None)
        factor = info.design.factors[0]
        factor_column = dict(mapping.factor_columns)[factor.name]
        config = AnalysisConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=mapping.unit_column_id,
            factor_name=factor.name,
            group_column_id=factor_column,
            outcome_column_id=gathered.outcome_id,
            levels=ordered_levels(factor.levels, factor.reference_level),
            reference_level=factor.reference_level,
            alpha=float(alpha),
            variance_model=model,
            posthoc=chosen_posthoc,
            alternative=Alternative(alternative),
        )
        data = None
        if not any(i.severity is Severity.ERROR for i in issues):
            units, groups, outcomes = self._read(
                gathered, [mapping.unit_column_id, factor_column, gathered.outcome_id]
            )
            input_issues, data = check_anova_input(config, units, groups, outcomes)
            issues += input_issues
        return self._plan(gathered, config, data)

    def plan_comparison(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        *,
        method: AnalysisMethod | str,
        alpha: float = 0.05,
        outcome_column_id: str | None = None,
        missing_outcome_policy: MissingOutcomePolicy | str = MissingOutcomePolicy.REFUSE,
    ) -> AnalysisPlan:
        """Plan a two-group comparison (ADR-020). The method is chosen before the data are
        analysed and is never switched on a diagnostic. Two-sample methods need an
        independent-groups design with two levels; paired methods need a paired design."""
        chosen = AnalysisMethod(method)
        policy = MissingOutcomePolicy(missing_outcome_policy)
        gathered = self._gather(session, experiment_id, dataset_version_id, outcome_column_id)
        info, mapping, issues = gathered.info, gathered.mapping, gathered.issues
        issues += _design_issues(info, chosen)
        if not info.design.factors:
            return self._plan(gathered, None, None)
        factor = info.design.factors[0]
        factor_column = dict(mapping.factor_columns)[factor.name]
        paired = chosen in PAIRED_METHODS
        pairing = info.design.pairing
        config = ComparisonConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=mapping.unit_column_id,
            factor_name=factor.name,
            group_column_id=factor_column,
            outcome_column_id=gathered.outcome_id,
            levels=ordered_levels(factor.levels, factor.reference_level),
            method=chosen,
            reference_level=factor.reference_level,
            alpha=float(alpha),
            pairing=str(pairing) if paired and pairing is not None else None,
            pair_column_id=mapping.pair_column_id if paired else None,
            missing_outcome_policy=policy,
        )
        data: AnovaInput | PairedInput | None = None
        if not any(i.severity is Severity.ERROR for i in issues):
            columns = [mapping.unit_column_id, factor_column, gathered.outcome_id]
            if config.pair_column_id is not None:
                columns.append(config.pair_column_id)
            values = self._read(gathered, columns)
            input_issues: list[AnalysisIssue]
            if paired:
                pair_values = values[3] if len(values) > 3 else None
                input_issues, data = check_paired_input(config, *values[:3], pair_values)
            else:
                input_issues, data = check_two_sample_input(config, *values)
            issues += input_issues
        return self._plan(gathered, config, data)

    def plan_two_way_anova(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        *,
        alpha: float = 0.05,
        outcome_column_id: str | None = None,
        sums_of_squares: SumsOfSquares | str = SumsOfSquares.TYPE_II,
    ) -> AnalysisPlan:
        """Plan a two-way ANOVA of a two-factor design (ADR-021): both main effects and
        their interaction, with the type of sums of squares chosen before the data are
        analysed. Every unit is independent and every combination of levels needs at
        least two units; nothing is dropped to make the data fit."""
        ss = SumsOfSquares(sums_of_squares)
        gathered = self._gather(session, experiment_id, dataset_version_id, outcome_column_id)
        info, mapping, issues = gathered.info, gathered.mapping, gathered.issues
        design = info.design
        if design.design_type is DesignType.MEASURED_VARIABLES:
            issues.append(_measured_refusal("Two-way ANOVA"))
            return self._plan(gathered, None, None)
        if design.design_type is DesignType.REPEATED_MEASURES:
            issues.append(_repeated_refusal("Two-way ANOVA"))
            return self._plan(gathered, None, None)
        if design.design_type is not DesignType.TWO_FACTOR or len(design.factors) != 2:
            issues.append(
                _error(
                    "design_not_two_factor",
                    "Two-way ANOVA needs a design that crosses two factors; this design has "
                    f"{len(design.factors)} factor(s)",
                    "Use one-way ANOVA or a two-group comparison, or declare the design as "
                    "two-factor if it is.",
                )
            )
            return self._plan(gathered, None, None)
        first, second = design.factors
        columns = dict(mapping.factor_columns)
        config = TwoWayConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=mapping.unit_column_id,
            factor_a=first.name,
            factor_a_column_id=columns[first.name],
            levels_a=ordered_levels(first.levels, first.reference_level),
            factor_b=second.name,
            factor_b_column_id=columns[second.name],
            levels_b=ordered_levels(second.levels, second.reference_level),
            outcome_column_id=gathered.outcome_id,
            reference_a=first.reference_level,
            reference_b=second.reference_level,
            alpha=float(alpha),
            sums_of_squares=ss,
        )
        data = None
        if not any(i.severity is Severity.ERROR for i in issues):
            values = self._read(
                gathered,
                [
                    mapping.unit_column_id,
                    config.factor_a_column_id,
                    config.factor_b_column_id,
                    gathered.outcome_id,
                ],
            )
            input_issues, data = check_two_way_input(config, *values)
            issues += input_issues
        return self._plan(gathered, config, data)

    def plan_kruskal_wallis(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        *,
        alpha: float = 0.05,
        outcome_column_id: str | None = None,
    ) -> AnalysisPlan:
        """Plan a Kruskal-Wallis test with Dunn's comparisons and Holm's adjustment
        (ADR-022): one factor with three or more independent groups. Two groups are pointed
        to the Mann-Whitney test; paired and two-factor designs are refused."""
        gathered = self._gather(session, experiment_id, dataset_version_id, outcome_column_id)
        info, mapping, issues = gathered.info, gathered.mapping, gathered.issues
        if info.design.design_type in _NOT_KRUSKAL_WALLIS:
            message, action = _NOT_KRUSKAL_WALLIS[info.design.design_type]
            issues.append(_error("design_not_one_way", message, action))
            return self._plan(gathered, None, None)
        factor = info.design.factors[0]
        factor_column = dict(mapping.factor_columns)[factor.name]
        config = KruskalWallisConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=mapping.unit_column_id,
            factor_name=factor.name,
            group_column_id=factor_column,
            outcome_column_id=gathered.outcome_id,
            levels=ordered_levels(factor.levels, factor.reference_level),
            reference_level=factor.reference_level,
            alpha=float(alpha),
        )
        data = None
        if not any(i.severity is Severity.ERROR for i in issues):
            units, groups, outcomes = self._read(
                gathered, [mapping.unit_column_id, factor_column, gathered.outcome_id]
            )
            input_issues, data = check_kw_input(config, units, groups, outcomes)
            issues += input_issues
        return self._plan(gathered, config, data)

    def measured_variables(
        self, session: ProjectSession, experiment_id: str, dataset_version_id: str
    ) -> list[tuple[str, str]]:
        """The (column id, name) of each variable mapped to the design, in mapping order."""
        self._check_open(session)
        mapping = self._experiments(session.root).mapping_for(experiment_id, dataset_version_id)
        version = self._datasets(session.root).get_version(dataset_version_id)
        names = {c.column_id: c.name for c in version.columns}
        return [(c, names.get(c, c)) for c in mapping.mapping.outcome_column_ids]

    def _unmapped(self, gathered: _Gathered, column_ids: list[str]) -> bool:
        """Adds an error and returns True when a chosen variable is not in the design."""
        unknown = [c for c in column_ids if c not in gathered.mapping.outcome_column_ids]
        if unknown:
            named = ", ".join(gathered.names.get(c, c) for c in unknown)
            gathered.issues.append(
                _error("unmapped_variable", f"Not a variable of this design: {named}")
            )
        return bool(unknown)

    def plan_correlation(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        x_column_id: str,
        y_column_id: str,
        *,
        method: AnalysisMethod | str = AnalysisMethod.PEARSON,
        alpha: float = 0.05,
        missing_value_policy: MissingValuePolicy | str = MissingValuePolicy.REFUSE,
    ) -> AnalysisPlan:
        """Plan the correlation of two measured variables (ADR-023). Pearson or Spearman is
        chosen here, before the data are analysed, and is never switched on a diagnostic."""
        chosen, policy = AnalysisMethod(method), MissingValuePolicy(missing_value_policy)
        gathered = self._gather(session, experiment_id, dataset_version_id, None)
        issues, names = gathered.issues, gathered.names
        issues += _not_measured_variables(
            gathered.info.design.design_type,
            CORRELATION_LABELS.get(chosen, "Correlation"),
            len(set(gathered.mapping.outcome_column_ids)),
        )
        if issues and issues[-1].code in _NOT_RELATABLE:
            return self._plan(gathered, None, None)
        if self._unmapped(gathered, [x_column_id, y_column_id]):
            return self._plan(gathered, None, None)
        config = CorrelationConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=gathered.mapping.unit_column_id,
            x_column_id=x_column_id,
            y_column_id=y_column_id,
            x_name=names[x_column_id],
            y_name=names[y_column_id],
            method=chosen,
            alpha=float(alpha),
            missing_value_policy=policy,
        )
        data = None
        if not any(i.severity is Severity.ERROR for i in issues):
            units, x, y = self._read_variables(gathered, [x_column_id, y_column_id])
            input_issues, data = check_correlation_input(config, units, x, y)
            issues += input_issues
        return self._plan(gathered, config, data, outcome=f"{config.x_name} and {config.y_name}")

    def plan_linear_regression(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        response_column_id: str,
        predictor_column_ids: Sequence[str],
        *,
        alpha: float = 0.05,
        missing_value_policy: MissingValuePolicy | str = MissingValuePolicy.REFUSE,
    ) -> AnalysisPlan:
        """Plan a linear regression with an intercept (ADR-023). The predictors are entered
        together in the order given; none is selected, transformed or dropped."""
        policy, predictors = MissingValuePolicy(missing_value_policy), list(predictor_column_ids)
        gathered = self._gather(session, experiment_id, dataset_version_id, None)
        issues, names = gathered.issues, gathered.names
        issues += _not_measured_variables(
            gathered.info.design.design_type,
            REGRESSION_LABEL,
            len(set(gathered.mapping.outcome_column_ids)),
        )
        if issues and issues[-1].code in _NOT_RELATABLE:
            return self._plan(gathered, None, None)
        if self._unmapped(gathered, [response_column_id, *predictors]):
            return self._plan(gathered, None, None)
        config = RegressionConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=gathered.mapping.unit_column_id,
            response_column_id=response_column_id,
            response_name=names[response_column_id],
            predictors=tuple((c, names[c]) for c in predictors),
            alpha=float(alpha),
            missing_value_policy=policy,
        )
        data = None
        if not any(i.severity is Severity.ERROR for i in issues):
            units, *values = self._read_variables(gathered, [response_column_id, *predictors])
            input_issues, data = check_regression_input(config, units, values[0], values[1:])
            issues += input_issues
        used = config.predictor_names
        on = ", ".join(used) if 0 < len(used) <= 3 else f"{len(used)} predictors"
        return self._plan(gathered, config, data, outcome=f"{config.response_name} on {on}")

    def plan_descriptives(
        self,
        session: ProjectSession,
        experiment_id: str,
        dataset_version_id: str,
        *,
        alpha: float = 0.05,
        outcome_column_id: str | None = None,
        summary: Summary | str = Summary.MEAN_SD,
    ) -> AnalysisPlan:
        """Plan descriptive statistics of any design (ADR-024): by group, condition (with the
        within-pair differences), combination of levels or variable. Missing values are
        counted and stated; they do not stop a description."""
        chosen = Summary(summary)
        gathered = self._gather(session, experiment_id, dataset_version_id, outcome_column_id)
        design, mapping, issues = gathered.info.design, gathered.mapping, gathered.issues
        if design.design_type is DesignType.REPEATED_MEASURES:
            issues.append(
                _error(
                    "repeated_measures_not_described",
                    "Descriptive statistics of a repeated-measures design, by time and "
                    "treatment, are not available yet; describing all measurements together "
                    "would mix the times and count each unit several times",
                    "Reduce each unit's measurements to one value with a summary measure, "
                    "then describe that value.",
                )
            )
            return self._plan(gathered, None, None)
        measured = design.design_type is DesignType.MEASURED_VARIABLES
        described = mapping.outcome_column_ids if measured else (gathered.outcome_id,)
        variables = tuple((c, gathered.names.get(c, c)) for c in described)
        issues += self._measurement_issues(gathered, described, chosen)
        columns = dict(mapping.factor_columns)
        factors = tuple(
            (f.name, columns[f.name], ordered_levels(f.levels, f.reference_level))
            for f in design.factors
        )
        combinations: dict[tuple[str, str], str] = {}
        if measured:
            series = tuple((name, SeriesKind.VARIABLE) for _, name in variables)
        elif design.design_type is DesignType.PAIRED:
            first, second = factors[0][2]
            series = (
                (first, SeriesKind.CONDITION),
                (second, SeriesKind.CONDITION),
                (f"{second} − {first}", SeriesKind.DIFFERENCE),
            )
        elif design.design_type is DesignType.TWO_FACTOR:
            combinations = combination_labels(factors[0][2], factors[1][2])
            series = tuple((label, SeriesKind.COMBINATION) for label in combinations.values())
        else:
            series = tuple((level, SeriesKind.GROUP) for level in factors[0][2])
        config = DescriptivesConfiguration(
            experiment_id=experiment_id,
            dataset_version_id=dataset_version_id,
            mapping_id=gathered.mapping_id,
            unit_column_id=mapping.unit_column_id,
            design_type=str(design.design_type),
            variables=variables,
            factors=factors,
            series=series,
            pair_column_id=mapping.pair_column_id,
            independent_unit=design.independent_unit_kind,
            alpha=float(alpha),
            summary=chosen,
        )
        data = None
        if not any(i.severity is Severity.ERROR for i in issues):
            wanted = [mapping.unit_column_id, *(c for _, c, _ in factors), *described]
            if mapping.pair_column_id is not None:
                wanted.append(mapping.pair_column_id)
            units, *rest = self._read(gathered, wanted)
            if measured:
                input_issues, data = describe_variables(config, units, rest)
            elif design.design_type is DesignType.PAIRED:
                input_issues, data = describe_pairs(config, units, *rest)
            else:
                groups = [tuple(None if v is None else str(v) for v in row)
                          for row in zip(*rest[: len(factors)], strict=True)]  # fmt: skip
                labels = [
                    combinations.get(g) if combinations else g[0]  # type: ignore[arg-type]
                    for g in groups
                ]
                input_issues, data = describe_groups(config, units, labels, rest[len(factors)])
            issues += input_issues
        outcome = ", ".join(n for _, n in variables[:3])
        if len(variables) > 3:
            outcome += f" and {len(variables) - 3} more"
        return self._plan(gathered, config, data, outcome=outcome)

    @staticmethod
    def _measurement_issues(
        gathered: _Gathered, column_ids: Sequence[str], summary: Summary
    ) -> list[AnalysisIssue]:
        """What the declared measurement level says about describing a column with numbers."""

        def named(level: MeasurementLevel) -> str:
            found = [gathered.columns.get(c) for c in column_ids]
            return ", ".join(c.name for c in found if c and c.measurement_level is level)

        issues = []
        if labels := named(MeasurementLevel.NOMINAL):
            issues.append(
                _error(
                    "nominal_outcome",
                    f"Declared nominal: {labels}. Its numbers are labels, so a mean or median "
                    "has no meaning",
                    "Change the measurement level if the declaration is wrong.",
                )
            )
        scores = named(MeasurementLevel.ORDINAL)
        if scores and summary is Summary.MEAN_SD:
            issues.append(
                AnalysisIssue(
                    Severity.WARNING,
                    "ordinal_outcome",
                    f"Declared ordinal: {scores}. A mean and SD treat the steps between scores "
                    "as equal",
                    "Consider reporting the median and quartiles.",
                )
            )
        return issues

    def design_facts(
        self, session: ProjectSession, experiment_id: str, dataset_version_id: str
    ) -> DesignFacts:
        """What the guided rules may know (ADR-024): the design, the declared measurement
        level and counts of units. Never a value, a test or a p-value."""
        plan = self.plan_descriptives(session, experiment_id, dataset_version_id)
        info = self._experiments(session.root).get_experiment(experiment_id)
        version = self._datasets(session.root).get_version(dataset_version_id)
        config = plan.configuration
        if isinstance(config, DescriptivesConfiguration):
            used = {c for c, _ in config.variables}
        else:  # a design that cannot be described yet (repeated measures, ADR-030)
            mapped = self._experiments(session.root).mapping_for(experiment_id, dataset_version_id)
            used = set(mapped.mapping.outcome_column_ids)
        levels = [c.measurement_level for c in version.columns if c.column_id in used]
        counts: tuple[GroupCount, ...] = ()
        if isinstance(plan.data, DescriptivesInput):
            counts = tuple(
                GroupCount(s.label, len(s.present), s.missing, s.kind is SeriesKind.DIFFERENCE)
                for s in plan.data.series
            )
        design = info.design
        one_factor = len(design.factors) == 1
        return DesignFacts(
            name=design.name,
            design_type=design.design_type,
            outcome=plan.outcome_name,
            levels=len(design.factors[0].levels) if one_factor else 0,
            control=design.factors[0].reference_level if one_factor else None,
            independent_units=design.independent_units,
            unit_kind=design.independent_unit_kind,
            counts=counts,
            declared_outcome=outcome_kind_for(levels),
            nominal=MeasurementLevel.NOMINAL in levels,
            variables=len(used),
            problems=tuple(
                i.message
                for i in plan.issues
                if i.severity is Severity.ERROR and i.code != "nominal_outcome"
            ),
        )

    def _read_variables(self, gathered: _Gathered, columns: list[str]) -> list[list[object]]:
        """The unit identifiers and each variable; a column chosen twice is read once (the
        configuration check refuses it)."""
        wanted = list(dict.fromkeys([gathered.mapping.unit_column_id, *columns]))
        values = dict(zip(wanted, self._read(gathered, wanted), strict=True))
        return [values[c] for c in (gathered.mapping.unit_column_id, *columns)]

    # --------------------------------------------------------------------- run
    def run(
        self,
        session: ProjectSession,
        plan: AnalysisPlan,
        *,
        name: str | None = None,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> AnalysisRun:
        if not plan.ready or plan.configuration is None or plan.data is None:
            errors = [i for i in plan.issues if i.severity is Severity.ERROR]
            raise InvalidAnalysisError(
                "The analysis cannot run: " + "; ".join(i.message for i in errors[:3]),
                errors,
                user_action=errors[0].user_action if errors else None,
            )
        check = self._engine.runtime_check()
        if not check.ok:
            raise AnalysisUnavailableError(
                check.message,
                details={"failure_kind": str(check.failure_kind)},
                user_action="Install R 4.5 or later with the jsonlite package, or set "
                "PYR_STATEPLOT_RSCRIPT to the Rscript executable.",
            )
        store = self._store(session)
        config = plan.configuration
        if isinstance(config, ComparisonConfiguration):
            label = METHOD_LABELS[config.method]
        elif isinstance(config, TwoWayConfiguration):
            label = f"Two-way ANOVA ({SS_LABELS[config.sums_of_squares]})"
        elif isinstance(config, KruskalWallisConfiguration):
            label = "Kruskal–Wallis"
        elif isinstance(config, CorrelationConfiguration):
            label = CORRELATION_LABELS[config.method]
        elif isinstance(config, RegressionConfiguration):
            label = REGRESSION_LABEL
        elif isinstance(config, DescriptivesConfiguration):
            label = DESCRIPTIVES_LABEL
        elif config.dunnett:
            label = (
                "One-way ANOVA with Dunnett"
                + {
                    Alternative.TWO_SIDED: "",
                    Alternative.GREATER: " (one-sided, greater)",
                    Alternative.LESS: " (one-sided, less)",
                }[Alternative(config.alternative)]
            )
        else:
            label = "Welch ANOVA" if config.welch else "One-way ANOVA"
        analysis_name = name or f"{label}: {plan.experiment_name} · {plan.outcome_name}"
        if progress is not None:
            progress("Recording the analysis revision", 0.1)
        analysis_id, revision, execution_id = store.start_run(
            analysis_name, plan.configuration, plan.design_validation_id, self._engine.name
        )
        workdir = Path(tempfile.mkdtemp(prefix="pyr-stateplot-r-"))
        if progress is not None:
            progress("Running R", 0.3)
        try:
            ids: dict[str, Any] = {
                "request_id": execution_id,
                "analysis_id": f"{analysis_id}/{revision}",
                "cancel": cancel,
            }
            if isinstance(config, ComparisonConfiguration):
                assert isinstance(plan.data, AnovaInput | PairedInput)
                outcome = self._engine.run_comparison(config, plan.data, workdir, **ids)
            elif isinstance(config, TwoWayConfiguration):
                assert isinstance(plan.data, TwoWayInput)
                outcome = self._engine.run_two_way_anova(config, plan.data, workdir, **ids)
            elif isinstance(config, KruskalWallisConfiguration):
                assert isinstance(plan.data, AnovaInput)
                outcome = self._engine.run_kruskal_wallis(config, plan.data, workdir, **ids)
            elif isinstance(config, CorrelationConfiguration):
                assert isinstance(plan.data, VariablesInput)
                outcome = self._engine.run_correlation(config, plan.data, workdir, **ids)
            elif isinstance(config, RegressionConfiguration):
                assert isinstance(plan.data, VariablesInput)
                outcome = self._engine.run_linear_regression(config, plan.data, workdir, **ids)
            elif isinstance(config, DescriptivesConfiguration):
                assert isinstance(plan.data, DescriptivesInput)
                outcome = self._engine.run_descriptives(config, plan.data, workdir, **ids)
            else:
                assert isinstance(plan.data, AnovaInput)
                outcome = self._engine.run_one_way_anova(config, plan.data, workdir, **ids)
        except Exception as exc:  # recorded as a failed execution, never as a result
            outcome = EngineOutcome(
                ExecutionStatus.FAILED,
                FailureKind.PROCESS_FAILED,
                str(OutOfMemoryError())
                if isinstance(exc, MemoryError)
                else f"{type(exc).__name__}: {exc}",
                None,
                check.runtime,
                None,
                None,
                {},
            )
        if progress is not None:
            progress("Storing the result", 0.9)
        run = store.finish_run(analysis_id, revision, execution_id, outcome)
        shutil.rmtree(workdir, ignore_errors=True)  # only after the run is recorded
        return run

    def rerun(
        self,
        session: ProjectSession,
        previous: AnalysisRun,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> AnalysisRun:
        """Run the same configuration again as a new revision of the same analysis."""
        config = previous.configuration
        if isinstance(config, ComparisonConfiguration):
            plan = self.plan_comparison(
                session,
                config.experiment_id,
                config.dataset_version_id,
                method=config.method,
                alpha=config.alpha,
                outcome_column_id=config.outcome_column_id,
                missing_outcome_policy=config.missing_outcome_policy,
            )
        elif isinstance(config, TwoWayConfiguration):
            plan = self.plan_two_way_anova(
                session,
                config.experiment_id,
                config.dataset_version_id,
                alpha=config.alpha,
                outcome_column_id=config.outcome_column_id,
                sums_of_squares=config.sums_of_squares,
            )
        elif isinstance(config, KruskalWallisConfiguration):
            plan = self.plan_kruskal_wallis(
                session,
                config.experiment_id,
                config.dataset_version_id,
                alpha=config.alpha,
                outcome_column_id=config.outcome_column_id,
            )
        elif isinstance(config, CorrelationConfiguration):
            plan = self.plan_correlation(
                session,
                config.experiment_id,
                config.dataset_version_id,
                config.x_column_id,
                config.y_column_id,
                method=config.method,
                alpha=config.alpha,
                missing_value_policy=config.missing_value_policy,
            )
        elif isinstance(config, RegressionConfiguration):
            plan = self.plan_linear_regression(
                session,
                config.experiment_id,
                config.dataset_version_id,
                config.response_column_id,
                [column for column, _ in config.predictors],
                alpha=config.alpha,
                missing_value_policy=config.missing_value_policy,
            )
        elif isinstance(config, DescriptivesConfiguration):
            plan = self.plan_descriptives(
                session,
                config.experiment_id,
                config.dataset_version_id,
                alpha=config.alpha,
                outcome_column_id=config.variables[0][0],
                summary=config.summary,
            )
        else:
            plan = self.plan_one_way_anova(
                session,
                config.experiment_id,
                config.dataset_version_id,
                alpha=config.alpha,
                outcome_column_id=config.outcome_column_id,
                variance_model=config.variance_model,
                posthoc=config.posthoc,
                alternative=config.alternative,
            )
        return self.run(session, plan, name=previous.name, progress=progress, cancel=cancel)

    # ----------------------------------------------------------------- queries
    def list_runs(self, session: ProjectSession) -> list[AnalysisRun]:
        return self._store(session).list_runs()

    def get_run(self, session: ProjectSession, analysis_id: str, revision: int) -> AnalysisRun:
        return self._store(session).get_run(analysis_id, revision)

    def manuscript_text(self, session: ProjectSession, run: AnalysisRun) -> ManuscriptText:
        """Draft methods and results text from the stored result (nothing is recalculated)."""
        self._check_open(session)
        config = run.configuration
        design = self._experiments(session.root).get_experiment(config.experiment_id).design
        version = self._datasets(session.root).get_version(config.dataset_version_id)
        names = {c.column_id: c.name for c in version.columns}
        if isinstance(config, CorrelationConfiguration):
            return correlation_manuscript_text(
                run, unit_type=design.unit_type, app_version=__version__
            )
        if isinstance(config, RegressionConfiguration):
            return regression_manuscript_text(
                run, unit_type=design.unit_type, app_version=__version__
            )
        if isinstance(config, DescriptivesConfiguration):
            return descriptives_manuscript_text(
                run, unit_type=design.unit_type, app_version=__version__
            )
        if isinstance(config, KruskalWallisConfiguration):
            return kruskal_manuscript_text(
                run,
                outcome=names.get(config.outcome_column_id, "the outcome"),
                factor=config.factor_name,
                unit_type=design.unit_type,
                app_version=__version__,
            )
        if isinstance(config, TwoWayConfiguration):
            return two_way_manuscript_text(
                run,
                outcome=names.get(config.outcome_column_id, "the outcome"),
                unit_type=design.unit_type,
                app_version=__version__,
            )
        draft = (
            comparison_manuscript_text
            if isinstance(config, ComparisonConfiguration)
            else manuscript_text
        )
        return draft(
            run,
            outcome=names.get(config.outcome_column_id, "the outcome"),
            factor=config.factor_name,
            unit_type=design.unit_type,
            app_version=__version__,
        )

    def recover_interrupted(self, session: ProjectSession) -> list[tuple[str, int]]:
        return self._store(session).mark_interrupted()
