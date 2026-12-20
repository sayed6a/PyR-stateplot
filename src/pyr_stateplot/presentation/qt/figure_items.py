"""The page view of the figure editor and the objects on it (ADR-010, ADR-026).

One scene unit is one millimetre. An item knows only its own object; selection, groups and
undo belong to the panel.
"""

from __future__ import annotations

import dataclasses
import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsSceneMouseEvent,
    QGraphicsView,
    QStyleOptionGraphicsItem,
    QWidget,
)

from pyr_stateplot.domain.figure import FigureObject, ObjectType
from pyr_stateplot.domain.graphics import MM_PER_INCH, POINTS_PER_INCH
from pyr_stateplot.presentation.texts import tr

if TYPE_CHECKING:
    from pyr_stateplot.presentation.qt.figure_view import FigurePanel

HANDLE_PX = 8.0
NUDGE_MM = 0.5
DRAWING = tr("Drawing…")
SELECTED, LOCKED = "#1a66cc", "#777777"
TOGGLE = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier

Corner = tuple[bool, bool]  # (left edge, top edge)


class FigureItem(QGraphicsItem):
    """One object on the page. Its position and size are millimetres."""

    def __init__(self, obj: FigureObject, panel: FigurePanel) -> None:
        super().__init__()
        self._obj = obj
        self._panel = panel
        self.width, self.height = obj.width_mm, obj.height_mm
        self.pixmap: QPixmap | None = None
        self.message = DRAWING
        self.generation = 0
        self._handle: Corner | None = None
        self._toggled = False
        self._start = obj
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.set_object(obj)

    # ------------------------------------------------------------------ object
    @property
    def object(self) -> FigureObject:
        """The object as it stands on the page now."""
        position = self.pos()
        return dataclasses.replace(
            self._obj,
            x_mm=position.x(),
            y_mm=position.y(),
            width_mm=self.width,
            height_mm=self.height,
            z_index=int(self.zValue()),
        )

    def set_object(self, obj: FigureObject) -> None:
        self.prepareGeometryChange()
        self._obj = obj
        self.width, self.height = obj.width_mm, obj.height_mm
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, not obj.locked)
        self.setPos(obj.x_mm, obj.y_mm)
        self.setZValue(obj.z_index)
        self.update()

    def set_content(self, **changes: object) -> None:
        self.set_object(dataclasses.replace(self.object, **changes))  # type: ignore[arg-type]

    def set_rect(self, x: float, y: float, width: float, height: float) -> None:
        self.set_object(self.object.moved_to(x, y).resized(width, height))

    # ---------------------------------------------------------------- painting
    def boundingRect(self) -> QRectF:  # noqa: N802 (Qt override name)
        margin = max(2.0, self._obj.bleed_mm)
        return QRectF(0, 0, self.width, self.height).adjusted(-margin, -margin, margin, margin)

    def shape(self) -> QPainterPath:
        """Where a click selects the object: only the line itself of anything not filled."""
        if not self._obj.is_shape or self._obj.fill_colour:
            return super().shape()
        outline = QPainterPath()
        if self._obj.is_line:
            start, end = self._line_ends()
            outline.moveTo(start)
            outline.lineTo(end)
        elif self._obj.object_type is ObjectType.ELLIPSE:
            outline.addEllipse(QRectF(0, 0, self.width, self.height))
        else:
            outline.addRect(QRectF(0, 0, self.width, self.height))
        stroker = QPainterPathStroker()
        line = self._obj.line_width_pt / POINTS_PER_INCH * MM_PER_INCH
        stroker.setWidth(max(line, 2 * self._reach()))
        path = stroker.createStroke(outline)
        if self.isSelected():
            reach = self._reach()
            for point in self._handles().values():
                path.addRect(QRectF(point.x() - reach, point.y() - reach, 2 * reach, 2 * reach))
        path.setFillRule(Qt.FillRule.WindingFill)
        return path

    def _line_ends(self) -> tuple[QPointF, QPointF]:
        """Start and end of a line, in the item's own coordinates."""
        obj = self._obj
        x = (self.width, 0.0) if obj.flip_x else (0.0, self.width)
        y = (self.height, 0.0) if obj.flip_y else (0.0, self.height)
        return QPointF(x[0], y[0]), QPointF(x[1], y[1])

    def _handles(self) -> dict[Corner, QPointF]:
        corners = {
            (left, top): QPointF(0.0 if left else self.width, 0.0 if top else self.height)
            for left in (False, True)
            for top in (False, True)
        }
        if self._obj.is_line:  # only its two ends
            start = (not self._obj.flip_x, not self._obj.flip_y)
            return {c: corners[c] for c in (start, (not start[0], not start[1]))}
        return corners

    @property
    def resizable(self) -> bool:
        return self.isSelected() and not self._obj.locked and len(self._panel.selected()) == 1

    def paint(
        self, painter: QPainter, option: QStyleOptionGraphicsItem, _widget: QWidget | None = None
    ) -> None:
        rect = QRectF(0, 0, self.width, self.height)
        if self.pixmap is not None:
            bleed = self._obj.bleed_mm
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(
                rect.adjusted(-bleed, -bleed, bleed, bleed), self.pixmap, QRectF(self.pixmap.rect())
            )
        else:
            painter.setPen(QPen(QColor("#b00020" if self.message != DRAWING else "#777777"), 0))
            painter.drawRect(rect)
            font = painter.font()
            font.setPointSizeF(3.0)
            painter.setFont(font)
            painter.drawText(rect, int(Qt.TextFlag.TextWordWrap), self.message)
        if not self.isSelected():
            return
        colour = QColor(LOCKED if self._obj.locked else SELECTED)
        pen = QPen(colour, 0)  # zero width: one screen pixel at any zoom
        pen.setCosmetic(True)
        if self._obj.locked or self._obj.group_id:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        if self.resizable:
            scale = max(0.01, option.levelOfDetailFromTransform(painter.worldTransform()))
            side = HANDLE_PX / scale
            painter.setBrush(QBrush(colour))
            for point in self._handles().values():
                painter.drawRect(QRectF(point.x() - side / 2, point.y() - side / 2, side, side))

    # ------------------------------------------------------------ mouse editing
    def _reach(self) -> float:
        return min(HANDLE_PX / self._panel.view.scale_px_per_mm(), 2.0)

    def handle_at(self, point: QPointF) -> Corner | None:
        """The nearest handle within reach of ``point``: (left edge, top edge), or None."""
        reach = self._reach()
        near = {
            corner: math.hypot(point.x() - at.x(), point.y() - at.y())
            for corner, at in self._handles().items()
            if abs(point.x() - at.x()) <= reach and abs(point.y() - at.y()) <= reach
        }
        return min(near, key=lambda corner: near[corner]) if near else None

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:  # noqa: N802
        self._start = self.object
        self._handle = self.handle_at(event.pos()) if self.resizable else None
        self._toggled = self._handle is None and bool(event.modifiers() & TOGGLE)
        if self._toggled:
            self._panel.toggle_selected(self)
            event.accept()
        elif self._handle is None:
            super().mousePressEvent(event)
        else:
            event.accept()

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:  # noqa: N802
        if self._toggled:
            return
        if self._handle is None:
            super().mouseMoveEvent(event)
            return
        point, start = event.scenePos(), self._start
        if start.is_line:
            self._move_end(point, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        else:
            left, top = self._handle
            least = start.min_size_mm
            x0 = min(point.x(), start.right_mm - least) if left else start.x_mm
            y0 = min(point.y(), start.bottom_mm - least) if top else start.y_mm
            x1 = start.right_mm if left else max(point.x(), start.x_mm + least)
            y1 = start.bottom_mm if top else max(point.y(), start.y_mm + least)
            self.set_rect(x0, y0, x1 - x0, y1 - y0)
        self._panel.geometry_changed(self)

    def _move_end(self, point: QPointF, straight: bool) -> None:
        """Drag one end of a line; Shift keeps it horizontal or vertical."""
        first, last = self._start.ends
        at_start = self._handle == (not self._start.flip_x, not self._start.flip_y)
        fixed = last if at_start else first
        new = (point.x(), point.y())
        if straight:
            wide = abs(new[0] - fixed[0]) >= abs(new[1] - fixed[1])
            new = (new[0], fixed[1]) if wide else (fixed[0], new[1])
        self.set_object(
            self._start.with_ends(new, fixed) if at_start else self._start.with_ends(fixed, new)
        )

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:  # noqa: N802
        if self._toggled or self._handle is not None:
            event.accept()
        else:
            super().mouseReleaseEvent(event)
        resized, self._handle, self._toggled = self._handle is not None, None, False
        if resized:
            self._panel.draw(self)
        self._panel.drag_finished(tr("Resize") if resized else tr("Move"))

    def itemChange(self, change: QGraphicsItem.GraphicsItemChange, value: object) -> object:  # noqa: N802
        if change is QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            self._panel.geometry_changed(self)
        return super().itemChange(change, value)


class FigureView(QGraphicsView):
    delete_pressed = Signal()
    nudged = Signal(float, float)

    def __init__(self, scene: QGraphicsScene) -> None:
        super().__init__(scene)
        self.setRenderHints(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor("#d9d9d9"))
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setAccessibleName(tr("Figure page"))

    def scale_px_per_mm(self) -> float:
        return max(0.01, self.transform().m11())

    def fit(self) -> None:
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        steps = {
            Qt.Key.Key_Left: (-NUDGE_MM, 0.0),
            Qt.Key.Key_Right: (NUDGE_MM, 0.0),
            Qt.Key.Key_Up: (0.0, -NUDGE_MM),
            Qt.Key.Key_Down: (0.0, NUDGE_MM),
        }
        selected = self.scene().selectedItems()
        if selected and event.key() in steps:
            self.nudged.emit(*steps[Qt.Key(event.key())])
        elif selected and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_pressed.emit()
        elif selected and event.key() == Qt.Key.Key_Escape:
            self.scene().clearSelection()
        else:
            super().keyPressEvent(event)
