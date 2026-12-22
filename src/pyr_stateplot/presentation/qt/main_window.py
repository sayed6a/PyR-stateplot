"""Main window: projects, datasets (P2), designs (P3), analyses (P4), graphs and figures (P5),
archives and repair (P6).

Only completed modules have screens. Long operations run off the GUI thread.
"""

from __future__ import annotations

import html
import logging
import re
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QToolButton,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot import APP_DISPLAY_NAME, COPYRIGHT, LICENSE_NOTICE, __version__
from pyr_stateplot.application.analysis_service import AnalysisService
from pyr_stateplot.application.archive_service import ArchiveService
from pyr_stateplot.application.dataset_service import DatasetService
from pyr_stateplot.application.experiment_service import ExperimentService
from pyr_stateplot.application.figure_service import FigureService
from pyr_stateplot.application.graph_service import GraphService
from pyr_stateplot.application.project_service import ProjectService, ProjectSession
from pyr_stateplot.application.report_service import ReportService
from pyr_stateplot.bootstrap.app_config import load_config
from pyr_stateplot.bootstrap.dependency_check import CheckStatus, check_located_r, locate_rscript
from pyr_stateplot.bootstrap.recent_projects import (
    RecentProject,
    forget,
    load_recent,
    recent_projects_path,
    remember,
    save_recent,
)
from pyr_stateplot.bootstrap.services import document_file
from pyr_stateplot.bootstrap.user_settings import UserSettings, load_settings, settings_path
from pyr_stateplot.domain.analysis import AnalysisRun
from pyr_stateplot.domain.dataset import DatasetVersionInfo
from pyr_stateplot.domain.errors import (
    MigrationRequiredError,
    ProjectError,
    ProjectIntegrityError,
)
from pyr_stateplot.domain.experiment import DesignType
from pyr_stateplot.domain.graph import GRAPH_TYPE_LABELS, LINKED_TYPES, GraphType
from pyr_stateplot.domain.guidance import Method
from pyr_stateplot.domain.transformation import Reproduction, ReproductionStatus
from pyr_stateplot.presentation.qt import background, icons, keyboard
from pyr_stateplot.presentation.qt.analysis_view import AnalysisDialog, AnalysisPanel
from pyr_stateplot.presentation.qt.archive_dialogs import (
    ExportArchiveDialog,
    ImportArchiveDialog,
)
from pyr_stateplot.presentation.qt.assistant_dialog import DesignAssistantDialog
from pyr_stateplot.presentation.qt.comparison_view import ComparisonDialog
from pyr_stateplot.presentation.qt.data_studio import DataStudio, problem_text
from pyr_stateplot.presentation.qt.data_table_dialog import NewDataTableDialog
from pyr_stateplot.presentation.qt.descriptives_view import DescriptivesDialog
from pyr_stateplot.presentation.qt.design_view import DesignDialog, DesignPanel, experiment_line
from pyr_stateplot.presentation.qt.export_dialog import ExportDialog
from pyr_stateplot.presentation.qt.figure_view import FigurePanel, NewFigureDialog
from pyr_stateplot.presentation.qt.graph_view import GraphPanel, NewDatasetGraphDialog
from pyr_stateplot.presentation.qt.guidance_view import GuidanceDialog, preselect
from pyr_stateplot.presentation.qt.help_view import USER_GUIDE, TextWindow
from pyr_stateplot.presentation.qt.import_dialog import ImportDialog
from pyr_stateplot.presentation.qt.inspector import (
    Inspector,
    analysis_details,
    dataset_details,
    experiment_details,
    figure_details,
    graph_details,
    project_details,
    report_details,
)
from pyr_stateplot.presentation.qt.keyboard import PaneSplitter
from pyr_stateplot.presentation.qt.kruskal_view import KruskalWallisDialog
from pyr_stateplot.presentation.qt.library import ItemTable, SectionList, short_time
from pyr_stateplot.presentation.qt.measures_dialog import SummaryMeasuresDialog
from pyr_stateplot.presentation.qt.plain_text import plain, plain_label
from pyr_stateplot.presentation.qt.project_check import ProjectCheckDialog
from pyr_stateplot.presentation.qt.repeats_dialog import SummariseRepeatsDialog
from pyr_stateplot.presentation.qt.report_view import ReportPanel
from pyr_stateplot.presentation.qt.settings_dialog import SettingsDialog
from pyr_stateplot.presentation.qt.transform_dialogs import (
    ChangeTypeDialog,
    ColumnDetailsDialog,
    DeriveColumnDialog,
    FilterDialog,
    OperationDialog,
    QualityDialog,
    ReshapeDialog,
)
from pyr_stateplot.presentation.qt.two_way_view import TwoWayDialog
from pyr_stateplot.presentation.qt.units_dialog import UnitsFromColumnsDialog
from pyr_stateplot.presentation.qt.variables_view import (
    CorrelationDialog,
    RegressionDialog,
    VariablesDialog,
)
from pyr_stateplot.presentation.texts import tr
from pyr_stateplot.shared.clock import utc_now_iso
from pyr_stateplot.shared.errors import ConfigurationError
from pyr_stateplot.shared.logging_config import failure_text

_log = logging.getLogger("pyr_stateplot.presentation.qt")

WINDOW_TITLE = tr("{app_display_name} — Prototype", app_display_name=APP_DISPLAY_NAME)
IMPORT_FILTER = tr("Data files (*.csv *.tsv *.tab *.txt *.xlsx *.xlsm);;All files (*)")
SHOWN_DIFFERENCES = 20
_FOLDER_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Sidebar sections, in the order of the views they open: title, icon, columns, empty text.
SECTIONS = (
    (tr("Datasets"), "import_data", (tr("Name"), tr("Details"), tr("Imported")),
     tr("No datasets yet. Click Import in the toolbar to add a CSV or Excel file.")),
    (tr("Experiments"), "design", (tr("Name"), tr("Design"), tr("Created")),
     tr("No experiments yet. Select a dataset, then click Design in the toolbar.")),
    (tr("Analyses"), "analysis", (tr("Name"), tr("Revision and status"), tr("Run")),
     tr("No analyses yet. Select an experiment, then click Analyse in the toolbar.")),
    (tr("Graphs"), "graph", (tr("Name"), tr("Type"), tr("Saved")),
     tr("No graphs yet. Select an analysis or dataset, then click Graph in the toolbar.")),
    (tr("Figures"), "figure", (tr("Name"), tr("Contents"), tr("Saved")),
     tr("No figures yet. Save two graphs, then click Figure in the toolbar.")),
    (tr("Reports"), "report", (tr("Name"), tr("Contents"), tr("Saved")),
     tr("No reports yet. Select an analysis, then click Report in the toolbar.")),
)  # fmt: skip


def error_text(exc: BaseException) -> str:
    action = getattr(exc, "user_action", None)
    text = str(exc)
    if isinstance(exc, ProjectIntegrityError):
        text = "\n".join(f"• {issue.message}" for issue in exc.report.errors())
    return f"{text}\n\n{action}" if action else text


class NewProjectDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("New project"))
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.location = QLineEdit(str(Path.home()))
        self.location.setAccessibleName(tr("Create in folder"))
        browse = QPushButton(tr("Choose…"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.location, 1)
        row.addWidget(browse)
        self.description = QLineEdit()
        form.addRow(tr("Project name"), self.name)
        form.addRow(tr("Create in folder"), row)
        form.addRow(tr("Description"), self.description)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, tr("Create the project in"), self.location.text()
        )
        if folder:
            self.location.setText(folder)

    def project_root(self) -> Path:
        folder = _FOLDER_UNSAFE.sub("_", self.name.text().strip()).strip(" .") or tr("Project")
        return Path(self.location.text()).expanduser() / folder


