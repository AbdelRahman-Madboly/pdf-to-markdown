"""Pages: every page of the open document, what can be done with them, and the chosen one large."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QHBoxLayout, QRadioButton, QSpinBox, QSplitter,
                               QVBoxLayout, QWidget)

from ..engine.convert import WORD
from ..engine.pages import starts_every
from .page_grid import PageGrid
from .widgets import Page, button, card, label

if TYPE_CHECKING:
    from .window import MainWindow

START = "Open a PDF or Word file, or drop one on this window."


def ranges(rows: list[int]) -> str:
    """[0, 1, 2, 6] as "1-3, 7"."""
    out: list[list[int]] = []
    for row in rows:
        if out and row == out[-1][1] + 1:
            out[-1][1] = row
        else:
            out.append([row, row])
    return ", ".join(f"{a + 1}" if a == b else f"{a + 1}-{b + 1}" for a, b in out)


class PagesPage(Page):
    def __init__(self, win: "MainWindow"):
        super().__init__("Pages")
        self.win = win
        self.b_open = button("Open…", "folder", tip="Ctrl+O")
        self.b_save = button("Save as…", "save", "primary", tip="Ctrl+S")
        self.b_open.clicked.connect(win.open_dialog)
        self.b_save.clicked.connect(lambda: win.save())
        for b in (self.b_open, self.b_save):
            self.head.addWidget(b, 0, Qt.AlignmentFlag.AlignBottom)

        self.b_cut = button("Cut out", "cut", tip="Remove the selected pages (Delete)")
        self.b_some = button("Save selected…", "some", tip="Save only the selected pages as a new PDF")
        self.b_left = button("Turn left", "left", tip="Turn the selected pages")
        self.b_right = button("Turn right", "right", tip="Turn the selected pages")
        self.b_split = button("Split…", "split", tip="Save the document as several PDF files")
        self.b_add = button("Add file…", "add", tip="Put another PDF or Word file after the selected page")
        self.b_undo = button("Undo", "undo", tip="Ctrl+Z")
        tools = QHBoxLayout()
        tools.setSpacing(8)
        for b, fn in ((self.b_cut, self.cut), (self.b_some, lambda: win.save(self.grid.chosen())),
                      (self.b_left, lambda: self.turn(-90)), (self.b_right, lambda: self.turn(90)),
                      (self.b_split, win.split), (self.b_add, win.add_dialog), (self.b_undo, self.undo)):
            b.clicked.connect(fn)
            if b is self.b_undo:
                tools.addStretch(1)
            tools.addWidget(b)
        self.lay.addLayout(tools)

        self.empty = QWidget()
        middle = QVBoxLayout(self.empty)
        self.empty_text = label(START, "muted")
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle.addStretch(1)
        middle.addWidget(self.empty_text)
        middle.addStretch(1)
        self.lay.addWidget(self.empty, 1)

        self.grid = PageGrid()
        self.grid.itemSelectionChanged.connect(self._chosen)
        self.grid.moved.connect(self.move)
        self.view = QPdfView()
        self.view.setAccessibleName("Page, large")
        self.view.setDocument(QPdfDocument(self))
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.view.setFrameShape(QPdfView.Shape.NoFrame)
        large, box = card(margins=(8, 8, 8, 8), spacing=4)
        box.addWidget(self.view, 1)
        zoom = QHBoxLayout()
        zoom.addStretch(1)
        for icon, tip, fn in (("smaller", "Smaller (Ctrl+-)", lambda: self.zoom(1 / 1.2)),
                              ("larger", "Larger (Ctrl++)", lambda: self.zoom(1.2))):
            b = button("", icon, "ghost", tip)
            b.setAccessibleName(tip)
            b.clicked.connect(fn)
            zoom.addWidget(b)
        fit = button("Fit width", "", "ghost", "Ctrl+0")
        fit.clicked.connect(lambda: self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth))
        zoom.addWidget(fit)
        box.addLayout(zoom)
        self.body = QSplitter(Qt.Orientation.Horizontal)
        self.body.setChildrenCollapsible(False)
        self.body.setHandleWidth(16)
        self.body.addWidget(self.grid)
        self.body.addWidget(large)
        self.body.setStretchFactor(0, 5)
        self.body.setStretchFactor(1, 6)
        self.grid.setMinimumWidth(300)
        large.setMinimumWidth(300)
        self.lay.addWidget(self.body, 1)

        for keys, fn in ((QKeySequence.StandardKey.Undo, self.undo), (QKeySequence.StandardKey.ZoomIn, lambda: self.zoom(1.2)),
                         (QKeySequence.StandardKey.ZoomOut, lambda: self.zoom(1 / 1.2)), ("Ctrl+0", fit.click)):
            QShortcut(QKeySequence(keys), self, activated=fn)
        for keys, fn in ((QKeySequence.StandardKey.Delete, self.cut), ("Alt+Left", lambda: self.nudge(-1)),
                         ("Alt+Right", lambda: self.nudge(1))):
            QShortcut(QKeySequence(keys), self.grid, activated=fn, context=Qt.ShortcutContext.WidgetShortcut)
        self.refresh()

    # -- showing the document
    def refresh(self, chosen: list[int] | None = None) -> None:
        doc = self.win.doc
        self.empty.setVisible(doc is None)
        self.body.setVisible(doc is not None)
        if doc:
            n = len(doc.pages)
            word = " · a Word file, saved from here as PDF" if doc.original.suffix.lower() in WORD else ""
            self.title.setText(doc.original.name)
            self.sub.setText(f"{n} page{'' if n == 1 else 's'} · {doc.original.parent}{word}")
            self.grid.show_pages(doc.pages, chosen or [])
        self.sync()

    def sync(self) -> None:
        """Which buttons make sense right now."""
        doc, some = self.win.doc, bool(self.grid.selectedIndexes())
        free = doc is not None and not self.win.busy
        self.b_open.setEnabled(not self.win.busy)
        for b in (self.b_save, self.b_split, self.b_add):
            b.setEnabled(free)
        for b in (self.b_cut, self.b_some, self.b_left, self.b_right):
            b.setEnabled(free and some)
        self.b_undo.setEnabled(free and doc.can_undo)

    def _chosen(self) -> None:
        rows = self.grid.chosen()
        self.sync()
        if rows:
            n = len(rows)
            self.win.say(f"{n} page{'' if n == 1 else 's'} selected: {ranges(rows)}")
            if rows[0] < self.view.document().pageCount():
                self.view.pageNavigator().jump(rows[0], QPointF(), self.view.pageNavigator().currentZoom())
        else:
            self.win.say("")

    def zoom(self, by: float) -> None:
        if self.view.zoomMode() != QPdfView.ZoomMode.Custom:          # go on from the size it has now
            page = self.view.document().pagePointSize(self.view.pageNavigator().currentPage()).width()
            shown = self.view.viewport().width() - self.view.documentMargins().left() - self.view.documentMargins().right()
            self.view.setZoomFactor(shown / (page * self.logicalDpiX() / 72) if page else 1)
            self.view.setZoomMode(QPdfView.ZoomMode.Custom)
        self.view.setZoomFactor(max(0.1, min(8, self.view.zoomFactor() * by)))

    def tint(self, back: str) -> None:
        colors = self.view.palette()
        for role in (QPalette.ColorRole.Dark, QPalette.ColorRole.Window, QPalette.ColorRole.Base):
            colors.setColor(role, back)
        self.view.setPalette(colors)

    # -- changing it
    def _can_change(self) -> bool:
        return self.win.doc is not None and not self.win.busy

    def cut(self) -> None:
        rows = self.grid.chosen()
        if not rows or not self._can_change():
            return
        if not self.win.doc.remove(rows):
            self.win.say("A document needs at least one page, so not all of them can be cut out.", bad=True)
            return
        self.win.pages_changed([])
        self.win.say(f"Cut out {len(rows)} page{'' if len(rows) == 1 else 's'}. Undo brings {'it' if len(rows) == 1 else 'them'} back.")

    def turn(self, degrees: int) -> None:
        rows = self.grid.chosen()
        if rows and self._can_change():
            self.win.doc.turn(rows, degrees)
            self.win.pages_changed(rows)

    def move(self, rows: list[int], to: int) -> None:
        if rows and self._can_change():
            self.win.pages_changed(self.win.doc.move(rows, to))

    def nudge(self, step: int) -> None:
        rows = self.grid.chosen()
        if rows:
            self.move(rows, max(0, rows[0] - 1) if step < 0 else min(self.grid.count(), rows[-1] + 2))

    def undo(self) -> None:
        if self._can_change() and self.win.doc.can_undo:
            self.win.doc.undo()
            self.win.pages_changed([])


class SplitDialog(QDialog):
    """Where the parts begin."""

    def __init__(self, parent: QWidget, count: int, chosen: list[int]):
        super().__init__(parent)
        self.setWindowTitle("Split")
        self.count, self.rows = count, [r for r in chosen if r]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(14)
        lay.addWidget(label("Start a new file", "section"))
        self.by_number, self.by_choice = QRadioButton("every"), QRadioButton(
            f"at each selected page: {ranges(self.rows)}" if self.rows else "at each selected page (none selected)")
        group = QButtonGroup(self)
        for b in (self.by_number, self.by_choice):
            group.addButton(b)
        self.number = QSpinBox()
        self.number.setRange(1, max(1, count - 1))
        self.number.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.number.setFixedWidth(70)
        self.number.setAccessibleName("Pages in each file")
        self.number.valueChanged.connect(lambda _n: self.by_number.setChecked(True))
        self.by_choice.setEnabled(bool(self.rows))
        (self.by_choice if self.rows else self.by_number).setChecked(True)
        row = QHBoxLayout()
        row.setSpacing(8)
        for w in (self.by_number, self.number, label("pages")):
            row.addWidget(w)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(self.by_choice)
        lay.addWidget(label("You choose the folder next.", "muted"))
        buttons = QDialogButtonBox()
        go = button("Choose folder…", "folder", "primary")
        buttons.addButton(button("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.addButton(go, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def starts(self) -> list[int]:
        return starts_every(self.count, self.number.value()) if self.by_number.isChecked() else self.rows
