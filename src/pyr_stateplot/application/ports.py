"""Interfaces the application layer needs from infrastructure (implemented in storage)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from pyr_stateplot.domain.analysis import (
    AnalysisConfiguration,
    AnalysisRun,
    AnovaInput,
    EngineOutcome,
    RuntimeCheck,
)
from pyr_stateplot.domain.analysis_records import AnyConfiguration
from pyr_stateplot.domain.archive import ArchiveExport, ArchiveManifest, ArchiveOptions
from pyr_stateplot.domain.comparisons import ComparisonConfiguration, PairedInput
from pyr_stateplot.domain.correlation import CorrelationConfiguration
from pyr_stateplot.domain.dataset import (
    DatasetVersionInfo,
    DataType,
    ImportOptions,
    ImportPreview,
    ImportRequest,
    InterruptedImport,
)
from pyr_stateplot.domain.descriptives import DescriptivesConfiguration, DescriptivesInput
from pyr_stateplot.domain.experiment import (
    DatasetMapping,
    DesignValidation,
    ExperimentDesign,
    ExperimentInfo,
    MappingInfo,
    StoredValidation,
)
from pyr_stateplot.domain.figure import FigureInfo, FigureObject, PageSpec
from pyr_stateplot.domain.graph import GraphDrawing, GraphInfo, GraphSpec
from pyr_stateplot.domain.graphics import ExportFormat, ExportRecord, ImageAsset, RendererInfo
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration
from pyr_stateplot.domain.linear_regression import RegressionConfiguration
from pyr_stateplot.domain.measured_variables import VariablesInput
from pyr_stateplot.domain.operations import Operation, RowCondition
from pyr_stateplot.domain.project import (
    FileProblem,
    IntegrityReport,
    ProjectIdentity,
    RestoreResult,
)
from pyr_stateplot.domain.quality import QualityReport
from pyr_stateplot.domain.report import ReportExport, ReportInfo, ReportSpec
from pyr_stateplot.domain.transformation import (
    MetadataRevision,
    Reproduction,
    TransformationRecord,
)
from pyr_stateplot.domain.two_way import TwoWayConfiguration, TwoWayInput


class OpenProjectHandle(Protocol):
    @property
    def identity(self) -> ProjectIdentity: ...

    def save(self) -> ProjectIdentity: ...

    def close(self) -> None: ...


class ProjectLockHandle(Protocol):
    """A held cross-process project lock (ADR-016)."""

    def release(self) -> None: ...


class ProjectStore(Protocol):
    @property
    def latest_schema_version(self) -> int: ...

    def lock(self, root: Path) -> ProjectLockHandle: ...

    def create(self, root: Path, name: str, description: str | None = None) -> ProjectIdentity: ...

    def inspect(self, root: Path) -> IntegrityReport: ...

    def open(self, root: Path, lock: ProjectLockHandle) -> OpenProjectHandle: ...

    def migrate(self, root: Path) -> list[int]: ...

    def rebuild_manifest(self, root: Path, project_id: str | None = None) -> None: ...

    def recover_database(self, root: Path) -> Path: ...

    def file_problems(self, root: Path) -> list[FileProblem]: ...

    def restore_files(
        self, root: Path, source: Path, cancel: Callable[[], bool] | None = None
    ) -> RestoreResult: ...


ProgressCallback = Callable[[str, float | None], None]
CancelCheck = Callable[[], bool]


class ArchiveStore(Protocol):
    """Portable copies of a project (ZIP)."""

    def export(
        self,
        root: Path,
        destination: Path,
        options: ArchiveOptions,
        *,
        overwrite: bool = False,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> ArchiveExport: ...

    def inspect(self, archive: Path) -> ArchiveManifest: ...

    def import_archive(
        self,
        archive: Path,
        destination: Path,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> ProjectIdentity: ...


class DatasetTableReader(Protocol):
    """Row-window access to one stored dataset version (plain Python values; None = missing)."""

    @property
    def row_count(self) -> int: ...

    @property
    def column_names(self) -> tuple[str, ...]: ...

    @property
    def data_types(self) -> tuple[DataType, ...]: ...

    def read_rows(self, start: int, count: int) -> list[tuple[object, ...]]: ...

    def column_values(self, names: list[str]) -> dict[str, list[object]]: ...

    def close(self) -> None: ...


class DatasetStore(Protocol):
    """Dataset import and access for one project folder."""

    def preview(self, source: Path, options: ImportOptions, max_rows: int) -> ImportPreview: ...

    def import_dataset(
        self,
        request: ImportRequest,
        *,
        progress: ProgressCallback | None = None,
        cancel: CancelCheck | None = None,
    ) -> DatasetVersionInfo: ...

    def list_datasets(self) -> list[DatasetVersionInfo]: ...

    def get_version(self, dataset_version_id: str) -> DatasetVersionInfo: ...

    def open_reader(self, dataset_version_id: str) -> DatasetTableReader: ...

    def revise_metadata(self, revision: MetadataRevision) -> DatasetVersionInfo: ...

    def list_versions(self, dataset_id: str) -> list[DatasetVersionInfo]: ...

    def transformation_for(self, dataset_version_id: str) -> TransformationRecord: ...

    def transform(self, operation: Operation) -> DatasetVersionInfo: ...

    def reproduce(self, dataset_version_id: str) -> Reproduction: ...

    def check_quality(self, dataset_version_id: str) -> QualityReport: ...

    def sort_order(
        self, dataset_version_id: str, column_id: str, descending: bool
    ) -> list[int]: ...

    def filtered_rows(
        self, dataset_version_id: str, conditions: tuple[RowCondition, ...]
    ) -> list[int]: ...

    def find_cells(self, dataset_version_id: str, text: str) -> list[tuple[int, int]]: ...

    def interrupted_imports(self) -> list[InterruptedImport]: ...

    def discard_interrupted_imports(self) -> list[InterruptedImport]: ...


DatasetStoreFactory = Callable[[Path], DatasetStore]


class ExperimentStore(Protocol):
    """Experiments, dataset mappings and stored validations for one project folder."""

    def create_experiment(
        self, design: ExperimentDesign, mapping: DatasetMapping | None = None
    ) -> tuple[ExperimentInfo, MappingInfo | None]: ...

    def add_mapping(self, experiment_id: str, mapping: DatasetMapping) -> MappingInfo: ...

    def record_validation(
        self, experiment_id: str, mapping: MappingInfo, validation: DesignValidation
    ) -> StoredValidation: ...

    def get_experiment(self, experiment_id: str) -> ExperimentInfo: ...

    def list_experiments(self) -> list[ExperimentInfo]: ...

    def mappings(self, experiment_id: str) -> list[MappingInfo]: ...

    def mapping_for(self, experiment_id: str, dataset_version_id: str) -> MappingInfo: ...

    def column_versions(self, column_ids: list[str]) -> dict[str, str]: ...

    def latest_validation(
        self, experiment_id: str, dataset_version_id: str
    ) -> StoredValidation | None: ...


ExperimentStoreFactory = Callable[[Path], ExperimentStore]


class StatisticsEngine(Protocol):
    """An isolated statistics runtime (R in the prototype)."""

    name: str

    def runtime_check(self, *, refresh: bool = False) -> RuntimeCheck: ...

    def run_one_way_anova(
        self,
        config: AnalysisConfiguration,
        data: AnovaInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...

    def run_comparison(
        self,
        config: ComparisonConfiguration,
        data: AnovaInput | PairedInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...

    def run_two_way_anova(
        self,
        config: TwoWayConfiguration,
        data: TwoWayInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...

    def run_kruskal_wallis(
        self,
        config: KruskalWallisConfiguration,
        data: AnovaInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...

    def run_correlation(
        self,
        config: CorrelationConfiguration,
        data: VariablesInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...

    def run_linear_regression(
        self,
        config: RegressionConfiguration,
        data: VariablesInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...

    def run_descriptives(
        self,
        config: DescriptivesConfiguration,
        data: DescriptivesInput,
        workdir: Path,
        *,
        request_id: str,
        analysis_id: str,
        cancel: CancelCheck | None = None,
    ) -> EngineOutcome: ...


class AnalysisStore(Protocol):
    def start_run(
        self,
        name: str,
        config: AnyConfiguration,
        design_validation_id: str | None,
        engine: str,
    ) -> tuple[str, int, str]: ...

    def finish_run(
        self, analysis_id: str, revision: int, execution_id: str, outcome: EngineOutcome
    ) -> AnalysisRun: ...

    def mark_interrupted(self) -> list[tuple[str, int]]: ...

    def get_run(self, analysis_id: str, revision: int) -> AnalysisRun: ...

    def list_runs(self) -> list[AnalysisRun]: ...


AnalysisStoreFactory = Callable[[Path], AnalysisStore]


@dataclass(frozen=True)
class RenderItem:
    """One thing to draw on a page: exactly one of a graph, an image, text or a shape.

    Millimetres from the page's top-left corner.
    """

    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    z_index: int = 0
    drawing: GraphDrawing | None = None
    image: Path | None = None
    text: str | None = None
    font_size_pt: float = 8.0
    bold: bool = False
    shape: FigureObject | None = None  # its look; its place is given above


class GraphicsRenderer(Protocol):
    """Draws pages of already computed content. It never calculates statistics."""

    def info(self) -> RendererInfo: ...

    def image_size(self, path: Path) -> tuple[int, int]: ...

    def png(
        self,
        items: Sequence[RenderItem],
        width_mm: float,
        height_mm: float,
        *,
        dpi: int,
        transparent: bool = False,
    ) -> bytes: ...

    def export(
        self,
        items: Sequence[RenderItem],
        width_mm: float,
        height_mm: float,
        path: Path,
        format: ExportFormat,
        *,
        dpi: int,
        title: str,
    ) -> None: ...

    def check_export(
        self, path: Path, format: ExportFormat, width_mm: float, height_mm: float, dpi: int
    ) -> list[str]: ...


class GraphicsStore(Protocol):
    """Graphs, figures, images and export records of one project folder."""

    def save_graph(
        self, name: str, spec: GraphSpec, renderer: dict[str, Any], graph_id: str | None = None
    ) -> GraphInfo: ...

    def get_graph(self, graph_id: str) -> GraphInfo: ...

    def list_graphs(self) -> list[GraphInfo]: ...

    def save_figure(
        self,
        name: str,
        page: PageSpec,
        objects: tuple[FigureObject, ...],
        figure_id: str | None = None,
    ) -> FigureInfo: ...

    def get_figure(self, figure_id: str) -> FigureInfo: ...

    def list_figures(self) -> list[FigureInfo]: ...

    def import_image(self, source: Path, size_px: tuple[int, int]) -> ImageAsset: ...

    def get_image(self, asset_id: str) -> ImageAsset: ...

    def image_path(self, asset_id: str) -> Path: ...

    def export_base(self, kind: str, name: str) -> Path: ...

    def record_export(self, record: ExportRecord) -> None: ...

    def list_exports(self) -> list[ExportRecord]: ...

    def relative(self, path: Path) -> str: ...

    def absolute(self, relative: str) -> Path: ...

    def file_facts(self, path: Path) -> tuple[str, int]: ...

    def timestamp(self) -> str: ...


GraphicsStoreFactory = Callable[[Path], GraphicsStore]


# ----------------------------------------------------------------------- reports
class TextStyle(StrEnum):
    TITLE = "title"
    AUTHORS = "authors"
    HEADING = "heading"
    SUBHEADING = "subheading"
    BODY = "body"
    LIST = "list"  # one bullet for each line
    NOTE = "note"  # where a block comes from and that it is a draft
    CAPTION = "caption"


@dataclass(frozen=True)
class TextPart:
    text: str
    style: TextStyle = TextStyle.BODY
    keep_with_next: bool = False


@dataclass(frozen=True)
class TablePart:
    title: str
    headers: tuple[str, ...]  # empty: rows of a label and a value, without a header line
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class PicturePart:
    """A graph or a whole figure, printed at its own size."""

    name: str
    items: tuple[RenderItem, ...]
    width_mm: float
    height_mm: float
    caption: str


ReportPart = TextPart | TablePart | PicturePart


@dataclass(frozen=True)
class PlacedText:
    """One line of text; millimetres from the page's top-left corner to its baseline."""

    x_mm: float
    y_mm: float
    text: str
    size_pt: float
    bold: bool = False
    grey: bool = False


