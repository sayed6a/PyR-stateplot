"""Figure editor: a page in millimetres on which stored graphs, images and text are placed.

One scene unit is one millimetre, so zoom and screen resolution never change a position.
Each object is drawn by the same renderer that makes the export. Moving or resizing an
object changes only the figure, never the graph it shows.
"""

from __future__ import annotations

import dataclasses
import html
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QPen, QPixmap, QUndoStack
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGraphicsScene,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.figure_service import FigureService, ResolvedFigure
from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.domain import figure_layout as layout_of
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.figure import (
    FILLED_TYPES,
    MAX_LINE_PT,
    MIN_LINE_PT,
    PAGE_SIZES,
    STRAIGHT_MM,
    FigureInfo,
    FigureObject,
    ObjectType,
    PageSpec,
)
from pyr_stateplot.domain.graph import GraphInfo
from pyr_stateplot.domain.graphics import MIN_SIZE_MM
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.export_dialog import ExportDialog
from pyr_stateplot.presentation.qt.figure_controls import (
    ColourButton,
    FigureActions,
    SnapshotEdit,
    State,
    action_button,
    menu_button,
)
from pyr_stateplot.presentation.qt.figure_items import FigureItem, FigureView
from pyr_stateplot.presentation.qt.graph_view import issues_html
from pyr_stateplot.presentation.qt.keyboard import read_only_text
from pyr_stateplot.presentation.qt.plain_text import rich_label
from pyr_stateplot.presentation.texts import tr
from pyr_stateplot.shared.ids import new_id

MARGIN_MM = 6.0
STATUS_DELAY_MS = 300
OBJECT_DPI = 144
IMAGE_FILTER = tr("Images (*.png *.jpg *.jpeg)")
CUSTOM_SIZE = tr("Own size")
WHITE = "#ffffff"
SHAPES = {
    ObjectType.LINE: tr("Line"),
    ObjectType.ARROW: tr("Arrow"),
    ObjectType.RECTANGLE: tr("Rectangle"),
    ObjectType.ELLIPSE: tr("Ellipse"),
}


