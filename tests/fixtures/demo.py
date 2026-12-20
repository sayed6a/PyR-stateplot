"""Projects made through the application services, for tests and benchmarks of either shell."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

from pyr_stateplot.bootstrap import services
from pyr_stateplot.domain.dataset import ColumnRole, ImportOptions, ImportRequest, SourceFormat
from pyr_stateplot.domain.experiment import DatasetMapping

ROLES = {
    "unit_id": ColumnRole.EXPERIMENTAL_UNIT_ID,
    "group": ColumnRole.GROUP,
    "response": ColumnRole.OUTCOME,
}


def import_csv(session, source: Path, name: str):
    datasets = services.create_dataset_service()
    preview = datasets.preview_import(session, source, ImportOptions(SourceFormat.DELIMITED))
    columns = [
        dataclasses.replace(spec, role=ROLES.get(spec.name, spec.role))
        for spec in preview.suggested_specs()
    ]
    request = ImportRequest(source, preview.options, tuple(columns), name, None, preview.sha256)
    return datasets.import_dataset(session, request)


def create_reference_project(root: Path, source: Path) -> dict[str, Any]:
    """The synthetic reference dataset with its declared, validated design."""
    projects = services.create_project_service()
    projects.create_project(root, "Reference")
    with projects.open_project(root) as session:
        version = import_csv(session, source, "Reference data")
        ids = {c.name: c.column_id for c in version.columns}
        experiments = services.create_experiment_service()
        proposal = experiments.propose_design(
            session,
            version.dataset_version_id,
            ids["unit_id"],
            ids["group"],
            name="Reference experiment",
            reference_level="Control",
        )
        design = dataclasses.replace(proposal.design, independence_confirmed=True)
        mapping = DatasetMapping(
            version.dataset_version_id,
            ids["unit_id"],
            (("group", ids["group"]),),
            (ids["response"],),
        )
        info = experiments.create_experiment(session, design, mapping)
    return {
        "root": str(root),
        "experiment_id": info.experiment_id,
        "dataset_version_id": version.dataset_version_id,
        "columns": ids,
    }


def create_large_project(root: Path, rows: int) -> dict[str, Any]:
    from tests.fixtures.data_files import write_large_csv

    projects = services.create_project_service()
    projects.create_project(root, f"{rows} rows")
    source = write_large_csv(root.parent / f"{rows}.csv", rows)
    with projects.open_project(root) as session:
        version = import_csv(session, source, f"{rows} rows")
    source.unlink()
    return {
        "root": str(root),
        "dataset_version_id": version.dataset_version_id,
        "columns": {c.name: c.column_id for c in version.columns},
    }
