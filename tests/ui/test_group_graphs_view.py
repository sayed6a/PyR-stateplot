"""Offscreen Qt tests: graphs of two factors, pairs and rank tests (M6 slice 2, ADR-025)."""

from __future__ import annotations

import importlib.util

import pytest

from tests.fixtures.analysis import StubEngine
from tests.ui.test_analysis_view import make_window
from tests.ui.test_data_grid import import_through_dialog, wait_until
from tests.ui.test_design_types_ui import write
from tests.ui.test_two_way_view import crossed_design, two_way_dialog
from tests.ui.test_variables_view import finish, graph_rows

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None, reason="PySide6 not installed"
)


def enabled(panel):
    from pyr_stateplot.domain.graph import GraphType

    model = panel.kind.model()
    return {str(k) for k in GraphType if model.item(panel.kind.findData(str(k))).isEnabled()}


def test_two_way_graph_options_and_swap(app, tmp_path):
    from pyr_stateplot.domain.graph import AxisScale, GraphType

    window = make_window(tmp_path, StubEngine())
    window.ask_unsaved = lambda _what: "discard"
    errors = []
    window._error = lambda title, exc: errors.append(f"{title}: {exc}")
    try:
        crossed_design(window, tmp_path)
        dialog = two_way_dialog(window)
        dialog.start()
        wait_until(lambda: not dialog.busy)
        assert not window.new_graph_from_analysis(GraphType.BOX)
        assert "interaction" in errors[0]
        assert window.new_graph_from_analysis(GraphType.MEAN_CI)
        panel = window.graph_panel
        wait_until(lambda: not panel.busy)
        assert panel.last_preview.png is not None, panel.banner.text()
        assert enabled(panel) == {"mean_ci", "bar"}
        assert "p-values" not in graph_rows(panel) and "Error bars" in graph_rows(panel)
        assert panel.overall.text() == "Show the stored tests"
        assert panel.x_label.text() == "drug" and panel._form.isRowVisible(panel.swap_button)
        panel.swap_button.click()
        wait_until(lambda: not panel.busy)
        assert panel.x_label.text() == "light"
        assert panel.current_spec().levels == ("dark", "light")
        assert panel.last_preview.resolved.result.drawing.ticks == ("dark", "light")

        panel.y_scale.setCurrentIndex(panel.y_scale.findData("log10"))
        panel.kind.setCurrentIndex(panel.kind.findData("bar"))
        wait_until(lambda: not panel.busy)
        assert not panel.y_scale.isEnabled()  # bars start at zero
        assert panel.current_spec().axes.y_scale is AxisScale.LINEAR
        assert panel.last_preview.png is not None
        panel.y_min.setText("5")
        wait_until(lambda: not panel.busy)
        assert "must include zero" in panel.banner.text() and panel.last_preview.png is None
        panel.y_min.setText("")
        wait_until(lambda: not panel.busy)
        assert panel.save() and not panel.dirty
        details = dict(window.inspector.details.rows)
        assert details["Type"] == "Bar graph of means" and details["Side by side"] == "none, drug"
        window.show_graph(panel.graph_id)
        wait_until(lambda: not panel.busy)
        assert enabled(panel) == {"mean_ci", "bar"} and not panel.dirty
    finally:
        window.graph_panel.clear()
        finish(window)


