"""Offscreen tests for the window design chosen on 2026-12-11 (toolbar, sidebar, inspector)."""

from __future__ import annotations

import dataclasses
import importlib.util

import pytest

from tests.ui.test_graph_figure_view import window  # noqa: F401  (shared fixture)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def rows(details):
    return dict(details.rows)


def test_toolbar_holds_the_menu_actions_in_sections(app):
    from PySide6.QtWidgets import QToolButton, QWidget

    from pyr_stateplot.presentation.qt.main_window import MainWindow

    main = MainWindow()
    try:
        toolbar = main.main_toolbar
        labels = []
        for action in toolbar.actions():
            widget = toolbar.widgetForAction(action)
            if isinstance(widget, QWidget) and widget.objectName() == "toolbarDivider":
                labels.append("|")
            elif isinstance(widget, QToolButton) and widget.menu() is not None:
                labels.append(widget.text())
            else:
                labels.append(action.iconText())
        assert labels == [
            "New", "Open", "|", "Import", "Transform", "Design", "Validate", "|", "Analyse",
            "Run again", "|", "Graph", "Figure", "Report", "|", "Archive", "Check",
        ]  # fmt: skip
        # The same actions as the menus, so they are enabled and disabled together.
        assert main.import_action in toolbar.actions()
        assert not main.import_action.isEnabled()  # no project open
        assert main.new_action.isEnabled() and not main.new_action.icon().isNull()
        graph_menu = main.graph_button.menu().actions()
        assert main.dataset_graph_action in graph_menu
        assert set(main.new_graph_menu.actions()) <= set(graph_menu)
        transform = [a for a in main.transform_button.menu().actions() if not a.isSeparator()]
        assert transform == [
            main.column_details_action, main.change_type_action, main.derive_action,
            main.filter_action, main.reshape_action, main.summarise_action, main.units_action,
            main.measures_action, main.quality_action, main.reproduce_action,
        ]  # fmt: skip
        assert not any(a.isEnabled() for a in transform)  # nothing shown yet
        archive = main.archive_button.menu().actions()
        assert archive == [main.export_archive_action, main.import_archive_action]
        assert not toolbar.isMovable()
    finally:
        main.close()


def test_window_fits_a_small_laptop_screen(app):
    """All views share one stack, so one tall view would push every view's buttons off screen."""
    from pyr_stateplot.presentation.qt.main_window import MainWindow

    main = MainWindow()
    try:
        tall = {
            main.tabs.tabText(i): main.tabs.widget(i).minimumSizeHint().height()
            for i in range(main.tabs.count())
        }
        assert max(tall.values()) <= 400, tall
        assert main.minimumSizeHint().height() <= 640
        main.resize(1024, 640)
        main.show()
        main.sections.select_index(1)  # Experiments
        app.processEvents()
        assert main.height() == 640
        panel, button = main.design_panel, main.design_panel.validate_button
        assert main.tabs.currentWidget() is panel
        assert button.geometry().bottom() < panel.height()
        assert not button.visibleRegion().isEmpty()
    finally:
        main.close()


def test_three_panes_sections_choose_the_items_and_the_view(window):  # noqa: F811
    from pyr_stateplot.domain.graph import GraphType
    from tests.ui.test_graph_figure_view import new_graph

    sections = window.sections
    titles = [sections.topLevelItem(i).text(0) for i in range(sections.topLevelItemCount())]
    assert titles == ["Datasets", "Experiments", "Analyses", "Graphs", "Figures", "Reports"]
    assert [sections.count_text(i) for i in range(5)] == ["1", "1", "1", "", ""]
    assert window.tabs.tabBar().isHidden()  # the sections choose the view

    # Choosing a section shows its items above the viewer and the matching view below.
    sections.select_index(0)
    assert window.item_stack.currentWidget() is window.dataset_list
    assert window.items_title.text() == "Datasets"
    assert window.tabs.currentIndex() == 0
    row = window.dataset_list.item(0)
    assert row.text(0) == "Reference" and "18 rows × 3 columns" in row.text(1)
    assert row.text(2).endswith("UTC")
    sections.select_index(2)
    assert window.item_stack.currentWidget() is window.analysis_list
    assert window.tabs.currentWidget() is window._analysis_tab
    assert "revision 1 · completed · not reviewed" in window.analysis_list.item(0).text(1)

    # Opening something elsewhere moves the sidebar along with it.
    panel = new_graph(window, GraphType.STRIP)
    assert sections.current_index() == 3 and window.items_title.text() == "Graphs"
    assert panel.save()
    assert sections.count_text(3) == "1"
    graph_row = window.graph_list.item(0)
    assert graph_row.text(1) == "Individual values · linked to an analysis"
    assert window.graph_list.currentItem() is graph_row  # the saved graph is marked
    assert window.inspector.details.kind == "Graph"  # and described

    assert window.close_project()
    assert [sections.count_text(i) for i in range(5)] == [""] * 5


