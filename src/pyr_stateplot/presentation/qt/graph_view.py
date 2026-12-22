"""Graph editor: options on the left, the drawn graph and its legend on the right."""

from __future__ import annotations

import dataclasses
import html
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.graph_service import PREVIEW_DPI, GraphPreview, GraphService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.dataset import ColumnInfo, DatasetVersionInfo, DataType
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.graph import (
    GRAPH_TYPE_LABELS,
    MEAN_TYPES,
    XY_TYPES,
    AnnotationKind,
    AnnotationSpec,
    AxisScale,
    AxisSpec,
    BinSpec,
    Centre,
    ColourAxis,
    ColourScale,
    ErrorBar,
    FitDisplay,
    GraphInfo,
    GraphSpec,
    GraphStyle,
    GraphType,
    Palette,
    linked_types,
)
from pyr_stateplot.domain.graph_options import COLOUR_SCALE_LABELS, DIVERGING
from pyr_stateplot.domain.graphics import GraphicIssue
from pyr_stateplot.domain.linear_regression import RegressionResult
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.export_dialog import ExportDialog
from pyr_stateplot.presentation.qt.keyboard import PaneSplitter, read_only_text
from pyr_stateplot.presentation.qt.own_colours import STARTING_COLOURS, OwnColours
from pyr_stateplot.presentation.qt.plain_text import plain_label, rich_label
from pyr_stateplot.presentation.texts import tr

PREVIEW_DELAY_MS = 200
CENTRE_LABELS = {Centre.NONE: tr("None"), Centre.MEAN: tr("Mean"), Centre.MEDIAN: tr("Median")}
ERROR_LABELS = {
    ErrorBar.NONE: tr("None"),
    ErrorBar.CI: tr("Confidence interval of the mean"),
    ErrorBar.SD: tr("Standard deviation"),
    ErrorBar.SEM: tr("Standard error of the mean"),
}
SCALE_LABELS = {AxisScale.LINEAR: tr("Linear"), AxisScale.LOG10: tr("Logarithmic")}
FIT_LABELS = {
    FitDisplay.NONE: tr("None"),
    FitDisplay.LINE: tr("Regression line"),
    FitDisplay.LINE_CI: tr("Regression line with confidence band"),
}
DATASET_TYPES = (
    GraphType.STRIP,
    GraphType.BOX,
    GraphType.PAIRED,
    GraphType.SCATTER,
    GraphType.LINE,
    GraphType.HISTOGRAM,
    GraphType.HEATMAP,
)
OWN_OPTIONS = (GraphType.HISTOGRAM, GraphType.HEATMAP)  # cannot become another type
ALWAYS_POINTS = (GraphType.STRIP, GraphType.SCATTER, GraphType.PAIRED)
DATASET_HINTS = {
    GraphType.LINE: tr(
        "Lines join the values of each series in order of the horizontal axis. "
        "Choose the column that separates them, for example the subject; values are never averaged."
    ),
    GraphType.PAIRED: tr(
        "A line joins the two values of each pair. Choose the column that says "
        "which values belong together, for example the subject."
    ),
    GraphType.HISTOGRAM: tr(
        "Bars count how many values fall in bins of equal width. The width can "
        "be changed afterwards."
    ),
    GraphType.HEATMAP: tr(
        "Each cell shows one value as a colour; values are never averaged. "
        "Colours are read less exactly than positions, so use a line graph or print the values "
        "when exact numbers matter. If the values stand in several columns, reshape the data first."
    ),
}
PALETTE_LABELS = {
    Palette.SINGLE: tr("One colour"),
    Palette.OKABE_ITO: tr("Okabe–Ito (up to 4 groups)"),
    Palette.GREYS: tr("Greys (up to 4 groups)"),
    Palette.OWN: tr("Own colours (up to 4)"),
}


def issues_html(issues: tuple[GraphicIssue, ...] | list[GraphicIssue]) -> str:
    lines = []
    for issue in issues:
        error = issue.severity is Severity.ERROR
        colour, word = ("#b00020", tr("Error")) if error else ("#9a6700", tr("Warning"))
        action = f" — {issue.user_action}" if issue.user_action else ""
        lines.append(
            f"<span style='color:{colour}'><b>{word}:</b> "
            f"{html.escape(issue.message + action)}</span>"
        )
    return "<br>".join(lines)


def _combo(labels: dict[Any, str]) -> QComboBox:
    combo = QComboBox()
    for value, label in labels.items():
        combo.addItem(label, str(value))
    return combo


def _choose(combo: QComboBox, value: Any) -> None:
    combo.setCurrentIndex(max(0, combo.findData(str(value))))


