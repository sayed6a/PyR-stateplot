"""Import dialog: explicit read options, live preview, column review, background import."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableView,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain.dataset import (
    CATEGORICAL_LEVELS,
    DATE_FORMATS,
    IDENTIFIER_ROLES,
    ISO_DATE_FORMAT,
    LEVEL_TYPES,
    MAX_SKIP_ROWS,
    TEMPORAL_TYPES,
    ColumnRole,
    ColumnSpec,
    DatasetVersionInfo,
    DataType,
    ImportIssue,
    ImportOptions,
    ImportPreview,
    ImportRequest,
    MeasurementLevel,
    SourceFormat,
    validate_column_specs,
)
from pyr_stateplot.domain.errors import DatasetImportError, ImportCancelledError, ProjectError
from pyr_stateplot.domain.project import Severity
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.data_table.table_model import TYPE_LABELS, TextRowsModel
from pyr_stateplot.presentation.qt.keyboard import CellTable, PaneSplitter
from pyr_stateplot.presentation.qt.levels_dialog import LevelsDialog
from pyr_stateplot.presentation.qt.plain_text import plain, plain_label
from pyr_stateplot.presentation.texts import tr

DELIMITERS = [
    (tr("Comma  ,"), ","),
    (tr("Semicolon  ;"), ";"),
    (tr("Tab"), "\t"),
    (tr("Vertical bar  |"), "|"),
]
ENCODINGS = ["utf-8", "utf-8-sig", "windows-1252", "latin-1", "utf-16"]
DECIMALS = [(tr("Point  (1.5)"), "."), (tr("Comma  (1,5)"), ",")]
XLSX_SUFFIXES = {".xlsx", ".xlsm"}
NONE_LABEL = "—"
(
    COL_SOURCE,
    COL_NAME,
    COL_TYPE,
    COL_FORMAT,
    COL_ROLE,
    COL_LEVEL,
    COL_LEVELS,
    COL_UNIT,
    COL_REASON,
) = range(9)
COLUMN_HEADERS = [
    tr("Import · source header"),
    tr("Name"),
    tr("Type"),
    tr("Date format"),
    tr("Role"),
    tr("Measurement level"),
    tr("Levels"),
    tr("Unit"),
    tr("Why"),
]
NO_LEVELS = tr("Set…")


def source_format_for(path: Path) -> SourceFormat:
    return SourceFormat.XLSX if path.suffix.lower() in XLSX_SUFFIXES else SourceFormat.DELIMITED


def parse_tokens(text: str) -> tuple[str, ...]:
    return tuple(t.strip() for t in text.split(",") if t.strip())


def _optional(kind: type[ColumnRole] | type[MeasurementLevel], box: QComboBox) -> Any:
    value = box.currentData()
    return None if value is None else kind(value)


def describe_issue(issue: ImportIssue) -> str:
    prefix = tr("Error") if issue.severity is Severity.ERROR else tr("Warning")
    action = f" — {issue.user_action}" if issue.user_action else ""
    return f"{prefix}: {issue.message}{action}"


class ImportDialog(QDialog):
    def __init__(
        self,
        service: DatasetService,
        session: ProjectSession,
        source: Path,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Import data — {source_name}", source_name=source.name))
        self.resize(1100, 760)
        self._service = service
        self._session = session
        self._source = source
        self._format = source_format_for(source)
        self._preview: ImportPreview | None = None
        self._generation = 0
        self._preview_task: background.BackgroundTask | None = None
        self._import_task: background.BackgroundTask | None = None
        self._type_touched: set[int] = set()
        self._levels: dict[int, tuple[str, ...]] = {}  # row -> declared levels
        self._filling = False
        self.result_version: DatasetVersionInfo | None = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh_preview)
        self._build()
        self.refresh_preview()

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        options = QGroupBox(tr("How to read the file"))
        form = QFormLayout(options)
        kind = (
            tr("Excel workbook (.xlsx)")
            if self._format is SourceFormat.XLSX
            else tr("Delimited text")
        )
        form.addRow(tr("File"), plain_label(f"{self._source}  ({kind})"))
        self.delimiter = QComboBox()
        for label, value in DELIMITERS:
            self.delimiter.addItem(label, value)
        if self._source.suffix.lower() in {".tsv", ".tab"}:
            self.delimiter.setCurrentIndex(2)
        self.encoding = QComboBox()
        self.encoding.setEditable(True)
        self.encoding.addItems(ENCODINGS)
        self.decimal = QComboBox()
        for label, value in DECIMALS:
            self.decimal.addItem(label, value)
        self.sheet = QComboBox()
        self.has_header = QCheckBox(tr("First row contains column names"))
        self.has_header.setChecked(True)
        self.skip_rows = QSpinBox()
        self.skip_rows.setRange(0, MAX_SKIP_ROWS)
        self.missing_tokens = QLineEdit()
        self.missing_tokens.setPlaceholderText(tr("for example: NA, n/a   (comma-separated)"))
        self.trim = QCheckBox(tr("Trim spaces around values"))
        if self._format is SourceFormat.DELIMITED:
            form.addRow(tr("Delimiter"), self.delimiter)
            form.addRow(tr("Encoding"), self.encoding)
            form.addRow(tr("Decimal separator"), self.decimal)
        else:
            form.addRow(tr("Sheet"), self.sheet)
        form.addRow(tr("Rows to skip before the data"), self.skip_rows)
        form.addRow("", self.has_header)
        form.addRow(tr("Missing-value tokens"), self.missing_tokens)
        form.addRow("", self.trim)
        layout.addWidget(options)
        for signal in (
            self.delimiter.currentIndexChanged,
            self.encoding.currentTextChanged,
            self.decimal.currentIndexChanged,
            self.sheet.activated,
            self.has_header.toggled,
            self.skip_rows.valueChanged,
            self.missing_tokens.textChanged,
            self.trim.toggled,
        ):
            signal.connect(self._schedule_preview)

        splitter = PaneSplitter(Qt.Orientation.Vertical)
        preview_box = QWidget()
        preview_layout = QVBoxLayout(preview_box)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        self.preview_label = QLabel(tr("Reading the file…"))
        self.preview_model = TextRowsModel(self)
        self.preview_view = QTableView()
        self.preview_view.setModel(self.preview_model)
        self.preview_view.setWordWrap(False)
        self.preview_view.setTabKeyNavigation(False)
        self.preview_view.setAccessibleName(tr("First rows of the file"))
        preview_layout.addWidget(self.preview_label)
        preview_layout.addWidget(self.preview_view)
        splitter.addWidget(preview_box)

        columns_box = QWidget()
        columns_layout = QVBoxLayout(columns_box)
        columns_layout.setContentsMargins(0, 0, 0, 0)
        self.columns_label = QLabel("")
        self.columns = CellTable(0, len(COLUMN_HEADERS))
        self.columns.setAccessibleName(tr("Columns to import"))
        self.columns.setHorizontalHeaderLabels(COLUMN_HEADERS)
        self.columns.itemChanged.connect(self._include_changed)
        self.columns.horizontalHeader().setStretchLastSection(True)
        for column, width in (
            (COL_SOURCE, 190),
            (COL_TYPE, 200),
            (COL_FORMAT, 190),
            (COL_ROLE, 200),
            (COL_LEVEL, 150),
            (COL_LEVELS, 110),
        ):
            self.columns.setColumnWidth(column, width)
        columns_layout.addWidget(self.columns_label)
        columns_layout.addWidget(self.columns)
        splitter.addWidget(columns_box)
        self.issues = QListWidget()
        self.issues.setAccessibleName(tr("Findings"))
        self.issues.setWordWrap(True)
        splitter.addWidget(self.issues)
        for index, stretch in enumerate((2, 4, 1)):
            splitter.setStretchFactor(index, stretch)
        splitter.setSizes([200, 320, 70])
        layout.addWidget(splitter, 1)

        name_row = QFormLayout()
        self.dataset_name = QLineEdit(self._source.stem)
        self.dataset_name.textChanged.connect(self._update_buttons)
        self.description = QLineEdit()
        name_row.addRow(tr("Dataset name"), self.dataset_name)
        name_row.addRow(tr("Description"), self.description)
        layout.addLayout(name_row)

        progress_row = QHBoxLayout()
        self.stage = plain_label()
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        progress_row.addWidget(self.stage, 1)
        progress_row.addWidget(self.progress, 1)
        layout.addLayout(progress_row)

        self.buttons = QDialogButtonBox()
        self.import_button = QPushButton(tr("Import"))
        self.import_button.setDefault(True)
        self.import_button.clicked.connect(self.start_import)
        self.cancel_button = QPushButton(tr("Cancel"))
        self.cancel_button.clicked.connect(self.reject)
        self.buttons.addButton(self.import_button, QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton(self.cancel_button, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(self.buttons)
        self._update_buttons()

    # ----------------------------------------------------------------- options
    def current_options(self) -> ImportOptions:
        common: dict[str, Any] = dict(
            source_format=self._format,
            has_header=self.has_header.isChecked(),
            skip_rows=self.skip_rows.value(),
            missing_tokens=parse_tokens(self.missing_tokens.text()),
            trim_whitespace=self.trim.isChecked(),
        )
        if self._format is SourceFormat.XLSX:
            return ImportOptions(sheet=self.sheet.currentText() or None, **common)
        return ImportOptions(
            delimiter=self.delimiter.currentData(),
            encoding=self.encoding.currentText().strip(),
            decimal_separator=self.decimal.currentData(),
            **common,
        )

    def _schedule_preview(self, *_: object) -> None:
        if not self._filling:
            self._timer.start()

    # ----------------------------------------------------------------- preview
    @property
    def preview(self) -> ImportPreview | None:
        return self._preview

    @property
    def busy(self) -> bool:
        return self._preview_task is not None or self._import_task is not None

    def refresh_preview(self) -> None:
        self._generation += 1
        generation = self._generation
        try:
            options = self.current_options().validated()
        except ProjectError as exc:
            self._show_preview_error(exc)
            return
        self.preview_label.setText(tr("Reading the file…"))
        task = background.BackgroundTask(
            lambda _progress, _cancel: self._service.preview_import(
                self._session, self._source, options
            )
        )
        task.signals.succeeded.connect(lambda preview: self._on_preview(generation, preview))
        task.signals.failed.connect(lambda exc: self._on_preview_failed(generation, exc))
        self._preview_task = task
        self._update_buttons()
        background.start(task)

    def _on_preview(self, generation: int, preview: ImportPreview) -> None:
        if generation != self._generation:
            return
        self._preview_task = None
        self._preview = preview
        self._filling = True
        try:
            if preview.sheet_names and self.sheet.count() != len(preview.sheet_names):
                self.sheet.clear()
                self.sheet.addItems(list(preview.sheet_names))
            if preview.options.sheet:
                self.sheet.setCurrentText(preview.options.sheet)
            headers = [s.spec.name for s in preview.suggestions]
            self.preview_model.set_rows(headers, preview.rows)
            shown = len(preview.rows)
            more = tr(" (more rows follow)") if preview.rows_truncated else ""
            self.preview_label.setText(
                tr(
                    "First {shown} data row(s) as text, {column_count} column(s){more}",
                    shown=shown,
                    column_count=preview.column_count,
                    more=more,
                )
            )
            self._fill_columns(preview)
            self._show_issues(preview.issues, preview.already_imported_as)
        finally:
            self._filling = False
        self._update_buttons()

    def _on_preview_failed(self, generation: int, exc: BaseException) -> None:
        if generation != self._generation:
            return
        self._preview_task = None
        self._show_preview_error(exc)

    def _show_preview_error(self, exc: BaseException) -> None:
        self._preview = None
        self.preview_model.set_rows([], ())
        self.columns.setRowCount(0)
        self.preview_label.setText(tr("The file could not be previewed"))
        issues = list(exc.issues) if isinstance(exc, DatasetImportError) else []
        self.issues.clear()
        if issues:
            self._show_issues(tuple(issues), ())
        else:
            action = getattr(exc, "user_action", None)
            self.issues.addItem(tr("Error: {exc}", exc=exc) + (f" — {action}" if action else ""))
        self._update_buttons()

    def _show_issues(self, issues: tuple[ImportIssue, ...], already: tuple[str, ...]) -> None:
        self.issues.clear()
        if already:
            self.issues.addItem(
                tr("Note: this exact file was already imported as ") + ", ".join(already)
            )
        for issue in issues:
            self.issues.addItem(describe_issue(issue))
        if not issues and not already:
            self.issues.addItem(tr("No problems found in the preview rows."))

    # ----------------------------------------------------------------- columns
    def _fill_columns(self, preview: ImportPreview) -> None:
        keep = self.columns.rowCount() == preview.column_count and self._column_signature() == [
            s.source_name for s in preview.suggestions
        ]
        previous = self._read_rows() if keep else []
        if not keep:
            self._type_touched.clear()
            self._levels.clear()
        self.columns.blockSignals(True)
        self.columns.setRowCount(preview.column_count)
        for row, suggestion in enumerate(preview.suggestions):
            spec = suggestion.spec
            source = QTableWidgetItem(suggestion.source_name or tr("(no header)"))
            source.setFlags(
                (source.flags() | Qt.ItemFlag.ItemIsUserCheckable) & ~Qt.ItemFlag.ItemIsEditable
            )
            source.setData(Qt.ItemDataRole.UserRole, suggestion.source_name)
            included = previous[row]["include"] if keep else spec.include
            source.setCheckState(Qt.CheckState.Checked if included else Qt.CheckState.Unchecked)
            source.setToolTip(tr("Tick to import this column; untick to leave it out"))
            self.columns.setItem(row, COL_SOURCE, source)
            old = previous[row] if keep else None
            self.columns.setItem(row, COL_NAME, QTableWidgetItem(old["name"] if old else spec.name))
            type_box = self._combo([(TYPE_LABELS[t], t) for t in DataType])
            chosen = old["type"] if old and row in self._type_touched else spec.data_type
            type_box.setCurrentIndex(type_box.findData(chosen))
            type_box.activated.connect(lambda _i, r=row: self._type_touched.add(r))
            self.columns.setCellWidget(row, COL_TYPE, type_box)
            format_box = self._combo([(label, code) for code, label in DATE_FORMATS.items()])
            wanted_format = (old or {}).get("format") or spec.date_format or ISO_DATE_FORMAT
            format_box.setCurrentIndex(format_box.findData(wanted_format))
            format_box.setToolTip(
                tr("How the dates are written; the day/month order is not guessed")
            )
            self.columns.setCellWidget(row, COL_FORMAT, format_box)
            role_box = self._combo([(NONE_LABEL, None), *[(str(r), r) for r in ColumnRole]])
            level_box = self._combo([(NONE_LABEL, None), *[(str(m), m) for m in MeasurementLevel]])
            if old:
                role_box.setCurrentIndex(role_box.findData(old["role"]))
                level_box.setCurrentIndex(level_box.findData(old["level"]))
            role_box.activated.connect(lambda _i, r=row: self._role_changed(r))
            self.columns.setCellWidget(row, COL_ROLE, role_box)
            self.columns.setCellWidget(row, COL_LEVEL, level_box)
            if not keep:
                self._levels.pop(row, None)
            levels_button = QPushButton(NO_LEVELS)
            levels_button.setToolTip(tr("The allowed values of a nominal or ordinal column"))
            levels_button.clicked.connect(lambda _c=False, r=row: self.edit_levels(r))
            self.columns.setCellWidget(row, COL_LEVELS, levels_button)
            type_box.currentIndexChanged.connect(lambda _i, r=row: self._update_row(r))
            level_box.currentIndexChanged.connect(lambda _i, r=row: self._update_row(r))
            self.columns.setItem(row, COL_UNIT, QTableWidgetItem(old["unit"] if old else ""))
            reason = QTableWidgetItem(suggestion.reason)
            reason.setToolTip(plain(suggestion.reason))
            reason.setFlags(reason.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.columns.setItem(row, COL_REASON, reason)
            self._show_included(row, included)
        self.columns.blockSignals(False)
        self._count_included()

    def is_included(self, row: int) -> bool:
        item = self.columns.item(row, COL_SOURCE)
        return item is not None and item.checkState() == Qt.CheckState.Checked

    def set_included(self, row: int, included: bool) -> None:
        """Tick or untick a column (used by tests and automation)."""
        state = Qt.CheckState.Checked if included else Qt.CheckState.Unchecked
        self.columns.item(row, COL_SOURCE).setCheckState(state)

    def _include_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == COL_SOURCE:
            self._show_included(item.row(), item.checkState() == Qt.CheckState.Checked)
            self._count_included()

    def _show_included(self, row: int, included: bool) -> None:
        """A column left out keeps its settings, greyed, so ticking it again restores them."""
        for col in (COL_TYPE, COL_ROLE, COL_LEVEL):
            widget = self.columns.cellWidget(row, col)
            if widget is not None:
                widget.setEnabled(included)
        self._update_row(row)
        for col in (COL_NAME, COL_UNIT):
            item = self.columns.item(row, col)
            if item is not None:
                flags = item.flags()
                item.setFlags(
                    flags | Qt.ItemFlag.ItemIsEnabled
                    if included
                    else flags & ~Qt.ItemFlag.ItemIsEnabled
                )

    def _count_included(self) -> None:
        total = self.columns.rowCount()
        chosen = sum(self.is_included(row) for row in range(total))
        left_out = total - chosen
        text = tr("Columns: {chosen} of {total} will be imported.", chosen=chosen, total=total)
        if left_out:
            text += tr(
                " {left_out} left out (unticked); the original file keeps them.", left_out=left_out
            )
        self.columns_label.setText(text)
        self._update_buttons()

    @staticmethod
    def _combo(items: list[tuple[str, object]]) -> QComboBox:
        box = QComboBox()
        for label, value in items:
            box.addItem(label, value)
        return box

    def _column_signature(self) -> list[str | None]:
        signature = []
        for row in range(self.columns.rowCount()):
            item = self.columns.item(row, COL_SOURCE)
            signature.append(item.data(Qt.ItemDataRole.UserRole) if item else None)
        return signature

    def _read_rows(self) -> list[dict[str, Any]]:
        rows = []
        for row in range(self.columns.rowCount()):
            name_item = self.columns.item(row, COL_NAME)
            unit_item = self.columns.item(row, COL_UNIT)
            data_type = DataType(self.columns.cellWidget(row, COL_TYPE).currentData())
            level = _optional(MeasurementLevel, self.columns.cellWidget(row, COL_LEVEL))
            format_box = self.columns.cellWidget(row, COL_FORMAT)
            rows.append(
                {
                    "name": name_item.text() if name_item else "",
                    "type": data_type,
                    "role": _optional(ColumnRole, self.columns.cellWidget(row, COL_ROLE)),
                    "level": level,
                    "unit": unit_item.text() if unit_item else "",
                    "include": self.is_included(row),
                    "format": format_box.currentData() if format_box is not None else None,
                    "levels": self._levels.get(row),
                }
            )
        return rows

    # ----------------------------------------------------------- dates, levels
    def _levels_apply(self, row: int) -> bool:
        data_type = DataType(self.columns.cellWidget(row, COL_TYPE).currentData())
        level = self.columns.cellWidget(row, COL_LEVEL).currentData()
        return data_type in LEVEL_TYPES and level in CATEGORICAL_LEVELS

    def _update_row(self, row: int) -> None:
        """Date format only for date types; levels only for nominal or ordinal text/numbers."""
        type_box = self.columns.cellWidget(row, COL_TYPE)
        format_box = self.columns.cellWidget(row, COL_FORMAT)
        button = self.columns.cellWidget(row, COL_LEVELS)
        if type_box is None or format_box is None or button is None:
            return
        included = self.is_included(row)
        format_box.setEnabled(included and type_box.currentData() in TEMPORAL_TYPES)
        applies = self._levels_apply(row)
        button.setEnabled(included and applies)
        levels = self._levels.get(row)
        button.setText(
            tr("{n_levels} level(s)", n_levels=len(levels)) if levels and applies else NO_LEVELS
        )

    def preview_values(self, row: int) -> list[str]:
        """Distinct non-missing values of a column in the preview rows."""
        if self._preview is None:
            return []
        missing = set(self._preview.options.missing_tokens)
        trim = self._preview.options.trim_whitespace
        found = []
        for values in self._preview.rows:
            if row < len(values):
                value = values[row].strip() if trim else values[row]
                if value.strip() and value not in missing:
                    found.append(value)
        return list(dict.fromkeys(found))

    def edit_levels(self, row: int) -> bool:
        dialog = self.levels_dialog(row)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self.set_column(row, levels=dialog.levels() or None)
        dialog.deleteLater()
        return accepted

    def levels_dialog(self, row: int) -> LevelsDialog:
        name_item = self.columns.item(row, COL_NAME)
        # Qt hands enum data back as plain text, so convert before comparing.
        level = _optional(MeasurementLevel, self.columns.cellWidget(row, COL_LEVEL))
        return LevelsDialog(
            name_item.text() if name_item else tr("column {number}", number=row + 1),
            self._levels.get(row),
            self.preview_values(row),
            preview_rows=len(self._preview.rows) if self._preview else 0,
            ordinal=level is MeasurementLevel.ORDINAL,
            parent=self,
        )

    def _role_changed(self, row: int) -> None:
        role = self.columns.cellWidget(row, COL_ROLE).currentData()
        if role in IDENTIFIER_ROLES:
            type_box = self.columns.cellWidget(row, COL_TYPE)
            type_box.setCurrentIndex(type_box.findData(DataType.STRING))
            self._type_touched.add(row)

    def set_column(self, row: int, **values: object) -> None:
        """Set a column definition programmatically (used by tests and automation)."""
        if "name" in values:
            self.columns.item(row, COL_NAME).setText(str(values["name"]))
        for key, col in (("data_type", COL_TYPE), ("role", COL_ROLE), ("level", COL_LEVEL)):
            if key in values:
                box = self.columns.cellWidget(row, col)
                box.setCurrentIndex(box.findData(values[key]))
                if key == "data_type":
                    self._type_touched.add(row)
        if "unit" in values:
            self.columns.item(row, COL_UNIT).setText(str(values["unit"]))
        if "date_format" in values:
            box = self.columns.cellWidget(row, COL_FORMAT)
            box.setCurrentIndex(box.findData(values["date_format"]))
        if "levels" in values:
            levels = values["levels"]
            if levels:
                self._levels[row] = tuple(str(v) for v in levels)  # type: ignore[union-attr]
            else:
                self._levels.pop(row, None)
        self._update_row(row)

    def column_specs(self) -> tuple[ColumnSpec, ...]:
        return tuple(
            ColumnSpec(
                source_position=row,
                name=values["name"],
                data_type=values["type"],
                role=values["role"],
                measurement_level=values["level"],
                unit=values["unit"] or None,
                include=values["include"],
                date_format=values["format"] if values["type"] in TEMPORAL_TYPES else None,
                levels=values["levels"] if self._levels_apply(row) else None,
            )
            for row, values in enumerate(self._read_rows())
        )

    # ------------------------------------------------------------------ import
    def _update_buttons(self) -> None:
        ready = (
            self._preview is not None
            and not self._preview.has_errors
            and self._preview.column_count > 0
            and any(self.is_included(row) for row in range(self.columns.rowCount()))
            and not self.busy
            and bool(self.dataset_name.text().strip())
        )
        self.import_button.setEnabled(ready)

    def start_import(self) -> None:
        preview = self._preview
        if preview is None or self.busy:
            return
        try:
            specs = validate_column_specs(self.column_specs(), preview.column_count)
        except ProjectError as exc:
            self.issues.clear()
            self.issues.addItem(tr("Error: {exc}", exc=exc))
            return
        request = ImportRequest(
            source_path=self._source,
            options=preview.options,
            columns=specs,
            dataset_name=self.dataset_name.text(),
            description=self.description.text() or None,
            expected_sha256=preview.sha256,
        )
        task = background.BackgroundTask(
            lambda progress, cancel: self._service.import_dataset(
                self._session, request, progress=progress, cancel=cancel
            )
        )
        task.signals.progress.connect(self._on_progress)
        task.signals.succeeded.connect(self._on_import_succeeded)
        task.signals.failed.connect(self._on_import_failed)
        self._import_task = task
        self._set_running(True)
        background.start(task)

    def _set_running(self, running: bool) -> None:
        self.progress.setVisible(running)
        self.progress.setValue(0)
        self.cancel_button.setText(tr("Stop import") if running else tr("Cancel"))
        for widget in (self.columns, self.dataset_name, self.description):
            widget.setEnabled(not running)
        self._update_buttons()

    def _on_progress(self, label: str, fraction: object) -> None:
        self.stage.setText(label)
        if isinstance(fraction, float):
            self.progress.setValue(int(fraction * 100))

    def _on_import_succeeded(self, version: DatasetVersionInfo) -> None:
        self._import_task = None
        self.result_version = version
        self._set_running(False)
        self.accept()

    def _on_import_failed(self, exc: BaseException) -> None:
        self._import_task = None
        self._set_running(False)
        self.issues.clear()
        if isinstance(exc, ImportCancelledError):
            self.stage.setText(tr("Import stopped; nothing was added to the project."))
            return
        self.stage.setText(tr("The import failed; nothing was added to the project."))
        if isinstance(exc, DatasetImportError) and exc.issues:
            for issue in exc.issues:
                self.issues.addItem(describe_issue(issue))
        else:
            action = getattr(exc, "user_action", None)
            self.issues.addItem(tr("Error: {exc}", exc=exc) + (f" — {action}" if action else ""))

    def reject(self) -> None:
        if self._import_task is not None:
            self._import_task.cancel()
            self.stage.setText(tr("Stopping the import…"))
            return
        super().reject()