def test_item_table_sorts_and_explains_an_empty_section(app):
    from pyr_stateplot.presentation.qt.library import ItemTable, short_time

    table = ItemTable("Things", ("Name", "Details", "Created"), "Nothing here yet.")
    table.add_row("b", ["Beta", "", "2026-12-12 09:00 UTC"])
    table.add_row("a", ["Alpha", "", "2026-12-11 09:00 UTC"])
    assert [table.identifier_at(r) for r in range(table.count())] == ["a", "b"]  # oldest first
    table.sortByColumn(0, table.header().sortIndicatorOrder().DescendingOrder)
    assert [table.item(r).text(0) for r in range(table.count())] == ["Beta", "Alpha"]
    table.setCurrentRow(1)
    assert ItemTable.identifier(table.currentItem()) == "a"
    table.setCurrentRow(-1)
    assert table.currentItem() is None
    table.clear()
    table.resize(300, 120)
    picture = table.grab()  # paints the empty-state text without error
    assert not picture.isNull()
    assert short_time("2026-12-12T08:31:44.529Z") == "2026-12-12 08:31 UTC"
    assert short_time("not a time") == "not a time"


def test_inspector_shows_stored_provenance_of_the_selection(window):  # noqa: F811
    from pyr_stateplot.domain.graph import GraphType
    from tests.ui.test_graph_figure_view import new_graph

    session = window.session
    inspector = window.inspector
    version = window._datasets.list_datasets(session)[0]
    assert window.show_dataset(version.dataset_version_id)
    details = inspector.details
    assert (details.kind, details.title) == ("Dataset", version.dataset_name)
    assert rows(details)["Original file (preserved)"] == version.raw_file.original_name
    assert rows(details)["Original SHA-256"] == version.raw_file.sha256[:12] + "…"
    assert rows(details)["Size"] == "18 rows × 3 columns"

    analysis_id, revision = window._current_run
    assert window.show_analysis(analysis_id, revision)
    details = inspector.details
    assert details.kind == "Analysis"
    assert rows(details)["Revision"] == str(revision)
    assert rows(details)["Scientific review"].startswith("Not reviewed")
    assert rows(details)["Dataset version"] == version.dataset_version_id

    panel = new_graph(window, GraphType.MEAN_CI)
    assert panel.save()
    assert window.show_graph(panel.graph_id)
    details = inspector.details
    assert details.kind == "Graph"
    assert rows(details)["Statistics from"] == f"Analysis {analysis_id}, revision {revision}"

    assert window.close_project()
    assert inspector.details is None


def test_detail_texts_for_items_without_a_source_or_analysis(window):  # noqa: F811
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.inspector import dataset_details, graph_details
    from tests.ui.test_graph_figure_view import new_graph

    version = window._datasets.list_datasets(window.session)[0]
    stored = {
        **version.transformation,
        "source_column_count": 5,
        "excluded_columns": [
            {"source_position": 0, "source_name": "", "non_blank_values": 0},
            {"source_position": 4, "source_name": "notes", "non_blank_values": 2},
        ],
        "warnings": [{"message": f"note {i}"} for i in range(7)],
    }
    derived = dataclasses.replace(version, raw_file=None, transformation=stored)
    details = dataset_details(derived)
    shown = rows(details)
    assert "Original file (preserved)" not in shown
    assert shown["Columns left out (2 of 5)"] == "column 1, column 5 (notes)"
    warnings = [value for caption, value in details.rows if caption == "Import warning"]
    assert warnings == ["note 0", "note 1", "note 2", "note 3", "note 4", "… and 2 more"]

    panel = new_graph(window, GraphType.STRIP)
    assert panel.save()
    info = window._graphs.get(window.session, panel.graph_id)
    unlinked = dataclasses.replace(info, spec=dataclasses.replace(info.spec, analysis=None))
    assert rows(graph_details(unlinked))["Statistics from"] == "None (drawn from the data only)"


def _luminance(colour: str) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    high, low = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def test_theme_text_is_readable_and_applies(app):
    from pyr_stateplot.presentation.qt import theme

    c = theme.COLOURS
    # WCAG 2.1 AA for normal text: 4.5:1.
    for ink, ground in [
        ("ink", "window"),
        ("ink2", "toolbar"),
        ("muted", "sidebar"),
        ("muted", "panel"),
        ("navy", "sidebar"),
        ("selection_ink", "selection_soft"),
    ]:
        assert _contrast(c[ink], c[ground]) >= 4.5, (ink, ground)
    assert _contrast("#FFFFFF", c["selection"]) >= 4.5

    before = app.styleSheet()
    try:
        theme.apply(app)
        sheet = app.styleSheet()
        for name in ("mainToolbar", "sectionTree", "itemTable", "inspector", "toolbarDivider"):
            assert f"#{name}" in sheet
    finally:
        app.setStyleSheet(before)