class LimitError(ValueError):
    pass


class NewDatasetGraphDialog(QDialog):
    """Columns for a graph of raw values that is not linked to an analysis."""

    def __init__(self, version: DatasetVersionInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("New graph from dataset"))
        form = QFormLayout(self)
        form.addRow(
            tr("Dataset"), plain_label(f"{version.dataset_name} (v{version.version_number})")
        )
        self._version = version
        self._form = form
        self.kind = _combo({t: GRAPH_TYPE_LABELS[t] for t in DATASET_TYPES})
        self.x = QComboBox()
        self.y = QComboBox()
        self.series = QComboBox()
        self.series.addItem(tr("None"), None)
        for column in version.columns:
            self.series.addItem(column.name, column.column_id)
        self.colour = QComboBox()
        self._fill(self.colour, "outcome", numeric=True)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        form.addRow(tr("Graph"), self.kind)
        form.addRow(tr("Groups"), self.x)
        form.addRow(tr("Values"), self.y)
        form.addRow(tr("Series"), self.series)
        form.addRow(tr("Colour"), self.colour)
        form.addRow(self.hint)
        self.problem = QLabel(tr("Choose a different column for each of these."))
        self.problem.setWordWrap(True)
        form.addRow(self.problem)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.kind.currentIndexChanged.connect(lambda _i: self._kind_changed())
        for combo in (self.x, self.y, self.series, self.colour):
            combo.currentIndexChanged.connect(lambda _i: self._check())
        self._kind_changed()

    @staticmethod
    def _numeric(column: ColumnInfo) -> bool:
        return column.data_type in (DataType.INT64, DataType.FLOAT64)

    def _fill(self, combo: QComboBox, role: str, *, numeric: bool) -> None:
        """The columns that suit; the chosen one is kept, else the one with the usual role."""
        chosen = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        usual = 0
        for column in self._version.columns:
            if numeric and not self._numeric(column):
                continue
            if str(column.role or "") == role:
                usual = combo.count()
            combo.addItem(column.name, column.column_id)
        found = combo.findData(chosen) if chosen is not None else -1
        combo.setCurrentIndex(found if found >= 0 else min(usual, combo.count() - 1))
        combo.blockSignals(False)

    def _kind_changed(self) -> None:
        """Show the columns that the type needs; axes with a scale need numbers."""
        kind = GraphType(self.kind.currentData())
        xy, heatmap, histogram = (
            kind in XY_TYPES, kind is GraphType.HEATMAP, kind is GraphType.HISTOGRAM,
        )  # fmt: skip
        self._fill(self.x, "outcome" if histogram else "group", numeric=xy or histogram)
        self._fill(self.y, "outcome", numeric=not heatmap)
        if heatmap:  # start with three different columns where there are three
            self._avoid(self.x, self.colour)
            self._avoid(self.y, self.colour, self.x)
        elif not histogram:
            self._avoid(self.x, self.y)
        names = {
            self.x: tr("Values") if histogram else tr("Columns") if heatmap
            else tr("Horizontal") if xy else tr("Groups"),
            self.y: tr("Rows") if heatmap else tr("Vertical") if xy else tr("Values"),
            self.series: tr("Pair") if kind is GraphType.PAIRED else tr("Series"),
        }  # fmt: skip
        for combo, name in names.items():
            self._form.labelForField(combo).setText(name)
        self._form.setRowVisible(self.y, not histogram)
        self._form.setRowVisible(self.series, xy or kind is GraphType.PAIRED)
        self._form.setRowVisible(self.colour, heatmap)
        self.hint.setText(DATASET_HINTS.get(kind, ""))
        self._form.setRowVisible(self.hint, kind in DATASET_HINTS)
        self._check()

    @staticmethod
    def _avoid(combo: QComboBox, *others: QComboBox) -> None:
        """Move on to the first column that the others do not use, if there is one."""
        used = {other.currentData() for other in others}
        if combo.currentData() in used:
            free = (i for i in range(combo.count()) if combo.itemData(i) not in used)
            combo.setCurrentIndex(next(free, combo.currentIndex()))

    def _check(self) -> None:
        columns = [self.x.currentData()]
        if self.y_column() != "":
            columns.append(self.y_column())
        if GraphType(self.kind.currentData()) is GraphType.HEATMAP:
            columns.append(self.colour_column())
        if self.series_column() is not None:
            columns.append(self.series_column())
        elif GraphType(self.kind.currentData()) is GraphType.PAIRED:
            columns.append(None)  # the pair is needed
        chosen = [c for c in columns if c is not None]
        repeated = len(set(chosen)) < len(chosen)
        self._form.setRowVisible(self.problem, repeated)
        ready = None not in columns and not repeated
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(ready)

    def y_column(self) -> str | None:
        """Empty for a histogram, which has no second column."""
        histogram = GraphType(self.kind.currentData()) is GraphType.HISTOGRAM
        return "" if histogram else self.y.currentData()

    def colour_column(self) -> str | None:
        heatmap = GraphType(self.kind.currentData()) is GraphType.HEATMAP
        return self.colour.currentData() if heatmap else None

    def series_column(self) -> str | None:
        if GraphType(self.kind.currentData()) not in (*XY_TYPES, GraphType.PAIRED):
            return None
        return self.series.currentData()