def test_paired_graph_from_a_dataset(app, tmp_path):
    from pyr_stateplot.domain.graph import GraphType
    from pyr_stateplot.presentation.qt.graph_view import NewDatasetGraphDialog

    window = make_window(tmp_path, StubEngine())
    window.ask_unsaved = lambda _what: "discard"
    try:
        rows = [f"m{i},{t},{v + i}" for i in range(4) for t, v in (("before", 2), ("after", 3))]
        source = write(tmp_path / "pairs.csv", "mouse,time,weight", rows)
        import_through_dialog(window, source, "Pairs")
        version = window._datasets.get_version(window.session, window._current_version)
        ids = {c.name: c.column_id for c in version.columns}
        dialog = NewDatasetGraphDialog(version, window)
        ok = dialog.buttons.button(dialog.buttons.StandardButton.Ok)
        dialog.kind.setCurrentIndex(dialog.kind.findData("paired"))
        dialog.x.setCurrentIndex(dialog.x.findData(ids["time"]))
        assert dialog._form.labelForField(dialog.series).text() == "Pair"
        assert "two values of each pair" in dialog.hint.text()
        assert dialog.series_column() is None and not ok.isEnabled()
        dialog.series.setCurrentIndex(dialog.series.findData(ids["mouse"]))
        assert ok.isEnabled() and dialog.series_column() == ids["mouse"]
        dialog.reject()
        assert window.new_graph_from_dataset(
            ids["time"], ids["weight"], GraphType.PAIRED, ids["mouse"]
        )
        panel = window.graph_panel
        wait_until(lambda: not panel.busy)
        assert len(panel.last_preview.resolved.result.drawing.pairs) == 4, panel.banner.text()
        assert enabled(panel) == {"paired"}
        assert not {"Centre", "Error bars", "p-values", "Fitted line"} & set(graph_rows(panel))
        assert not panel.points.isEnabled() and not panel._form.isRowVisible(panel.swap_button)
        assert panel.save()
    finally:
        window.graph_panel.clear()
        finish(window)


