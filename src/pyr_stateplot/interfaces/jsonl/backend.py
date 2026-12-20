"""The operations a shell may ask for, on one open project."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pyr_stateplot import __version__
from pyr_stateplot.application.analysis_service import AnalysisService
from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.experiment_service import ExperimentService
from pyr_stateplot.application.graph_service import GraphService
from pyr_stateplot.application.ports import CancelCheck, DatasetTableReader, ProgressCallback
from pyr_stateplot.application.project_service import ProjectService, ProjectSession
from pyr_stateplot.application.table_window import cell_text
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.graph import GraphSpec, GraphType
from pyr_stateplot.interfaces.jsonl import protocol, views
from pyr_stateplot.shared.ids import new_id

Json = dict[str, Any]

# Operations not listed here run on the "main" lane. Each lane is one thread, so a
# running analysis never delays the data grid.
LANES = {
    "analysis.run": "analysis",
    "backend.info": "analysis",  # asks R for its version
    "graph.from_analysis": "graphics",
    "graph.from_dataset": "graphics",
}
# Work on other lanes that needs the project to stay open.
USES_PROJECT = frozenset({"analysis.run", "graph.from_analysis", "graph.from_dataset"})


class Backend:
    def __init__(
        self,
        projects: ProjectService,
        datasets: DatasetService,
        experiments: ExperimentService,
        analyses: AnalysisService,
        graphs: GraphService,
        preview_dir: Path,
    ) -> None:
        self._projects = projects
        self._datasets = datasets
        self._experiments = experiments
        self._analyses = analyses
        self._graphs = graphs
        self._preview_dir = preview_dir
        self._session: ProjectSession | None = None
        self._reader: tuple[str, DatasetTableReader] | None = None
        self._operations: dict[str, Callable[[Any, ProgressCallback, CancelCheck], Json]] = {
            "backend.info": self._info,
            "project.open": self._open,
            "project.close": self._close,
            "dataset.list": self._list_datasets,
            "dataset.rows": self._rows,
            "experiment.list": self._list_experiments,
            "analysis.run": self._run_analysis,
            "analysis.list": self._list_analyses,
            "analysis.get": self._get_analysis,
            "graph.from_analysis": self._graph_from_analysis,
            "graph.from_dataset": self._graph_from_dataset,
        }

    @staticmethod
    def lane(operation: str) -> str:
        return LANES.get(operation, "main")

    def run(
        self, request: protocol.Request, progress: ProgressCallback, cancel: CancelCheck
    ) -> Json:
        return self._operations[request.operation](request.params, progress, cancel)

    @property
    def session(self) -> ProjectSession:
        if self._session is None:
            raise ProjectError(
                "No project is open", code="project_closed", user_action="Open a project."
            )
        return self._session

    # ------------------------------------------------------------------ project
    def _info(self, *_: object) -> Json:
        check = self._analyses.runtime_check()
        return {
            "app_version": __version__,
            "protocol_version": protocol.PROTOCOL_VERSION,
            "r_ready": check.ok,
            "r_message": check.message,
        }

    def _open(self, params: protocol.OpenProject, *_: object) -> Json:
        path = Path(params.path)
        if not path.is_absolute():
            raise ProjectError("The project folder must be a full path", code="invalid_params")
        self.close()
        session = self._projects.open_project(path)  # runs the full integrity check
        self._session = session
        self._datasets.discard_interrupted_imports(session)
        self._analyses.recover_interrupted(session)
        identity = session.identity
        return {"project_id": identity.project_id, "name": identity.name, "path": str(session.root)}

    def _close(self, *_: object) -> Json:
        self.close()
        return {}

    def close(self) -> None:
        self._close_reader()
        if self._session is not None:
            session, self._session = self._session, None
            session.close()

    # --------------------------------------------------------------------- data
    def _list_datasets(self, *_: object) -> Json:
        found = self._datasets.list_datasets(self.session)
        return {"datasets": [views.dataset_view(v) for v in found]}

    def _close_reader(self) -> None:
        if self._reader is not None:
            self._reader[1].close()
            self._reader = None

    def _rows(self, params: protocol.Rows, *_: object) -> Json:
        session = self.session
        if self._reader is None or self._reader[0] != params.dataset_version_id:
            self._close_reader()
            reader = self._datasets.open_table(session, params.dataset_version_id)
            self._reader = (params.dataset_version_id, reader)
        reader = self._reader[1]
        rows = reader.read_rows(params.start, params.count)
        return {
            "start": params.start,
            "row_count": reader.row_count,
            "rows": [[cell_text(value) for value in row] for row in rows],
        }

    # ----------------------------------------------------------------- analysis
    def _list_experiments(self, *_: object) -> Json:
        session = self.session
        found = []
        for info in self._experiments.list_experiments(session):
            mappings = [
                (
                    m,
                    self._experiments.latest_validation(
                        session, info.experiment_id, m.mapping.dataset_version_id
                    ),
                )
                for m in self._experiments.mappings(session, info.experiment_id)
            ]
            found.append(views.experiment_view(info, mappings))
        return {"experiments": found}

    def _run_analysis(
        self, params: protocol.RunAnalysis, progress: ProgressCallback, cancel: CancelCheck
    ) -> Json:
        session = self.session
        plan = self._analyses.plan_one_way_anova(
            session,
            params.experiment_id,
            params.dataset_version_id,
            variance_model=params.variance_model,
        )
        run = self._analyses.run(session, plan, progress=progress, cancel=cancel)
        return {"run": views.run_view(run)}

    def _list_analyses(self, *_: object) -> Json:
        return {"runs": [views.run_summary(r) for r in self._analyses.list_runs(self.session)]}

    def _get_analysis(self, params: protocol.GetAnalysis, *_: object) -> Json:
        run = self._analyses.get_run(self.session, params.analysis_id, params.revision)
        return {"run": views.run_view(run)}

    # ------------------------------------------------------------------- graphs
    def _graph_from_analysis(self, params: protocol.AnalysisGraph, *_: object) -> Json:
        session = self.session
        spec = self._graphs.spec_from_analysis(
            session, params.analysis_id, params.revision, GraphType(params.graph_type)
        )
        return self._preview(session, spec, params.dpi)

    def _graph_from_dataset(self, params: protocol.DatasetGraph, *_: object) -> Json:
        session = self.session
        spec = self._graphs.spec_from_dataset(
            session,
            params.dataset_version_id,
            params.x_column_id,
            params.y_column_id,
            GraphType(params.graph_type),
        )
        return self._preview(session, spec, params.dpi)

    def _preview(self, session: ProjectSession, spec: GraphSpec, dpi: int) -> Json:
        """The picture goes to the host's private preview folder; only its name is sent."""
        preview = self._graphs.preview(session, spec, dpi=dpi)
        resolved = preview.resolved
        image = None
        if preview.png is not None:
            image = f"{new_id()}.png"
            (self._preview_dir / image).write_bytes(preview.png)
        return {
            "image": image,
            "legend": resolved.legend,
            "issues": [i.to_dict() for i in resolved.result.issues],
            "notes": list(resolved.result.notes),
        }
