"""Composition root: wires application services to concrete infrastructure."""

from __future__ import annotations

import sys
from pathlib import Path

from pyr_stateplot.application.analysis_service import AnalysisService
from pyr_stateplot.application.archive_service import ArchiveService
from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.experiment_service import ExperimentService
from pyr_stateplot.application.figure_service import FigureService
from pyr_stateplot.application.graph_service import GraphService
from pyr_stateplot.application.project_service import ProjectService
from pyr_stateplot.application.report_service import ReportService
from pyr_stateplot.bootstrap.app_config import AppConfig, load_config
from pyr_stateplot.bootstrap.dependency_check import find_rscript
from pyr_stateplot.infrastructure.rendering.matplotlib_renderer import MatplotlibRenderer
from pyr_stateplot.infrastructure.rendering.report_renderer import MatplotlibReportRenderer
from pyr_stateplot.infrastructure.statistics.r_engine import REngine
from pyr_stateplot.infrastructure.storage.analysis_store import FileSystemAnalysisStore
from pyr_stateplot.infrastructure.storage.archive_store import FileSystemArchiveStore
from pyr_stateplot.infrastructure.storage.dataset_store import FileSystemDatasetStore
from pyr_stateplot.infrastructure.storage.experiment_store import FileSystemExperimentStore
from pyr_stateplot.infrastructure.storage.graphics_store import FileSystemGraphicsStore
from pyr_stateplot.infrastructure.storage.project_store import FileSystemProjectStore
from pyr_stateplot.infrastructure.storage.report_store import FileSystemReportStore


def create_project_service() -> ProjectService:
    return ProjectService(FileSystemProjectStore())


def create_dataset_service() -> DatasetService:
    return DatasetService(FileSystemDatasetStore)


def create_experiment_service() -> ExperimentService:
    return ExperimentService(FileSystemExperimentStore, FileSystemDatasetStore)


def environment_file(name: str, *, frozen: bool | None = None, bundle: Path | None = None) -> Path:
    """Where a lock file is: in the packaged app's ``environment`` folder, else the checkout.

    The packaging spec copies ``renv.lock`` and ``uv.lock`` into ``environment/``; a
    development checkout keeps them at their usual places. The file may be missing
    (for example in a plain wheel install); callers check.
    """
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if frozen:
        base = Path(getattr(sys, "_MEIPASS", "")) if bundle is None else bundle
        return base / "environment" / name
    repository = Path(__file__).resolve().parents[3]
    return repository / ("r-runtime/renv.lock" if name == "renv.lock" else name)


def document_file(name: str, *, frozen: bool | None = None, bundle: Path | None = None) -> Path:
    """A document that comes with the program: beside the packaged app's files, or in the
    checkout. ``licences`` exists only in a packaged app."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if frozen:
        return (Path(getattr(sys, "_MEIPASS", "")) if bundle is None else bundle) / name
    return Path(__file__).resolve().parents[3] / name


R_LOCKFILE = environment_file("renv.lock")
UV_LOCKFILE = environment_file("uv.lock")


def create_archive_service() -> ArchiveService:
    return ArchiveService(FileSystemArchiveStore(environment_files=(R_LOCKFILE, UV_LOCKFILE)))


def create_analysis_service(config: AppConfig | None = None) -> AnalysisService:
    """R is looked up again at each refreshed check (see ``locate_rscript``).

    Order: PYR_STATEPLOT_RSCRIPT, the path saved in Settings, PATH, then the standard
    install locations. The path used is recorded with every run (ADR-009 amendment).
    """
    lockfile = R_LOCKFILE if R_LOCKFILE.is_file() else None
    resolved = config or load_config()
    engine = REngine(lambda: find_rscript(resolved), lockfile=lockfile)
    return AnalysisService(
        FileSystemAnalysisStore, FileSystemExperimentStore, FileSystemDatasetStore, engine
    )


def create_graph_service() -> GraphService:
    return GraphService(
        FileSystemGraphicsStore,
        FileSystemAnalysisStore,
        FileSystemExperimentStore,
        FileSystemDatasetStore,
        MatplotlibRenderer(),
    )


def create_figure_service(graphs: GraphService) -> FigureService:
    return FigureService(graphs)


def create_report_service(
    graphs: GraphService,
    figures: FigureService,
    analyses: AnalysisService,
    datasets: DatasetService,
) -> ReportService:
    return ReportService(
        FileSystemReportStore, graphs, figures, analyses, datasets, MatplotlibReportRenderer()
    )
