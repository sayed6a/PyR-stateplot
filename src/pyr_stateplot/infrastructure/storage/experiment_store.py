"""Experiment, mapping and validation persistence for one project folder (ADR-008).

Each operation opens its own SQLite connection (as the dataset store does), so
work can run off the GUI thread. Creating an experiment and its first mapping
is one transaction, together with the provenance events.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

from pyr_stateplot import __version__
from pyr_stateplot.domain.errors import (
    DatasetLinkError,
    DuplicateExperimentNameError,
    ExperimentNotFoundError,
)
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignValidation,
    ExperimentDesign,
    ExperimentInfo,
    MappingInfo,
    StoredValidation,
)
from pyr_stateplot.infrastructure.database import dataset_repository as datasets
from pyr_stateplot.infrastructure.database import experiment_repository as repo
from pyr_stateplot.infrastructure.database.connection import connect, stored_records, transaction
from pyr_stateplot.infrastructure.storage.manifest import DATABASE_FILE
from pyr_stateplot.shared.clock import utc_now_iso


def _link_error(exc: sqlite3.IntegrityError) -> DatasetLinkError:
    text = str(exc)
    if "different experiment" in text:
        return DatasetLinkError(
            "The dataset is already linked to a different experiment",
            user_action="Choose a dataset that is not used by another experiment.",
        )
    if "UNIQUE" in text and "design_mappings" in text:
        return DatasetLinkError("This dataset version is already mapped to the experiment")
    return DatasetLinkError(f"The mapping could not be stored: {text}")


class FileSystemExperimentStore:
    def __init__(self, root: Path, *, now: Callable[[], str] = utc_now_iso) -> None:
        self.root = Path(root)
        self.now = now

    def _connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        return connect(self.root / DATABASE_FILE, read_only=read_only)

    def create_experiment(
        self, design: ExperimentDesign, mapping: DatasetMapping | None = None
    ) -> tuple[ExperimentInfo, MappingInfo | None]:
        conn = self._connect()
        try:
            if repo.experiment_name_exists(conn, design.name):
                raise DuplicateExperimentNameError(
                    f"An experiment named {design.name!r} already exists",
                    user_action="Choose a different name.",
                )
            project = datasets.project_id(conn)
            now = self.now()
            try:
                with transaction(conn):
                    info = repo.insert_experiment(conn, project, design, now)
                    datasets.record_event(
                        conn,
                        project,
                        "experiment.created",
                        "experiment",
                        info.experiment_id,
                        {
                            "name": design.name,
                            "configuration": design.configuration(),
                            "unit_count": len(design.units),
                            "app_version": __version__,
                        },
                        now,
                    )
                    mapping_info = None
                    if mapping is not None:
                        mapping_info = self._insert_mapping(
                            conn, project, info.experiment_id, mapping, now
                        )
            except sqlite3.IntegrityError as exc:
                raise _link_error(exc) from exc
            return info, mapping_info
        finally:
            conn.close()

    def _insert_mapping(
        self,
        conn: sqlite3.Connection,
        project: str,
        experiment_id: str,
        mapping: DatasetMapping,
        now: str,
    ) -> MappingInfo:
        info = repo.insert_mapping(conn, experiment_id, mapping, now)
        datasets.record_event(
            conn,
            project,
            "design.mapped",
            "design_mapping",
            info.mapping_id,
            {
                "experiment_id": experiment_id,
                "dataset_version_id": mapping.dataset_version_id,
                "columns": [
                    {"column_id": c, "role": str(r), "factor": f}
                    for c, r, f in mapping.column_roles()
                ],
            },
            now,
        )
        return info

    def add_mapping(self, experiment_id: str, mapping: DatasetMapping) -> MappingInfo:
        conn = self._connect()
        try:
            repo.load_experiment(conn, experiment_id)
            project = datasets.project_id(conn)
            try:
                with transaction(conn):
                    return self._insert_mapping(conn, project, experiment_id, mapping, self.now())
            except sqlite3.IntegrityError as exc:
                raise _link_error(exc) from exc
        finally:
            conn.close()

    def record_validation(
        self, experiment_id: str, mapping: MappingInfo, validation: DesignValidation
    ) -> StoredValidation:
        conn = self._connect()
        try:
            project = datasets.project_id(conn)
            now = self.now()
            with transaction(conn):
                stored = repo.insert_validation(conn, experiment_id, mapping, validation, now)
                datasets.record_event(
                    conn,
                    project,
                    "design.validated",
                    "design_validation",
                    stored.validation_id,
                    {
                        "experiment_id": experiment_id,
                        "dataset_version_id": mapping.mapping.dataset_version_id,
                        "status": str(validation.status),
                        "errors": len(validation.errors),
                        "warnings": len(validation.warnings),
                        "validator_version": validation.validator_version,
                    },
                    now,
                )
            return stored
        finally:
            conn.close()

    # ---------------------------------------------------------------- queries
    def _read(self, function, *args):  # type: ignore[no-untyped-def]
        conn = self._connect(read_only=True)
        try:
            with stored_records("an experiment"):
                return function(conn, *args)
        finally:
            conn.close()

    def get_experiment(self, experiment_id: str) -> ExperimentInfo:
        return self._read(repo.load_experiment, experiment_id)

    def list_experiments(self) -> list[ExperimentInfo]:
        def load_all(conn: sqlite3.Connection) -> list[ExperimentInfo]:
            return [repo.load_experiment(conn, i) for i in repo.experiment_ids(conn)]

        return self._read(load_all)

    def mappings(self, experiment_id: str) -> list[MappingInfo]:
        return self._read(repo.load_mappings, experiment_id)

    def mapping_for(self, experiment_id: str, dataset_version_id: str) -> MappingInfo:
        for info in self.mappings(experiment_id):
            if info.mapping.dataset_version_id == dataset_version_id:
                return info
        raise ExperimentNotFoundError(
            "The experiment has no mapping for this dataset version",
            code="mapping_not_found",
            user_action="Map the dataset to the experiment first.",
        )

    def column_versions(self, column_ids: list[str]) -> dict[str, str]:
        return self._read(repo.column_versions, column_ids)

    def latest_validation(
        self, experiment_id: str, dataset_version_id: str
    ) -> StoredValidation | None:
        return self._read(repo.latest_validation, experiment_id, dataset_version_id)
