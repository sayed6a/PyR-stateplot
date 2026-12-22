"""Experimental-design use cases: propose, create, map, validate, inspect (ADR-008, ADR-019).

A design is stored only when its own structure is valid (unique unit IDs, one
level per unit, confirmed independence). A dataset mapping is stored only when
every design variable points at a column of that dataset version. Data
problems (unknown levels, conflicting rows, missing outcomes ...) do not block
storage: they are recorded as a validation result, which later steps consult.
"""

from __future__ import annotations

from pyr_stateplot.application.ports import (
    DatasetStore,
    DatasetStoreFactory,
    ExperimentStore,
    ExperimentStoreFactory,
)
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.design_assistant import TableProfile, profile_table
from pyr_stateplot.domain.design_data import validate
from pyr_stateplot.domain.design_proposals import (
    propose_design,
    propose_measured_variables_design,
    propose_paired_design,
    propose_repeated_measures_design,
    propose_two_factor_design,
)
from pyr_stateplot.domain.errors import InvalidDesignError, ProjectError
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignIssue,
    DesignProposal,
    ExperimentDesign,
    ExperimentInfo,
    MappedData,
    MappingInfo,
    StoredValidation,
    validate_design,
    validate_mapping,
)
from pyr_stateplot.domain.project import Severity


def _raise_if_errors(issues: list[DesignIssue], what: str) -> None:
    errors = [i for i in issues if i.severity is Severity.ERROR]
    if errors:
        raise InvalidDesignError(
            f"The {what} has {len(errors)} problem(s): " + "; ".join(e.message for e in errors[:3]),
            issues,
            user_action=errors[0].user_action or "Correct the listed problems.",
        )