class NewFigureDialog(QDialog):
    """Two saved graphs side by side."""

    def __init__(
        self, graphs: Sequence[GraphInfo], name: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("New two-panel figure"))
        form = QFormLayout(self)
        self.name = QLineEdit(name)
        self.title = QLineEdit()
        self.title.setPlaceholderText(tr("optional; can be edited later"))
        self.panels = (QComboBox(), QComboBox())
        for combo in self.panels:
            for graph in graphs:
                combo.addItem(graph.name, graph.graph_id)
        if len(graphs) > 1:
            self.panels[1].setCurrentIndex(1)
        form.addRow(tr("Name"), self.name)
        form.addRow(tr("Panel A"), self.panels[0])
        form.addRow(tr("Panel B"), self.panels[1])
        form.addRow(tr("Title"), self.title)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class FigurePanel(QWidget):
    saved = Signal(str)
    changed = Signal()

    def __init__(self, service: FigureService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._session: ProjectSession | None = None
        self._info: FigureInfo | None = None
        self._items: dict[str, FigureItem] = {}
        self._tasks: set[background.BackgroundTask] = set()
        self._epoch = 0  # results drawn for an earlier figure are ignored
        self._loading = False
        self.resolved: ResolvedFigure | None = None
        self._active = True  # this view is the one in front, so its shortcuts apply
        self._selecting = False
        self._reached: frozenset[str] = frozenset()  # by the keyboard, with its group
        self._committed: State | None = None  # what the next undo step starts from
        self.undo_stack = QUndoStack(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(STATUS_DELAY_MS)
        self._timer.timeout.connect(self._check)

        self.scene = QGraphicsScene(self)
        self.scene.selectionChanged.connect(self._selection_changed)
        self.view = FigureView(self.scene)
        self.view.delete_pressed.connect(self.remove_selected)
        self.view.nudged.connect(self.nudge)
        self.actions_ = FigureActions(self)
        self.page_item = self.scene.addRect(
            QRectF(0, 0, 1, 1), QPen(QColor("#999999"), 0), QBrush(QColor("white"))
        )
        self.page_item.setZValue(-1e6)

        self.name = QLineEdit()
        self.page_width = self._spin(20, 1000)
        self.page_height = self._spin(20, 1000)
        self.graphs = QComboBox()
        self.page_size = QComboBox()
        self.page_size.addItems([CUSTOM_SIZE, *PAGE_SIZES])
        self.page_size.setAccessibleName(tr("Page size"))
        self.graphs.setAccessibleName(tr("Graph to add"))
        for combo in (self.page_size, self.graphs):  # long names must not widen the pane
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            combo.setMinimumContentsLength(7)
        self.turn_button = QPushButton(tr("Turn"))
        self.turn_button.setToolTip(tr("Swap the width and height of the page"))
        self.turn_button.clicked.connect(lambda: self.turn_page())
        self.banner = rich_label(tr("No figure selected"))
        self.banner.setWordWrap(True)
        self.add_graph_button = QPushButton(tr("Add Graph"))
        self.add_graph_button.clicked.connect(lambda: self.add_graph(self.graphs.currentData()))
        image_button = QPushButton(tr("Add Image…"))
        image_button.clicked.connect(self._choose_image)
        text_button = QPushButton(tr("Add Text"))
        text_button.clicked.connect(lambda: self.add_text(ObjectType.TEXT, tr("Text")))
        label_button = QPushButton(tr("Add Panel Label"))
        label_button.clicked.connect(
            lambda: self.add_text(ObjectType.PANEL_LABEL, self._next_label())
        )
        self.remove_button = QPushButton(tr("Remove from Figure"))
        self.remove_button.clicked.connect(self.remove_selected)
        shapes = QMenu(self)
        for kind, text in SHAPES.items():
            shapes.addAction(text).triggered.connect(lambda _on=False, k=kind: self.add_shape(k))
        self.shape_button = menu_button(
            tr("Add Shape"), shapes, tr("A line, arrow, rectangle or ellipse")
        )
        self.selection = QLabel()
        self.x, self.y = self._spin(-1000, 1000), self._spin(-1000, 1000)
        self.w, self.h = self._spin(0, 1000), self._spin(0, 1000)
        self.text = QLineEdit()
        self.font_size = self._spin(4, 72, " pt")
        self.bold = QCheckBox(tr("Bold"))
        self.line_width = self._spin(MIN_LINE_PT, MAX_LINE_PT, " pt")
        self.line_colour = ColourButton(tr("Line colour"))
        self.filled = QCheckBox(tr("Filled"))
        self.fill_colour = ColourButton(tr("Fill colour"))
        fill = QWidget()
        fill_row = QHBoxLayout(fill)
        fill_row.setContentsMargins(0, 0, 0, 0)
        fill_row.addWidget(self.filled)
        fill_row.addWidget(self.fill_colour)
        fill_row.addStretch(1)
        self.reverse_button = QPushButton(tr("Reverse"))
        self.reverse_button.setToolTip(tr("Put the head at the other end"))
        self.reverse_button.clicked.connect(lambda: self._reverse())
        self.legend = read_only_text()
        self.legend.setAccessibleName(tr("Draft figure legend"))
        copy = QPushButton(tr("Copy legend"))
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.legend.toPlainText()))
        self.save_button = QPushButton(tr("Save Figure"))
        self.save_button.clicked.connect(lambda: self.save())
        self.export_button = QPushButton(tr("Export…"))
        self.export_button.clicked.connect(lambda: self.export_dialog().exec())

        side = QWidget()
        side_layout = QVBoxLayout(side)
        form = QFormLayout()
        # A label goes above its field when both do not fit side by side: Windows draws
        # wider buttons and text than macOS, and the pane has a fixed width.
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(tr("Name"), self.name)
        size = QHBoxLayout()
        size.addWidget(self.page_size, 1)
        size.addWidget(self.turn_button)
        form.addRow(tr("Page size"), size)
        form.addRow(tr("Page width"), self.page_width)
        form.addRow(tr("Page height"), self.page_height)
        side_layout.addLayout(form)
        add = QGridLayout()
        add.addWidget(self.graphs, 0, 0)
        add.addWidget(self.add_graph_button, 0, 1)
        add.addWidget(image_button, 1, 0)
        add.addWidget(text_button, 1, 1)
        add.addWidget(label_button, 2, 0)
        add.addWidget(self.shape_button, 2, 1)
        add.addWidget(self.remove_button, 3, 0, 1, 2)
        side_layout.addLayout(add)
        commands = self.actions_
        arrange = QHBoxLayout()
        for text, group, tip in (
            (
                tr("Align"),
                commands.align,
                tr("Line objects up with each other, or one with the page"),
            ),
            (tr("Distribute"), commands.distribute, tr("Equal gaps between three or more objects")),
            (tr("Order"), commands.order, tr("What lies in front of what")),
        ):
            arrange.addWidget(menu_button(text, commands.menu(text, group, self), tip))
        arrange.addStretch(1)
        keep = QHBoxLayout()
        for action in (commands.group, commands.ungroup, commands.lock):
            keep.addWidget(action_button(action))
        keep.addStretch(1)
        side_layout.addLayout(arrange)
        side_layout.addLayout(keep)
        side_layout.addWidget(self.selection)
        self.properties = QWidget()
        prop_form = QFormLayout(self.properties)
        prop_form.setContentsMargins(0, 0, 0, 0)
        prop_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        for label, widget in (
            (tr("From left"), self.x),
            (tr("From top"), self.y),
            (tr("Width"), self.w),
            (tr("Height"), self.h),
            (tr("Text"), self.text),
            (tr("Text size"), self.font_size),
            ("", self.bold),
            (tr("Line width"), self.line_width),
            (tr("Line colour"), self.line_colour),
            (tr("Area"), fill),
            (tr("Arrow head"), self.reverse_button),
        ):
            prop_form.addRow(label, widget)
        self._fill_row = fill
        self._form = prop_form
        side_layout.addWidget(self.properties)
        side_layout.addWidget(QLabel(tr("<b>Draft figure legend</b>")))
        side_layout.addWidget(self.legend, 1)
        side_layout.addWidget(copy)
        row = QHBoxLayout()
        row.addWidget(self.save_button)
        row.addWidget(self.export_button)
        side_layout.addLayout(row)
        main = QVBoxLayout()
        main.addWidget(self.banner)
        main.addWidget(self.view, 1)
        # The controls scroll, so their height never sets the window's minimum height
        # (every view shares one stack, so it would cut off the other views too).
        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        side_scroll.setWidget(side)
        side_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # it follows its controls
        self._side_scroll = side_scroll  # its width follows the controls: _fit_pane
        layout = QHBoxLayout(self)
        layout.addLayout(main, 1)
        layout.addWidget(side_scroll)
        self._side = side
        self._fit_pane()

        self.name.textChanged.connect(lambda _t: self._edited())
        for spin in (self.page_width, self.page_height):
            spin.valueChanged.connect(lambda _v: self._page_changed())
        for spin in (self.x, self.y, self.w, self.h):
            spin.valueChanged.connect(lambda _v: self._geometry_typed())
        self.text.editingFinished.connect(self._text_typed)
        self.font_size.valueChanged.connect(lambda _v: self._text_typed())
        self.bold.toggled.connect(lambda _on: self._text_typed())
        self.line_width.valueChanged.connect(lambda _v: self._look_chosen())
        self.filled.toggled.connect(lambda _on: self._look_chosen())
        for button in (self.line_colour, self.fill_colour):
            button.chosen.connect(lambda _c: self._look_chosen())
        self.page_size.activated.connect(lambda _i: self._size_chosen())
        for signal in (self.undo_stack.indexChanged, self.undo_stack.cleanChanged):
            signal.connect(lambda _v: self._update_actions())
        self.clear()

    @staticmethod
    def _spin(low: float, high: float, suffix: str = " mm") -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(low, high)
        spin.setDecimals(1)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        return spin

    # -------------------------------------------------------------------- open
    @property
    def busy(self) -> bool:
        return bool(self._tasks) or self._timer.isActive()

    @property
    def figure_id(self) -> str | None:
        return None if self._info is None else self._info.figure_id

    @property
    def dirty(self) -> bool:
        info = self._info
        if info is None:
            return False
        return (self.name.text().strip(), self.page, sorted(self.objects(), key=_key)) != (
            info.name,
            info.page,
            sorted(info.objects, key=_key),
        )

    @property
    def page(self) -> PageSpec:
        """The page size. The fields show 0.1 mm; an untouched size keeps its full value."""
        width, height = self.page_width.value(), self.page_height.value()
        if self._info is not None:
            stored = self._info.page
            width = stored.width_mm if round(stored.width_mm, 1) == width else width
            height = stored.height_mm if round(stored.height_mm, 1) == height else height
        return PageSpec(width, height)

    def objects(self) -> tuple[FigureObject, ...]:
        return tuple(item.object for item in self._items.values())

    def item(self, object_id: str) -> FigureItem:
        return self._items[object_id]

    def clear(self) -> None:
        self._timer.stop()
        self._epoch += 1
        self._tasks.clear()
        self._loading = True
        for item in self._items.values():
            self.scene.removeItem(item)
        self._items = {}
        self._committed = None
        self.undo_stack.clear()
        self._info = self._session = None
        self.resolved = None
        self.name.clear()
        self.legend.clear()
        self._loading = False
        self.banner.setText(tr("No figure selected"))
        self._side.setEnabled(False)
        self._show_selection()

    def open_figure(
        self, session: ProjectSession, info: FigureInfo, graphs: Sequence[GraphInfo]
    ) -> None:
        self.clear()
        self._loading = True
        self._session, self._info = session, info
        self.name.setText(info.name)
        self.page_width.setValue(info.page.width_mm)
        self.page_height.setValue(info.page.height_mm)
        for obj in info.objects:
            self._place(obj)
        self._loading = False
        self.set_graphs(graphs)
        self._side.setEnabled(True)
        self._committed = self._state()
        self._page_changed()
        for item in self._items.values():
            self.draw(item)
        self._show_selection()
        self._edited()

    def set_graphs(self, graphs: Sequence[GraphInfo]) -> None:
        self.graphs.clear()
        for graph in graphs:
            self.graphs.addItem(graph.name, graph.graph_id)
        self.add_graph_button.setEnabled(bool(graphs))

    def refresh_graphs(self, graphs: Sequence[GraphInfo]) -> None:
        """A graph was saved: offer it, and draw again where it is shown."""
        self.set_graphs(graphs)
        for item in self._items.values():
            if item.object.graph_id is not None:
                self.draw(item)
        self._edited()

    # ----------------------------------------------------------------- editing
    def _place(self, obj: FigureObject) -> FigureItem:
        item = FigureItem(obj, self)
        self._items[obj.object_id] = item
        self.scene.addItem(item)
        return item

    def _add(self, obj: FigureObject) -> FigureItem:
        item = self._place(obj)
        self.scene.clearSelection()
        item.setSelected(True)
        self.draw(item)
        self.commit(tr("Add {kind}", kind=str(obj.object_type).replace("_", " ").capitalize()))
        return item

    def _next_z(self) -> int:
        return 1 + max((o.z_index for o in self.objects()), default=-1)

    def _next_label(self) -> str:
        used = {o.text for o in self.objects() if o.object_type is ObjectType.PANEL_LABEL}
        return next((c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in used), "A")

    def add_graph(self, graph_id: str | None) -> None:
        if graph_id:
            self._add(
                FigureObject(
                    new_id(), ObjectType.GRAPH, MARGIN_MM, MARGIN_MM, 80, 65, self._next_z(),
                    graph_id=graph_id,
                )
            )  # fmt: skip

    def add_text(self, kind: ObjectType, text: str) -> None:
        label = kind is ObjectType.PANEL_LABEL
        self._add(
            FigureObject(
                new_id(), kind, MARGIN_MM, MARGIN_MM, 8.0 if label else 40.0, 6.0,
                self._next_z(), text=text, font_size_pt=11.0 if label else 8.0, bold=label,
            )
        )  # fmt: skip

    def add_shape(self, kind: ObjectType) -> None:
        flat = kind in (ObjectType.LINE, ObjectType.ARROW)
        self._add(
            FigureObject(
                new_id(), kind, MARGIN_MM, MARGIN_MM, 25.0, STRAIGHT_MM if flat else 15.0,
                self._next_z(),
            )
        )  # fmt: skip

    def _choose_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("Add image"), "", IMAGE_FILTER)
        if path:
            self.add_image(Path(path))

    def add_image(self, path: Path) -> bool:
        assert self._session is not None
        try:
            asset = self._service.import_image(self._session, path)
        except (ProjectError, OSError) as exc:
            self._message(exc)
            return False
        width = min(60.0, self.page.width_mm - 2 * MARGIN_MM)
        height = max(MIN_SIZE_MM, width * asset.height_px / asset.width_px)
        self._add(
            FigureObject(
                new_id(), ObjectType.IMAGE, MARGIN_MM, MARGIN_MM, width, height, self._next_z(),
                asset_id=asset.asset_id,
            )
        )  # fmt: skip
        return True

    def selected(self) -> list[FigureItem]:
        return [i for i in self._items.values() if i.isSelected()]

    def selected_ids(self) -> set[str]:
        return {i.object.object_id for i in self.selected()}

    def toggle_selected(self, item: FigureItem) -> None:
        """Add an object, with its group, to the selection or take it out."""
        chosen = not item.isSelected()
        self._selecting = True
        for object_id in layout_of.with_groups(self.objects(), {item.object.object_id}):
            self._items[object_id].setSelected(chosen)
        self._selecting = False
        self._selection_changed()

    def select_all(self) -> None:
        self._selecting = True
        for item in self._items.values():
            item.setSelected(True)
        self._selecting = False
        self._selection_changed()

    def select_next(self, step: int, extend: bool = False) -> None:
        """Select the next object, from the top of the page to the bottom, or add it."""
        objects = self.objects()
        stops: list[frozenset[str]] = []  # a group is one stop
        for obj in sorted(objects, key=lambda o: (o.y_mm, o.x_mm, o.object_id)):
            stop = frozenset(layout_of.with_groups(objects, {obj.object_id}))
            if stop not in stops:
                stops.append(stop)
        if not stops:
            return
        chosen = self.selected_ids()
        held = [i for i, stop in enumerate(stops) if stop <= chosen]
        if self._reached in stops and self._reached <= chosen:
            now = stops.index(self._reached)
        elif held:
            now = held[-1] if step > 0 else held[0]
        else:
            now = -1 if step > 0 else 0
        self._reached = stops[(now + step) % len(stops)]
        self._selecting = True
        for object_id, item in self._items.items():
            item.setSelected(object_id in self._reached or (extend and object_id in chosen))
        self._selecting = False
        self._selection_changed()
        self.view.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _selection_changed(self) -> None:
        """A group is always selected as a whole."""
        if self._selecting:
            return
        self._selecting = True
        chosen = self.selected_ids()
        for object_id in layout_of.with_groups(self.objects(), chosen) - chosen:
            self._items[object_id].setSelected(True)
        self._selecting = False
        for item in self._items.values():
            item.update()  # handles appear only while one object is selected
        self._show_selection()

    # ----------------------------------------------------------- arranging, undo
    def _state(self) -> State:
        return self.page, tuple(sorted(self.objects(), key=_key))

    def commit(self, label: str, merge: object = None) -> None:
        """Make the changes since the last step one undo step, if there are any."""
        if self._loading or self._committed is None:
            return
        before, now = self._committed, self._state()
        if now != before:
            self._committed = now
            self.undo_stack.push(SnapshotEdit(self, before, now, label, merge))
        self._edited()

    def restore(self, state: State) -> None:
        """Show this page and exactly these objects; draw again only what looks different."""
        page, objects = state
        self._loading = True
        self.page_width.setValue(page.width_mm)
        self.page_height.setValue(page.height_mm)
        kept = {o.object_id for o in objects}
        for object_id in [i for i in self._items if i not in kept]:
            self.scene.removeItem(self._items.pop(object_id))
        redraw = []
        for obj in objects:
            item = self._items.get(obj.object_id)
            if item is None:
                redraw.append(self._place(obj))
            else:
                if _look(item.object) != _look(obj):
                    redraw.append(item)
                item.set_object(obj)
        self._loading = False
        self._committed = self._state()
        self._show_page()
        for item in redraw:
            self.draw(item)
        self._selection_changed()
        self._edited()

    def undo(self) -> None:
        if not self._dragging:
            self.undo_stack.undo()

    def redo(self) -> None:
        if not self._dragging:
            self.undo_stack.redo()

    def _arrange(self, label: str, objects: Sequence[FigureObject]) -> None:
        if self._dragging or self._committed is None:
            return
        before = self._committed
        after = (before[0], tuple(sorted(objects, key=_key)))
        if after != before:
            self.restore(after)
            self.undo_stack.push(SnapshotEdit(self, before, after, label))

    def align(self, edge: layout_of.Edge) -> None:
        self._arrange(
            tr("Align"), layout_of.align(self.objects(), self.selected_ids(), edge, self.page)
        )

    def distribute(self, direction: layout_of.Direction) -> None:
        self._arrange(
            tr("Distribute"), layout_of.distribute(self.objects(), self.selected_ids(), direction)
        )

    def reorder(self, order: layout_of.Order) -> None:
        self._arrange(
            tr("Change Order"), layout_of.reorder(self.objects(), self.selected_ids(), order)
        )

    def bring_to_front(self) -> None:
        self.reorder(layout_of.Order.FRONT)

    def group(self) -> None:
        self._arrange(tr("Group"), layout_of.group(self.objects(), self.selected_ids(), new_id()))

    def ungroup(self) -> None:
        self._arrange(tr("Ungroup"), layout_of.ungroup(self.objects(), self.selected_ids()))

    def toggle_lock(self) -> None:
        lock = not self._all_locked()
        self._arrange(
            tr("Lock") if lock else tr("Unlock"),
            layout_of.set_locked(self.objects(), self.selected_ids(), lock),
        )

    def _all_locked(self) -> bool:
        chosen = self.selected()
        return bool(chosen) and all(i.object.locked for i in chosen)

    def remove_selected(self) -> None:
        self._arrange(tr("Remove"), layout_of.remove(self.objects(), self.selected_ids()))

    def nudge(self, dx: float, dy: float) -> None:
        moving = [i for i in self.selected() if not i.object.locked]
        for item in moving:
            item.moveBy(dx, dy)
        self.commit(tr("Move"), merge=("nudge", frozenset(i.object.object_id for i in moving)))

    def drag_finished(self, label: str) -> None:
        self.commit(label)

    def set_active(self, active: bool) -> None:
        """Only the view in front takes the shortcuts; another view has its own undo."""
        self._active = active
        self.actions_.undo.setVisible(active)
        self.actions_.redo.setVisible(active)
        self._update_actions()

    def _update_actions(self) -> None:
        commands, stack = self.actions_, self.undo_stack
        usable = self._active and self._info is not None
        for action, possible, verb, what in (
            (commands.undo, stack.canUndo(), tr("&Undo"), stack.undoText()),
            (commands.redo, stack.canRedo(), tr("&Redo"), stack.redoText()),
        ):
            action.setEnabled(usable and possible)
            action.setText(f"{verb} {what}" if what else verb)
        objects, chosen = self.objects(), self.selected_ids()
        free = any(not i.object.locked for i in self.selected())
        for action in (commands.select_all, *commands.step):
            action.setEnabled(usable and bool(objects))
        for action in (*commands.align.values(), *commands.order.values()):
            action.setEnabled(usable and free)
        spread = layout_of.can_distribute(objects, chosen)
        for action in commands.distribute.values():
            action.setEnabled(usable and spread)
        commands.group.setEnabled(usable and layout_of.can_group(objects, chosen))
        grouped = any(i.object.group_id and not i.object.locked for i in self.selected())
        commands.ungroup.setEnabled(usable and grouped)
        commands.lock.setEnabled(usable and bool(chosen))
        commands.lock.setText(tr("Unloc&k") if self._all_locked() else tr("Loc&k"))

    # -------------------------------------------------------------------- page
    def _size_chosen(self) -> None:
        size = PAGE_SIZES.get(self.page_size.currentText())
        if size is not None:
            self._set_page(*size)

    def turn_page(self) -> None:
        page = self.page
        self._set_page(page.height_mm, page.width_mm)

    def _set_page(self, width: float, height: float) -> None:
        self._loading = True
        self.page_width.setValue(width)
        self.page_height.setValue(height)
        self._loading = False
        self._page_changed()

    def _show_page(self) -> None:
        page = self.page
        rect = QRectF(0, 0, page.width_mm, page.height_mm)
        size = sorted((round(page.width_mm, 1), round(page.height_mm, 1)))
        name = next((n for n, s in PAGE_SIZES.items() if sorted(s) == size), CUSTOM_SIZE)
        self.page_size.setCurrentText(name)
        if self.page_item.rect() != rect:
            self.page_item.setRect(rect)
            self.scene.setSceneRect(rect.adjusted(-MARGIN_MM, -MARGIN_MM, MARGIN_MM, MARGIN_MM))
            self.view.fit()

    def _page_changed(self) -> None:
        if self._loading:
            return
        self._show_page()
        self.commit(tr("Change Page Size"))

    def geometry_changed(self, item: FigureItem) -> None:
        if self._loading:
            return
        if item.isSelected():
            self._show_selection()
        self._edited()

    def _fit_pane(self) -> None:
        """Make the pane as wide as its widest row of controls and a scroll bar.

        Windows draws text and buttons much wider than macOS, so a fixed width cut
        controls off there; 310 to 330 pixels stays the width wherever they fit.
        """
        bar = max(16, self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent) + 2)
        needed = self._side.minimumSizeHint().width() + bar
        self._side_scroll.setMinimumWidth(max(310, needed))
        self._side_scroll.setMaximumWidth(max(330, needed))

    def _show_selection(self) -> None:
        try:
            self._show_selection_values()
        finally:
            self._fit_pane()  # the rows shown depend on the object

    def _show_selection_values(self) -> None:
        chosen = self.selected()
        one = chosen[0] if len(chosen) == 1 else None
        self.properties.setVisible(one is not None)
        self.properties.setEnabled(one is not None and not one.object.locked)
        self.remove_button.setEnabled(any(not i.object.locked for i in chosen))
        self._update_actions()
        if one is None:
            self.selection.setText(
                tr("{n_chosen} objects selected", n_chosen=len(chosen))
                if chosen
                else tr("Select an object to edit it")
            )
            return
        obj = one.object
        self._loading = True
        for spin, value in (
            (self.x, obj.x_mm),
            (self.y, obj.y_mm),
            (self.w, obj.width_mm),
            (self.h, obj.height_mm),
            (self.font_size, obj.font_size_pt),
        ):
            spin.setValue(value)
        self.text.setText(obj.text)
        self.bold.setChecked(obj.bold)
        self.line_width.setValue(obj.line_width_pt)
        self.line_colour.set_colour(obj.line_colour)
        self.filled.setChecked(bool(obj.fill_colour))
        self.fill_colour.set_colour(obj.fill_colour or WHITE)
        self.fill_colour.setEnabled(bool(obj.fill_colour))
        for widget, shown in (
            (self.text, obj.is_text),
            (self.font_size, obj.is_text),
            (self.bold, obj.is_text),
            (self.line_width, obj.is_shape),
            (self.line_colour, obj.is_shape),
            (self._fill_row, obj.object_type in FILLED_TYPES),
            (self.reverse_button, obj.object_type is ObjectType.ARROW),
        ):
            self._form.setRowVisible(widget, shown)
        self._loading = False
        name = str(obj.object_type).replace("_", " ").capitalize()
        self.selection.setText(tr("{name} (locked)", name=name) if obj.locked else name)

    def _geometry_typed(self) -> None:
        chosen = self.selected()
        if self._loading or len(chosen) != 1:
            return
        item = chosen[0]
        size = (item.width, item.height)

        def typed(spin: QDoubleSpinBox, current: float) -> float:
            # The fields show 0.1 mm: an untouched field must not round a dragged position.
            return current if round(current, 1) == spin.value() else spin.value()

        position = item.pos()
        self._loading = True
        item.set_rect(
            typed(self.x, position.x()),
            typed(self.y, position.y()),
            typed(self.w, item.width),
            typed(self.h, item.height),
        )
        self._loading = False
        if (item.width, item.height) != size:
            self.draw(item)
        self._show_selection()  # a size below the smallest allowed is not kept
        self.commit(tr("Change Position and Size"))

    def _text_typed(self) -> None:
        chosen = self.selected()
        if self._loading or len(chosen) != 1 or not chosen[0].object.is_text:
            return
        item = chosen[0]
        new = {
            "text": self.text.text(),
            "font_size_pt": self.font_size.value(),
            "bold": self.bold.isChecked(),
        }
        obj = item.object
        if new != {"text": obj.text, "font_size_pt": obj.font_size_pt, "bold": obj.bold}:
            item.set_content(**new)
            self.draw(item)
            self.commit(tr("Edit Text"))

    def _look_chosen(self) -> None:
        """Line width and colours of one shape."""
        chosen = self.selected()
        if self._loading or len(chosen) != 1 or not chosen[0].object.is_shape:
            return
        item, obj = chosen[0], chosen[0].object
        filled = self.filled.isChecked() and obj.object_type in FILLED_TYPES
        width = self.line_width.value()
        new = dataclasses.replace(
            obj,
            # The field shows 0.1 pt: an untouched field must not round the stored width.
            line_width_pt=obj.line_width_pt if round(obj.line_width_pt, 1) == width else width,
            line_colour=self.line_colour.colour,
            fill_colour=self.fill_colour.colour if filled else "",
        )
        if new != obj:
            item.set_object(new)
            self.fill_colour.setEnabled(filled)
            self.draw(item)
            self.commit(tr("Change Appearance"))

    def _reverse(self) -> None:
        [item] = self.selected()
        start, end = item.object.ends
        item.set_object(item.object.with_ends(end, start))
        self.draw(item)
        self.commit(tr("Reverse Arrow"))

    def _edited(self) -> None:
        if self._loading or self._info is None:
            return
        self._update_buttons()
        self._timer.start()

    def _update_buttons(self) -> None:
        dirty = self.dirty
        self.save_button.setEnabled(dirty)
        self.export_button.setEnabled(self._info is not None and not dirty)
        self.export_button.setToolTip(
            "" if not dirty else tr("Save the figure before exporting it")
        )
        self.changed.emit()

    # ----------------------------------------------------------------- drawing
    def _start(self, work, done, failed) -> None:
        epoch = self._epoch
        task = background.BackgroundTask(lambda _p, _c: work())

        def finish(callback, value) -> None:
            if epoch == self._epoch:
                self._tasks.discard(task)
                callback(value)

        task.signals.succeeded.connect(lambda result: finish(done, result))
        task.signals.failed.connect(lambda exc: finish(failed, exc))
        self._tasks.add(task)
        background.start(task)

    def draw(self, item: FigureItem) -> None:
        """Draw one object at its present size, off the GUI thread."""
        if self._session is None:
            return
        session, obj = self._session, item.object
        item.generation += 1
        generation = item.generation

        def done(png: bytes) -> None:
            if generation == item.generation:
                item.pixmap = QPixmap()
                item.pixmap.loadFromData(png, "PNG")
                item.update()

        def failed(exc: BaseException) -> None:
            if generation == item.generation:
                item.pixmap = None
                item.message = str(exc)
                item.update()

        dpi = round(OBJECT_DPI * self.devicePixelRatioF())
        self._start(lambda: self._service.object_preview(session, obj, dpi=dpi), done, failed)

    @property
    def _dragging(self) -> bool:
        """A longer or shorter banner resizes the page view, which must not happen mid-drag."""
        return self.scene.mouseGrabberItem() is not None

    def _check(self) -> None:
        """Warnings and the legend for the figure as it stands."""
        if self._session is None:
            return
        if self._dragging:
            self._timer.start()
            return
        session, page, objects = self._session, self.page, self.objects()

        def done(resolved: ResolvedFigure) -> None:
            if self._dragging:
                self._timer.start()
                return
            self.resolved = resolved
            notes = "<br>".join(html.escape(n) for n in resolved.notes)
            text = issues_html(resolved.issues)
            self.banner.setText("<br>".join(t for t in (text, notes) if t) or tr("Ready"))
            self.legend.setPlainText(resolved.legend)

        self._start(lambda: self._service.resolve(session, page, objects), done, self._message)

    def _message(self, exc: BaseException) -> None:
        action = getattr(exc, "user_action", None)
        text = html.escape(f"{exc}" + (f" — {action}" if action else ""))
        self.banner.setText(f"<span style='color:#b00020'>{text}</span>")

    # ------------------------------------------------------------ save and export
    def save(self) -> bool:
        if self._session is None or self._info is None:
            return False
        try:
            self._info = self._service.save(
                self._session, self.name.text(), self.page, self.objects(), self._info.figure_id
            )
        except ProjectError as exc:
            self._message(exc)
            return False
        self._update_buttons()
        self.saved.emit(self._info.figure_id)
        return True

    def export_dialog(self) -> ExportDialog:
        """The export dialog for the saved figure; the caller shows it."""
        assert self._session is not None and self._info is not None
        session, figure_id = self._session, self._info.figure_id
        return ExportDialog(
            tr("Export figure"),
            lambda formats, dpi, accept: self._service.export(
                session, figure_id, formats, dpi=dpi, acknowledge_warnings=accept
            ),
            session.root,
            self,
        )


def _key(obj: FigureObject) -> str:
    return obj.object_id


def _look(obj: FigureObject) -> FigureObject:
    """The object without its place: what has to be drawn again when it changes."""
    return dataclasses.replace(obj, x_mm=0.0, y_mm=0.0, z_index=0, locked=False, group_id=None)
