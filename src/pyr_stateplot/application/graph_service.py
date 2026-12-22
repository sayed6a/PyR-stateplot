"""Graph use cases: start from a result or a dataset, preview, save, relink and export (P5).

Graphs read the stored dataset version and the stored analysis result; nothing is
recalculated. A graph linked to an older revision of its analysis says so, and is
exported only after the user accepts that.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pyr_stateplot.application.graphics_support import check_open, export_files, raise_for_errors
from pyr_stateplot.application.ports import (
    AnalysisStoreFactory,
    DatasetStore,
    DatasetStoreFactory,
    ExperimentStoreFactory,
    GraphicsRenderer,
    GraphicsStore,
    GraphicsStoreFactory,
    RenderItem,
)
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.comparisons import ComparisonConfiguration
from pyr_stateplot.domain.correlation import CorrelationConfiguration
from pyr_stateplot.domain.dataset import ColumnInfo, DatasetVersionInfo, DataType
from pyr_stateplot.domain.descriptives import DescriptivesConfiguration
from pyr_stateplot.domain.errors import InvalidGraphicError, ProjectError
from pyr_stateplot.domain.graph import (
    GRAPH_TYPE_LABELS,
    MAX_DISTINCT_SERIES,
    MAX_HEATMAP_LEVELS,
    MEAN_TYPES,
    XY_TYPES,
    AnalysisReference,
    AnnotationKind,
    AnnotationSpec,
    AxisSpec,
    Centre,
    ColourAxis,
    DrawingResult,
    ErrorBar,
    FitDisplay,
    GraphInfo,
    GraphSpec,
    GraphStyle,
    GraphType,
    Palette,
    build_drawing,
    legend_text,
    linked_types,
)
from pyr_stateplot.domain.graph_sources import pair_column
from pyr_stateplot.domain.graphics import ExportFormat, ExportRecord, graphic_error
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration
from pyr_stateplot.domain.linear_regression import RegressionConfiguration
from pyr_stateplot.domain.two_way import TwoWayConfiguration

PREVIEW_DPI = 144
MAX_DEFAULT_PAIRS = 6  # more brackets than this hide the graph; the user can still add them
MAX_GROUPS_FROM_DATA = 30
MAX_LINES_FROM_DATA = 500  # one line for each subject


@dataclass(frozen=True)
class ResolvedGraph:
    """A specification with the stored data and result it refers to."""

    spec: GraphSpec
    result: DrawingResult
    run: AnalysisRun | None
    latest_result_revision: int | None
    version: DatasetVersionInfo | None
    legend: str

    @property
    def stale(self) -> bool:
        return any(i.code == "stale_analysis" for i in self.result.issues)


@dataclass(frozen=True)
class GraphPreview:
    resolved: ResolvedGraph
    png: bytes | None  # None when the graph cannot be drawn


class GraphService:
    def __init__(
        self,
        graphics: GraphicsStoreFactory,
        analyses: AnalysisStoreFactory,
        experiments: ExperimentStoreFactory,
        datasets: DatasetStoreFactory,
        renderer: GraphicsRenderer,
    ) -> None:
        self._graphics = graphics
        self._analyses = analyses
        self._experiments = experiments
        self._datasets = datasets
        self.renderer = renderer

    def store(self, session: ProjectSession) -> GraphicsStore:
        check_open(session)
        return self._graphics(session.root)

    # ------------------------------------------------------------------- start
    @staticmethod
    def _axis_label(column: ColumnInfo) -> str:
        return f"{column.name} ({column.unit})" if column.unit else column.name

    def spec_from_analysis(
        self,
        session: ProjectSession,
        analysis_id: str,
        revision: int,
        graph_type: GraphType,
    ) -> GraphSpec:
        """A starting graph of the data an analysis used, linked to that exact result."""
        check_open(session)
        run = self._analyses(session.root).get_run(analysis_id, revision)
        if run.result is None or run.result_id is None:
            raise InvalidGraphicError(
                "This analysis revision has no result to show",
                user_action="Choose a completed revision.",
            )
        config = run.configuration
        if graph_type not in linked_types(config):
            raise self._unsuitable(config, graph_type)
        if isinstance(config, CorrelationConfiguration | RegressionConfiguration):
            return self._scatter_of_result(session, run)
        if isinstance(config, DescriptivesConfiguration):
            return self._time_course_of_result(session, run)
        version = self._datasets(session.root).get_version(config.dataset_version_id)
        columns = {c.column_id: c for c in version.columns}
        reference = AnalysisReference(run.analysis_id, run.revision, run.result_id)
        means = graph_type in MEAN_TYPES
        ranks = isinstance(config, KruskalWallisConfiguration)
        annotations: list[AnnotationSpec] = []
        if means or ranks or graph_type is GraphType.PAIRED:
            annotations.append(AnnotationSpec(AnnotationKind.OVERALL_TEST, reference))
            pairs = getattr(run.result, "comparisons", ())
            if len(pairs) <= MAX_DEFAULT_PAIRS:
                annotations += [
                    AnnotationSpec(AnnotationKind.PAIRWISE_P, reference, c.group_a, c.group_b)
                    for c in pairs
                ]
        spec = GraphSpec(
            graph_type=graph_type,
            dataset_id=version.dataset_id,
            dataset_version_id=version.dataset_version_id,
            x_column_id="",
            y_column_id=config.outcome_column_id,
            unit_column_id=config.unit_column_id,
            levels=(),
            analysis=reference,
            centre=Centre.MEAN if means else Centre.NONE,
            error_bar=ErrorBar.CI if means else ErrorBar.NONE,
            axes=AxisSpec(y_label=self._axis_label(columns[config.outcome_column_id])),
            annotations=tuple(annotations),
        )
        if isinstance(config, TwoWayConfiguration):
            side_by_side = len(config.levels_b) <= MAX_DISTINCT_SERIES
            if not side_by_side and len(config.levels_a) > MAX_DISTINCT_SERIES:
                raise InvalidGraphicError(
                    f"Both factors have more than {MAX_DISTINCT_SERIES} levels, which cannot be "
                    "told apart side by side",
                    user_action="Report the cell means from the analysis view.",
                )
            return self._with_factors(spec, config, a_along_axis=side_by_side)
        series = pair_column(config) if graph_type is GraphType.PAIRED else None
        return dataclasses.replace(
            spec,
            x_column_id=config.group_column_id,
            levels=config.levels,
            series_column_id=series,
            axes=dataclasses.replace(spec.axes, x_label=config.factor_name),
        )

    def _time_course_of_result(self, session: ProjectSession, run: AnalysisRun) -> GraphSpec:
        """Each unit's curve and the stored means ± 95% CI at each time (ADR-030)."""
        config = run.configuration
        assert isinstance(config, DescriptivesConfiguration) and run.result_id is not None
        version = self._datasets(session.root).get_version(config.dataset_version_id)
        columns = {c.column_id: c for c in version.columns}
        (time_name, time_column, times), *rest = config.factors
        outcome = config.variables[0][0]
        treatment = rest[0] if rest else None
        return GraphSpec(
            graph_type=GraphType.TIME_COURSE,
            dataset_id=version.dataset_id,
            dataset_version_id=version.dataset_version_id,
            x_column_id=time_column,
            y_column_id=outcome,
            levels=times,
            unit_column_id=config.unit_column_id,
            analysis=AnalysisReference(run.analysis_id, run.revision, run.result_id),
            centre=Centre.MEAN,
            error_bar=ErrorBar.CI,
            axes=AxisSpec(x_label=time_name, y_label=self._axis_label(columns[outcome])),
            series_column_id=treatment[1] if treatment else None,
            series_levels=treatment[2] if treatment else (),
            style=GraphStyle(palette=Palette.OKABE_ITO) if treatment else GraphStyle(),
        )

    @staticmethod
    def _unsuitable(config: object, graph_type: GraphType) -> InvalidGraphicError:
        """Why this type of graph would not show what the analysis compared."""
        if isinstance(config, DescriptivesConfiguration) and linked_types(config):
            return InvalidGraphicError(
                "A description of a repeated-measures design is drawn over time; groups of "
                "values would hide which units recur at each time",
                user_action="Choose Values over time.",
            )
        if isinstance(config, DescriptivesConfiguration):
            return InvalidGraphicError(
                "Descriptive statistics are not linked to graphs, except over time for a "
                "repeated-measures design: the linked graphs annotate a test, and a "
                "description has none",
                user_action="Draw the data with Graph › New from Dataset, or run a comparison "
                "and link that.",
            )
        if isinstance(config, RegressionConfiguration) and len(config.predictors) != 1:
            return InvalidGraphicError(
                f"A regression with {len(config.predictors)} predictors has no single line: a "
                "line through one predictor would ignore the others",
                user_action="Report the coefficients from the analysis view, or draw a "
                "scatter plot of the data without linking it.",
            )
        if isinstance(config, CorrelationConfiguration | RegressionConfiguration):
            reason = "This analysis relates two measured variables and has no groups to draw"
        elif isinstance(config, ComparisonConfiguration) and config.paired:
            reason = (
                "A graph of the two conditions as separate groups would hide the pairing that "
                "the analysis used"
            )
        elif graph_type in XY_TYPES:
            reason = "The analysis compares groups, not two measured variables"
        elif graph_type is GraphType.PAIRED:
            reason = "This analysis compares independent groups and has no pairs to join"
        elif isinstance(config, TwoWayConfiguration):
            reason = (
                "A graph of one factor would hide the other factor and the interaction that the "
                "analysis tested"
            )
        else:
            reason = "A rank test does not compare means, and none are stored with its result"
        names = [GRAPH_TYPE_LABELS[t] for t in linked_types(config)]
        return InvalidGraphicError(reason, user_action=f"Choose {' or '.join(names)}.")

    @staticmethod
    def _with_factors(
        spec: GraphSpec, config: TwoWayConfiguration, *, a_along_axis: bool
    ) -> GraphSpec:
        """One factor along the axis, the other side by side and named in the key."""
        a = (config.factor_a_column_id, config.levels_a, config.factor_a)
        b = (config.factor_b_column_id, config.levels_b, config.factor_b)
        along, beside = (a, b) if a_along_axis else (b, a)
        return dataclasses.replace(
            spec,
            x_column_id=along[0],
            levels=along[1],
            series_column_id=beside[0],
            series_levels=beside[1],
            axes=dataclasses.replace(spec.axes, x_label=along[2]),
            style=dataclasses.replace(spec.style, palette=Palette.OKABE_ITO),
        )

    def swap_factors(self, session: ProjectSession, spec: GraphSpec) -> GraphSpec:
        """The same two-way graph with the other factor along the axis."""
        check_open(session)
        if not spec.is_grouped or spec.analysis is None:
            raise InvalidGraphicError("Only a graph of two factors can be turned round")
        reference = spec.analysis
        run = self._analyses(session.root).get_run(reference.analysis_id, reference.revision)
        config = run.configuration
        if not isinstance(config, TwoWayConfiguration):
            raise InvalidGraphicError("The linked analysis does not have two factors")
        names = {
            config.factor_a_column_id: config.factor_a,
            config.factor_b_column_id: config.factor_b,
        }
        label = spec.axes.x_label
        if label == names.get(spec.x_column_id):  # a label the user typed is kept
            label = names.get(spec.series_column_id or "", label)
        assert spec.series_column_id is not None
        return dataclasses.replace(
            spec,
            x_column_id=spec.series_column_id,
            levels=spec.series_levels,
            series_column_id=spec.x_column_id,
            series_levels=spec.levels,
            axes=dataclasses.replace(spec.axes, x_label=label),
        )

    def _scatter_of_result(self, session: ProjectSession, run: AnalysisRun) -> GraphSpec:
        """The two variables of a correlation or one-predictor regression, with its result."""
        config = run.configuration
        fit = FitDisplay.NONE
        if isinstance(config, RegressionConfiguration):
            x_id, y_id, fit = config.predictors[0][0], config.response_column_id, FitDisplay.LINE_CI
        else:
            assert isinstance(config, CorrelationConfiguration)
            x_id, y_id = config.x_column_id, config.y_column_id
        version = self._datasets(session.root).get_version(config.dataset_version_id)
        columns = {c.column_id: c for c in version.columns}
        assert run.result_id is not None
        reference = AnalysisReference(run.analysis_id, run.revision, run.result_id)
        return GraphSpec(
            graph_type=GraphType.SCATTER,
            dataset_id=version.dataset_id,
            dataset_version_id=version.dataset_version_id,
            x_column_id=x_id,
            y_column_id=y_id,
            unit_column_id=config.unit_column_id,
            levels=(),
            analysis=reference,
            fit=fit,
            axes=AxisSpec(
                x_label=self._axis_label(columns[x_id]), y_label=self._axis_label(columns[y_id])
            ),
            annotations=(AnnotationSpec(AnnotationKind.OVERALL_TEST, reference),),
        )

    def spec_from_dataset(
        self,
        session: ProjectSession,
        dataset_version_id: str,
        x_column_id: str,
        y_column_id: str,
        graph_type: GraphType = GraphType.STRIP,
        series_column_id: str | None = None,
        value_column_id: str | None = None,
    ) -> GraphSpec:
        """A starting graph of the dataset itself that is not linked to an analysis.

        A histogram takes one column (``y_column_id`` stays empty). A heatmap takes columns,
        rows and, as ``value_column_id``, the numbers that give the colour.
        """
        check_open(session)
        datasets = self._datasets(session.root)
        version = datasets.get_version(dataset_version_id)
        columns = {c.column_id: c for c in version.columns}
        histogram = graph_type is GraphType.HISTOGRAM
        wanted = [x_column_id, *([] if histogram else [y_column_id])]
        wanted += [c for c in (series_column_id, value_column_id) if c]
        if any(c not in columns for c in wanted):
            raise InvalidGraphicError("The chosen column is not in this dataset version")
        if histogram:
            return self._histogram(version, columns[x_column_id])
        if graph_type is GraphType.HEATMAP:
            if value_column_id is None:
                raise InvalidGraphicError(
                    "A heatmap needs a column for its colours",
                    user_action="Choose the numeric column that the colours show.",
                )
            chosen = (columns[x_column_id], columns[y_column_id], columns[value_column_id])
            return self._heatmap(datasets, version, *chosen)
        x, y = columns[x_column_id], columns[y_column_id]
        numeric_axes = graph_type in XY_TYPES
        for axis in (x, y) if numeric_axes else (y,):
            self._need_numbers(axis)
        paired = graph_type is GraphType.PAIRED
        if graph_type in MEAN_TYPES:
            raise InvalidGraphicError(
                "Means and their error bars come from a stored analysis",
                user_action="Run the analysis and make the graph from its result.",
            )
        if series_column_id and not numeric_axes and not paired:
            raise InvalidGraphicError("A series column belongs to a scatter or line graph")
        if paired and not series_column_id:
            raise InvalidGraphicError(
                "Paired values need a column that says which values are a pair",
                user_action="Choose the pair or subject column.",
            )
        by = x if not numeric_axes else columns[series_column_id] if series_column_id else None
        levels: tuple[str, ...] = ()
        if by is not None:
            reader = datasets.open_reader(dataset_version_id)
            try:
                found = reader.column_values([by.name])[by.name]
            finally:
                reader.close()
            levels = tuple(dict.fromkeys(str(v) for v in found if v is not None and v != ""))
            most = MAX_LINES_FROM_DATA if graph_type is GraphType.LINE else MAX_GROUPS_FROM_DATA
            if len(levels) > most:
                raise InvalidGraphicError(
                    f"{by.name} has {len(levels)} different values; this graph takes at most "
                    f"{most}",
                    user_action="Choose a column that holds groups.",
                )
            if paired and len(levels) != 2:
                raise InvalidGraphicError(
                    f"{by.name} has {len(levels)} different values; paired values need exactly two",
                    user_action="Choose the column that holds the two conditions.",
                )
            if not levels:
                raise InvalidGraphicError(f"{by.name} has no values to group by")
        return GraphSpec(
            graph_type=graph_type,
            dataset_id=version.dataset_id,
            dataset_version_id=dataset_version_id,
            x_column_id=x_column_id,
            y_column_id=y_column_id,
            levels=levels,
            series_column_id=series_column_id,
            axes=AxisSpec(x_label=self._axis_label(x), y_label=self._axis_label(y)),
        )

    @staticmethod
    def _need_numbers(column: ColumnInfo) -> None:
        if column.data_type not in (DataType.INT64, DataType.FLOAT64):
            raise InvalidGraphicError(
                f"{column.name} does not hold numbers",
                user_action="Choose a numeric value column.",
            )

    def _histogram(self, version: DatasetVersionInfo, column: ColumnInfo) -> GraphSpec:
        self._need_numbers(column)
        return GraphSpec(
            graph_type=GraphType.HISTOGRAM,
            dataset_id=version.dataset_id,
            dataset_version_id=version.dataset_version_id,
            x_column_id=column.column_id,
            y_column_id="",
            levels=(),
            show_points=False,
            axes=AxisSpec(x_label=self._axis_label(column), y_label="Number of values"),
        )

    def _heatmap(
        self,
        datasets: DatasetStore,
        version: DatasetVersionInfo,
        x: ColumnInfo,
        y: ColumnInfo,
        value: ColumnInfo,
    ) -> GraphSpec:
        self._need_numbers(value)
        reader = datasets.open_reader(version.dataset_version_id)
        try:
            stored = reader.column_values(list(dict.fromkeys([x.name, y.name])))
        finally:
            reader.close()
        levels = {}
        for axis in (x, y):
            found = list(dict.fromkeys(v for v in stored[axis.name] if v is not None and v != ""))
            if axis.levels:  # the declared order, for example low, medium, high
                order = {name: i for i, name in enumerate(axis.levels)}
                found.sort(key=lambda v: order.get(str(v), len(order)))
            elif axis.data_type in (DataType.INT64, DataType.FLOAT64):
                found.sort()
            if not found:
                raise InvalidGraphicError(f"{axis.name} has no values")
            if len(found) > MAX_HEATMAP_LEVELS:
                raise InvalidGraphicError(
                    f"{axis.name} has {len(found)} different values; a heatmap takes at most "
                    f"{MAX_HEATMAP_LEVELS} on each side",
                    user_action="Choose a column with fewer values, or filter the data first.",
                )
            levels[axis.column_id] = tuple(str(v) for v in found)
        return GraphSpec(
            graph_type=GraphType.HEATMAP,
            dataset_id=version.dataset_id,
            dataset_version_id=version.dataset_version_id,
            x_column_id=x.column_id,
            y_column_id=y.column_id,
            levels=levels[x.column_id],
            series_levels=levels[y.column_id],
            show_points=False,
            axes=AxisSpec(x_label=self._axis_label(x), y_label=self._axis_label(y)),
            value_column_id=value.column_id,
            colour=ColourAxis(label=self._axis_label(value)),
        )

    # ------------------------------------------------------------------ resolve
    def _latest_result_revision(self, session: ProjectSession, analysis_id: str) -> int | None:
        """The newest revision that has a result; failed attempts do not make a graph stale."""
        revisions = [
            run.revision
            for run in self._analyses(session.root).list_runs()
            if run.analysis_id == analysis_id and run.result is not None
        ]
        return max(revisions, default=None)

    def resolve(self, session: ProjectSession, spec: GraphSpec) -> ResolvedGraph:
        check_open(session)
        run, latest = None, None
        if spec.analysis is not None:
            try:
                run = self._analyses(session.root).get_run(
                    spec.analysis.analysis_id, spec.analysis.revision
                )
            except ProjectError as exc:
                if exc.code != "analysis_not_found":
                    raise
            latest = self._latest_result_revision(session, spec.analysis.analysis_id)
        datasets = self._datasets(session.root)
        version = datasets.get_version(spec.dataset_version_id)
        names = {c.column_id: c.name for c in version.columns}
        wanted = spec.column_ids()
        absent = [c for c in wanted if c not in names]
        if version.dataset_id != spec.dataset_id or absent:
            issue = graphic_error(
                "column_missing", "The graph's columns are not in its dataset version"
            )
            return ResolvedGraph(spec, DrawingResult(None, (issue,)), run, latest, version, "")
        reader = datasets.open_reader(spec.dataset_version_id)  # verifies the checksum
        try:
            values = reader.column_values([names[c] for c in wanted])
        finally:
            reader.close()

        def column(column_id: str | None) -> Sequence[object] | None:
            return values[names[column_id]] if column_id else None

        result = build_drawing(
            spec,
            column(spec.x_column_id) or (),
            column(spec.y_column_id) or (),
            run,
            latest,
            column(spec.series_column_id),
            column(spec.value_column_id),
            column(spec.unit_column_id) if spec.graph_type is GraphType.TIME_COURSE else None,
        )
        legend = ""
        if result.drawing is not None:
            unit_type = None
            if run is not None:
                experiments = self._experiments(session.root)
                design = experiments.get_experiment(run.configuration.experiment_id).design
                unit_type = design.unit_type
            legend = legend_text(spec, result.drawing, run, unit_type)
        return ResolvedGraph(spec, result, run, latest, version, legend)

    @staticmethod
    def item(resolved: ResolvedGraph) -> RenderItem:
        """The graph alone on a page of its own size."""
        assert resolved.result.drawing is not None
        style = resolved.spec.style
        return RenderItem(0, 0, style.width_mm, style.height_mm, drawing=resolved.result.drawing)

    def preview(
        self, session: ProjectSession, spec: GraphSpec, *, dpi: int = PREVIEW_DPI
    ) -> GraphPreview:
        resolved = self.resolve(session, spec)
        if resolved.result.drawing is None:
            return GraphPreview(resolved, None)
        style = spec.style
        png = self.renderer.png([self.item(resolved)], style.width_mm, style.height_mm, dpi=dpi)
        return GraphPreview(resolved, png)

    # -------------------------------------------------------------------- store
    def save(
        self, session: ProjectSession, name: str, spec: GraphSpec, graph_id: str | None = None
    ) -> GraphInfo:
        raise_for_errors("graph cannot be saved", self.resolve(session, spec).result.issues)
        return self.store(session).save_graph(name, spec, self.renderer.info().to_dict(), graph_id)

    def get(self, session: ProjectSession, graph_id: str) -> GraphInfo:
        return self.store(session).get_graph(graph_id)

    def list(self, session: ProjectSession) -> list[GraphInfo]:
        return self.store(session).list_graphs()

    def use_revision(
        self, session: ProjectSession, spec: GraphSpec, revision: int | None = None
    ) -> GraphSpec:
        """The same graph linked to another revision of its analysis (default: the newest)."""
        check_open(session)
        if spec.analysis is None:
            raise InvalidGraphicError("This graph is not linked to an analysis")
        analysis_id = spec.analysis.analysis_id
        target = revision or self._latest_result_revision(session, analysis_id)
        if target is None:
            raise InvalidGraphicError("The analysis has no result")
        run = self._analyses(session.root).get_run(analysis_id, target)
        if run.result is None or run.result_id is None:
            raise InvalidGraphicError(f"Revision {target} has no result")
        reference = AnalysisReference(run.analysis_id, run.revision, run.result_id)
        return dataclasses.replace(
            spec,
            analysis=reference,
            annotations=tuple(
                dataclasses.replace(a, reference=reference) for a in spec.annotations
            ),
        )

    # ------------------------------------------------------------------- export
    def lineage(self, resolved: ResolvedGraph) -> dict[str, Any]:
        """Where the graph's numbers come from."""
        version, run = resolved.version, resolved.run
        analysis = None
        if run is not None and resolved.spec.analysis is not None:
            analysis = {
                "analysis_id": run.analysis_id,
                "name": run.name,
                "revision": run.revision,
                "result_id": run.result_id,
                "latest_result_revision": resolved.latest_result_revision,
                "review_status": str(run.review_status),
                "execution_status": str(run.execution.status),
                "engine": run.execution.engine,
                "engine_version": run.execution.engine_version,
            }
        return {
            "specification": resolved.spec.to_dict(),
            "dataset": None
            if version is None
            else {
                "name": version.dataset_name,
                "version": version.version_number,
                "dataset_version_id": version.dataset_version_id,
                "sha256": version.sha256,
            },
            "analysis": analysis,
            "legend": resolved.legend,
            "notes": list(resolved.result.notes),
        }

    def export(
        self,
        session: ProjectSession,
        graph_id: str,
        formats: Sequence[ExportFormat],
        *,
        dpi: int = 300,
        acknowledge_warnings: bool = False,
    ) -> list[ExportRecord]:
        """Export the saved graph. Unsaved changes are never exported."""
        store = self.store(session)
        info = store.get_graph(graph_id)
        resolved = self.resolve(session, info.spec)
        raise_for_errors("graph cannot be exported", resolved.result.issues)
        style = info.spec.style
        return export_files(
            store,
            self.renderer,
            [self.item(resolved)],
            kind="graph",
            object_id=graph_id,
            name=info.name,
            revision=info.revision,
            width_mm=style.width_mm,
            height_mm=style.height_mm,
            formats=formats,
            dpi=dpi,
            issues=resolved.result.issues,
            acknowledge_warnings=acknowledge_warnings,
            metadata=self.lineage(resolved),
        )