class ExperimentService:
    def __init__(self, experiments: ExperimentStoreFactory, datasets: DatasetStoreFactory) -> None:
        self._experiments = experiments
        self._datasets = datasets

    def _stores(self, session: ProjectSession) -> tuple[ExperimentStore, DatasetStore]:
        if session.closed:
            raise ProjectError(
                "The project is closed", code="project_closed", user_action="Open the project."
            )
        return self._experiments(session.root), self._datasets(session.root)

    @staticmethod
    def _read(
        datasets: DatasetStore, version: DatasetVersionInfo, column_ids: list[str]
    ) -> dict[str, list[object]]:
        names = {c.column_id: c.name for c in version.columns}
        reader = datasets.open_reader(version.dataset_version_id)
        try:
            values = reader.column_values([names[c] for c in column_ids])
        finally:
            reader.close()
        return {c: values[names[c]] for c in column_ids}

    # ---------------------------------------------------------------- proposal
    def propose_design(
        self,
        session: ProjectSession,
        dataset_version_id: str,
        unit_column_id: str,
        factor_column_id: str,
        *,
        name: str,
        expected_levels: list[str] | None = None,
        reference_level: str | None = None,
        unit_type: str = "experimental unit",
        replicate_role: str = "independent experimental unit",
    ) -> DesignProposal:
        _, datasets = self._stores(session)
        version = datasets.get_version(dataset_version_id)
        factor = next(c for c in version.columns if c.column_id == factor_column_id)
        values = self._read(datasets, version, [unit_column_id, factor_column_id])
        return propose_design(
            name,
            values[unit_column_id],
            factor.name,
            values[factor_column_id],
            expected_levels=expected_levels,
            reference_level=reference_level,
            unit_type=unit_type,
            replicate_role=replicate_role,
        )

    def _column_name(self, version: DatasetVersionInfo, column_id: str) -> str:
        return next(c.name for c in version.columns if c.column_id == column_id)

    def propose_paired_design(
        self,
        session: ProjectSession,
        dataset_version_id: str,
        unit_column_id: str,
        factor_column_id: str,
        *,
        name: str,
        pair_column_id: str | None = None,
        expected_levels: list[str] | None = None,
        reference_level: str | None = None,
        unit_type: str = "experimental unit",
        replicate_role: str = "independent experimental unit",
    ) -> DesignProposal:
        """Same-unit pairs without a pair column; matched pairs with one."""
        _, datasets = self._stores(session)
        version = datasets.get_version(dataset_version_id)
        ids = [unit_column_id, factor_column_id] + ([pair_column_id] if pair_column_id else [])
        values = self._read(datasets, version, ids)
        return propose_paired_design(
            name,
            values[unit_column_id],
            self._column_name(version, factor_column_id),
            values[factor_column_id],
            pair_values=values[pair_column_id] if pair_column_id else None,
            expected_levels=expected_levels,
            reference_level=reference_level,
            unit_type=unit_type,
            replicate_role=replicate_role,
        )

    def propose_two_factor_design(
        self,
        session: ProjectSession,
        dataset_version_id: str,
        unit_column_id: str,
        factor_column_ids: tuple[str, str],
        *,
        name: str,
        expected_levels: tuple[list[str] | None, list[str] | None] = (None, None),
        reference_levels: tuple[str | None, str | None] = (None, None),
        unit_type: str = "experimental unit",
        replicate_role: str = "independent experimental unit",
    ) -> DesignProposal:
        _, datasets = self._stores(session)
        version = datasets.get_version(dataset_version_id)
        values = self._read(datasets, version, [unit_column_id, *factor_column_ids])
        return propose_two_factor_design(
            name,
            values[unit_column_id],
            [(self._column_name(version, c), values[c]) for c in factor_column_ids],
            expected_levels=expected_levels,
            reference_levels=reference_levels,
            unit_type=unit_type,
            replicate_role=replicate_role,
        )

    def propose_measured_variables_design(
        self,
        session: ProjectSession,
        dataset_version_id: str,
        unit_column_id: str,
        *,
        name: str,
        unit_type: str = "experimental unit",
        replicate_role: str = "independent experimental unit",
    ) -> DesignProposal:
        """Units measured once on several numeric variables, no factors (ADR-023)."""
        _, datasets = self._stores(session)
        version = datasets.get_version(dataset_version_id)
        values = self._read(datasets, version, [unit_column_id])
        return propose_measured_variables_design(
            name, values[unit_column_id], unit_type=unit_type, replicate_role=replicate_role
        )

    def propose_repeated_measures_design(
        self,
        session: ProjectSession,
        dataset_version_id: str,
        unit_column_id: str,
        time_column_id: str,
        *,
        name: str,
        treatment_column_id: str | None = None,
        expected_levels: list[str] | None = None,
        reference_level: str | None = None,
        unit_type: str = "experimental unit",
        replicate_role: str = "independent experimental unit",
    ) -> DesignProposal:
        """Units measured at several times or conditions, with or without a treatment."""
        _, datasets = self._stores(session)
        version = datasets.get_version(dataset_version_id)
        ids = [unit_column_id, time_column_id]
        ids += [treatment_column_id] if treatment_column_id else []
        values = self._read(datasets, version, ids)
        treatment = None
        if treatment_column_id:
            treatment = (
                self._column_name(version, treatment_column_id),
                values[treatment_column_id],
            )
        return propose_repeated_measures_design(
            name,
            values[unit_column_id],
            self._column_name(version, time_column_id),
            values[time_column_id],
            treatment=treatment,
            expected_levels=expected_levels,
            reference_level=reference_level,
            unit_type=unit_type,
            replicate_role=replicate_role,
        )

    def profile_for_assistant(
        self, session: ProjectSession, dataset_version_id: str, unit_column_id: str
    ) -> TableProfile:
        """Rows per unit, and how every other column behaves within units (read only)."""
        _, datasets = self._stores(session)
        version = datasets.get_version(dataset_version_id)
        others = [c.column_id for c in version.columns if c.column_id != unit_column_id]
        values = self._read(datasets, version, [unit_column_id, *others])
        return profile_table(
            values[unit_column_id],
            [(c, self._column_name(version, c), values[c]) for c in others],
        )

    # ---------------------------------------------------------------- creation
    def create_experiment(
        self,
        session: ProjectSession,
        design: ExperimentDesign,
        mapping: DatasetMapping | None = None,
    ) -> ExperimentInfo:
        """Store a structurally valid design (and optionally its mapping), then validate."""
        experiments, datasets = self._stores(session)
        _raise_if_errors(validate_design(design), "design")
        if mapping is not None:
            _raise_if_errors(
                self._mapping_issues(experiments, datasets, design, mapping), "mapping"
            )
        info, mapping_info = experiments.create_experiment(design, mapping)
        if mapping_info is not None:
            self._validate(experiments, datasets, info, mapping_info)
        return info

    def map_dataset(
        self, session: ProjectSession, experiment_id: str, mapping: DatasetMapping
    ) -> MappingInfo:
        experiments, datasets = self._stores(session)
        info = experiments.get_experiment(experiment_id)
        _raise_if_errors(
            self._mapping_issues(experiments, datasets, info.design, mapping), "mapping"
        )
        return experiments.add_mapping(experiment_id, mapping)

    @staticmethod
    def _mapping_issues(
        experiments: ExperimentStore,
        datasets: DatasetStore,
        design: ExperimentDesign,
        mapping: DatasetMapping,
    ) -> list[DesignIssue]:
        version = datasets.get_version(mapping.dataset_version_id)
        owners = experiments.column_versions([c for c, _, _ in mapping.column_roles()])
        return validate_mapping(design, mapping, version.columns, owners)

    # -------------------------------------------------------------- validation
    def validate(
        self, session: ProjectSession, experiment_id: str, dataset_version_id: str
    ) -> StoredValidation:
        experiments, datasets = self._stores(session)
        info = experiments.get_experiment(experiment_id)
        mapping = experiments.mapping_for(experiment_id, dataset_version_id)
        return self._validate(experiments, datasets, info, mapping)

    def _validate(
        self,
        experiments: ExperimentStore,
        datasets: DatasetStore,
        info: ExperimentInfo,
        mapping_info: MappingInfo,
    ) -> StoredValidation:
        mapping = mapping_info.mapping
        version = datasets.get_version(mapping.dataset_version_id)
        owners = experiments.column_versions([c for c, _, _ in mapping.column_roles()])
        mapping_issues = validate_mapping(info.design, mapping, version.columns, owners)
        data = None
        if not any(i.severity is Severity.ERROR for i in mapping_issues):
            names = {c.column_id: c.name for c in version.columns}
            ids = [c for c, _, _ in mapping.column_roles()]
            values = self._read(datasets, version, ids)
            data = MappedData(
                unit_values=values[mapping.unit_column_id],
                factor_values={f: values[c] for f, c in mapping.factor_columns},
                outcome_values={names[c]: values[c] for c in mapping.outcome_column_ids},
                pair_values=(values[mapping.pair_column_id] if mapping.pair_column_id else None),
            )
        result = validate(info.design, mapping_issues, data)
        return experiments.record_validation(info.experiment_id, mapping_info, result)

    # ----------------------------------------------------------------- queries
    def list_experiments(self, session: ProjectSession) -> list[ExperimentInfo]:
        return self._stores(session)[0].list_experiments()

    def get_experiment(self, session: ProjectSession, experiment_id: str) -> ExperimentInfo:
        return self._stores(session)[0].get_experiment(experiment_id)

    def mappings(self, session: ProjectSession, experiment_id: str) -> list[MappingInfo]:
        return self._stores(session)[0].mappings(experiment_id)

    def latest_validation(
        self, session: ProjectSession, experiment_id: str, dataset_version_id: str
    ) -> StoredValidation | None:
        return self._stores(session)[0].latest_validation(experiment_id, dataset_version_id)