def test_histogram_heatmap_and_axis_options(app, tmp_path):
    """M6 slice 3: the dialog asks only for what the type needs; settings reach the graph."""
    from pyr_stateplot.domain.graph import BinSpec, ColourScale, GraphType, Palette
    from pyr_stateplot.presentation.qt.graph_view import NewDatasetGraphDialog

    window = make_window(tmp_path, StubEngine())
    window.ask_unsaved = lambda _what: "discard"
    try:
        rows = [f"g{i},s{j},{10 * i + j}" for i in range(3) for j in range(8)]
        source = write(tmp_path / "expr.csv", "gene,sample,level", rows)
        import_through_dialog(window, source, "Expression")
        version = window._datasets.get_version(window.session, window._current_version)
        ids = {c.name: c.column_id for c in version.columns}
        dialog = NewDatasetGraphDialog(version, window)
        form, ok = dialog._form, dialog.buttons.button(dialog.buttons.StandardButton.Ok)
        dialog.kind.setCurrentIndex(dialog.kind.findData("histogram"))
        assert not form.isRowVisible(dialog.y) and not form.isRowVisible(dialog.colour)
        assert [dialog.x.itemText(i) for i in range(dialog.x.count())] == ["level"]
        assert dialog.y_column() == "" and dialog.colour_column() is None and ok.isEnabled()
        dialog.kind.setCurrentIndex(dialog.kind.findData("heatmap"))
        assert form.labelForField(dialog.y).text() == "Rows" and form.isRowVisible(dialog.colour)
        assert dialog.y.count() == 3 and dialog.colour_column() == ids["level"]
        # three different columns from the start
        assert {dialog.x.currentData(), dialog.y_column()} == {ids["gene"], ids["sample"]}
        assert ok.isEnabled() and not form.isRowVisible(dialog.problem)
        dialog.x.setCurrentIndex(dialog.x.findData(ids["sample"]))
        dialog.y.setCurrentIndex(dialog.y.findData(ids["sample"]))
        assert not ok.isEnabled() and form.isRowVisible(dialog.problem)
        dialog.y.setCurrentIndex(dialog.y.findData(ids["gene"]))
        assert ok.isEnabled()
        dialog.kind.setCurrentIndex(dialog.kind.findData("strip"))
        assert dialog.y.count() == 1  # values are numbers again
        dialog.reject()

        panel = window.graph_panel
        assert window.new_graph_from_dataset(ids["level"], "", GraphType.HISTOGRAM)
        wait_until(lambda: not panel.busy)
        assert panel.last_preview.png is not None, panel.banner.text()
        assert enabled(panel) == {"histogram"}
        shown = graph_rows(panel)
        assert {"Bin width", "First bin at", "Line at", "Grid"} <= set(shown)
        assert not {"Centre", "Error bars", "Values", "Test", "Value axis", "Point size"} & set(
            shown
        )
        panel.bin_width.setText("4")
        panel.bin_start.setText("0")
        panel.x_line.setText("12,5")
        panel.x_line_label.setText("cut-off")
        panel.grid.setChecked(True)
        panel.y_step.setText("1")
        wait_until(lambda: not panel.busy)
        spec = panel.current_spec()
        assert spec.bins == BinSpec(4.0, 0.0) and spec.axes.grid and spec.axes.y_step == 1
        assert (spec.axes.x_line, spec.axes.x_line_label) == (12.5, "cut-off")
        assert "width 4 (set)" in panel.legend.toPlainText()
        assert "(cut-off): 12.5, entered by hand" in panel.legend.toPlainText()
        panel.palette.setCurrentIndex(panel.palette.findData("own"))
        assert panel._form.isRowVisible(panel.own_colours)
        panel.own_colours.ask = lambda _current: "#884400"
        panel.own_colours.buttons[0].click()
        wait_until(lambda: not panel.busy)  # so that only the removal can redraw the graph
        assert panel.last_preview.resolved.spec.style.colours[0] == "#884400"
        while panel.own_colours.fewer.isEnabled():
            panel.own_colours.fewer.click()
        wait_until(lambda: not panel.busy)
        assert panel.current_spec().style.colours == ("#884400",)
        assert panel.last_preview.resolved.spec.style.colours == ("#884400",)
        assert panel.own_colours.sizeHint().width() < 230  # the settings stay in their pane
        assert panel.save() and not panel.dirty
        assert dict(window.inspector.details.rows)["Values"] == "level"
        saved = panel.graph_id
        window.show_graph(saved)
        wait_until(lambda: not panel.busy)
        assert panel.current_spec() == window._graphs.get(window.session, saved).spec
        assert not panel.dirty and panel.bin_width.text() == "4.0"

        assert window.new_graph_from_dataset(
            ids["sample"], ids["gene"], GraphType.HEATMAP, None, ids["level"]
        )
        wait_until(lambda: not panel.busy)
        assert panel.last_preview.png is not None, panel.banner.text()
        assert panel.points.text() == "Print the values" and not panel.points.isChecked()
        assert not {"Centre at", "Grid", "Axis from", "Colours", "Line at"} & set(graph_rows(panel))
        panel.points.setChecked(True)
        panel.colour_scale.setCurrentIndex(panel.colour_scale.findData("purple_orange"))
        panel.colour_centre.setText("11")
        wait_until(lambda: not panel.busy)
        assert "Centre at" in graph_rows(panel)
        spec = panel.current_spec()
        assert spec.colour.scale is ColourScale.PURPLE_ORANGE and spec.colour.centre == 11
        assert spec.show_points and spec.style.palette is Palette.SINGLE
        assert "the lightest colour is 11" in panel.legend.toPlainText()
        assert panel.save()
        assert dict(window.inspector.details.rows)["Rows"] == "g0, g1, g2"
    finally:
        window.graph_panel.clear()
        finish(window)


def test_tick_distance_does_not_apply_to_a_logarithmic_axis(app, tmp_path):
    from pyr_stateplot.domain.graph import GraphType

    window = make_window(tmp_path, StubEngine())
    window.ask_unsaved = lambda _what: "discard"
    try:
        rows = [f"{g},{v}" for g in "ab" for v in (1, 10, 100, 900)]
        import_through_dialog(window, write(tmp_path / "v.csv", "group,value", rows), "Values")
        version = window._datasets.get_version(window.session, window._current_version)
        ids = {c.name: c.column_id for c in version.columns}
        assert window.new_graph_from_dataset(ids["group"], ids["value"], GraphType.STRIP)
        panel = window.graph_panel
        panel.y_step.setText("200")
        assert panel.current_spec().axes.y_step == 200
        panel.y_scale.setCurrentIndex(panel.y_scale.findData("log10"))
        assert not panel.y_step.isEnabled() and panel.current_spec().axes.y_step is None
        wait_until(lambda: not panel.busy)
        assert panel.last_preview.png is not None, panel.banner.text()
    finally:
        window.graph_panel.clear()
        finish(window)