class MainWindow(QMainWindow):
    def __init__(
        self,
        project_service: ProjectService | None = None,
        dataset_service: DatasetService | None = None,
        experiment_service: ExperimentService | None = None,
        analysis_service: AnalysisService | None = None,
        graph_service: GraphService | None = None,
        archive_service: ArchiveService | None = None,
        report_service: ReportService | None = None,
    ) -> None:
        super().__init__()
        services = (project_service, dataset_service, experiment_service, analysis_service)
        if None in (*services, graph_service, archive_service):
            from pyr_stateplot.bootstrap.services import (
                create_analysis_service,
                create_archive_service,
                create_dataset_service,
                create_experiment_service,
                create_graph_service,
                create_project_service,
            )

            project_service = project_service or create_project_service()
            dataset_service = dataset_service or create_dataset_service()
            experiment_service = experiment_service or create_experiment_service()
            analysis_service = analysis_service or create_analysis_service()
            graph_service = graph_service or create_graph_service()
            archive_service = archive_service or create_archive_service()
        assert project_service and dataset_service and experiment_service and analysis_service
        assert graph_service and archive_service
        self._projects = project_service
        self._datasets = dataset_service
        self._experiments = experiment_service
        self._analyses = analysis_service
        self._graphs = graph_service
        self._figures = FigureService(graph_service)
        if report_service is None:
            from pyr_stateplot.bootstrap.services import create_report_service

            report_service = create_report_service(
                graph_service, self._figures, analysis_service, dataset_service
            )
        self._reports = report_service
        self._archives = archive_service
        self._session: ProjectSession | None = None
        self._current_version: str | None = None
        self._current_experiment: str | None = None
        self._validation_task: background.BackgroundTask | None = None
        self._current_run: tuple[str, int] | None = None
        self._r_status_task: background.BackgroundTask | None = None
        self._reproducing = False
        self.last_reproduction: Reproduction | None = None
        self.last_design_dialog: DesignDialog | None = None  # opened by the design assistant
        self.message_box: QMessageBox | None = None
        self._help_windows: dict[str, TextWindow] = {}
        self.setWindowTitle(WINDOW_TITLE)
        self.resize(1280, 820)
        self._build_workspace()
        self._build_menus()
        self._build_toolbar()
        self.location_label = plain_label()
        self.statusBar().addPermanentWidget(self.location_label)
        self.runtime_label = plain_label(tr("Checking R installation…"))
        self.statusBar().addPermanentWidget(self.runtime_label)
        self.statusBar().showMessage(tr("Checking R installation…"))
        self._update_actions()

    # ------------------------------------------------------------------ layout
    def _build_workspace(self) -> None:
        # Layout from the chosen CloneOne design (theme.py): sidebar | views | inspector.
        splitter = PaneSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("workspaceSplitter")
        splitter.setChildrenCollapsible(False)
        side = QWidget()
        side.setObjectName("sidebar")
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(12, 12, 6, 8)
        side_layout.setSpacing(0)
        self.project_label = plain_label(
            tr(
                "Welcome to {app_display_name} {version}",
                app_display_name=APP_DISPLAY_NAME,
                version=__version__,
            )
        )
        self.project_label.setObjectName("projectTitle")
        self.project_label.setWordWrap(True)
        self.project_hint = plain_label(tr("Create or open a project to begin."))
        self.project_hint.setObjectName("projectHint")
        self.project_hint.setWordWrap(True)
        side_layout.addWidget(self.project_label)
        side_layout.addWidget(self.project_hint)
        heading = QLabel(tr("PROJECT"))
        heading.setObjectName("sectionHeader")
        side_layout.addWidget(heading)
        self.sections = SectionList([(title, icon) for title, icon, *_ in SECTIONS])
        self.sections.currentItemChanged.connect(lambda *_: self._section_chosen())
        side_layout.addWidget(self.sections)
        side_layout.addStretch(1)
        splitter.addWidget(side)

        # One item table per section, shown above the viewer.
        tables = [ItemTable(title, columns, empty) for title, _i, columns, empty in SECTIONS]
        self.dataset_list, self.experiment_list, self.analysis_list = tables[:3]
        self.graph_list, self.figure_list, self.report_list = tables[3:]
        self.item_tables = tables
        handlers = (
            self._dataset_selected,
            self._experiment_selected,
            self._analysis_selected,
            self._graph_selected,
            self._figure_selected,
            self._report_selected,
        )
        self.item_stack = QStackedWidget()
        for table, handler in zip(tables, handlers, strict=True):
            table.currentItemChanged.connect(handler)
            model = table.model()
            for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
                signal.connect(self._update_counts)
            self.item_stack.addWidget(table)
        items_box = QWidget()
        items_box.setObjectName("itemsPane")
        items_layout = QVBoxLayout(items_box)
        items_layout.setContentsMargins(14, 10, 14, 6)
        items_layout.setSpacing(6)
        self.items_title = QLabel(SECTIONS[0][0])
        self.items_title.setObjectName("folderTitle")
        items_layout.addWidget(self.items_title)
        items_layout.addWidget(self.item_stack, 1)

        self.data_studio = DataStudio(self._datasets)
        main = self.data_studio
        # The data view's parts, under the names the rest of the window uses.
        self.table_title = self.data_studio.table_title
        self.table_state = self.data_studio.table_state
        self.table_model = self.data_studio.table_model
        self.table_view = self.data_studio.table_view
        self.data_studio.changed.connect(self._update_actions)
        self.data_studio.saved.connect(self._edits_saved)
        self.data_studio.version_chosen.connect(lambda v: self.show_dataset(v))
        self.data_studio.details_requested.connect(lambda c: self._exec_column_details(c))
        self.design_panel = DesignPanel()
        self.design_panel.validate_button.clicked.connect(self.validate_current_design)
        self.tabs = QTabWidget()
        self.tabs.addTab(main, tr("Data"))
        self.tabs.addTab(self.design_panel, tr("Design"))
        self.analysis_panel = AnalysisPanel()
        analysis_scroll = QScrollArea()
        analysis_scroll.setWidgetResizable(True)
        analysis_scroll.setWidget(self.analysis_panel)
        analysis_scroll.setAccessibleName(tr("Analysis results"))
        self.tabs.addTab(analysis_scroll, tr("Analysis"))
        self._analysis_tab = analysis_scroll
        self.graph_panel = GraphPanel(self._graphs)
        self.graph_panel.saved.connect(self._graph_saved)
        self.graph_panel.changed.connect(self._update_actions)
        self.tabs.addTab(self.graph_panel, tr("Graph"))
        self.figure_panel = FigurePanel(self._figures)
        self.figure_panel.saved.connect(self._figure_saved)
        self.figure_panel.changed.connect(self._update_actions)
        self.tabs.addTab(self.figure_panel, tr("Figure"))
        self.report_panel = ReportPanel(self._reports)
        self.report_panel.saved.connect(self._report_saved)
        self.report_panel.changed.connect(self._update_actions)
        self.tabs.addTab(self.report_panel, tr("Report"))
        self.tabs.setDocumentMode(True)
        # The sidebar sections choose the view, so the tab bar would only repeat them.
        self.tabs.tabBar().hide()
        # The tab widget passes the keyboard to its bar; hidden, that would stop the Tab key.
        self.tabs.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabs.currentChanged.connect(self._view_changed)
        centre = PaneSplitter(Qt.Orientation.Vertical)
        centre.setObjectName("centreSplitter")
        centre.setChildrenCollapsible(False)
        centre.addWidget(items_box)
        centre.addWidget(self.tabs)
        centre.setStretchFactor(0, 0)
        centre.setStretchFactor(1, 1)
        centre.setSizes([190, 610])
        self.centre_splitter = centre
        splitter.addWidget(centre)
        self.inspector = Inspector()
        splitter.addWidget(self.inspector)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([210, 810, 260])
        self.workspace_splitter = splitter
        self.setCentralWidget(splitter)
        self.sections.select_index(0)

    # ---------------------------------------------------------------- sections
    def _section_chosen(self) -> None:
        index = self.sections.current_index()
        if index < 0:
            return
        self.item_stack.setCurrentIndex(index)
        self.items_title.setText(SECTIONS[index][0])
        if self.tabs.currentIndex() != index:
            self.tabs.setCurrentIndex(index)

    def _view_changed(self, index: int) -> None:
        """Opening something elsewhere (for example a new graph) moves the sidebar along."""
        if 0 <= index < len(SECTIONS) and self.sections.current_index() != index:
            self.sections.blockSignals(True)
            self.sections.select_index(index)
            self.sections.blockSignals(False)
            self.item_stack.setCurrentIndex(index)
            self.items_title.setText(SECTIONS[index][0])
        self._undo_follows_view()

    def _undo_follows_view(self) -> None:
        """Undo changes what the user sees, never a view in the background."""
        shown = self.tabs.currentWidget()
        own_undo = (self.figure_panel, self.report_panel)
        for panel in own_undo:
            panel.set_active(shown is panel)
        for action in (self.data_studio.undo_action, self.data_studio.redo_action):
            action.setVisible(shown not in own_undo)
        if hasattr(self, "save_action"):  # the menus are made after the views
            self._update_actions()

    def _update_counts(self, *_args: object) -> None:
        for index, table in enumerate(self.item_tables):
            self.sections.set_count(index, table.count())

    def _build_menus(self) -> None:
        file_menu = self.menuBar().addMenu(tr("&File"))
        self.new_action = QAction(tr("&New Project…"), self)
        self.new_action.setShortcut(QKeySequence(QKeySequence.StandardKey.New))
        self.new_action.triggered.connect(self._new_project)
        self.open_action = QAction(tr("&Open Project…"), self)
        self.open_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Open))
        self.open_action.triggered.connect(self._open_project)
        self.save_action = QAction(tr("&Save"), self)
        self.save_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Save))
        self.save_action.triggered.connect(lambda: self.save_shown())
        self.close_action = QAction(tr("&Close Project"), self)
        self.close_action.triggered.connect(self.close_project)
        quit_action = QAction(tr("&Quit"), self)
        quit_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Quit))
        quit_action.triggered.connect(self.close)
        file_menu.addAction(self.new_action)
        file_menu.addAction(self.open_action)
        self.recent_menu = QMenu(tr("Open &Recent"), self)
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        file_menu.addMenu(self.recent_menu)
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.close_action)
        self._fill_recent_menu()
        file_menu.addSeparator()
        self.export_archive_action = QAction(tr("&Export Archive…"), self)
        self.export_archive_action.triggered.connect(lambda: self._exec_export_archive())
        self.import_archive_action = QAction(tr("&Import Archive…"), self)
        self.import_archive_action.triggered.connect(lambda: self._exec_import_archive())
        self.check_action = QAction(tr("Chec&k Project…"), self)
        self.check_action.triggered.connect(lambda: self._check_chosen_project())
        for action in (self.export_archive_action, self.import_archive_action, self.check_action):
            file_menu.addAction(action)
        file_menu.addSeparator()
        # On macOS Qt moves this to the application menu as "Settings…" (PreferencesRole).
        self.settings_action = QAction(tr("Se&ttings…"), self)
        self.settings_action.setMenuRole(QAction.MenuRole.PreferencesRole)
        self.settings_action.setShortcut(QKeySequence(QKeySequence.StandardKey.Preferences))
        self.settings_action.triggered.connect(lambda: self._exec_settings())
        file_menu.addAction(self.settings_action)
        file_menu.addSeparator()
        file_menu.addAction(quit_action)

        edit_menu = self.menuBar().addMenu(tr("&Edit"))
        studio = self.data_studio
        figure = self.figure_panel.actions_
        for action in (  # only the undo of the view in front is shown (_view_changed)
            studio.undo_action,
            studio.redo_action,
            figure.undo,
            figure.redo,
            self.report_panel.undo_action,
            self.report_panel.redo_action,
            None,
            studio.copy_action,
            studio.paste_action,
            studio.missing_action,
            None,
            studio.find_action,
        ):
            if action is None:
                edit_menu.addSeparator()
            else:
                edit_menu.addAction(action)

        data_menu = self.menuBar().addMenu(tr("&Data"))
        self.new_data_table_action = QAction(tr("&New Data Table…"), self)
        self.new_data_table_action.triggered.connect(lambda: self.new_data_table_dialog().exec())
        data_menu.addAction(self.new_data_table_action)
        self.import_action = QAction(tr("&Import Data…"), self)
        self.import_action.triggered.connect(self._import_data)
        data_menu.addAction(self.import_action)
        data_menu.addSeparator()
        self.column_details_action = QAction(tr("Edit Column &Details…"), self)
        self.column_details_action.triggered.connect(lambda: self._exec_column_details())
        self.change_type_action = QAction(tr("Change Column &Type…"), self)
        self.change_type_action.triggered.connect(lambda: self._exec_dialog(ChangeTypeDialog))
        self.derive_action = QAction(tr("&Calculate New Column…"), self)
        self.derive_action.triggered.connect(lambda: self._exec_dialog(DeriveColumnDialog))
        self.filter_action = QAction(tr("&Filter Rows…"), self)
        self.filter_action.triggered.connect(lambda: self._exec_dialog(FilterDialog))
        self.reshape_action = QAction(tr("&Reshape…"), self)
        self.reshape_action.triggered.connect(lambda: self._exec_dialog(ReshapeDialog))
        self.summarise_action = QAction(tr("&Summarise Technical Repeats…"), self)
        self.summarise_action.triggered.connect(lambda: self._exec_dialog(SummariseRepeatsDialog))
        self.units_action = QAction(tr("One Row per &Unit…"), self)
        self.units_action.triggered.connect(lambda: self._exec_dialog(UnitsFromColumnsDialog))
        self.measures_action = QAction(tr("Summary &Measures…"), self)
        self.measures_action.triggered.connect(lambda: self._exec_dialog(SummaryMeasuresDialog))
        self.quality_action = QAction(tr("Check Data &Quality…"), self)
        self.quality_action.triggered.connect(lambda: self.quality_dialog().show())
        self.reproduce_action = QAction(tr("Re&produce This Version"), self)
        self.reproduce_action.triggered.connect(lambda: self.reproduce_current())
        for action in (
            self.column_details_action,
            self.change_type_action,
            self.derive_action,
            self.filter_action,
            self.reshape_action,
            self.summarise_action,
            self.units_action,
            self.measures_action,
            None,
            *self.data_studio.sort_actions,
            None,
            self.quality_action,
            self.reproduce_action,
        ):
            if action is None:
                data_menu.addSeparator()
            else:
                data_menu.addAction(action)

        experiment_menu = self.menuBar().addMenu(tr("E&xperiment"))
        self.new_design_action = QAction(tr("&New Design from Dataset…"), self)
        self.new_design_action.triggered.connect(lambda: self._exec_design_dialog())
        self.assistant_action = QAction(tr("Design &Assistant…"), self)
        self.assistant_action.triggered.connect(lambda: self._exec_assistant_dialog())
        self.validate_action = QAction(tr("&Validate Design"), self)
        self.validate_action.triggered.connect(self.validate_current_design)
        experiment_menu.addAction(self.assistant_action)
        experiment_menu.addAction(self.new_design_action)
        experiment_menu.addAction(self.validate_action)

        analysis_menu = self.menuBar().addMenu(tr("&Analysis"))
        self.guidance_action = QAction(tr("Choose a &Method…"), self)
        self.guidance_action.triggered.connect(lambda: self._exec_guidance_dialog())
        self.descriptives_action = QAction(tr("&Describe the Data…"), self)
        self.descriptives_action.triggered.connect(lambda: self._exec_descriptives_dialog())
        self.run_anova_action = QAction(tr("Run One-way &ANOVA…"), self)
        self.run_anova_action.triggered.connect(lambda: self._exec_analysis_dialog())
        self.compare_action = QAction(tr("Compare &Two Groups…"), self)
        self.compare_action.triggered.connect(lambda: self._exec_comparison_dialog())
        self.two_way_action = QAction(tr("Run T&wo-way ANOVA…"), self)
        self.two_way_action.triggered.connect(lambda: self._exec_two_way_dialog())
        self.kruskal_action = QAction(tr("Run &Kruskal–Wallis Test…"), self)
        self.kruskal_action.triggered.connect(lambda: self._exec_kruskal_dialog())
        self.correlation_action = QAction(tr("Run &Correlation…"), self)
        self.correlation_action.triggered.connect(lambda: self._exec_correlation_dialog())
        self.regression_action = QAction(tr("Run &Linear Regression…"), self)
        self.regression_action.triggered.connect(lambda: self._exec_regression_dialog())
        self.rerun_action = QAction(tr("Run A&gain (new revision)"), self)
        self.rerun_action.triggered.connect(lambda: self.rerun_current_analysis())
        analysis_menu.addAction(self.guidance_action)
        analysis_menu.addSeparator()
        analysis_menu.addAction(self.descriptives_action)
        analysis_menu.addAction(self.compare_action)
        analysis_menu.addAction(self.run_anova_action)
        analysis_menu.addAction(self.two_way_action)
        analysis_menu.addAction(self.kruskal_action)
        analysis_menu.addAction(self.correlation_action)
        analysis_menu.addAction(self.regression_action)
        analysis_menu.addAction(self.rerun_action)

        graph_menu = self.menuBar().addMenu(tr("&Graph"))
        self.new_graph_menu = graph_menu.addMenu(tr("&New from Selected Analysis"))
        for kind in LINKED_TYPES:
            action = QAction(GRAPH_TYPE_LABELS[kind], self)
            action.triggered.connect(lambda _on=False, k=kind: self.new_graph_from_analysis(k))
            self.new_graph_menu.addAction(action)
        self.dataset_graph_action = QAction(tr("New from &Dataset…"), self)
        self.dataset_graph_action.triggered.connect(lambda: self._exec_dataset_graph())
        self.save_graph_action = QAction(tr("&Save Graph"), self)
        self.save_graph_action.triggered.connect(lambda: self.graph_panel.save())
        self.export_graph_action = QAction(tr("&Export Graph…"), self)
        self.export_graph_action.triggered.connect(lambda: self.graph_panel.export_dialog().exec())
        for action in (
            self.dataset_graph_action,
            self.save_graph_action,
            self.export_graph_action,
        ):
            graph_menu.addAction(action)

        figure_menu = self.menuBar().addMenu(tr("F&igure"))
        self.new_figure_action = QAction(tr("&New Two-panel Figure…"), self)
        self.new_figure_action.triggered.connect(lambda: self._exec_new_figure())
        self.save_figure_action = QAction(tr("&Save Figure"), self)
        self.save_figure_action.triggered.connect(lambda: self.figure_panel.save())
        self.export_figure_action = QAction(tr("&Export Figure…"), self)
        self.export_figure_action.triggered.connect(
            lambda: self.figure_panel.export_dialog().exec()
        )
        for action in (
            self.new_figure_action,
            self.save_figure_action,
            self.export_figure_action,
        ):
            figure_menu.addAction(action)
        figure_menu.addSeparator()
        self.figure_panel.actions_.fill(figure_menu)

        report_menu = self.menuBar().addMenu(tr("&Report"))
        self.analysis_report_action = QAction(tr("&New from Selected Analysis"), self)
        self.analysis_report_action.triggered.connect(lambda: self.new_report(linked=True))
        self.empty_report_action = QAction(tr("New E&mpty Report"), self)
        self.empty_report_action.triggered.connect(lambda: self.new_report(linked=False))
        self.save_report_action = QAction(tr("&Save Report"), self)
        self.save_report_action.triggered.connect(lambda: self.report_panel.save())
        self.export_report_action = QAction(tr("&Export PDF…"), self)
        self.export_report_action.triggered.connect(
            lambda: self.report_panel.export_dialog().exec()
        )
        for action in (
            self.analysis_report_action,
            self.empty_report_action,
            self.save_report_action,
            self.export_report_action,
        ):
            report_menu.addAction(action)
        report_menu.addSeparator()
        report_menu.addAction(self.report_panel.newest_action)
        self._undo_follows_view()

        self._build_view_menu()

        help_menu = self.menuBar().addMenu(tr("&Help"))
        self.guide_action = QAction(tr("User &Guide"), self)
        self.guide_action.setShortcut(QKeySequence(QKeySequence.StandardKey.HelpContents))
        self.guide_action.triggered.connect(lambda: self.show_help("guide"))
        self.notices_action = QAction(tr("&Third-party Notices"), self)
        self.notices_action.triggered.connect(lambda: self.show_help("notices"))
        help_menu.addAction(self.guide_action)
        help_menu.addAction(self.notices_action)
        help_menu.addSeparator()
        about_action = QAction(
            tr("&About {app_display_name}", app_display_name=APP_DISPLAY_NAME), self
        )
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _build_view_menu(self) -> None:
        """Going to a part of the window, and what else would need the mouse."""
        view_menu = self.menuBar().addMenu(tr("&View"))
        self.section_actions = []
        for index, (title, *_rest) in enumerate(SECTIONS):
            action = QAction(f"&{index + 1} {title}", self)
            action.setShortcut(QKeySequence(f"Ctrl+{index + 1}"))
            action.triggered.connect(lambda _on=False, i=index: self.go_to_section(i))
            view_menu.addAction(action)
            self.section_actions.append(action)
        view_menu.addSeparator()
        self.next_pane_action = QAction(tr("&Next Pane"), self)
        self.next_pane_action.setShortcut(QKeySequence("F6"))
        self.next_pane_action.triggered.connect(lambda: self.go_to_pane(1))
        self.previous_pane_action = QAction(tr("&Previous Pane"), self)
        self.previous_pane_action.setShortcut(QKeySequence("Shift+F6"))
        self.previous_pane_action.triggered.connect(lambda: self.go_to_pane(-1))
        view_menu.addAction(self.next_pane_action)
        view_menu.addAction(self.previous_pane_action)
        view_menu.addSeparator()
        self.sort_list_menu = QMenu(tr("&Sort the List by"), self)
        self.sort_list_menu.aboutToShow.connect(self._fill_sort_menu)
        self._fill_sort_menu()
        view_menu.addMenu(self.sort_list_menu)

    def go_to_section(self, index: int) -> None:
        self.sections.select_index(index)
        self.item_tables[index].setFocus(Qt.FocusReason.ShortcutFocusReason)

    def go_to_pane(self, step: int) -> None:
        """The sidebar, the list, the view and the inspector, in turn."""
        panes = [
            self.sections,
            self.item_stack.currentWidget(),
            self.tabs.currentWidget(),
            self.inspector,
        ]
        focus = self.focusWidget()
        now = next((i for i, p in enumerate(panes) if p is focus or p.isAncestorOf(focus)), None)
        start = (-1 if step > 0 else 0) if now is None else now
        for distance in range(1, len(panes) + 1):
            if keyboard.enter(panes[(start + step * distance) % len(panes)]):
                return

    def _fill_sort_menu(self) -> None:
        """The same as clicking a column's heading; a second time reverses the order."""
        self.sort_list_menu.clear()
        table = self.item_tables[self.item_stack.currentIndex()]
        header = table.header()
        for column in range(table.columnCount()):
            action = self.sort_list_menu.addAction(table.headerItem().text(column))
            action.setCheckable(True)
            action.setChecked(header.sortIndicatorSection() == column)
            action.triggered.connect(lambda _on=False, c=column: table.sort_by(c))

    def save_shown(self) -> None:
        """Save what is in front: the edited cells, the graph, the figure or the report."""
        shown = self.tabs.currentWidget()
        if shown is self.data_studio:
            shown.ask_save()
        elif shown in (self.graph_panel, self.figure_panel, self.report_panel):
            shown.save()

    def _build_toolbar(self) -> None:
        """Main actions as line icons in sections; the same actions as the menus."""
        toolbar = QToolBar(tr("Main toolbar"), self)
        toolbar.setObjectName("mainToolbar")
        toolbar.setMovable(False)
        toolbar.setFloatable(False)
        toolbar.setIconSize(QSize(20, 20))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        toolbar.toggleViewAction().setEnabled(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, toolbar)
        self.setUnifiedTitleAndToolBarOnMac(True)

        def add(action: QAction, icon_name: str, label: str) -> None:
            action.setIcon(icons.icon(icon_name))
            action.setIconText(label)
            toolbar.addAction(action)

        def add_menu(icon_name: str, label: str, actions: list[QAction | None]) -> QToolButton:
            menu = QMenu(label, toolbar)
            for action in actions:
                if action is None:
                    menu.addSeparator()
                else:
                    menu.addAction(action)
            button = QToolButton(toolbar)
            button.setIcon(icons.icon(icon_name))
            button.setText(label)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setMenu(menu)
            # Like the toolbar's other buttons: the keyboard uses the menus.
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            toolbar.addWidget(button)
            return button

        def divider() -> None:
            line = QWidget(toolbar)
            line.setObjectName("toolbarDivider")
            line.setFixedWidth(14)
            toolbar.addWidget(line)

        add(self.new_action, "new_project", tr("New"))
        add(self.open_action, "open_project", tr("Open"))
        open_button = toolbar.widgetForAction(self.open_action)
        if isinstance(open_button, QToolButton):  # click opens; the arrow lists recent ones
            open_button.setMenu(self.recent_menu)
            open_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        divider()
        add(self.import_action, "import_data", tr("Import"))
        self.transform_button = add_menu(
            "transform",
            tr("Transform"),
            [
                self.column_details_action,
                self.change_type_action,
                self.derive_action,
                self.filter_action,
                self.reshape_action,
                self.summarise_action,
                self.units_action,
                self.measures_action,
                None,
                self.quality_action,
                self.reproduce_action,
            ],
        )
        add(self.new_design_action, "design", tr("Design"))
        add(self.validate_action, "validate", tr("Validate"))
        divider()
        self.analysis_button = add_menu(
            "analysis",
            tr("Analyse"),
            [
                self.guidance_action,
                None,
                self.descriptives_action,
                self.compare_action,
                self.run_anova_action,
                self.two_way_action,
                self.kruskal_action,
                self.correlation_action,
                self.regression_action,
            ],
        )
        add(self.rerun_action, "rerun", tr("Run again"))
        divider()
        self.graph_button = add_menu(
            "graph", tr("Graph"), [*self.new_graph_menu.actions(), None, self.dataset_graph_action]
        )
        add(self.new_figure_action, "figure", tr("Figure"))
        self.report_button = add_menu(
            "report", tr("Report"), [self.analysis_report_action, self.empty_report_action]
        )
        divider()
        self.archive_button = add_menu(
            "export_archive",
            tr("Archive"),
            [self.export_archive_action, self.import_archive_action],
        )
        add(self.check_action, "check_project", tr("Check"))
        self.main_toolbar = toolbar

    def _update_actions(self) -> None:
        is_open = self._session is not None
        self.close_action.setEnabled(is_open)
        self.export_archive_action.setEnabled(is_open)
        self.import_action.setEnabled(is_open)
        self.new_data_table_action.setEnabled(is_open)
        studio = self.data_studio
        shown = is_open and studio.version is not None and not studio.busy
        clean = shown and not studio.dirty and not self._reproducing
        for action in (
            self.column_details_action,
            self.change_type_action,
            self.derive_action,
            self.summarise_action,
        ):
            action.setEnabled(clean and studio.latest)
        self.filter_action.setEnabled(clean)  # an older version can still be viewed filtered
        self.reshape_action.setEnabled(clean)  # a reshape makes a new dataset from any version
        self.units_action.setEnabled(clean)  # so does one row per unit
        self.measures_action.setEnabled(clean)  # and summary measures
        self.quality_action.setEnabled(shown)
        self.reproduce_action.setEnabled(shown and not self._reproducing)
        self.new_design_action.setEnabled(is_open and self._current_version is not None)
        self.assistant_action.setEnabled(is_open and self._current_version is not None)
        self.validate_action.setEnabled(is_open and self._current_experiment is not None)
        self.run_anova_action.setEnabled(is_open)  # without a design it says what is needed
        self.compare_action.setEnabled(is_open)  # without a design it says what is needed
        self.guidance_action.setEnabled(is_open)  # without a design it says what is needed
        self.descriptives_action.setEnabled(is_open)  # without a design it says what is needed
        self.two_way_action.setEnabled(is_open)  # without a design it says what is needed
        self.kruskal_action.setEnabled(is_open)  # without a design it says what is needed
        self.correlation_action.setEnabled(is_open)  # without a design it says what is needed
        self.regression_action.setEnabled(is_open)  # without a design it says what is needed
        self.rerun_action.setEnabled(is_open and self._current_run is not None)
        self.new_graph_menu.setEnabled(is_open and self._current_run is not None)
        self.dataset_graph_action.setEnabled(is_open and self._current_version is not None)
        graph, figure = self.graph_panel, self.figure_panel
        self.save_action.setEnabled(is_open and getattr(self.tabs.currentWidget(), "dirty", False))
        self.save_graph_action.setEnabled(is_open and graph.dirty)
        self.export_graph_action.setEnabled(graph.graph_id is not None and not graph.dirty)
        self.new_figure_action.setEnabled(is_open and self.graph_list.count() > 0)
        self.save_figure_action.setEnabled(is_open and figure.dirty)
        self.export_figure_action.setEnabled(figure.figure_id is not None and not figure.dirty)
        report = self.report_panel
        self.analysis_report_action.setEnabled(is_open and self._current_run is not None)
        self.empty_report_action.setEnabled(is_open)
        self.save_report_action.setEnabled(is_open and report.dirty)
        self.export_report_action.setEnabled(report.report_id is not None and not report.dirty)

    # ---------------------------------------------------------------- projects
    @property
    def session(self) -> ProjectSession | None:
        return self._session

    def _new_project(self) -> None:
        dialog = NewProjectDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.create_project_at(
                dialog.project_root(), dialog.name.text(), dialog.description.text() or None
            )

    def create_project_at(self, root: Path, name: str, description: str | None = None) -> bool:
        try:
            self._projects.create_project(root, name, description)
        except ProjectError as exc:
            self._error(tr("The project could not be created"), exc)
            return False
        return self.open_project_at(root)

    def _open_project(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, tr("Open project folder"), str(Path.home()))
        if folder:
            self.open_project_at(Path(folder))

    def open_project_at(self, root: Path) -> bool:
        if self._session is not None and not self.close_project():
            return False
        try:
            session = self._projects.open_project(root)
        except MigrationRequiredError as exc:
            if not self.ask_upgrade(root):
                return False
            try:
                self._projects.migrate_project(root)
                session = self._projects.open_project(root)
            except ProjectError as failure:
                self._error(tr("The project could not be upgraded"), failure)
                return False
            _log.info("project upgraded: %s", failure_text(exc))
        except ProjectIntegrityError as exc:
            _log.warning("project not opened: %s", failure_text(exc))
            return self.check_project(root)
        except ProjectError as exc:
            self._error(tr("The project could not be opened"), exc)
            return False
        self._session = session
        discarded: list[object] = []
        interrupted: list[object] = []
        try:
            discarded = list(self._datasets.discard_interrupted_imports(session))
            interrupted = list(self._analyses.recover_interrupted(session))
        except ProjectError as exc:
            self._error(tr("Interrupted work from the last session could not be tidied up"), exc)
        identity = session.identity
        self.setWindowTitle(f"{identity.name} — {WINDOW_TITLE}")
        self.project_label.setText(identity.name)
        self.project_hint.setText(identity.description or "")
        self.project_hint.setVisible(bool(identity.description))
        self.location_label.setText(str(session.root))
        self.inspector.show_details(project_details(identity, session.root))
        message = tr("Opened project {identity_name}", identity_name=identity.name)
        if discarded:
            message += tr(
                "; removed partial files from {n_discarded} interrupted import(s)",
                n_discarded=len(discarded),
            )
        if interrupted:
            message += tr(
                "; {n_interrupted} unfinished analysis run(s) recorded as interrupted",
                n_interrupted=len(interrupted),
            )
        self.statusBar().showMessage(message, 10_000)
        self._remember_project(session.root, identity.name)
        self._update_actions()
        self.refresh_datasets()
        self.refresh_experiments()
        self.refresh_analyses()
        self.refresh_graphs()
        self.refresh_figures()
        self.refresh_reports()
        return True

    # ---------------------------------------------------------- recent projects
    @staticmethod
    def _recent_file() -> Path:
        return recent_projects_path(load_config())

    def recent_projects(self) -> list[RecentProject]:
        try:
            return load_recent(self._recent_file())
        except ConfigurationError as exc:  # a convenience list: start again, but say so
            _log.warning("recent projects not read: %s", failure_text(exc))
            return []

    def _save_recent(self, entries: list[RecentProject]) -> None:
        try:
            save_recent(self._recent_file(), entries)
        except (ConfigurationError, OSError) as exc:
            _log.warning("recent projects not saved: %s", failure_text(exc))

    def _remember_project(self, root: Path, name: str) -> None:
        self._save_recent(remember(self.recent_projects(), root, name, utc_now_iso()))

    def _fill_recent_menu(self) -> None:
        menu = self.recent_menu
        menu.clear()
        entries = self.recent_projects()
        if not entries:
            empty = menu.addAction(tr("No recent projects"))
            empty.setEnabled(False)
        for entry in entries:
            label = f"{entry.name} — {entry.path}"
            if not entry.available:
                label += tr(" (not found)")
            action = menu.addAction(label.replace("&", "&&"))
            action.setToolTip(plain(str(entry.path)))
            action.triggered.connect(lambda _checked=False, p=entry.path: self.open_recent(p))
        menu.addSeparator()
        clear = menu.addAction(tr("Clear Menu"))
        clear.setEnabled(bool(entries))
        clear.triggered.connect(self.clear_recent_projects)

    def open_recent(self, root: Path) -> bool:
        if not root.is_dir():
            answer = QMessageBox.question(
                self,
                tr("Project not found"),
                plain(
                    tr(
                        "There is no folder at\n{root}\n\nIt may have been moved, renamed or be on "
                        "a disk that is not connected. Remove it from the recent projects?",
                        root=root,
                    )
                ),
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._save_recent(forget(self.recent_projects(), root))
            return False
        return self.open_project_at(root)

    def clear_recent_projects(self) -> None:
        self._save_recent([])

    # ------------------------------------------------- archives, checks and repair
    def export_archive_dialog(self) -> ExportArchiveDialog | None:
        """The export dialog, or None when the user wants to finish something first."""
        if self._session is None:
            return None
        if self._import_running():
            QMessageBox.information(self, tr("Work in progress"), tr("Wait for it to finish."))
            return None
        if not self._may_leave_all():  # only saved graphs, figures and reports are archived
            return None
        return ExportArchiveDialog(self._archives, self._session, self)

    def _exec_export_archive(self) -> None:
        dialog = self.export_archive_dialog()
        if dialog is not None:
            dialog.exec()
            dialog.deleteLater()

    def import_archive_dialog(self) -> ImportArchiveDialog:
        folder = Path.home() if self._session is None else self._session.root.parent
        return ImportArchiveDialog(self._archives, folder, self)

    def _exec_import_archive(self) -> None:
        dialog = self.import_archive_dialog()
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        root = dialog.imported_root
        dialog.deleteLater()
        if accepted and root is not None:
            self.open_project_at(root)

    # ---------------------------------------------------------------- settings
    def settings_dialog(self) -> SettingsDialog:
        config = load_config()
        file = settings_path(config)
        try:
            current = load_settings(file)
        except ConfigurationError as exc:
            # Saving writes a fresh file, which is how a damaged one is repaired.
            self._error(tr("Saved settings could not be read"), exc)
            current = UserSettings()
        return SettingsDialog(
            current, file, lambda choice: locate_rscript(config, settings=choice), parent=self
        )

    def _exec_settings(self) -> None:
        dialog = self.settings_dialog()
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if accepted:
            self.refresh_r_status()

    def refresh_r_status(self) -> None:
        """Look for R again (new Settings apply at once) and update the status bar."""
        self.runtime_label.setText(tr("Checking R installation…"))
        analyses = self._analyses

        def operation(_progress: object, _cancel: object) -> tuple[str, bool]:
            analyses.runtime_check(refresh=True)  # the engine now uses the new choice
            result = check_located_r(locate_rscript(load_config()))
            return result.summary, result.status is CheckStatus.OK

        task = background.BackgroundTask(operation)
        task.signals.succeeded.connect(lambda result: self.show_environment_status(*result))
        task.signals.failed.connect(
            lambda exc: self.show_environment_status(
                tr("R could not be checked: {exc}", exc=exc), False
            )
        )
        self._r_status_task = task
        background.start(task)

    def _check_chosen_project(self) -> None:
        if self._session is not None:
            self.check_project(self._session.root)
            return
        folder = QFileDialog.getExistingDirectory(
            self, tr("Check project folder"), str(Path.home())
        )
        if folder:
            self.check_project(Path(folder))

    def check_project(self, root: Path) -> bool:
        """Show what is wrong with a project. True when it was then opened."""
        dialog = ProjectCheckDialog(self._projects, root, self)
        self.exec_check(dialog)
        wanted = dialog.open_requested
        dialog.deleteLater()
        return wanted and self.open_project_at(root)

    def exec_check(self, dialog: ProjectCheckDialog) -> None:
        dialog.exec()

    def ask_upgrade(self, root: Path) -> bool:
        """Upgrading changes the project's database, so the user decides."""
        answer = QMessageBox.question(
            self,
            tr("Upgrade project?"),
            plain(
                tr(
                    "{root_name} was made with an earlier version of {app_display_name}. "
                    "Upgrade it now? A backup of its database is kept in the project's backups "
                    "folder. Earlier versions of the program cannot open it afterwards.",
                    root_name=root.name,
                    app_display_name=APP_DISPLAY_NAME,
                )
            ),
        )
        return answer is QMessageBox.StandardButton.Yes

    def ask_unsaved(self, what: str) -> str:
        """``save``, ``discard`` or ``cancel``."""
        answer = QMessageBox.question(
            self,
            tr("Save the {what}?", what=what),
            tr("The {what} has changes that are not saved.", what=what),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
        )
        return {
            QMessageBox.StandardButton.Save: "save",
            QMessageBox.StandardButton.Discard: "discard",
        }.get(answer, "cancel")

    def _may_leave(self, panel: GraphPanel | FigurePanel | ReportPanel, what: str) -> bool:
        """True when the panel's content may be replaced."""
        if not panel.dirty:
            return True
        answer = self.ask_unsaved(what)
        return answer == "discard" or (answer == "save" and panel.save())

    def _may_leave_all(self) -> bool:
        return (
            self.may_leave_edits()
            and self._may_leave(self.graph_panel, tr("graph"))
            and self._may_leave(self.figure_panel, tr("figure"))
            and self._may_leave(self.report_panel, tr("report"))
        )

    def may_leave_edits(self) -> bool:
        """True when unsaved cell edits may be dropped (there are none, or the user agrees)."""
        if not self.data_studio.dirty:
            return True
        if self.ask_discard_edits(len(self.data_studio.table_model.pending)):
            self.data_studio.discard()
            return True
        return False

    def ask_discard_edits(self, count: int) -> bool:
        answer = QMessageBox.question(
            self,
            tr("Discard the changed cells?"),
            tr(
                "{count} changed cell(s) are not saved. Save them as a new version first "
                "(Save as New Version… below the table), or discard them.",
                count=count,
            ),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard

    def close_project(self) -> bool:
        if self._session is None:
            return True
        if self._import_running():
            QMessageBox.information(self, tr("Work in progress"), tr("Wait for it to finish."))
            return False
        if not self._may_leave_all():
            return False
        for dialog in self.findChildren(QualityDialog):
            dialog.close()  # it shows a version of the project being closed
        self.data_studio.clear()
        self.dataset_list.clear()
        self.experiment_list.clear()
        self.design_panel.clear()
        self.analysis_list.clear()
        self.analysis_panel.clear()
        self.graph_list.clear()
        self.graph_panel.clear()
        self.figure_list.clear()
        self.figure_panel.clear()
        self.report_list.clear()
        self.report_panel.clear()
        self._current_run = None
        self._current_version = self._current_experiment = None
        self.table_title.setText(tr("No dataset selected"))
        self.table_state.setText("")
        session, self._session = self._session, None
        session.close()
        self.setWindowTitle(WINDOW_TITLE)
        self.project_label.setText(tr("No project open"))
        self.project_hint.setText(tr("Create or open a project to begin."))
        self.project_hint.setVisible(True)
        self.location_label.setText("")
        self.inspector.clear()
        self.statusBar().showMessage(tr("Project closed"), 5000)
        self._update_actions()
        return True

    def _import_running(self) -> bool:
        dialogs = [*self.findChildren(ImportDialog), *self.findChildren(DesignDialog)]
        dialogs += self.findChildren(AnalysisDialog)
        dialogs += self.findChildren(ExportDialog)
        dialogs += self.findChildren(ExportArchiveDialog)
        dialogs += self.findChildren(OperationDialog)
        dialogs += self.findChildren(QualityDialog)
        busy = self.validating or self.analysis_running or self.data_studio.busy
        return busy or self._reproducing or any(w.busy for w in dialogs)

    # ---------------------------------------------------------------- datasets
    def refresh_datasets(self, select: str | None = None) -> None:
        if self._session is None:
            return
        try:
            versions = self._datasets.list_datasets(self._session)
        except ProjectError as exc:
            self._error(tr("The datasets could not be listed"), exc)
            return
        self.dataset_list.blockSignals(True)
        self.dataset_list.clear()
        for version in versions:
            source = version.raw_file.original_name if version.raw_file else ""
            self.dataset_list.add_row(
                version.dataset_version_id,
                [
                    version.dataset_name,
                    tr(
                        "v{version_number} · {row_count:,} rows × {column_count} columns",
                        version_number=version.version_number,
                        row_count=version.row_count,
                        column_count=version.column_count,
                    )
                    + (f" · {source}" if source else ""),
                    short_time(version.created_at),
                ],
            )
        self.dataset_list.blockSignals(False)
        if not versions:
            self.table_title.setText(tr("No datasets yet — use Data › Import Data…"))
            return
        target = select or versions[-1].dataset_version_id
        for row in range(self.dataset_list.count()):
            if self.dataset_list.identifier_at(row) == target:
                self.dataset_list.setCurrentRow(row)

    def _dataset_selected(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.show_dataset(ItemTable.identifier(current))

    def show_dataset(self, dataset_version_id: str) -> bool:
        if self._session is None:
            return False
        studio = self.data_studio
        current = studio.version.dataset_version_id if studio.version else None
        if dataset_version_id != current and not self.may_leave_edits():
            self._select(self.dataset_list, self._current_version)
            if studio.version is not None:
                studio.set_versions(self._version_labels(studio.version), current or "")
            return False
        try:
            version = self._datasets.get_version(self._session, dataset_version_id)
            versions = self._datasets.list_versions(self._session, version.dataset_id)
            studio.show_version(
                self._session, version, latest=versions[-1].version_number == version.version_number
            )
        except ProjectError as exc:
            studio.clear()
            self.table_title.setText(tr("This dataset cannot be displayed"))
            message = html.escape(error_text(exc)).replace("\n", "<br>")
            self.table_state.setText(f"<span style='color:#b00020'>{message}</span>")
            return False
        studio.set_versions(self._version_labels(version, versions), dataset_version_id)
        self.table_title.setText(self._describe(version))
        try:
            record = self._datasets.transformation_for(self._session, dataset_version_id)
        except ProjectError as exc:  # shown without its origin rather than not at all
            _log.warning("transformation record not read: %s", failure_text(exc))
            record = None
        self.inspector.show_details(dataset_details(version, record))
        self._current_version = dataset_version_id
        self._update_actions()
        return True

    def _version_labels(
        self, version: DatasetVersionInfo, versions: list[DatasetVersionInfo] | None = None
    ) -> list[tuple[str, str]]:
        if versions is None:
            assert self._session is not None
            versions = self._datasets.list_versions(self._session, version.dataset_id)
        latest = versions[-1].version_number
        return [
            (
                v.dataset_version_id,
                tr("Version {version_number}", version_number=v.version_number)
                + (tr(" (latest)") if v.version_number == latest else "")
                + f" · {short_time(v.created_at)}",
            )
            for v in versions
        ]

    def _edits_saved(self, version: DatasetVersionInfo) -> None:
        self.statusBar().showMessage(
            tr(
                "Saved as version {version_number} of {dataset_name}; "
                "the earlier version is unchanged",
                version_number=version.version_number,
                dataset_name=version.dataset_name,
            ),
            15_000,
        )
        self.refresh_datasets(select=version.dataset_version_id)
        self.show_dataset(version.dataset_version_id)

    # ------------------------------------------------------ edits and transformations
    def transform_dialog(self, kind: type[OperationDialog], **options: object) -> OperationDialog:
        """Create a dialog for the shown version; the caller shows it (``exec``/``open``)."""
        studio = self.data_studio
        assert self._session is not None and studio.version is not None
        dialog = kind(self._datasets, self._session, studio.version, self, **options)
        new_dataset = (ReshapeDialog, UnitsFromColumnsDialog, SummaryMeasuresDialog)
        if not studio.latest and kind not in new_dataset:
            dialog.run_button.setEnabled(False)
            dialog.run_button.setToolTip(tr("Only the latest version can be changed"))
        dialog.accepted.connect(lambda: self._transform_finished(dialog))
        return dialog

    def _exec_dialog(self, kind: type[OperationDialog]) -> None:
        if self._session is not None and self.data_studio.version is not None:
            self.transform_dialog(kind).exec()

    def _exec_column_details(self, column_id: str | None = None) -> None:
        studio = self.data_studio
        if self._session is None or studio.version is None:
            return
        if not studio.latest or studio.dirty:
            self.statusBar().showMessage(
                tr("Column details can be changed in the latest version, with no unsaved cells"),
                10_000,
            )
            return
        self.transform_dialog(ColumnDetailsDialog, focus=column_id).exec()

    def _transform_finished(self, dialog: OperationDialog) -> None:
        if isinstance(dialog, FilterDialog) and dialog.view_conditions is not None:
            if self.data_studio.show_filter(dialog.view_conditions):
                self.statusBar().showMessage(
                    tr("Showing the matching rows only: a view, nothing is changed"), 10_000
                )
            return
        version = dialog.result_version
        if version is None:
            return
        if version.version_number == 1:
            message = tr("Created dataset {dataset_name}", dataset_name=version.dataset_name)
        else:
            message = tr(
                "Saved as version {version_number} of {dataset_name}; "
                "the earlier version is unchanged",
                version_number=version.version_number,
                dataset_name=version.dataset_name,
            )
        self.statusBar().showMessage(message, 15_000)
        self.refresh_datasets(select=version.dataset_version_id)
        self.show_dataset(version.dataset_version_id)

    def quality_dialog(self) -> QualityDialog:
        studio = self.data_studio
        assert self._session is not None and studio.version is not None
        dialog = QualityDialog(self._datasets, self._session, studio.version, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.rows_requested.connect(lambda rows, columns: studio.select_rows(rows, columns))
        return dialog

    def reproduce_current(self) -> bool:
        """Re-run the shown version's record off the GUI thread and report the outcome."""
        studio = self.data_studio
        if self._session is None or studio.version is None or self._reproducing:
            return False
        session, version_id = self._session, studio.version.dataset_version_id
        task = background.BackgroundTask(
            lambda _p, _c: self._datasets.reproduce(session, version_id)
        )
        task.signals.succeeded.connect(self._reproduced)
        task.signals.failed.connect(self._reproduce_failed)
        self._reproducing = True
        self.statusBar().showMessage(tr("Reproducing this version from its record…"))
        self._update_actions()
        background.start(task)
        return True

    def _reproduced(self, result: Reproduction) -> None:
        self._reproducing = False
        self.last_reproduction = result
        self._update_actions()
        titles = {
            ReproductionStatus.REPRODUCED: tr("Reproduced"),
            ReproductionStatus.DIFFERENT: tr("Not the same"),
            ReproductionStatus.NOT_REPRODUCIBLE: tr("Cannot be reproduced"),
        }
        details = "\n".join(f"• {d}" for d in result.differences[:SHOWN_DIFFERENCES])
        if len(result.differences) > SHOWN_DIFFERENCES:
            details += tr("\n• … and {more} more", more=len(result.differences) - SHOWN_DIFFERENCES)
        icon = (
            QMessageBox.Icon.Information
            if result.status is ReproductionStatus.REPRODUCED
            else QMessageBox.Icon.Warning
        )
        self.statusBar().showMessage(
            tr("Reproduction: {outcome}", outcome=titles[result.status]), 15_000
        )
        self._show_message(icon, titles[result.status], result.message, details)

    def _reproduce_failed(self, exc: BaseException) -> None:
        self._reproducing = False
        self.last_reproduction = None
        self._update_actions()
        self.statusBar().showMessage(tr("The reproduction could not run"), 15_000)
        self._show_message(
            QMessageBox.Icon.Warning, tr("The reproduction could not run"), problem_text(exc), ""
        )

    def _show_message(self, icon: QMessageBox.Icon, title: str, text: str, details: str) -> None:
        # macOS does not show message-box titles, so the outcome is the main text.
        box = QMessageBox(icon, title, title, QMessageBox.StandardButton.Close, self)
        box.setInformativeText(plain(text))
        if details:
            box.setDetailedText(details)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.message_box = box
        box.open()  # not modal to the app: tests and other work are not blocked

    @staticmethod
    def _describe(version: DatasetVersionInfo) -> str:
        source = (
            tr(" · from {original_name}", original_name=version.raw_file.original_name)
            if version.raw_file
            else ""
        )
        return tr(
            "{dataset_name} · version {version_number} · "
            "{row_count:,} rows × {column_count} columns{source}",
            dataset_name=version.dataset_name,
            version_number=version.version_number,
            row_count=version.row_count,
            column_count=version.column_count,
            source=source,
        )

    def _import_data(self) -> None:
        if self._session is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Import data"), str(Path.home()), IMPORT_FILTER
        )
        if path:
            self.import_file(Path(path)).exec()

    def import_file(self, path: Path) -> ImportDialog:
        """Create the import dialog for ``path``; the caller shows it (``exec``/``open``)."""
        assert self._session is not None
        dialog = ImportDialog(self._datasets, self._session, path, self)
        dialog.accepted.connect(lambda: self._import_finished(dialog))
        return dialog

    def new_data_table_dialog(self) -> NewDataTableDialog:
        """Create the dialog for a typed table; the caller shows it (``exec``/``open``)."""
        assert self._session is not None
        dialog = NewDataTableDialog(self._datasets, self._session, self)
        dialog.accepted.connect(lambda: self._table_created(dialog))
        return dialog

    def _table_created(self, dialog: NewDataTableDialog) -> None:
        version = dialog.result_version
        if version is None:
            return
        message = tr(
            "Created {dataset_name}: {row_count:,} rows × {column_count} columns, "
            "kept as an original file with its checksum",
            dataset_name=version.dataset_name,
            row_count=version.row_count,
            column_count=version.column_count,
        )
        layout = (version.transformation or {}).get("typed_table") or {}
        if layout.get("replicates") == "technical":
            message += tr(
                ". Its technical repeats are not yet one value per unit: "
                "use Data › Summarise Technical Repeats"
            )
        self.statusBar().showMessage(message, 20_000)
        self.refresh_datasets(select=version.dataset_version_id)

    def _import_finished(self, dialog: ImportDialog) -> None:
        version = dialog.result_version
        if version is None:
            return
        message = tr(
            "Imported {dataset_name}: {row_count:,} rows × {column_count} columns",
            dataset_name=version.dataset_name,
            row_count=version.row_count,
            column_count=version.column_count,
        )
        left_out = len((version.transformation or {}).get("excluded_columns") or [])
        if left_out:
            message += tr("; {left_out} source column(s) left out", left_out=left_out)
        if version.warnings:
            message += tr(
                "; {n_warnings} warning(s), shown in the inspector",
                n_warnings=len(version.warnings),
            )
        self.statusBar().showMessage(message, 15_000)
        self.refresh_datasets(select=version.dataset_version_id)

    # -------------------------------------------------------------- experiments
    def refresh_experiments(self, select: str | None = None) -> None:
        if self._session is None:
            return
        try:
            experiments = self._experiments.list_experiments(self._session)
        except ProjectError as exc:
            self._error(tr("The experiments could not be listed"), exc)
            return
        self.experiment_list.blockSignals(True)
        self.experiment_list.clear()
        for info in experiments:
            design = info.design
            self.experiment_list.add_row(
                info.experiment_id,
                [
                    design.name,
                    experiment_line(design),
                    short_time(info.created_at),
                ],
            )
        self.experiment_list.blockSignals(False)
        if select is not None:
            for row in range(self.experiment_list.count()):
                if self.experiment_list.identifier_at(row) == select:
                    self.experiment_list.setCurrentRow(row)

    def _experiment_selected(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.show_experiment(ItemTable.identifier(current))

    def show_experiment(self, experiment_id: str) -> bool:
        if self._session is None:
            return False
        try:
            info = self._experiments.get_experiment(self._session, experiment_id)
            mappings = self._experiments.mappings(self._session, experiment_id)
            columns: dict[str, str] = {}
            names: dict[str, str] = {}
            validation = None
            for mapping in mappings:
                version_id = mapping.mapping.dataset_version_id
                version = self._datasets.get_version(self._session, version_id)
                names[version_id] = f"{version.dataset_name} (v{version.version_number})"
                columns.update({c.column_id: c.name for c in version.columns})
            if mappings:
                validation = self._experiments.latest_validation(
                    self._session, experiment_id, mappings[0].mapping.dataset_version_id
                )
        except ProjectError as exc:
            self._error(tr("The experiment could not be shown"), exc)
            return False
        self.design_panel.show_experiment(info, mappings, validation, columns, names)
        self.inspector.show_details(experiment_details(info))
        self._current_experiment = experiment_id
        self.tabs.setCurrentWidget(self.design_panel)
        self._update_actions()
        return True

    def new_design(self) -> DesignDialog:
        """Create the design dialog for the selected dataset; the caller shows it."""
        assert self._session is not None and self._current_version is not None
        version = self._datasets.get_version(self._session, self._current_version)
        dialog = DesignDialog(self._experiments, self._session, version, self)
        dialog.accepted.connect(lambda: self._design_finished(dialog))
        return dialog

    def design_assistant(self) -> DesignAssistantDialog:
        """Create the design assistant for the selected dataset; the caller shows it. When
        the user chooses Open New Design, New Design opens with the type and columns filled
        in."""
        assert self._session is not None and self._current_version is not None
        version = self._datasets.get_version(self._session, self._current_version)
        dialog = DesignAssistantDialog(self._experiments, self._session, version, self)
        dialog.accepted.connect(lambda: self._assistant_finished(dialog))
        return dialog

    def _exec_assistant_dialog(self) -> None:
        if self._session is not None and self._current_version is not None:
            self.design_assistant().exec()

    def _assistant_finished(self, assistant: DesignAssistantDialog) -> None:
        advice, unit = assistant.advice, assistant.answers().unit_column_id
        if not advice.ready or advice.design_type is None or unit is None:
            return
        dialog = self.new_design()
        dialog.preset(
            advice.design_type,
            advice.pairing,
            unit,
            advice.factor_column_ids,
            advice.pair_column_id,
        )
        self.last_design_dialog = dialog
        dialog.open()

    def _exec_design_dialog(self) -> None:
        if self._session is not None and self._current_version is not None:
            self.new_design().exec()

    def _design_finished(self, dialog: DesignDialog) -> None:
        info = dialog.result_experiment
        if info is None:
            return
        self.statusBar().showMessage(
            tr("Created experiment {design_name}", design_name=info.design.name), 10_000
        )
        self.refresh_experiments(select=info.experiment_id)

    def validate_current_design(self) -> bool:
        """Re-validate every mapping of the selected experiment on a worker thread."""
        if self._session is None or self._current_experiment is None or self.validating:
            return False
        session, experiment_id = self._session, self._current_experiment

        def work(_progress: object, _cancel: object) -> None:
            for mapping in self._experiments.mappings(session, experiment_id):
                self._experiments.validate(
                    session, experiment_id, mapping.mapping.dataset_version_id
                )

        task = background.BackgroundTask(work)
        task.signals.succeeded.connect(lambda _r: self._validation_done(experiment_id))
        task.signals.failed.connect(lambda exc: self._validation_failed(exc))
        self._validation_task = task
        self.design_panel.status.setText(tr("Validating…"))
        self.design_panel.validate_button.setEnabled(False)
        background.start(task)
        return True

    @property
    def validating(self) -> bool:
        return self._validation_task is not None

    def _validation_done(self, experiment_id: str) -> None:
        self._validation_task = None
        if self._session is not None:
            self.show_experiment(experiment_id)

    def _validation_failed(self, exc: BaseException) -> None:
        self._validation_task = None
        self.design_panel.validate_button.setEnabled(True)
        self._error(tr("The design could not be validated"), exc)

    # ---------------------------------------------------------------- analyses
    @property
    def analysis_running(self) -> bool:
        return getattr(self, "_rerun_task", None) is not None

    def refresh_analyses(self, select: tuple[str, int] | None = None) -> None:
        if self._session is None:
            return
        try:
            runs = self._analyses.list_runs(self._session)
        except ProjectError as exc:
            self._error(tr("The analyses could not be listed"), exc)
            return
        self.analysis_list.blockSignals(True)
        self.analysis_list.clear()
        for run in runs:
            status = str(run.execution.status).replace("_", " ")
            review = str(run.review_status).replace("_", " ")
            self.analysis_list.add_row(
                (run.analysis_id, run.revision),
                [
                    run.name,
                    tr(
                        "revision {revision} · {status} · {review}",
                        revision=run.revision,
                        status=status,
                        review=review,
                    ),
                    short_time(run.created_at),
                ],
            )
        self.analysis_list.blockSignals(False)
        if select is not None:
            for row in range(self.analysis_list.count()):
                if tuple(self.analysis_list.identifier_at(row)) == select:
                    self.analysis_list.setCurrentRow(row)

    def _analysis_selected(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is not None:
            analysis_id, revision = ItemTable.identifier(current)
            self.show_analysis(analysis_id, int(revision))

    def show_analysis(self, analysis_id: str, revision: int) -> bool:
        if self._session is None:
            return False
        try:
            run = self._analyses.get_run(self._session, analysis_id, revision)
            text = None
            if run.result is not None:
                text = self._analyses.manuscript_text(self._session, run).as_text()
        except ProjectError as exc:
            self._error(tr("The analysis could not be shown"), exc)
            return False
        self.analysis_panel.show_run(run, text)
        self.inspector.show_details(analysis_details(run))
        self._current_run = (analysis_id, revision)
        self.tabs.setCurrentWidget(self._analysis_tab)
        self._update_actions()
        return True

    def run_analysis_dialog(self) -> AnalysisDialog:
        """Create the ANOVA dialog for the selected experiment's first mapping."""
        assert self._session is not None and self._current_experiment is not None
        mappings = self._experiments.mappings(self._session, self._current_experiment)
        if not mappings:
            raise ProjectError(tr("The experiment is not mapped to a dataset"))
        dialog = AnalysisDialog(
            self._analyses,
            self._session,
            self._current_experiment,
            mappings[0].mapping.dataset_version_id,
            self,
        )
        dialog.accepted.connect(lambda: self._analysis_finished(dialog.result_run))
        return dialog

    def run_comparison_dialog(self) -> ComparisonDialog:
        """Create the two-group comparison dialog; the methods offered follow the design."""
        assert self._session is not None and self._current_experiment is not None
        mappings = self._experiments.mappings(self._session, self._current_experiment)
        if not mappings:
            raise ProjectError(tr("The experiment is not mapped to a dataset"))
        info = self._experiments.get_experiment(self._session, self._current_experiment)
        dialog = ComparisonDialog(
            self._analyses,
            self._session,
            self._current_experiment,
            mappings[0].mapping.dataset_version_id,
            paired=info.design.design_type is DesignType.PAIRED,
            parent=self,
        )
        dialog.accepted.connect(lambda: self._analysis_finished(dialog.result_run))
        return dialog

    def run_two_way_dialog(self) -> TwoWayDialog:
        """Create the two-way ANOVA dialog for the selected experiment's first mapping."""
        assert self._session is not None and self._current_experiment is not None
        mappings = self._experiments.mappings(self._session, self._current_experiment)
        if not mappings:
            raise ProjectError(tr("The experiment is not mapped to a dataset"))
        dialog = TwoWayDialog(
            self._analyses,
            self._session,
            self._current_experiment,
            mappings[0].mapping.dataset_version_id,
            self,
        )
        dialog.accepted.connect(lambda: self._analysis_finished(dialog.result_run))
        return dialog

    def run_kruskal_dialog(self) -> KruskalWallisDialog:
        """Create the Kruskal–Wallis dialog for the selected experiment's first mapping."""
        assert self._session is not None and self._current_experiment is not None
        mappings = self._experiments.mappings(self._session, self._current_experiment)
        if not mappings:
            raise ProjectError(tr("The experiment is not mapped to a dataset"))
        dialog = KruskalWallisDialog(
            self._analyses,
            self._session,
            self._current_experiment,
            mappings[0].mapping.dataset_version_id,
            self,
        )
        dialog.accepted.connect(lambda: self._analysis_finished(dialog.result_run))
        return dialog

    def run_descriptives_dialog(self) -> DescriptivesDialog:
        """Create the descriptive statistics dialog for the selected experiment."""
        assert self._session is not None and self._current_experiment is not None
        dialog = DescriptivesDialog(
            self._analyses, self._session, self._current_experiment, self._mapped_version(), self
        )
        dialog.accepted.connect(lambda: self._analysis_finished(dialog.result_run))
        return dialog

    def _mapped_version(self) -> str:
        assert self._session is not None and self._current_experiment is not None
        mappings = self._experiments.mappings(self._session, self._current_experiment)
        if not mappings:
            raise ProjectError(tr("The experiment is not mapped to a dataset"))
        return mappings[0].mapping.dataset_version_id

    def guidance_dialog(self) -> GuidanceDialog:
        """Create the guided choice for the selected experiment (ADR-024); it runs nothing."""
        assert self._session is not None and self._current_experiment is not None
        facts = self._analyses.design_facts(
            self._session, self._current_experiment, self._mapped_version()
        )
        return GuidanceDialog(facts, self)

    def method_dialog(self, method: Method) -> AnalysisDialog:
        """The ordinary dialog of an advised method, with that method selected."""
        makers: dict[Method, Callable[[], AnalysisDialog]] = {
            Method.DESCRIPTIVES: self.run_descriptives_dialog,
            Method.WELCH_ANOVA: self.run_analysis_dialog,
            Method.CLASSICAL_ANOVA: self.run_analysis_dialog,
            Method.DUNNETT: self.run_analysis_dialog,
            Method.KRUSKAL_WALLIS: self.run_kruskal_dialog,
            Method.TWO_WAY_ANOVA: self.run_two_way_dialog,
            Method.PEARSON: self.run_correlation_dialog,
            Method.SPEARMAN: self.run_correlation_dialog,
            Method.REGRESSION: self.run_regression_dialog,
        }
        dialog = makers.get(method, self.run_comparison_dialog)()
        preselect(dialog, method)
        return dialog

    def _design_missing(self) -> bool:
        """True when an analysis cannot start: without a design it says what is needed and
        offers to make one from the selected dataset (M10, ADR-029)."""
        if self._session is None:
            return True
        if self._current_experiment is not None:
            return False
        if self.ask_for_design(has_dataset=self._current_version is not None):
            self._exec_design_dialog()
        return True

    def ask_for_design(self, *, has_dataset: bool) -> bool:
        """Explain that analyses need a design; True when the user wants to make one now."""
        text = tr(
            "An analysis needs to know what one independent unit is (a culture, an animal, a "
            "patient) and which column holds the groups or the measured variables."
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(tr("First describe the experiment"))
        if not has_dataset:
            box.setInformativeText(
                text + " " + tr("Import a dataset, or select one in the list, then make a design.")
            )
            box.setStandardButtons(QMessageBox.StandardButton.Close)
            box.exec()
            return False
        box.setInformativeText(text + " " + tr("Make a design from the selected dataset now?"))
        make = box.addButton(tr("New Design…"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(make)
        box.exec()
        return box.clickedButton() is make

    def _exec_guidance_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            guidance = self.guidance_dialog()
            guidance.exec()
            if guidance.chosen is None:
                return
            dialog = self.method_dialog(guidance.chosen)
        except ProjectError as exc:
            self._error(tr("The method cannot be chosen"), exc)
            return
        dialog.exec()

    def _exec_descriptives_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_descriptives_dialog()
        except ProjectError as exc:
            self._error(tr("The description cannot be started"), exc)
            return
        dialog.exec()

    def _variables_dialog[Dialog: VariablesDialog](self, kind: type[Dialog]) -> Dialog:
        """A correlation or regression dialog over the selected experiment's variables."""
        assert self._session is not None and self._current_experiment is not None
        mappings = self._experiments.mappings(self._session, self._current_experiment)
        if not mappings:
            raise ProjectError(tr("The experiment is not mapped to a dataset"))
        version_id = mappings[0].mapping.dataset_version_id
        variables = self._analyses.measured_variables(
            self._session, self._current_experiment, version_id
        )
        dialog = kind(
            self._analyses, self._session, self._current_experiment, version_id, variables, self
        )
        dialog.accepted.connect(lambda: self._analysis_finished(dialog.result_run))
        return dialog

    def run_correlation_dialog(self) -> CorrelationDialog:
        return self._variables_dialog(CorrelationDialog)

    def run_regression_dialog(self) -> RegressionDialog:
        return self._variables_dialog(RegressionDialog)

    def _exec_correlation_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_correlation_dialog()
        except ProjectError as exc:
            self._error(tr("The correlation cannot be started"), exc)
            return
        dialog.exec()

    def _exec_regression_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_regression_dialog()
        except ProjectError as exc:
            self._error(tr("The linear regression cannot be started"), exc)
            return
        dialog.exec()

    def _exec_kruskal_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_kruskal_dialog()
        except ProjectError as exc:
            self._error(tr("The Kruskal–Wallis test cannot be started"), exc)
            return
        dialog.exec()

    def _exec_two_way_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_two_way_dialog()
        except ProjectError as exc:
            self._error(tr("The two-way ANOVA cannot be started"), exc)
            return
        dialog.exec()

    def _exec_comparison_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_comparison_dialog()
        except ProjectError as exc:
            self._error(tr("The comparison cannot be started"), exc)
            return
        dialog.exec()

    def _exec_analysis_dialog(self) -> None:
        if self._design_missing():
            return
        try:
            dialog = self.run_analysis_dialog()
        except ProjectError as exc:
            self._error(tr("The analysis cannot be started"), exc)
            return
        dialog.exec()

    def _analysis_finished(self, run: AnalysisRun | None) -> None:
        if run is None:
            return
        self.statusBar().showMessage(
            tr(
                "{run_name}: revision {revision} {status}",
                run_name=run.name,
                revision=run.revision,
                status=run.execution.status,
            ),
            10_000,
        )
        self.refresh_analyses(select=(run.analysis_id, run.revision))
        self.report_panel.refresh()

    def rerun_current_analysis(self) -> bool:
        """Run the selected analysis again (new revision) on a worker thread."""
        if self._session is None or self._current_run is None or self.analysis_running:
            return False
        session = self._session
        previous = self._analyses.get_run(session, *self._current_run)
        task = background.BackgroundTask(
            lambda progress, cancel: self._analyses.rerun(
                session, previous, progress=progress, cancel=cancel
            )
        )
        task.signals.succeeded.connect(self._rerun_done)
        task.signals.failed.connect(self._rerun_failed)
        self._rerun_task = task
        self.statusBar().showMessage(tr("Running the analysis in R…"))
        background.start(task)
        return True

    def _rerun_done(self, run: AnalysisRun) -> None:
        self._rerun_task = None
        self._analysis_finished(run)

    def _rerun_failed(self, exc: BaseException) -> None:
        self._rerun_task = None
        self._error(tr("The analysis could not be run"), exc)

    # ------------------------------------------------------------------ graphs
    @staticmethod
    def _unused_name(base: str, used: set[str]) -> str:
        name, number = base, 2
        while name in used:
            name, number = f"{base} ({number})", number + 1
        return name

    @staticmethod
    def _select(widget: ItemTable, identifier: str | None) -> None:
        """Mark an entry as current without opening it again."""
        widget.blockSignals(True)
        widget.setCurrentRow(-1)
        for row in range(widget.count()):
            if widget.identifier_at(row) == identifier:
                widget.setCurrentRow(row)
        widget.blockSignals(False)

    def _fill(
        self, widget: ItemTable, entries: list[tuple[str, list[str]]], now: str | None
    ) -> None:
        widget.blockSignals(True)
        widget.clear()
        for identifier, values in entries:
            widget.add_row(identifier, values)
        widget.blockSignals(False)
        self._select(widget, now)
        self._update_actions()

    def refresh_graphs(self) -> None:
        if self._session is None:
            return
        try:
            graphs = self._graphs.list(self._session)
        except ProjectError as exc:
            self._error(tr("The graphs could not be listed"), exc)
            return
        entries = [
            (
                g.graph_id,
                [
                    g.name,
                    GRAPH_TYPE_LABELS.get(g.spec.graph_type, str(g.spec.graph_type))
                    + (
                        tr(" · linked to an analysis")
                        if g.spec.analysis
                        else tr(" · from the data")
                    ),
                    short_time(g.updated_at),
                ],
            )
            for g in graphs
        ]
        self._fill(self.graph_list, entries, self.graph_panel.graph_id)

    def _graph_selected(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.show_graph(ItemTable.identifier(current))

    def show_graph(self, graph_id: str) -> bool:
        if self._session is None:
            return False
        if not self._may_leave(self.graph_panel, tr("graph")):
            self._select(self.graph_list, self.graph_panel.graph_id)
            return False
        try:
            info = self._graphs.get(self._session, graph_id)
        except ProjectError as exc:
            self._error(tr("The graph could not be shown"), exc)
            return False
        self.graph_panel.open_graph(self._session, info)
        self.inspector.show_details(graph_details(info))
        self._select(self.graph_list, graph_id)
        self.tabs.setCurrentWidget(self.graph_panel)
        return True

    def new_graph_from_analysis(self, kind: GraphType) -> bool:
        if self._session is None or self._current_run is None:
            return False
        if not self._may_leave(self.graph_panel, tr("graph")):
            return False
        try:
            run = self._analyses.get_run(self._session, *self._current_run)
            spec = self._graphs.spec_from_analysis(self._session, *self._current_run, kind)
            used = {g.name for g in self._graphs.list(self._session)}
        except ProjectError as exc:
            self._error(tr("The graph could not be made"), exc)
            return False
        name = self._unused_name(f"{run.name} · {GRAPH_TYPE_LABELS[kind].lower()}", used)
        self._show_new_graph(name, spec)
        return True

    def _show_new_graph(self, name: str, spec: object) -> None:
        assert self._session is not None
        self.graph_panel.open_new(self._session, name, spec)  # type: ignore[arg-type]
        self._select(self.graph_list, None)
        self.tabs.setCurrentWidget(self.graph_panel)

    def _exec_dataset_graph(self) -> None:
        if self._session is None or self._current_version is None:
            return
        version = self._datasets.get_version(self._session, self._current_version)
        dialog = NewDatasetGraphDialog(version, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.new_graph_from_dataset(
                dialog.x.currentData(),
                dialog.y_column() or "",
                GraphType(dialog.kind.currentData()),
                dialog.series_column(),
                dialog.colour_column(),
            )

    def new_graph_from_dataset(
        self,
        x_column: str,
        y_column: str,
        kind: GraphType,
        series_column: str | None = None,
        colour_column: str | None = None,
    ) -> bool:
        if self._session is None or self._current_version is None:
            return False
        if not self._may_leave(self.graph_panel, tr("graph")):
            return False
        try:
            version = self._datasets.get_version(self._session, self._current_version)
            spec = self._graphs.spec_from_dataset(
                self._session,
                self._current_version,
                x_column,
                y_column,
                kind,
                series_column,
                colour_column,
            )
            used = {g.name for g in self._graphs.list(self._session)}
        except ProjectError as exc:
            self._error(tr("The graph could not be made"), exc)
            return False
        label = f"{version.dataset_name} · {GRAPH_TYPE_LABELS[kind].lower()}"
        self._show_new_graph(self._unused_name(label, used), spec)
        return True

    def _graph_saved(self, graph_id: str) -> None:
        self.refresh_graphs()
        if self._session is not None:
            try:
                self.inspector.show_details(
                    graph_details(self._graphs.get(self._session, graph_id))
                )
            except ProjectError as exc:
                _log.warning("saved graph could not be described: %s", failure_text(exc))
        if self._session is not None and self.figure_panel.figure_id is not None:
            self.figure_panel.refresh_graphs(self._graphs.list(self._session))
        self.report_panel.refresh()
        self.statusBar().showMessage(tr("Graph saved"), 5000)

    # ----------------------------------------------------------------- figures
    def refresh_figures(self) -> None:
        if self._session is None:
            return
        try:
            figures = self._figures.list(self._session)
        except ProjectError as exc:
            self._error(tr("The figures could not be listed"), exc)
            return
        entries = [
            (
                f.figure_id,
                [
                    f.name,
                    tr(
                        "{n_objects} objects · {width_mm:g} × {height_mm:g} mm",
                        n_objects=len(f.objects),
                        width_mm=f.page.width_mm,
                        height_mm=f.page.height_mm,
                    ),
                    short_time(f.updated_at),
                ],
            )
            for f in figures
        ]
        self._fill(self.figure_list, entries, self.figure_panel.figure_id)

    def _figure_selected(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.show_figure(ItemTable.identifier(current))

    def show_figure(self, figure_id: str) -> bool:
        if self._session is None:
            return False
        if not self._may_leave(self.figure_panel, tr("figure")):
            self._select(self.figure_list, self.figure_panel.figure_id)
            return False
        try:
            info = self._figures.get(self._session, figure_id)
            graphs = self._graphs.list(self._session)
        except ProjectError as exc:
            self._error(tr("The figure could not be shown"), exc)
            return False
        self.figure_panel.open_figure(self._session, info, graphs)
        self.inspector.show_details(figure_details(info))
        self._select(self.figure_list, figure_id)
        self.tabs.setCurrentWidget(self.figure_panel)
        return True

    def _exec_new_figure(self) -> None:
        if self._session is None:
            return
        used = {f.name for f in self._figures.list(self._session)}
        dialog = NewFigureDialog(
            self._graphs.list(self._session), self._unused_name(tr("Figure 1"), used), self
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.new_two_panel_figure(
                dialog.name.text(),
                dialog.panels[0].currentData(),
                dialog.panels[1].currentData(),
                dialog.title.text().strip(),
            )

    def new_two_panel_figure(self, name: str, graph_a: str, graph_b: str, title: str = "") -> bool:
        if self._session is None or not self._may_leave(self.figure_panel, tr("figure")):
            return False
        try:
            info = self._figures.create_two_panel(
                self._session, name, graph_a, graph_b, title=title
            )
        except ProjectError as exc:
            self._error(tr("The figure could not be made"), exc)
            return False
        self.figure_panel.clear()
        self.refresh_figures()
        return self.show_figure(info.figure_id)

    def _figure_saved(self, figure_id: str) -> None:
        self.refresh_figures()
        if self._session is not None:
            try:
                info = self._figures.get(self._session, figure_id)
                self.inspector.show_details(figure_details(info))
            except ProjectError as exc:
                _log.warning("saved figure could not be described: %s", failure_text(exc))
        self.report_panel.refresh()
        self.statusBar().showMessage(tr("Figure saved"), 5000)

    # ----------------------------------------------------------------- reports
    def refresh_reports(self) -> None:
        if self._session is None:
            return
        try:
            reports = self._reports.list(self._session)
        except ProjectError as exc:
            self._error(tr("The reports could not be listed"), exc)
            return
        entries = [
            (
                r.report_id,
                [
                    r.name,
                    tr(
                        "{n_blocks} blocks · {page_size}",
                        n_blocks=len(r.spec.blocks),
                        page_size=r.spec.page_size,
                    ),
                    short_time(r.updated_at),
                ],
            )
            for r in reports
        ]
        self._fill(self.report_list, entries, self.report_panel.report_id)

    def _report_selected(self, current: QTreeWidgetItem | None, _previous: object) -> None:
        if current is not None:
            self.show_report(ItemTable.identifier(current))

    def show_report(self, report_id: str) -> bool:
        if self._session is None:
            return False
        if not self._may_leave(self.report_panel, tr("report")):
            self._select(self.report_list, self.report_panel.report_id)
            return False
        try:
            info = self._reports.get(self._session, report_id)
        except ProjectError as exc:
            self._error(tr("The report could not be shown"), exc)
            return False
        self.report_panel.open_report(self._session, info)
        self.inspector.show_details(report_details(info))
        self._select(self.report_list, report_id)
        self.tabs.setCurrentWidget(self.report_panel)
        return True

    def new_report(self, *, linked: bool) -> bool:
        """A report of the selected analysis revision, or one with a single text block."""
        if self._session is None or (linked and self._current_run is None):
            return False
        if not self._may_leave(self.report_panel, tr("report")):
            return False
        try:
            if linked:
                assert self._current_run is not None
                spec = self._reports.spec_from_analysis(self._session, *self._current_run)
            else:
                spec = self._reports.empty_spec(tr("Untitled report"))
            used = {r.name for r in self._reports.list(self._session)}
        except ProjectError as exc:
            self._error(tr("The report could not be made"), exc)
            return False
        name = self._unused_name(
            tr("{title} · report", title=spec.title) if linked else tr("Report 1"), used
        )
        self.report_panel.open_new(self._session, name, spec)
        self._select(self.report_list, None)
        self.tabs.setCurrentWidget(self.report_panel)
        return True

    def _report_saved(self, report_id: str) -> None:
        self.refresh_reports()
        if self._session is not None:
            try:
                info = self._reports.get(self._session, report_id)
                self.inspector.show_details(report_details(info))
            except ProjectError as exc:
                _log.warning("saved report could not be described: %s", failure_text(exc))
        self.statusBar().showMessage(tr("Report saved"), 5000)

    # ------------------------------------------------------------------ status
    def show_environment_status(self, summary: str, ok: bool) -> None:
        """Show the R check result; a failed check is shown as a setup warning."""
        text = summary if ok else tr("Setup warning: {summary}", summary=summary)
        self.runtime_label.setText(text)
        self.statusBar().showMessage(text)

    def _error(self, title: str, exc: BaseException) -> None:
        _log.warning("%s: %s", title, failure_text(exc))
        QMessageBox.warning(self, title, plain(error_text(exc)))

    def show_help(self, which: str) -> TextWindow:
        """The user guide or the licence notices, in a window that can stay open."""
        window = self._help_windows.get(which)
        if window is None:
            if which == "guide":
                window = TextWindow(tr("User Guide"), USER_GUIDE, parent=self)
            else:
                window = TextWindow(
                    tr("Third-party Notices"),
                    document_file("THIRD_PARTY_NOTICES.md"),
                    folder=document_file("licences"),
                    parent=self,
                )
            self._help_windows[which] = window
        window.show()
        window.raise_()
        window.activateWindow()
        return window

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            tr("About {app_display_name}", app_display_name=APP_DISPLAY_NAME),
            tr(
                "{app_display_name} {version}\nPrototype build.\n\n{copyright}\n{license_notice}"
                "\n\nThe window uses Qt for Python under the GNU Lesser General Public License, "
                "version 3. Help › Third-party Notices lists all parts and their licences.",
                app_display_name=APP_DISPLAY_NAME,
                version=__version__,
                copyright=COPYRIGHT,
                license_notice=LICENSE_NOTICE,
            ),
        )

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt override name)
        if self._session is not None and not self._may_leave_all():
            event.ignore()
            return
        _log.info("main window closing")
        background.cancel_all()
        background.wait_for_all(30_000)
        self.data_studio.clear()
        self.graph_panel.clear()
        self.figure_panel.clear()
        self.report_panel.clear()
        if self._session is not None:
            self._session.close()
            self._session = None
        event.accept()
