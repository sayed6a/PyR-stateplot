"""The inspector: what the selected item is, where it came from and where it is stored.

It only shows records the services have already stored; it never computes anything.
The ``*_details`` functions are pure, so they can be tested without a window.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from pyr_stateplot.domain.analysis import AnalysisRun, ReviewStatus, one_way_method_label
from pyr_stateplot.domain.comparisons import (
    METHOD_LABELS,
    ComparisonConfiguration,
    MissingOutcomePolicy,
)
from pyr_stateplot.domain.correlation import METHOD_LABELS as CORRELATION_LABELS
from pyr_stateplot.domain.correlation import CorrelationConfiguration
from pyr_stateplot.domain.dataset import (
    ColumnInfo,
    DatasetVersionInfo,
    DataType,
    MeasurementLevel,
)
from pyr_stateplot.domain.descriptives import DescriptivesConfiguration
from pyr_stateplot.domain.experiment import (
    DESIGN_TYPE_LABELS,
    PAIRING_LABELS,
    ExperimentInfo,
    FactorKind,
    PairingKind,
)
from pyr_stateplot.domain.figure import FigureInfo
from pyr_stateplot.domain.graph import GRAPH_TYPE_LABELS, GraphInfo, GraphType
from pyr_stateplot.domain.kruskal_wallis import KruskalWallisConfiguration
from pyr_stateplot.domain.linear_regression import RegressionConfiguration
from pyr_stateplot.domain.measured_variables import MissingValuePolicy
from pyr_stateplot.domain.operation_plans import describe, measures_text, summary_text
from pyr_stateplot.domain.project import ProjectIdentity
from pyr_stateplot.domain.report import PICTURE_KINDS, ReportInfo
from pyr_stateplot.domain.transformation import TransformationKind, TransformationRecord
from pyr_stateplot.domain.two_way import SS_LABELS, TwoWayConfiguration
from pyr_stateplot.presentation.qt.plain_text import plain_label
from pyr_stateplot.presentation.texts import tr

REVIEW_TEXT = {
    ReviewStatus.NOT_REVIEWED: tr("Not reviewed (a completed run is not a reviewed result)"),
    ReviewStatus.ACCEPTED: tr("Accepted"),
    ReviewStatus.REJECTED: tr("Rejected"),
}


MAX_WARNINGS_SHOWN = 5
MAX_CHANGES_SHOWN = 8
MAX_COLUMNS_SHOWN = 12
FIELD_LABELS = {
    "name": tr("name"),
    "role": tr("role"),
    "measurement_level": tr("measurement level"),
    "unit": tr("unit"),
    "description": tr("description"),
    "levels": tr("levels"),
    "limits": tr("limits"),
}


@dataclass(frozen=True)
class Details:
    kind: str  # shown in capitals above the title
    title: str
    rows: tuple[tuple[str, str], ...]


def _short(sha256: str) -> str:
    return f"{sha256[:12]}…" if len(sha256) > 12 else sha256


def project_details(identity: ProjectIdentity, root: Path) -> Details:
    rows = [(tr("Folder"), str(root)), (tr("Created"), identity.created_at)]
    if identity.description:
        rows.append((tr("Description"), identity.description))
    return Details(tr("Project"), identity.name, tuple(rows))


def _value_text(value: object) -> str:
    if value is None:
        return tr("none")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or tr("none")
    if isinstance(value, dict):
        parts = [f"{k.replace('_', ' ')} {v:g}" for k, v in value.items() if v is not None]
        return ", ".join(parts) or tr("none")
    return str(value)


def _column_notes(column: ColumnInfo) -> str | None:
    """Declared levels, date format and limits of one column, or None if it has none."""
    notes = []
    if column.date_format is not None:
        if column.data_type is DataType.DATETIME:
            notes.append(
                tr("date and time written {date_format} HH:MM[:SS]", date_format=column.date_format)
            )
        else:
            notes.append(tr("date written {date_format}", date_format=column.date_format))
    if column.levels:
        joiner = " < " if column.measurement_level is MeasurementLevel.ORDINAL else ", "
        notes.append(
            tr(
                "{measurement_level} levels: {levels}",
                measurement_level=column.measurement_level,
                levels=joiner.join(column.levels),
            )
        )
    if column.limits is not None and not column.limits.is_empty():
        unit = f" {column.unit}" if column.unit else ""
        limits = column.limits
        parts = [
            f"{label} {value:g}{unit}"
            for label, value in (
                ("LOD", limits.detection),
                ("LLOQ", limits.lower_quantification),
                ("ULOQ", limits.upper_quantification),
            )
            if value is not None
        ]
        notes.append(" · ".join(parts))
    return "; ".join(notes) or None


OPERATION_KINDS = frozenset(
    {
        TransformationKind.CELL_EDIT,
        TransformationKind.TYPE_CHANGE,
        TransformationKind.DERIVE_COLUMN,
        TransformationKind.FILTER_ROWS,
        TransformationKind.RESHAPE_LONGER,
        TransformationKind.RESHAPE_WIDER,
        TransformationKind.SUMMARISE_REPEATS,
        TransformationKind.UNITS_FROM_COLUMNS,
        TransformationKind.SUMMARY_MEASURES,
    }
)
# Operations that make a new dataset, so their source is named with its dataset.
NEW_DATASET_KINDS = (
    TransformationKind.RESHAPE_LONGER,
    TransformationKind.RESHAPE_WIDER,
    TransformationKind.UNITS_FROM_COLUMNS,
    TransformationKind.SUMMARY_MEASURES,
)
# Stored results shown in the inspector, in this order (the record holds them all).
RESULT_LABELS = (
    ("changed_cells", tr("Cells changed")),
    ("converted_values", tr("Values converted")),
    ("from_type", tr("Stored type before")),
    ("n", tr("Values used (n)")),
    ("mean", tr("Mean")),
    ("standard_deviation", tr("Standard deviation (n − 1)")),
    ("missing_results", tr("Missing results (missing inputs)")),
    ("kept_rows", tr("Rows kept")),
    ("removed_rows", tr("Rows removed")),
    ("rows", tr("Rows")),
    ("absent_combinations", tr("Absent combinations (missing)")),
    ("missing_values", tr("Missing values")),
    ("repeat_sets", tr("Sets of technical repeats")),
    ("units_with_missing_repeats", tr("Units with a repeat missing")),
    ("blank_cells_left_out", tr("Blank cells left out (no unit)")),
    ("units", tr("Units")),
    ("missing_readings", tr("Missing readings (left out, not filled in)")),
    ("units_with_missing_times", tr("Units with a time missing")),
    ("units_without_summary", tr("Units without a summary (missing)")),
)


def _result_text(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return _value_text(value)
    return f"{value:,}" if isinstance(value, int) else f"{value:.6g}"


def _operation_rows(record: TransformationRecord) -> list[tuple[str, str]]:
    params = record.parameters
    source = params.get("source_version_number")
    made = describe(record.kind)
    if record.kind in NEW_DATASET_KINDS:
        made += tr(
            " from {source_dataset_name} version {source}",
            source_dataset_name=params.get("source_dataset_name"),
            source=source,
        )
    else:
        made += tr(" in version {source}", source=source)
    rows = [(tr("Made by"), made)]
    if record.kind is TransformationKind.SUMMARISE_REPEATS:
        rows.append((tr("Summary"), summary_text(params)))
    if record.kind is TransformationKind.SUMMARY_MEASURES:
        rows.append((tr("Summary"), measures_text(params)))
    if params.get("note"):
        rows.append((tr("Reason"), str(params["note"])))
    results = params.get("results") or {}
    for key, label in RESULT_LABELS:
        if key in results and not isinstance(results[key], list | dict):
            rows.append((label, _result_text(results[key])))
    removed = results.get("removed_row_numbers") or []
    if removed:
        shown = ", ".join(str(r) for r in removed[:20])
        more = len(removed) > 20 or not results.get("removed_rows_listed_in_full", True)
        rows.append((tr("Removed rows (stored numbering)"), shown + (", …" if more else "")))
    left_out = results.get("left_out_columns") or []
    if left_out:
        rows.append((tr("Columns left out"), ", ".join(str(c.get("name")) for c in left_out)))
    blank = results.get("left_out_cells") or []
    if blank:
        shown = ", ".join(f"{c.get('column')} row {c.get('row')}" for c in blank[:20])
        more = len(blank) > 20 or not results.get("left_out_cells_listed_in_full", True)
        rows.append((tr("Blank cells (column and row)"), shown + (", …" if more else "")))
    gaps = results.get("missing_times") or []
    if gaps:
        shown = "; ".join(
            f"{g.get('unit')}: {', '.join(str(t) for t in g.get('missing_times') or [])}"
            for g in gaps[:10]
        )
        more = len(gaps) > 10 or not results.get("missing_times_listed_in_full", True)
        rows.append((tr("Times missing (unit: times)"), shown + ("; …" if more else "")))
    rows.append((tr("Reproducible"), tr("Data › Reproduce This Version re-runs this record")))
    return rows


def _origin_rows(record: TransformationRecord) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    if record.kind is TransformationKind.METADATA_REVISION:
        source = record.parameters.get("source_version_number")
        rows.append(
            (
                tr("Made by"),
                tr("Metadata revision of version {source}", source=source)
                if source
                else tr("Metadata revision"),
            )
        )
        if record.parameters.get("note"):
            rows.append((tr("Reason"), str(record.parameters["note"])))
        changes = record.parameters.get("changes") or []
        for change in changes[:MAX_CHANGES_SHOWN]:
            field = FIELD_LABELS.get(change.get("field"), str(change.get("field")))
            rows.append(
                (
                    tr(
                        "Changed: {column_name} · {field}",
                        column_name=change.get("column_name"),
                        field=field,
                    ),
                    f"{_value_text(change.get('before'))} → {_value_text(change.get('after'))}",
                )
            )
        if len(changes) > MAX_CHANGES_SHOWN:
            rows.append(
                (tr("Changed"), tr("… and {more} more", more=len(changes) - MAX_CHANGES_SHOWN))
            )
        rows.append((tr("Data file"), tr("Shared with the earlier version (values unchanged)")))
    elif record.kind is TransformationKind.IMPORT:
        rows.append((tr("Made by"), tr("Import of the preserved original file")))
    elif record.kind in OPERATION_KINDS:
        rows += _operation_rows(record)
    else:
        rows.append((tr("Made by"), tr("Not recorded (an early version)")))
    recorded = tr(
        "{created_at} · app {app_version}",
        created_at=record.created_at,
        app_version=record.app_version,
    )
    if record.backfilled:
        recorded += tr(" · record written when the project was upgraded")
    rows.append((tr("Recorded"), recorded))
    return rows


def dataset_details(
    version: DatasetVersionInfo, record: TransformationRecord | None = None
) -> Details:
    rows = [
        (tr("Version"), str(version.version_number)),
        (
            tr("Size"),
            tr(
                "{row_count:,} rows × {column_count} columns",
                row_count=version.row_count,
                column_count=version.column_count,
            ),
        ),
        (tr("Created"), version.created_at),
    ]
    if record is not None:
        rows += _origin_rows(record)
    if version.raw_file is not None:
        raw = version.raw_file
        rows += [
            (tr("Original file (preserved)"), raw.original_name),
            (tr("Original SHA-256"), _short(raw.sha256)),
            (tr("Imported"), raw.imported_at),
        ]
    rows += [
        (tr("Stored copy"), f"{version.storage_format} · {version.relative_path}"),
        (tr("Stored SHA-256"), _short(version.sha256)),
    ]
    transformation = version.transformation or {}
    excluded = transformation.get("excluded_columns") or []
    if excluded:
        total = transformation.get("source_column_count", version.column_count + len(excluded))
        names = ", ".join(
            tr("column {number}", number=c["source_position"] + 1)
            + (f" ({c['source_name']})" if c.get("source_name") else "")
            for c in excluded
        )
        rows.append(
            (
                tr(
                    "Columns left out ({n_excluded} of {total})",
                    n_excluded=len(excluded),
                    total=total,
                ),
                names,
            )
        )
    # Warnings are stored with the import record, so they are shown whenever it is opened.
    stored = [w.get("message", "") for w in transformation.get("warnings") or []]
    messages = stored or [w.message for w in version.warnings]
    for message in messages[:MAX_WARNINGS_SHOWN]:
        rows.append((tr("Import warning"), message))
    if len(messages) > MAX_WARNINGS_SHOWN:
        rows.append(
            (tr("Import warning"), tr("… and {more} more", more=len(messages) - MAX_WARNINGS_SHOWN))
        )
    noted = [(c.name, n) for c in version.columns if (n := _column_notes(c)) is not None]
    for name, note in noted[:MAX_COLUMNS_SHOWN]:
        rows.append((tr("Column: {name}", name=name), note))
    if len(noted) > MAX_COLUMNS_SHOWN:
        rows.append(
            (
                tr("Column"),
                tr("… and {more} more with details", more=len(noted) - MAX_COLUMNS_SHOWN),
            )
        )
    return Details(tr("Dataset"), version.dataset_name, tuple(rows))


def experiment_details(info: ExperimentInfo) -> Details:
    design = info.design
    rows = [
        (tr("Design"), DESIGN_TYPE_LABELS[design.design_type].capitalize()),
        (tr("Units"), f"{len(design.units)} × {design.unit_type}"),
    ]
    if design.pairing is not None:
        rows.append((tr("Pairing"), PAIRING_LABELS[design.pairing].capitalize()))
    if design.pairing is PairingKind.MATCHED_UNITS:
        rows.append(
            (
                tr("Independent units"),
                tr("{independent_units} pairs", independent_units=design.independent_units),
            )
        )
    for factor in design.factors:
        within = tr(" (within units)") if factor.kind is FactorKind.WITHIN_UNITS else ""
        rows.append(
            (
                tr("Factor: {factor_name}{within}", factor_name=factor.name, within=within),
                ", ".join(factor.levels),
            )
        )
        if factor.reference_level:
            rows.append((tr("Reference level"), factor.reference_level))
    independent = tr("Pairs independent") if design.pairing is not None else tr("Units independent")
    rows += [
        (independent, tr("Confirmed") if design.independence_confirmed else tr("Not confirmed")),
        (tr("Created"), info.created_at),
    ]
    return Details(tr("Experiment"), design.name, tuple(rows))


def analysis_details(run: AnalysisRun) -> Details:
    config = run.configuration
    execution = run.execution
    if isinstance(config, ComparisonConfiguration):
        method = METHOD_LABELS[config.method]
        if config.missing_outcome_policy is MissingOutcomePolicy.EXCLUDE_INCOMPLETE_PAIRS:
            method += tr(" (incomplete pairs left out)")
    elif isinstance(config, TwoWayConfiguration):
        method = tr(
            "Two-way ANOVA ({kind} sums of squares)",
            kind=SS_LABELS[config.sums_of_squares],
        )
    elif isinstance(config, KruskalWallisConfiguration):
        method = tr("Kruskal–Wallis test with Dunn's comparisons (Holm)")
    elif isinstance(config, CorrelationConfiguration):
        method = tr(
            "{method} of {x_name} and {y_name}",
            method=CORRELATION_LABELS[config.method],
            x_name=config.x_name,
            y_name=config.y_name,
        )
    elif isinstance(config, DescriptivesConfiguration):
        method = tr(
            "Descriptive statistics of {variables}",
            variables=", ".join(n for _, n in config.variables),
        )
    elif isinstance(config, RegressionConfiguration):
        method = tr(
            "Linear regression of {response_name} on {predictor_names}",
            response_name=config.response_name,
            predictor_names=", ".join(config.predictor_names),
        )
    else:
        method = one_way_method_label(config)
    if (
        isinstance(config, CorrelationConfiguration | RegressionConfiguration)
        and config.missing_value_policy is MissingValuePolicy.EXCLUDE_INCOMPLETE_UNITS
    ):
        method += tr(" (incomplete units left out)")
    runtime = execution.runtime
    rows = [
        (tr("Revision"), str(run.revision)),
        (tr("Method"), method),
        (tr("Run"), execution.status.value.replace("_", " ").capitalize()),
        (tr("Scientific review"), REVIEW_TEXT.get(run.review_status, str(run.review_status))),
        (tr("Engine"), runtime.get("version_string") or execution.engine),
        (tr("R environment"), runtime.get("lock_status") or tr("not recorded")),
        (tr("Dataset version"), config.dataset_version_id),
        (tr("Created"), run.created_at),
    ]
    return Details(tr("Analysis"), run.name, tuple(rows))


def graph_details(info: GraphInfo) -> Details:
    spec = info.spec
    linked = (
        tr(
            "Analysis {analysis_id}, revision {revision}",
            analysis_id=spec.analysis.analysis_id,
            revision=spec.analysis.revision,
        )
        if spec.analysis is not None
        else tr("None (drawn from the data only)")
    )
    shown = tr("Series") if spec.is_xy else tr("Groups")
    second = ((tr("Side by side"), ", ".join(spec.series_levels)),) if spec.is_grouped else ()
    if spec.graph_type is GraphType.HEATMAP:
        shown, second = tr("Columns"), ((tr("Rows"), ", ".join(spec.series_levels)),)
    levels = ((shown, ", ".join(spec.levels) or tr("None")), *second)
    if spec.graph_type is GraphType.HISTOGRAM:  # one column of values, without groups
        levels = ((tr("Values"), spec.axes.x_label),)
    if spec.graph_type is GraphType.TIME_COURSE:  # each unit at every time
        levels = ((tr("Times"), ", ".join(spec.levels)),)
        if spec.series_levels:
            levels += ((tr("Treatments"), ", ".join(spec.series_levels)),)
    rows = (
        (tr("Type"), GRAPH_TYPE_LABELS.get(spec.graph_type, str(spec.graph_type))),
        *levels,
        (tr("Statistics from"), linked),
        (tr("Dataset version"), spec.dataset_version_id),
        (tr("Saved revision"), str(info.revision)),
        (tr("Updated"), info.updated_at),
    )
    return Details(tr("Graph"), info.name, rows)


def figure_details(info: FigureInfo) -> Details:
    rows = (
        (
            tr("Page"),
            tr(
                "{width_mm:g} × {height_mm:g} mm",
                width_mm=info.page.width_mm,
                height_mm=info.page.height_mm,
            ),
        ),
        (tr("Objects"), str(len(info.objects))),
        (tr("Graphs shown"), str(len(info.graph_ids()))),
        (tr("Saved revision"), str(info.revision)),
        (tr("Updated"), info.updated_at),
    )
    return Details(tr("Figure"), info.name, rows)


def report_details(info: ReportInfo) -> Details:
    blocks = info.spec.blocks
    results = {b.analysis for b in blocks if b.analysis is not None}
    edited = sum(b.edited for b in blocks)
    rows = (
        (tr("Title"), info.spec.title),
        (tr("Page"), info.spec.page_size),
        (tr("Blocks"), str(len(blocks))),
        (tr("Results shown"), str(len(results))),
        (tr("Graphs and figures"), str(sum(b.kind in PICTURE_KINDS for b in blocks))),
        (tr("Drafts edited by you"), str(edited)),
        (tr("Saved revision"), str(info.revision)),
        (tr("Updated"), info.updated_at),
    )
    return Details(tr("Report"), info.name, rows)


class Inspector(QScrollArea):
    """Right-hand pane listing the stored details of the selected item."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inspectorScroll")
        self.setWidgetResizable(True)
        self.setAccessibleName(tr("Inspector"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.details: Details | None = None
        self.clear()

    def _reset(self) -> QVBoxLayout:
        body = QWidget()
        body.setObjectName("inspector")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(1)
        self.setWidget(body)
        return layout

    def clear(self, message: str = tr("Select an item to see its details.")) -> None:
        self.details = None
        layout = self._reset()
        empty = plain_label(message)
        empty.setObjectName("inspectorEmpty")
        empty.setWordWrap(True)
        layout.addWidget(empty)
        layout.addStretch(1)

    def show_details(self, details: Details) -> None:
        self.details = details
        layout = self._reset()
        heading = ((details.kind.upper(), "inspectorKind"), (details.title, "inspectorTitle"))
        for text, name in heading:
            label = plain_label(text)
            label.setObjectName(name)
            label.setWordWrap(True)
            layout.addWidget(label)
        for caption, value in details.rows:
            for text, name in ((caption, "inspectorLabel"), (value, "inspectorValue")):
                label = plain_label(text)
                label.setObjectName(name)
                label.setWordWrap(True)
                if name == "inspectorValue":
                    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                layout.addWidget(label)
        layout.addStretch(1)
