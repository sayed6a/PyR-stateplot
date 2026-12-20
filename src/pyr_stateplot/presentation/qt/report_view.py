"""The report editor: pages as they will be printed, and the blocks beside them (M8).

The panel edits a ``ReportSpec``. Pages, drafts and warnings come from the report service and
are made off the GUI thread; results that belong to an earlier state are ignored.
"""

from __future__ import annotations

import dataclasses
import html

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QPixmap, QUndoStack
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pyr_stateplot.application.project_service import ProjectSession
from pyr_stateplot.application.report_service import ReportPreview, ReportService, ResolvedBlock
from pyr_stateplot.domain.errors import ProjectError
from pyr_stateplot.domain.graphics import ExportFormat
from pyr_stateplot.domain.report import (
    ANALYSIS_KINDS,
    BLOCK_LABELS,
    DRAFTED_KINDS,
    OWN_KINDS,
    REPORT_PAGE_SIZES,
    BlockKind,
    ReportBlock,
    ReportInfo,
    ReportSpec,
    fingerprint,
    insert_block,
    move_block,
    remove_block,
    replace_block,
)
from pyr_stateplot.presentation.qt import background
from pyr_stateplot.presentation.qt.export_dialog import ExportDialog
from pyr_stateplot.presentation.qt.figure_controls import SnapshotEdit, menu_button
from pyr_stateplot.presentation.qt.graph_view import issues_html
from pyr_stateplot.presentation.qt.plain_text import plain, plain_label, rich_label
from pyr_stateplot.presentation.texts import tr, trn
from pyr_stateplot.shared.ids import new_id

PREVIEW_DELAY_MS = 450  # after the last change
PREVIEW_DPI = 110
PAGE_MAX_WIDTH = 900
PAGE_EDGE = 12
ID_ROLE = Qt.ItemDataRole.UserRole
MAX_ISSUE_LINES = 4


class ReportPages(QScrollArea):
    """The pages under each other, as wide as the view allows."""

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setAccessibleName(tr("Report pages"))
        body = QWidget()
        body.setObjectName("reportPages")
        body.setStyleSheet("#reportPages { background: #D9DCE1; }")
        self._layout = QVBoxLayout(body)
        self._layout.setContentsMargins(PAGE_EDGE, PAGE_EDGE, PAGE_EDGE, PAGE_EDGE)
        self._layout.setSpacing(PAGE_EDGE)
        self._layout.addStretch(1)
        self._layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.setWidget(body)
        self.labels: list[QLabel] = []
        self._pictures: list[tuple[bytes, QPixmap]] = []
        self.viewport().installEventFilter(self)

    def show_pages(self, pages: list[bytes]) -> None:
        known = dict(self._pictures)
        self._pictures = []
        for png in pages:
            pixmap = known.get(png)
            if pixmap is None:
                pixmap = QPixmap()
                pixmap.loadFromData(png, "PNG")
            self._pictures.append((png, pixmap))
        while len(self.labels) > len(pages):
            self.labels.pop().deleteLater()
        while len(self.labels) < len(pages):
            label = QLabel()
            label.setAccessibleName(tr("Page {number}", number=len(self.labels) + 1))
            self._layout.insertWidget(len(self.labels), label, 0, Qt.AlignmentFlag.AlignHCenter)
            self.labels.append(label)
        self._scale()

    def _scale(self) -> None:
        ratio = self.devicePixelRatioF()
        width = min(PAGE_MAX_WIDTH, max(120, self.viewport().width() - 2 * PAGE_EDGE))
        for label, (_png, pixmap) in zip(self.labels, self._pictures, strict=True):
            scaled = pixmap.scaledToWidth(
                round(width * ratio), Qt.TransformationMode.SmoothTransformation
            )
            scaled.setDevicePixelRatio(ratio)
            label.setPixmap(scaled)
            label.setFixedSize(scaled.deviceIndependentSize().toSize())  # never squeezed
        self._layout.activate()  # now, so that pages never overlap until the next event

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt override)
        if event.type() is QEvent.Type.Resize and watched is self.viewport():
            self._scale()
        return super().eventFilter(watched, event)