@dataclass(frozen=True)
class PlacedRule:
    x_mm: float
    y_mm: float
    width_mm: float
    line_width_pt: float


@dataclass(frozen=True)
class ReportPage:
    texts: tuple[PlacedText, ...]
    rules: tuple[PlacedRule, ...]
    items: tuple[RenderItem, ...]


class ReportRenderer(Protocol):
    """Lays out and draws report pages. It never calculates statistics."""

    def info(self) -> RendererInfo: ...

    def unprintable(self, text: str) -> str:
        """The characters of ``text`` that the report font does not have."""
        ...

    def lay_out(
        self, parts: Sequence[ReportPart], width_mm: float, height_mm: float, footer: str
    ) -> tuple[ReportPage, ...]: ...

    def page_png(self, page: ReportPage, width_mm: float, height_mm: float, dpi: int) -> bytes: ...

    def write_pdf(
        self,
        pages: Sequence[ReportPage],
        width_mm: float,
        height_mm: float,
        path: Path,
        *,
        title: str,
        authors: str,
        cancel: CancelCheck | None = None,
    ) -> None: ...

    def check_pdf(
        self, path: Path, page_count: int, width_mm: float, height_mm: float
    ) -> list[str]: ...


class ReportStore(Protocol):
    """Reports and their export records of one project folder."""

    def save_report(self, name: str, spec: ReportSpec, report_id: str | None) -> ReportInfo: ...

    def get_report(self, report_id: str) -> ReportInfo: ...

    def list_reports(self) -> list[ReportInfo]: ...

    def export_path(self, name: str) -> Path: ...

    def record_export(self, record: ReportExport) -> None: ...

    def list_exports(self) -> list[ReportExport]: ...

    def relative(self, path: Path) -> str: ...

    def file_facts(self, path: Path) -> tuple[str, int]: ...

    def timestamp(self) -> str: ...


ReportStoreFactory = Callable[[Path], ReportStore]