class GraphPanel(QWidget):
    saved = Signal(str)
    changed = Signal()

    def __init__(self, service: GraphService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._session: ProjectSession | None = None
        self._base: GraphSpec | None = None
        self._saved: tuple[str, GraphSpec] | None = None
        self.graph_id: str | None = None
        self._run: AnalysisRun | None = None
        self._has_fit = False  # the linked result is a regression
        self._generation = 0
        self._preview_task: background.BackgroundTask | None = None
        self._loading = False
        self.last_preview: GraphPreview | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self._render)

        layout = QHBoxLayout(self)
        splitter = PaneSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter)
        options = QWidget()
        form = QFormLayout(options)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.name = QLineEdit()
        self.source = plain_label()
        self.source.setWordWrap(True)
        self.kind = _combo(GRAPH_TYPE_LABELS)
        self.points = QCheckBox(tr("Show every value"))
        self.centre = _combo(CENTRE_LABELS)
        self.error_bar = _combo(ERROR_LABELS)
        self.fit = _combo(FIT_LABELS)
        self.x_label = QLineEdit()
        self.y_label = QLineEdit()
        self.y_scale = _combo(SCALE_LABELS)
        self.y_min = QLineEdit()
        self.y_max = QLineEdit()
        self.x_scale = _combo(SCALE_LABELS)
        self.x_min = QLineEdit()
        self.x_max = QLineEdit()
        self.x_step, self.y_step = QLineEdit(), QLineEdit()
        self.bin_width, self.bin_start = QLineEdit(), QLineEdit()
        self.colour_low, self.colour_high = QLineEdit(), QLineEdit()
        for edit in (
            self.y_min, self.y_max, self.x_min, self.x_max, self.x_step, self.y_step,
            self.bin_width, self.bin_start, self.colour_low, self.colour_high,
        ):  # fmt: skip
            edit.setPlaceholderText(tr("automatic"))
        self.x_line, self.y_line = QLineEdit(), QLineEdit()
        self.x_line_label, self.y_line_label = QLineEdit(), QLineEdit()
        for edit in (self.x_line, self.y_line):
            edit.setPlaceholderText(tr("none"))
        for edit in (self.x_line_label, self.y_line_label):
            edit.setPlaceholderText(tr("for example: detection limit"))
        self.grid = QCheckBox(tr("Show grid lines"))
        self.colour_scale = _combo(COLOUR_SCALE_LABELS)
        self.colour_centre = QLineEdit()
        self.colour_label = QLineEdit()
        self.own_colours = OwnColours()
        self.width = self._spin(20, 400, " mm")
        self.height = self._spin(20, 400, " mm")
        self.font_size = self._spin(4, 36, " pt", 0.5)
        self.point_size = self._spin(0.5, 20, " pt", 0.5)
        self.palette = _combo(PALETTE_LABELS)
        self.overall = QCheckBox(tr("Show the overall test"))
        self.pairs = QListWidget()
        self.pairs.setMaximumHeight(110)
        self.revision_button = QPushButton()
        self.revision_button.setVisible(False)
        self.revision_button.clicked.connect(self.use_latest_revision)
        self.swap_button = QPushButton(tr("Swap Factors"))
        self.swap_button.setToolTip(tr("Put the other factor along the horizontal axis"))
        self.swap_button.clicked.connect(self.swap_factors)
        for label, widget in (
            (tr("Name"), self.name),
            ("", self.revision_button),
            (tr("Graph"), self.kind),
            ("", self.swap_button),
            (tr("Values"), self.points),
            (tr("Centre"), self.centre),
            (tr("Error bars"), self.error_bar),
            (tr("Fitted line"), self.fit),
            (tr("Group label"), self.x_label),
            (tr("Horizontal axis"), self.x_scale),
            (tr("Axis from"), self.x_min),
            (tr("Axis to"), self.x_max),
            (tr("Tick every"), self.x_step),
            (tr("Line at"), self.x_line),
            (tr("Line label"), self.x_line_label),
            (tr("Bin width"), self.bin_width),
            (tr("First bin at"), self.bin_start),
            (tr("Value label"), self.y_label),
            (tr("Value axis"), self.y_scale),
            (tr("Axis from"), self.y_min),
            (tr("Axis to"), self.y_max),
            (tr("Tick every"), self.y_step),
            (tr("Line at"), self.y_line),
            (tr("Line label"), self.y_line_label),
            (tr("Grid"), self.grid),
            (tr("Colour scale"), self.colour_scale),
            (tr("Colour label"), self.colour_label),
            (tr("Colours from"), self.colour_low),
            (tr("Colours to"), self.colour_high),
            (tr("Centre at"), self.colour_centre),
            (tr("Width"), self.width),
            (tr("Height"), self.height),
            (tr("Text size"), self.font_size),
            (tr("Point size"), self.point_size),
            (tr("Colours"), self.palette),
            ("", self.own_colours),
            (tr("Test"), self.overall),
            (tr("p-values"), self.pairs),
        ):
            form.addRow(label, widget)
        self.save_button = QPushButton(tr("Save Graph"))
        self.save_button.clicked.connect(lambda: self.save())
        self.export_button = QPushButton(tr("Export…"))
        self.export_button.clicked.connect(lambda: self.export_dialog().exec())
        row = QHBoxLayout()
        row.addWidget(self.save_button)
        row.addWidget(self.export_button)
        form.addRow(row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(options)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # it follows its controls
        scroll.setMinimumWidth(330)
        splitter.addWidget(scroll)

        view = QWidget()
        view_layout = QVBoxLayout(view)
        self.banner = rich_label(tr("No graph selected"))
        self.banner.setWordWrap(True)
        view_layout.addWidget(self.source)
        view_layout.addWidget(self.banner)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image_scroll = QScrollArea()
        image_scroll.setWidgetResizable(True)
        image_scroll.setWidget(self.image)
        image_scroll.setAccessibleName(tr("Graph"))
        view_layout.addWidget(image_scroll, 1)
        view_layout.addWidget(QLabel(tr("<b>Draft figure legend</b>")))
        self.legend = read_only_text()
        self.legend.setAccessibleName(tr("Draft figure legend"))
        self.legend.setMaximumHeight(110)
        view_layout.addWidget(self.legend)
        self.copy_button = QPushButton(tr("Copy legend"))
        self.copy_button.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(self.legend.toPlainText())
        )
        view_layout.addWidget(self.copy_button)
        splitter.addWidget(view)
        splitter.setStretchFactor(1, 1)
        self._options = options
        self._form = form

        self.name.textChanged.connect(lambda _t: self._update_buttons())
        for edit in (
            self.x_label, self.y_label, self.y_min, self.y_max, self.x_min, self.x_max,
            self.x_step, self.y_step, self.x_line, self.y_line, self.x_line_label,
            self.y_line_label, self.bin_width, self.bin_start, self.colour_low, self.colour_high,
            self.colour_centre, self.colour_label,
        ):  # fmt: skip
            edit.textChanged.connect(lambda _t: self._edited())
        for combo in (
            self.kind, self.centre, self.error_bar, self.y_scale, self.palette, self.fit,
            self.x_scale, self.colour_scale,
        ):  # fmt: skip
            combo.currentIndexChanged.connect(lambda _i: self._edited())
        for spin in (self.width, self.height, self.font_size, self.point_size):
            spin.valueChanged.connect(lambda _v: self._edited())
        self.own_colours.changed.connect(self._edited)
        for box in (self.points, self.overall, self.grid):
            box.toggled.connect(lambda _on: self._edited())
        self.pairs.itemChanged.connect(lambda _i: self._edited())
        self.clear()

    @staticmethod
    def _spin(low: float, high: float, suffix: str, step: float = 1.0) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(1)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        return spin

    # -------------------------------------------------------------------- open
    @property
    def busy(self) -> bool:
        """A preview is being drawn or is about to be."""
        return self._preview_task is not None or self._timer.isActive()

    @property
    def has_graph(self) -> bool:
        return self._base is not None

    @property
    def dirty(self) -> bool:
        if self._base is None:
            return False
        try:
            return self._saved != (self.name.text().strip(), self.current_spec())
        except LimitError:
            return True

    def clear(self) -> None:
        self._timer.stop()
        self._generation += 1
        self._preview_task = None
        self._base = self._saved = self._session = self._run = None
        self.graph_id = None
        self._has_fit = False
        self.last_preview = None
        self._options.setEnabled(False)
        self.image.clear()
        self.legend.clear()
        self.banner.setText(tr("No graph selected"))

    def open_graph(self, session: ProjectSession, info: GraphInfo) -> None:
        self._load(session, info.name, info.spec)
        self.graph_id = info.graph_id
        self._saved = (info.name, info.spec)
        self._update_buttons()

    def open_new(self, session: ProjectSession, name: str, spec: GraphSpec) -> None:
        """Show an unsaved graph."""
        self._load(session, name, spec)
        self._update_buttons()

    def _load(self, session: ProjectSession, name: str, spec: GraphSpec) -> None:
        self.clear()
        self._session = session
        self._base = spec
        self._loading = True
        try:
            self.name.setText(name)
            self.source.setText("")
            _choose(self.kind, spec.graph_type)
            self._enable_kinds(spec, None)
            _choose(self.fit, spec.fit)
            self.points.setChecked(spec.show_points)
            _choose(self.centre, spec.centre)
            _choose(self.error_bar, spec.error_bar)
            self.x_label.setText(spec.axes.x_label)
            self.y_label.setText(spec.axes.y_label)
            _choose(self.y_scale, spec.axes.y_scale)
            _choose(self.x_scale, spec.axes.x_scale)
            for edit, number in (
                (self.y_min, spec.axes.y_min), (self.y_max, spec.axes.y_max),
                (self.x_min, spec.axes.x_min), (self.x_max, spec.axes.x_max),
                (self.x_step, spec.axes.x_step), (self.y_step, spec.axes.y_step),
                (self.x_line, spec.axes.x_line), (self.y_line, spec.axes.y_line),
                (self.bin_width, spec.bins.width), (self.bin_start, spec.bins.start),
                (self.colour_low, spec.colour.low), (self.colour_high, spec.colour.high),
                (self.colour_centre, spec.colour.centre),
            ):  # fmt: skip
                edit.setText("" if number is None else f"{number!r}")
            self.x_line_label.setText(spec.axes.x_line_label)
            self.y_line_label.setText(spec.axes.y_line_label)
            self.colour_label.setText(spec.colour.label)
            self.grid.setChecked(spec.axes.grid)
            _choose(self.colour_scale, spec.colour.scale)
            self.own_colours.set_colours(spec.style.colours or STARTING_COLOURS)
            self.width.setValue(spec.style.width_mm)
            self.height.setValue(spec.style.height_mm)
            self.font_size.setValue(spec.style.font_size_pt)
            self.point_size.setValue(spec.style.point_size_pt)
            _choose(self.palette, spec.style.palette)
            self.overall.setChecked(
                any(a.kind is AnnotationKind.OVERALL_TEST for a in spec.annotations)
            )
            self.overall.setEnabled(spec.analysis is not None)
            self.pairs.clear()
            self.pairs.setEnabled(spec.analysis is not None)
        finally:
            self._loading = False
        self._options.setEnabled(True)
        self._sync_options()
        self._render()

    # ------------------------------------------------------------------ options
    def _enable_kinds(self, spec: GraphSpec, run: AnalysisRun | None) -> None:
        """Only types that can show the same columns and the same result can be chosen."""
        if spec.graph_type in OWN_OPTIONS:
            suitable = (spec.graph_type,)
        elif run is not None:
            suitable = linked_types(run.configuration)
        elif spec.is_grouped:
            suitable = MEAN_TYPES
        elif spec.graph_type is GraphType.PAIRED:
            suitable = (GraphType.PAIRED,)
        elif spec.is_xy:
            suitable = XY_TYPES if spec.analysis is None else (GraphType.SCATTER,)
        else:  # a linked graph offers its other types once the result is loaded
            suitable = (GraphType.STRIP, GraphType.BOX)
        model = self.kind.model()
        for kind in GraphType:
            enabled = kind in suitable or kind is spec.graph_type
            model.item(self.kind.findData(str(kind))).setEnabled(enabled)

    def _sync_options(self) -> None:
        """Only options that mean something for the chosen graph can be changed."""
        kind = GraphType(self.kind.currentData())
        linked = self._base is not None and self._base.analysis is not None
        xy = kind in XY_TYPES
        paired = kind is GraphType.PAIRED
        histogram, heatmap = kind is GraphType.HISTOGRAM, kind is GraphType.HEATMAP
        groups = not (xy or paired or histogram or heatmap)
        time = kind is GraphType.TIME_COURSE  # no test: a description over time
        grouped = self._base is not None and self._base.is_grouped
        x_log, y_log = (c.currentData() == "log10" for c in (self.x_scale, self.y_scale))
        own = self.palette.currentData() == str(Palette.OWN)
        for widgets, shown in (
            ((self.centre, self.error_bar), groups),
            ((self.pairs,), groups and not grouped and not time),
            ((self.swap_button,), grouped),
            ((self.points,), not histogram),
            ((self.overall,), not histogram and not heatmap and not time),
            ((self.x_scale,), xy),
            ((self.x_min, self.x_max, self.x_step, self.x_line, self.x_line_label),
             xy or histogram),
            ((self.bin_width, self.bin_start), histogram),
            ((self.y_scale,), not histogram and not heatmap),
            ((self.y_min, self.y_max, self.y_step, self.y_line, self.y_line_label, self.grid,
              self.point_size, self.palette), not heatmap),
            ((self.colour_scale, self.colour_label, self.colour_low, self.colour_high), heatmap),
            ((self.colour_centre,),
             heatmap and ColourScale(self.colour_scale.currentData()) in DIVERGING),
            ((self.own_colours,), own and not heatmap),
        ):  # fmt: skip
            for widget in widgets:
                self._form.setRowVisible(widget, shown)
        self._form.setRowVisible(self.point_size, not histogram and not heatmap)
        self.x_step.setEnabled(not (xy and x_log))  # ticks of a logarithmic axis are powers
        self.y_step.setEnabled(not y_log or kind is GraphType.BAR or histogram)
        self.x_line_label.setEnabled(bool(self.x_line.text().strip()))
        self.y_line_label.setEnabled(bool(self.y_line.text().strip()))
        self.points.setText(
            tr("Print the values")
            if heatmap
            else tr("Show each unit's curve")
            if time
            else tr("Show every value")
        )
        fitted = self._base is not None and self._base.fit is not FitDisplay.NONE
        self._form.setRowVisible(self.fit, kind is GraphType.SCATTER and (fitted or self._has_fit))
        self._form.labelForField(self.x_label).setText(
            tr("Column label")
            if heatmap
            else tr("Horizontal label")
            if xy or histogram
            else tr("Time label")
            if time
            else tr("Group label")
        )
        self._form.labelForField(self.y_label).setText(
            tr("Row label")
            if heatmap
            else tr("Vertical label")
            if xy or histogram
            else tr("Value label")
        )
        result = xy or paired
        self._form.labelForField(self.overall).setText(tr("Result") if result else tr("Test"))
        self.overall.setText(
            tr("Show the stored result")
            if result
            else tr("Show the stored tests")
            if grouped
            else tr("Show the overall test")
        )
        self._form.labelForField(self.y_scale).setText(
            tr("Vertical axis") if xy else tr("Value axis")
        )
        self.points.setEnabled(kind not in ALWAYS_POINTS)
        self.y_scale.setEnabled(kind is not GraphType.BAR)  # bars start at zero
        self.centre.setEnabled(kind not in MEAN_TYPES)
        mean = kind in MEAN_TYPES or self.centre.currentData() == str(Centre.MEAN)
        self.error_bar.setEnabled(linked and mean and kind is not GraphType.BOX)

    @staticmethod
    def _limit(edit: QLineEdit) -> float | None:
        if not edit.isEnabledTo(edit.parentWidget()):  # it does not apply to this axis
            return None
        text = edit.text().strip().replace(",", ".").replace("−", "-")
        if not text:
            return None
        try:
            return float(text)
        except ValueError as exc:
            raise LimitError(tr("{typed!r} is not a number", typed=edit.text())) from exc

    def _annotations(self) -> tuple[AnnotationSpec, ...]:
        assert self._base is not None
        reference = self._base.analysis
        if reference is None:
            return ()
        found = []
        if self.overall.isChecked():
            found.append(AnnotationSpec(AnnotationKind.OVERALL_TEST, reference))
        if self._run is None:  # the list of comparisons has not been loaded yet
            found += [a for a in self._base.annotations if a.kind is AnnotationKind.PAIRWISE_P]
            return tuple(found)
        for i in range(self.pairs.count()):
            item = self.pairs.item(i)
            if item.checkState() is Qt.CheckState.Checked:
                a, b = item.data(Qt.ItemDataRole.UserRole)
                found.append(AnnotationSpec(AnnotationKind.PAIRWISE_P, reference, a, b))
        return tuple(found)

    def current_spec(self) -> GraphSpec:
        """The specification the options describe. Raises :class:`LimitError`."""
        assert self._base is not None
        kind = GraphType(self.kind.currentData())
        centre = Centre(self.centre.currentData())
        error_bar = ErrorBar(self.error_bar.currentData())
        if kind in MEAN_TYPES:
            centre = Centre.MEAN
        if not self.error_bar.isEnabled():
            error_bar = ErrorBar.NONE
        histogram, heatmap = kind is GraphType.HISTOGRAM, kind is GraphType.HEATMAP
        if kind in (*XY_TYPES, GraphType.PAIRED, *OWN_OPTIONS):
            centre, error_bar = Centre.NONE, ErrorBar.NONE
        axes = AxisSpec(self.x_label.text().strip(), self.y_label.text().strip())
        if kind in XY_TYPES or histogram:
            line = self._limit(self.x_line)
            axes = dataclasses.replace(
                axes,
                x_scale=AxisScale.LINEAR if histogram else AxisScale(self.x_scale.currentData()),
                x_min=self._limit(self.x_min),
                x_max=self._limit(self.x_max),
                x_step=self._limit(self.x_step),
                x_line=line,
                x_line_label="" if line is None else self.x_line_label.text().strip(),
            )
        if not heatmap:
            line = self._limit(self.y_line)
            linear = histogram or kind is GraphType.BAR  # both start at zero
            axes = dataclasses.replace(
                axes,
                y_scale=AxisScale.LINEAR if linear else AxisScale(self.y_scale.currentData()),
                y_min=self._limit(self.y_min),
                y_max=self._limit(self.y_max),
                y_step=self._limit(self.y_step),
                y_line=line,
                y_line_label="" if line is None else self.y_line_label.text().strip(),
                grid=self.grid.isChecked(),
            )
        palette = Palette.SINGLE if heatmap else Palette(self.palette.currentData())
        points = self.points.isChecked() or kind in ALWAYS_POINTS
        spec = dataclasses.replace(
            self._base,
            graph_type=kind,
            show_points=points and not histogram,
            fit=FitDisplay(self.fit.currentData())
            if kind is GraphType.SCATTER
            else FitDisplay.NONE,
            centre=centre,
            error_bar=error_bar,
            axes=axes,
            style=GraphStyle(
                width_mm=self.width.value(),
                height_mm=self.height.value(),
                font_size_pt=self.font_size.value(),
                point_size_pt=self.point_size.value(),
                palette=palette,
                colours=self.own_colours.colours() if palette is Palette.OWN else (),
            ),
            annotations=self._annotations(),
        )
        if histogram:
            bins = BinSpec(self._limit(self.bin_width), self._limit(self.bin_start))
            return dataclasses.replace(spec, bins=bins)
        if heatmap:
            scale = ColourScale(self.colour_scale.currentData())
            centre_at = self._limit(self.colour_centre) if scale in DIVERGING else None
            colour = ColourAxis(
                scale,
                self._limit(self.colour_low),
                self._limit(self.colour_high),
                centre_at or 0.0,
                self.colour_label.text().strip(),
            )
            return dataclasses.replace(spec, colour=colour)
        return spec

    def _edited(self) -> None:
        if self._loading or self._base is None:
            return
        self._sync_options()
        self._update_buttons()
        self._timer.start()

    def _update_buttons(self) -> None:
        dirty = self.dirty
        self.save_button.setEnabled(self._base is not None and dirty)
        self.export_button.setEnabled(self.graph_id is not None and not dirty)
        self.export_button.setToolTip("" if not dirty else tr("Save the graph before exporting it"))
        self.changed.emit()

    # ------------------------------------------------------------------ preview
    def _render(self) -> None:
        if self._base is None or self._session is None:
            return
        self._generation += 1
        generation, session = self._generation, self._session
        try:
            spec = self.current_spec()
        except LimitError as exc:
            self.banner.setText(f"<span style='color:#b00020'>{html.escape(str(exc))}</span>")
            return
        ratio = self.devicePixelRatioF()  # sharp on high-density screens
        dpi = round(PREVIEW_DPI * ratio)
        task = background.BackgroundTask(
            lambda _p, _c: self._service.preview(session, spec, dpi=dpi)
        )
        task.signals.succeeded.connect(lambda result: self._rendered(generation, result, ratio))
        task.signals.failed.connect(lambda exc: self._render_failed(generation, exc))
        self._preview_task = task
        background.start(task)

    def _rendered(self, generation: int, preview: GraphPreview, ratio: float) -> None:
        if generation != self._generation:
            return
        self._preview_task = None
        self.last_preview = preview
        resolved = preview.resolved
        if self._run is None and resolved.run is not None and resolved.run.result is not None:
            self._fill_pairs(resolved.run)
            self._enable_kinds(resolved.spec, resolved.run)
            self._has_fit = isinstance(resolved.run.result, RegressionResult)
            self._sync_options()
        version, run = resolved.version, resolved.run
        source = f"{version.dataset_name} (v{version.version_number})" if version else ""
        if run is not None:
            source += tr(
                " · {run_name}, revision {revision}", run_name=run.name, revision=run.revision
            )
        elif resolved.spec.analysis is None:
            source += tr(" · not linked to an analysis")
        self.source.setText(source)
        latest = resolved.latest_result_revision
        self.revision_button.setVisible(resolved.stale)
        if resolved.stale:
            self.revision_button.setText(tr("Use Revision {latest}", latest=latest))
        text = issues_html(resolved.result.issues)
        notes = "<br>".join(html.escape(n) for n in resolved.result.notes)
        self.banner.setText("<br>".join(t for t in (text, notes) if t) or tr("Ready"))
        if preview.png is None:
            self.image.setText(tr("The graph cannot be drawn. See the message above."))
        else:
            pixmap = QPixmap()
            pixmap.loadFromData(preview.png, "PNG")
            pixmap.setDevicePixelRatio(ratio)
            self.image.setPixmap(pixmap)
        self.legend.setPlainText(resolved.legend)
        self._update_buttons()

    def _render_failed(self, generation: int, exc: BaseException) -> None:
        if generation != self._generation:
            return
        self._preview_task = None
        action = getattr(exc, "user_action", None)
        message = html.escape(f"{exc}" + (f" — {action}" if action else ""))
        self.banner.setText(f"<span style='color:#b00020'>{message}</span>")
        self.image.setText(tr("The graph cannot be drawn. See the message above."))

    def _fill_pairs(self, run: AnalysisRun) -> None:
        assert self._base is not None and run.result is not None
        shown = {
            (a.group_a, a.group_b)
            for a in self._base.annotations
            if a.kind is AnnotationKind.PAIRWISE_P
        }
        self._loading = True
        try:
            self.pairs.clear()
            for c in getattr(run.result, "comparisons", ()):  # none for two variables
                item = QListWidgetItem(f"{c.group_b} − {c.group_a}")
                item.setData(Qt.ItemDataRole.UserRole, (c.group_a, c.group_b))
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                checked = (c.group_a, c.group_b) in shown
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                self.pairs.addItem(item)
        finally:
            self._loading = False
        self._run = run

    def swap_factors(self) -> None:
        """Put the other factor of a two-way graph along the horizontal axis."""
        if self._base is None or self._session is None:
            return
        try:
            spec = self._service.swap_factors(self._session, self.current_spec())
        except (ProjectError, LimitError) as exc:
            self.banner.setText(f"<span style='color:#b00020'>{html.escape(str(exc))}</span>")
            return
        self._base = spec
        self._loading = True
        try:
            self.x_label.setText(spec.axes.x_label)
        finally:
            self._loading = False
        self._update_buttons()
        self._render()

    def use_latest_revision(self) -> None:
        """Link the graph to the newest result of its analysis."""
        if self._base is None or self._session is None:
            return
        try:
            spec = self._service.use_revision(self._session, self.current_spec())
        except (ProjectError, LimitError) as exc:
            self.banner.setText(f"<span style='color:#b00020'>{html.escape(str(exc))}</span>")
            return
        self._base = dataclasses.replace(
            self._base, analysis=spec.analysis, annotations=spec.annotations
        )
        self._update_buttons()
        self._render()

    # ------------------------------------------------------------ save and export
    def save(self) -> bool:
        if self._session is None or self._base is None:
            return False
        try:
            spec = self.current_spec()
            info = self._service.save(self._session, self.name.text(), spec, self.graph_id)
        except (ProjectError, LimitError) as exc:  # nothing was stored
            action = getattr(exc, "user_action", None)
            message = html.escape(f"{exc}" + (f" — {action}" if action else ""))
            self.banner.setText(f"<span style='color:#b00020'>{message}</span>")
            return False
        self.graph_id = info.graph_id
        self._base = info.spec
        self._saved = (info.name, info.spec)
        self._update_buttons()
        self.saved.emit(info.graph_id)
        return True

    def export_dialog(self) -> ExportDialog:
        """The export dialog for the saved graph; the caller shows it."""
        assert self._session is not None and self.graph_id is not None
        session, graph_id = self._session, self.graph_id
        return ExportDialog(
            tr("Export graph"),
            lambda formats, dpi, accept: self._service.export(
                session, graph_id, formats, dpi=dpi, acknowledge_warnings=accept
            ),
            session.root,
            self,
        )