class ReportPanel(QWidget):
    saved = Signal(str)
    changed = Signal()

    def __init__(self, service: ReportService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._session: ProjectSession | None = None
        self._info: ReportInfo | None = None
        self._spec: ReportSpec | None = None
        self._task: background.BackgroundTask | None = None
        self._again = False  # something changed while the pages were being made
        self._epoch = 0
        self._loading = False
        self._emptied: str | None = None  # the block whose text was just deleted
        self._active = True
        self.preview: ReportPreview | None = None
        self.undo_stack = QUndoStack(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self._draw)

        self.undo_action = self._action(tr("&Undo"), self.undo, QKeySequence.StandardKey.Undo)
        self.redo_action = self._action(tr("&Redo"), self.redo, QKeySequence.StandardKey.Redo)
        self.newest_action = self._action(tr("Use Ne&west Results"), self.use_newest)

        self.banner = rich_label(tr("No report selected"))
        self.banner.setWordWrap(True)
        self.pages = ReportPages()
        self.name = QLineEdit()
        self.title = QLineEdit()
        self.authors = QLineEdit()
        self.page_size = QComboBox()
        self.page_size.addItems(list(REPORT_PAGE_SIZES))
        self.add_menu = QMenu(self)
        self.add_menu.aboutToShow.connect(self._fill_add_menu)
        self.add_button = menu_button(
            tr("Add"), self.add_menu, tr("Add a block after the selected one")
        )
        self.up_button = QToolButton()
        self.up_button.setText(tr("Up"))
        self.up_button.clicked.connect(lambda: self.move(-1))
        self.down_button = QToolButton()
        self.down_button.setText(tr("Down"))
        self.down_button.clicked.connect(lambda: self.move(1))
        self.remove_button = QToolButton()
        self.remove_button.setText(tr("Remove"))
        self.remove_button.clicked.connect(lambda: self.remove())
        self.blocks = QListWidget()
        self.tables = QListWidget()
        self.blocks.setAccessibleName(tr("Blocks of the report"))
        self.blocks.setMinimumHeight(170)
        for names in (self.blocks, self.tables):  # long names are cut; a tip shows them in full
            names.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            names.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.blocks.currentItemChanged.connect(lambda *_: self._block_chosen())
        self.source = plain_label()
        self.source.setWordWrap(True)
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.newest_button = QPushButton()
        self.newest_button.clicked.connect(lambda: self.use_newest(self.current_id()))
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.text = QPlainTextEdit()
        self.text.setAccessibleName(tr("Text of the block"))
        self.text.setTabChangesFocus(True)
        self.text.setMinimumHeight(150)
        self.text.textChanged.connect(self._typed)
        self.draft_button = QPushButton(tr("Use the Draft"))
        self.draft_button.setToolTip(tr("Replace your text by the generated draft"))
        self.draft_button.clicked.connect(lambda: self.use_draft())
        self.keep_button = QPushButton(tr("Keep My Text"))
        self.keep_button.setToolTip(tr("You compared your text with the new draft and it is right"))
        self.keep_button.clicked.connect(lambda: self.keep_text())
        self.tables.setAccessibleName(tr("Tables to show"))
        self.tables.setMinimumHeight(110)
        self.tables.itemChanged.connect(lambda _i: self._tables_chosen())
        self.complete = rich_label()
        self.complete.setWordWrap(True)
        self.save_button = QPushButton(tr("Save Report"))
        self.save_button.clicked.connect(lambda: self.save())
        self.export_button = QPushButton(tr("Export PDF…"))
        self.export_button.clicked.connect(lambda: self.export_dialog().exec())

        side = QWidget()
        column = QVBoxLayout(side)
        form = QFormLayout()
        form.addRow(tr("Name"), self.name)
        form.addRow(tr("Title"), self.title)
        form.addRow(tr("Authors"), self.authors)
        form.addRow(tr("Page size"), self.page_size)
        column.addLayout(form)
        column.addWidget(QLabel(tr("<b>Blocks</b>")))
        column.addWidget(self.blocks)
        row = QHBoxLayout()
        for button in (self.add_button, self.up_button, self.down_button, self.remove_button):
            row.addWidget(button)
        row.addStretch(1)
        column.addLayout(row)
        for widget in (self.source, self.newest_button, self.state, self.text):
            column.addWidget(widget)
        row = QHBoxLayout()
        row.addWidget(self.draft_button)
        row.addWidget(self.keep_button)
        row.addStretch(1)
        column.addLayout(row)
        column.addWidget(self.tables)
        column.addWidget(self.complete)
        column.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.save_button)
        row.addWidget(self.export_button)
        column.addLayout(row)
        scroll = QScrollArea()  # its height never sets the window's minimum height
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(side)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # it follows its controls
        scroll.setMinimumWidth(310)
        scroll.setMaximumWidth(330)
        main = QVBoxLayout()
        main.addWidget(self.banner)
        main.addWidget(self.pages, 1)
        layout = QHBoxLayout(self)
        layout.addLayout(main, 1)
        layout.addWidget(scroll)
        self._side = side

        self.name.textChanged.connect(lambda _t: self._update())
        self.title.textEdited.connect(lambda t: self._set(tr("Change Title"), title=t))
        self.authors.textEdited.connect(lambda t: self._set(tr("Change Authors"), authors=t))
        self.page_size.activated.connect(
            lambda _i: self._set(tr("Change Page Size"), page_size=self.page_size.currentText())
        )
        for signal in (self.undo_stack.indexChanged, self.undo_stack.cleanChanged):
            signal.connect(lambda _v: self._update_actions())
        self.clear()

    def _action(self, text: str, slot, key: QKeySequence.StandardKey | None = None) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _on=False: slot())
        if key is not None:
            action.setShortcut(QKeySequence(key))
        return action

    # -------------------------------------------------------------------- open
    @property
    def busy(self) -> bool:
        return self._task is not None or self._timer.isActive()

    @property
    def report_id(self) -> str | None:
        return None if self._info is None else self._info.report_id

    @property
    def spec(self) -> ReportSpec | None:
        return self._spec

    @property
    def dirty(self) -> bool:
        if self._spec is None:
            return False
        if self._info is None:
            return True  # a new report that was never saved
        return (self.name.text().strip(), self._spec) != (self._info.name, self._info.spec)

    def clear(self) -> None:
        self._timer.stop()
        self._epoch += 1
        self._again = False
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self._loading = True
        self._session = self._info = self._spec = self.preview = None
        self.undo_stack.clear()
        for field in (self.name, self.title, self.authors):
            field.clear()
        self._loading = False
        self.banner.setText(tr("No report selected"))
        self.pages.show_pages([])
        self._side.setEnabled(False)
        self._list_blocks()
        self._update()

    def open_report(self, session: ProjectSession, info: ReportInfo) -> None:
        self._open(session, info.name, info.spec, info)

    def open_new(self, session: ProjectSession, name: str, spec: ReportSpec) -> None:
        """Show a report that is not saved yet."""
        self._open(session, name, spec, None)

    def _open(
        self, session: ProjectSession, name: str, spec: ReportSpec, info: ReportInfo | None
    ) -> None:
        self.clear()
        self._session, self._info = session, info
        self.name.setText(name)
        self.name.setCursorPosition(0)
        self._side.setEnabled(True)
        self.banner.setText(tr("Making the pages…"))
        self._show_spec(spec)
        self._draw()

    def refresh(self) -> None:
        """A graph, figure or analysis was saved: what the report shows may be different."""
        if self._spec is not None:
            self._timer.start()

    # ----------------------------------------------------------------- editing
    def _show_spec(self, spec: ReportSpec, select: str | None = None) -> None:
        self._spec = spec
        self._loading = True
        for field, text in ((self.title, spec.title), (self.authors, spec.authors)):
            if field.text() != text:
                field.setText(text)
                field.setCursorPosition(0)
        self.page_size.setCurrentText(spec.page_size)
        self._loading = False
        self._list_blocks(select)
        self._update()

    def restore(self, spec: ReportSpec) -> None:
        """Called by undo and redo."""
        self._show_spec(spec, self.current_id())
        self._timer.start()

    def _change(
        self, spec: ReportSpec, label: str, select: str | None = None, merge: object = None
    ) -> None:
        before = self._spec
        if before is None or spec == before:
            return
        self._show_spec(spec, select or self.current_id())
        self.undo_stack.push(SnapshotEdit(self, before, spec, label, merge))
        self._timer.start()

    def _set(self, label: str, **values: str) -> None:
        if self._spec is not None and not self._loading:
            self._change(dataclasses.replace(self._spec, **values), label, merge=label)

    def undo(self) -> None:
        self.undo_stack.undo()

    def redo(self) -> None:
        self.undo_stack.redo()

    def current_id(self) -> str | None:
        item = self.blocks.currentItem()
        return None if item is None else item.data(ID_ROLE)

    def current_block(self) -> ReportBlock | None:
        block_id = self.current_id()
        return None if self._spec is None or block_id is None else self._spec.block(block_id)

    def select(self, block_id: str) -> None:
        for row in range(self.blocks.count()):
            if self.blocks.item(row).data(ID_ROLE) == block_id:
                self.blocks.setCurrentRow(row)

    def _fill_add_menu(self) -> None:
        menu = self.add_menu
        menu.clear()
        for old in menu.findChildren(QMenu):
            old.deleteLater()
        if self._session is None:
            return
        for kind in (BlockKind.HEADING, BlockKind.TEXT):
            self._add_entry(menu, BLOCK_LABELS[kind], kind)
        menu.addSeparator()
        choices = self._service.choices(self._session)
        for kind in (BlockKind.METHODS, BlockKind.RESULTS, BlockKind.TABLES):
            entries = [
                (tr("{name}, revision {revision}", name=name, revision=r), (a, r))
                for a, r, name in choices.analyses
            ]
            self._submenu(menu, kind, entries)
        self._submenu(menu, BlockKind.GRAPH, [(name, g) for g, name in choices.graphs])
        self._submenu(menu, BlockKind.FIGURE, [(name, f) for f, name in choices.figures])
        menu.addSeparator()
        self._add_entry(menu, BLOCK_LABELS[BlockKind.REPRODUCIBILITY], BlockKind.REPRODUCIBILITY)

    def _add_entry(self, menu: QMenu, text: str, kind: BlockKind, link: object = None) -> None:
        # "&" marks a shortcut letter in a menu, so one in a name is doubled.
        action = menu.addAction(text.replace("&", "&&"))
        action.triggered.connect(lambda _on=False: self.add(kind, link))

    def _submenu(self, menu: QMenu, kind: BlockKind, entries: list[tuple[str, object]]) -> None:
        sub = QMenu(BLOCK_LABELS[kind], menu)
        for text, link in entries:
            self._add_entry(sub, text, kind, link)
        sub.setEnabled(bool(entries))
        menu.addMenu(sub)

    def add(self, kind: BlockKind, link: object = None) -> bool:
        """Add a block after the selected one. ``link``: (analysis, revision) or an ID."""
        if self._session is None or self._spec is None:
            return False
        try:
            if kind in ANALYSIS_KINDS:
                analysis_id, revision = link  # type: ignore[misc]
                block = self._service.analysis_block(self._session, kind, analysis_id, revision)
            else:
                block = ReportBlock(
                    new_id(), kind,
                    graph_id=str(link) if kind is BlockKind.GRAPH else None,
                    figure_id=str(link) if kind is BlockKind.FIGURE else None,
                )  # fmt: skip
        except ProjectError as exc:
            self._message(exc)
            return False
        spec = insert_block(self._spec, block, self.current_id())
        self._change(spec, tr("Add {block}", block=BLOCK_LABELS[kind]), select=block.block_id)
        if kind in OWN_KINDS:
            self.text.setFocus()
        return True

    def move(self, steps: int) -> None:
        block_id = self.current_id()
        if self._spec is not None and block_id is not None:
            self._change(move_block(self._spec, block_id, steps), tr("Move Block"))

    def remove(self) -> None:
        row, block_id = self.blocks.currentRow(), self.current_id()
        if self._spec is None or block_id is None:
            return
        rest = remove_block(self._spec, block_id)
        near = rest.blocks[min(row, len(rest.blocks) - 1)].block_id if rest.blocks else None
        self._change(rest, tr("Remove Block"), select=near)

    def use_newest(self, block_id: str | None = None) -> None:
        if self._session is None or self._spec is None:
            return
        try:
            spec = self._service.use_newest(self._session, self._spec, block_id)
        except ProjectError as exc:
            self._message(exc)
            return
        self._change(spec, tr("Use Newest Result"))

    # --------------------------------------------------------- the selected block
    def _resolved(self, block: ReportBlock | None) -> ResolvedBlock | None:
        """What the block showed when the pages were last made, if it still has that link."""
        if block is None or self.preview is None:
            return None
        return self.preview.resolved.blocks.get(block.block_id)

    def _entry(self, block: ReportBlock) -> str:
        label = BLOCK_LABELS[block.kind]
        if block.kind in OWN_KINDS:
            words = " ".join(block.text.split())
            return (
                f"{label}: {words[:40]}{'…' if len(words) > 40 else ''}"
                if words
                else (tr("{label} (empty)", label=label))
            )
        shown = self._resolved(block)
        text = label
        if shown is not None and shown.source and block.kind is not BlockKind.REPRODUCIBILITY:
            text += f": {shown.source}"
        if block.edited:
            text += tr(" (edited)")
        if shown is not None and shown.newest_revision is not None:
            text += tr(" — newer result")
        return text

    def _list_blocks(self, select: str | None = None) -> None:
        blocks = () if self._spec is None else self._spec.blocks
        self.blocks.blockSignals(True)
        if [self.blocks.item(i).data(ID_ROLE) for i in range(self.blocks.count())] != [
            b.block_id for b in blocks
        ]:
            self.blocks.clear()
            for block in blocks:
                item = QListWidgetItem()
                item.setData(ID_ROLE, block.block_id)
                self.blocks.addItem(item)
        for row, block in enumerate(blocks):
            text = self._entry(block)
            self.blocks.item(row).setText(text)
            self.blocks.item(row).setToolTip(plain(text))
        ids = [b.block_id for b in blocks]
        if select in ids:
            self.blocks.setCurrentRow(ids.index(select))
        elif blocks and self.blocks.currentRow() < 0:
            self.blocks.setCurrentRow(0)
        self.blocks.blockSignals(False)
        self._show_block()

    def _block_chosen(self) -> None:
        self._emptied = None
        self._show_block()

    def _show_block(self) -> None:
        block = self.current_block()
        shown = self._resolved(block)
        row, count = self.blocks.currentRow(), self.blocks.count()
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(0 <= row < count - 1)
        self.remove_button.setEnabled(row >= 0)
        drafted = block is not None and block.kind in DRAFTED_KINDS
        own = block is not None and block.kind in OWN_KINDS
        tables = block is not None and block.kind is BlockKind.TABLES
        self.source.setText("" if shown is None else shown.source)
        self.source.setVisible(bool(self.source.text()))
        newer = None if shown is None else shown.newest_revision
        self.newest_button.setVisible(newer is not None)
        self.newest_button.setText(tr("Use Revision {newer}", newer=newer))
        self.text.setVisible(drafted or own)
        self.state.setVisible(drafted)
        self.draft_button.setVisible(drafted)
        self.keep_button.setVisible(False)
        self.tables.setVisible(tables)
        to_complete = shown.to_complete if shown is not None else ()
        self.complete.setVisible(bool(to_complete))
        if to_complete:
            entries = "".join(f"<li>{html.escape(t)}</li>" for t in to_complete)
            self.complete.setText(tr("<b>Only you can add</b><ul>{entries}</ul>", entries=entries))
        if block is None:
            return
        if drafted:
            self._show_draft(block, shown)
        elif own:
            self._put_text(block.text, editable=True)
        if tables:
            self._show_tables(block, shown)

    def _show_draft(self, block: ReportBlock, shown: ResolvedBlock | None) -> None:
        outdated = (
            block.edited and shown is not None and bool(shown.draft)
            and block.draft_sha256 != fingerprint(shown.draft)
        )  # fmt: skip
        if block.edited:
            self.state.setText(
                tr("The draft changed after you edited it. Compare your text with it.")
                if outdated
                else tr("Your text, edited from the draft.")
            )
            self._put_text(block.text, editable=shown is not None)
        else:
            self.state.setText(tr("Generated draft. Type to make it your own text."))
            if self._emptied != block.block_id:
                self._put_text("" if shown is None else shown.draft, editable=shown is not None)
        self.draft_button.setEnabled(block.edited)
        self.keep_button.setVisible(outdated)

    def _put_text(self, text: str, editable: bool) -> None:
        self.text.setReadOnly(not editable)
        if self.text.toPlainText() != text:  # else the cursor would jump while typing
            self._loading = True
            self.text.setPlainText(text)
            self._loading = False

    def _typed(self) -> None:
        block = self.current_block()
        if self._loading or self._spec is None or block is None:
            return
        text, shown = self.text.toPlainText(), self._resolved(block)
        # Emptied text means "use the draft", but it must not return under the author's cursor.
        self._emptied = None if text else block.block_id
        if block.kind in DRAFTED_KINDS:
            if shown is None:
                return
            new = self._service.edit_draft(block, shown.draft, text)
        else:
            new = dataclasses.replace(block, text=text)
        if new == block:
            return
        self._change(
            replace_block(self._spec, new), tr("Edit Text"), merge=("text", block.block_id)
        )

    def use_draft(self) -> None:
        self._emptied = None
        block = self.current_block()
        if self._spec is not None and block is not None:
            plain = dataclasses.replace(block, text="", draft_sha256=None)
            self._change(replace_block(self._spec, plain), tr("Use the Draft"))

    def keep_text(self) -> None:
        block = self.current_block()
        shown = self._resolved(block)
        if self._spec is not None and block is not None and shown is not None:
            kept = self._service.keep_text(block, shown.draft)
            self._change(replace_block(self._spec, kept), tr("Keep Text"))

    def _show_tables(self, block: ReportBlock, shown: ResolvedBlock | None) -> None:
        self._loading = True
        self.tables.clear()
        for key, title in () if shown is None else shown.tables:
            item = QListWidgetItem(title)
            item.setToolTip(plain(title))
            item.setData(ID_ROLE, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = not block.tables or key in block.tables
            item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.tables.addItem(item)
        self._loading = False

    def _tables_chosen(self) -> None:
        block = self.current_block()
        if self._loading or self._spec is None or block is None:
            return
        items = [self.tables.item(i) for i in range(self.tables.count())]
        keys = [i.data(ID_ROLE) for i in items if i.checkState() is Qt.CheckState.Checked]
        if not keys:  # a block without tables shows nothing: removing it says so
            self.banner.setText(tr("Keep at least one table, or remove the block."))
            self._show_tables(block, self._resolved(block))
            return
        chosen = () if len(keys) == len(items) else tuple(keys)
        self._change(
            replace_block(self._spec, dataclasses.replace(block, tables=chosen)),
            tr("Choose Tables"),
        )

    # ------------------------------------------------------------------- pages
    def _draw(self) -> None:
        if self._session is None or self._spec is None:
            return
        if self._task is not None:  # one at a time: the next one starts when it is done
            self._again = True
            return
        session, spec, previous, epoch = self._session, self._spec, self.preview, self._epoch
        dpi = round(PREVIEW_DPI * self.devicePixelRatioF())
        task = background.BackgroundTask(
            lambda _p, cancel: self._service.preview(
                session, spec, dpi=dpi, previous=previous, cancel=cancel
            )
        )

        def finish(show, value) -> None:
            if epoch != self._epoch:
                return
            self._task = None
            show(value)
            if self._again:
                self._again = False
                self._draw()

        task.signals.succeeded.connect(lambda result: finish(self._drawn, result))
        task.signals.failed.connect(lambda exc: finish(self._message, exc))
        self._task = task
        background.start(task)

    def _drawn(self, preview: ReportPreview) -> None:
        self.preview = preview
        if preview.pages:
            self.pages.show_pages([png for _, png in preview.pages])
        issues = preview.issues
        text = issues_html(issues[:MAX_ISSUE_LINES])
        if len(issues) > MAX_ISSUE_LINES:
            text += tr("<br>… and {more} more", more=len(issues) - MAX_ISSUE_LINES)
        count = len(preview.pages)
        self.banner.setText(text or trn("{count} page", "{count} pages", count))
        self.banner.setToolTip(issues_html(issues) if len(issues) > MAX_ISSUE_LINES else "")
        self._list_blocks(self.current_id())

    def _message(self, exc: BaseException) -> None:
        action = getattr(exc, "user_action", None)
        text = html.escape(f"{exc}" + (f" — {action}" if action else ""))
        self.banner.setText(f"<span style='color:#b00020'>{text}</span>")

    # ------------------------------------------------------------------ actions
    def set_active(self, active: bool) -> None:
        """Only the view in front takes the shortcuts; another view has its own undo."""
        self._active = active
        self.undo_action.setVisible(active)
        self.redo_action.setVisible(active)
        self._update_actions()

    def _update(self) -> None:
        dirty = self.dirty
        self.save_button.setEnabled(dirty)
        self.export_button.setEnabled(self._info is not None and not dirty)
        self.export_button.setToolTip(
            "" if not dirty else tr("Save the report before exporting it")
        )
        self._update_actions()
        self.changed.emit()

    def _update_actions(self) -> None:
        stack, usable = self.undo_stack, self._active and self._spec is not None
        for action, possible, verb, what in (
            (self.undo_action, stack.canUndo(), tr("&Undo"), stack.undoText()),
            (self.redo_action, stack.canRedo(), tr("&Redo"), stack.redoText()),
        ):
            action.setEnabled(usable and possible)
            action.setText(f"{verb} {what}" if possible and what else verb)
        linked = self._spec is not None and any(b.analysis for b in self._spec.blocks)
        self.newest_action.setEnabled(linked)

    # ------------------------------------------------------------ save and export
    def save(self) -> bool:
        if self._session is None or self._spec is None:
            return False
        try:
            self._info = self._service.save(
                self._session, self.name.text(), self._spec, self.report_id
            )
        except ProjectError as exc:
            self._message(exc)
            return False
        if self.name.text() != self._info.name:
            self.name.setText(self._info.name)
        self._update()
        self.saved.emit(self._info.report_id)
        return True

    def export_dialog(self) -> ExportDialog:
        """The export dialog for the saved report; the caller shows it."""
        assert self._session is not None and self._info is not None
        session, report_id = self._session, self._info.report_id
        return ExportDialog(
            tr("Export report"),
            lambda _formats, _dpi, accept: [
                self._service.export(session, report_id, acknowledge_warnings=accept)
            ],
            session.root,
            self,
            formats=(ExportFormat.PDF,),
        )
