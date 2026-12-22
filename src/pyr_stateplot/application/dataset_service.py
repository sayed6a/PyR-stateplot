"""Dataset use cases: preview, import, list, open for viewing, revise column metadata,
edit and transform as new versions, reproduce versions, follow lineage, recover
interrupted imports.

Every call needs an open :class:`ProjectSession`. Requests are validated with
the domain rules before any file is touched. The service exposes only domain
value objects and the :class:`DatasetTableReader` port, so pandas or Polars
adapters can be added later without changing callers.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path

from pyr_stateplot.application.ports import (
    CancelCheck,
    DatasetStore,
    DatasetStoreFactory,
    DatasetTableReader,
    ProgressCallback,
)
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.data_tables import DataTableDraft
from pyr_stateplot.domain.dataset import (
    DEFAULT_PREVIEW_ROWS,
    DatasetVersionInfo,
    ImportOptions,
    ImportPreview,
    ImportRequest,
    InterruptedImport,
    validate_column_specs,
    validate_dataset_name,
)
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.operations import Operation, RowCondition
from pyr_stateplot.domain.quality import QualityReport
from pyr_stateplot.domain.transformation import (
    MetadataRevision,
    Reproduction,
    TransformationRecord,
)


class DatasetService:
    def __init__(self, store_factory: DatasetStoreFactory) -> None:
        self._factory = store_factory

    def _store(self, session: ProjectSession) -> DatasetStore:
        if session.closed:
            raise ProjectError(
                "The project is closed", code="project_closed", user_action="Open the project."
            )
        return self._factory(session.root)

    def preview_import(
        self,
        session: ProjectSession,
        source: Path,
        options: ImportOptions,
        max_rows: int = DEFAULT_PREVIEW_ROWS,
    ) -> ImportPreview:
        return self._store(session).preview(Path(source), options.validated(), max_rows)

    def import_dataset(
        self,
        session: ProjectSession,
        request: ImportRequest,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> DatasetVersionInfo:
        request.options.validated()
        validate_dataset_name(request.dataset_name)
        validate_column_specs(tuple(request.columns), len(request.columns))
        return self._store(session).import_dataset(request, progress=progress, cancel=cancel)

    def create_data_table(
        self,
        session: ProjectSession,
        draft: DataTableDraft,
        dataset_name: str,
        description: str | None = None,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> DatasetVersionInfo:
        """Store a typed table as a new dataset (ADR-029).

        The cells are written once as a CSV file, which the ordinary import preserves
        with its checksum and reads back; the checksum is compared, so what is stored
        is exactly what was typed. The table's layout is recorded with the version.
        """
        name = validate_dataset_name(dataset_name)
        table = draft.validated()
        data = table.to_csv_bytes()
        stem = re.sub(r"[^\w .-]", "_", name).strip(" .")[:100] or "table"
        with tempfile.TemporaryDirectory(prefix="pyr-stateplot-table-") as folder:
            source = Path(folder) / f"{stem}.csv"
            source.write_bytes(data)
            request = ImportRequest(
                source_path=source,
                options=table.import_options(),
                columns=table.column_specs(),
                dataset_name=name,
                description=description,
                expected_sha256=hashlib.sha256(data).hexdigest(),
                typed_table=table.layout(),
            )
            return self.import_dataset(session, request, progress=progress, cancel=cancel)

    def list_datasets(self, session: ProjectSession) -> list[DatasetVersionInfo]:
        return self._store(session).list_datasets()

    def get_version(self, session: ProjectSession, dataset_version_id: str) -> DatasetVersionInfo:
        return self._store(session).get_version(dataset_version_id)

    def open_table(self, session: ProjectSession, dataset_version_id: str) -> DatasetTableReader:
        return self._store(session).open_reader(dataset_version_id)

    def revise_metadata(
        self, session: ProjectSession, revision: MetadataRevision
    ) -> DatasetVersionInfo:
        """New column metadata as a new version; the data file is shared, not copied."""
        return self._store(session).revise_metadata(revision)

    def list_versions(self, session: ProjectSession, dataset_id: str) -> list[DatasetVersionInfo]:
        return self._store(session).list_versions(dataset_id)

    def transformation_for(
        self, session: ProjectSession, dataset_version_id: str
    ) -> TransformationRecord:
        """How a version was made: its inputs, parameters, application version and time."""
        return self._store(session).transformation_for(dataset_version_id)

    def transform(self, session: ProjectSession, operation: Operation) -> DatasetVersionInfo:
        """Store an edit or transformation as a new version; the input never changes."""
        return self._store(session).transform(operation)

    def reproduce(self, session: ProjectSession, dataset_version_id: str) -> Reproduction:
        """Run a version's record again and say whether it gives the stored version."""
        return self._store(session).reproduce(dataset_version_id)

    def check_quality(self, session: ProjectSession, dataset_version_id: str) -> QualityReport:
        """Data-quality findings with the rows they concern; nothing is changed."""
        return self._store(session).check_quality(dataset_version_id)

    # Views: they never change data.
    def sort_order(
        self, session: ProjectSession, dataset_version_id: str, column_id: str, descending: bool
    ) -> list[int]:
        """Row positions sorted by one column (missing last; levels in their order)."""
        return self._store(session).sort_order(dataset_version_id, column_id, descending)

    def filtered_rows(
        self, session: ProjectSession, dataset_version_id: str, conditions: tuple[RowCondition, ...]
    ) -> list[int]:
        """Rows meeting every condition: the rows a saved filter that keeps them would keep."""
        return self._store(session).filtered_rows(dataset_version_id, conditions)

    def find_cells(
        self, session: ProjectSession, dataset_version_id: str, text: str
    ) -> list[tuple[int, int]]:
        """(row, column position) of cells whose shown text contains ``text``."""
        return self._store(session).find_cells(dataset_version_id, text)

    def interrupted_imports(self, session: ProjectSession) -> list[InterruptedImport]:
        return self._store(session).interrupted_imports()

    def discard_interrupted_imports(self, session: ProjectSession) -> list[InterruptedImport]:
        return self._store(session).discard_interrupted_imports()
