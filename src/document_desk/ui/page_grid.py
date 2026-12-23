"""The pages as small pictures: selected, dragged into a new order, and drawn as they scroll into view."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QTransform
from PySide6.QtPdf import QPdfDocument, QPdfPageRenderer
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

from ..engine.pages import PageRef
from . import theme

BOX = QSize(118, 150)              # room for a page's picture in its tile
SHARP = 2                          # drawn at twice that, for dense screens


class Pictures(QObject):
    """A small picture of every page asked for, made by Qt's own PDF threads and then kept."""

    ready = Signal()

    def __init__(self):
        super().__init__()
        self._files: dict[Path, tuple[QPdfDocument, QPdfPageRenderer]] = {}
        self._made: dict[tuple[Path, int], QImage | None] = {}

    def _open(self, path: Path) -> tuple[QPdfDocument, QPdfPageRenderer]:
        if path not in self._files:
            document, renderer = QPdfDocument(self), QPdfPageRenderer(self)
            document.load(str(path))
            renderer.setDocument(document)
            renderer.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
            renderer.pageRendered.connect(lambda number, _size, image, *_: self._keep(path, number, image))
            self._files[path] = document, renderer
        return self._files[path]

    def _keep(self, path: Path, number: int, image: QImage) -> None:
        if path in self._files:
            self._made[path, number] = image
            self.ready.emit()

    def shape(self, ref: PageRef) -> QSize:
        """The page's size inside the box, as it is turned now."""
        size = self._open(ref.source)[0].pagePointSize(ref.index).toSize()
        if ref.turn % 180:
            size.transpose()
        return size.scaled(BOX, Qt.AspectRatioMode.KeepAspectRatio) if size.isValid() and not size.isEmpty() else BOX

    def get(self, ref: PageRef) -> QImage | None:
        key = ref.source, ref.index
        if key not in self._made:
            self._made[key] = None                                   # asked for, not here yet
            upright = PageRef(ref.source, ref.index)
            self._open(ref.source)[1].requestPage(ref.index, self.shape(upright) * SHARP)
        image = self._made[key]
        return image.transformed(QTransform().rotate(ref.turn)) if image is not None and ref.turn else image

    def forget(self) -> None:
        for document, renderer in self._files.values():
            renderer.deleteLater()
            document.deleteLater()
        self._files.clear()
        self._made.clear()


class PageTile(QStyledItemDelegate):
    def __init__(self, pictures: Pictures, parent=None):
        super().__init__(parent)
        self.pictures = pictures

    def sizeHint(self, option, index):
        return QSize(BOX.width() + 20, BOX.height() + 42)

    def paint(self, p, option, index):
        t, ref, r = theme.current, index.data(Qt.ItemDataRole.UserRole), option.rect.adjusted(3, 3, -3, -3)
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(QColor(t.accent_soft if chosen else t.border))
            p.setBrush(QColor(t.selected if chosen else t.surface))
            p.drawRoundedRect(QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        size = self.pictures.shape(ref)
        place = QRect(QPoint(r.center().x() - size.width() // 2, r.y() + 7 + (BOX.height() - size.height()) // 2), size)
        p.fillRect(place, QColor("#ffffff"))                          # paper is white in both themes
        if (image := self.pictures.get(ref)) is not None:
            p.drawImage(place, image)
        p.setPen(QColor(t.border))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(place.adjusted(-1, -1, 0, 0))
        font = QFont(option.font)
        font.setWeight(QFont.Weight.DemiBold if chosen else QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor(t.text if chosen else t.muted))
        p.drawText(QRect(r.x(), r.bottom() - 22, r.width(), 20), Qt.AlignmentFlag.AlignCenter, str(index.row() + 1))
        p.restore()


class PageGrid(QListWidget):
    moved = Signal(list, int)          # rows, and the row they go in front of

    def __init__(self):
        super().__init__()
        self.pictures = Pictures()
        self.pictures.ready.connect(self.viewport().update)
        self.setItemDelegate(PageTile(self.pictures, self))
        self.setAccessibleName("Pages")
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)                             # it is drawn below, between two pages
        self._gap: int | None = None

    def show_pages(self, pages: Iterable[PageRef], chosen: Iterable[int] = ()) -> None:
        at = self.verticalScrollBar().value()
        self.blockSignals(True)
        self.clear()
        for n, ref in enumerate(pages, 1):
            item = QListWidgetItem(self)
            item.setData(Qt.ItemDataRole.UserRole, ref)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"Page {n}")
        self.blockSignals(False)
        self.doItemsLayout()
        self.verticalScrollBar().setValue(at)
        self.select(chosen)

    def chosen(self) -> list[int]:
        return sorted(i.row() for i in self.selectedIndexes())

    def select(self, rows: Iterable[int]) -> None:
        rows = [r for r in rows if r < self.count()]
        self.blockSignals(True)
        self.clearSelection()
        if rows:
            self.setCurrentRow(rows[0])
        for row in rows:
            self.item(row).setSelected(True)
        self.blockSignals(False)
        self.itemSelectionChanged.emit()

    # -- dragging pages into a new order
    def gap_at(self, point: QPoint) -> int:
        """The row a page dropped here goes in front of."""
        for row in range(self.count()):
            r = self.visualItemRect(self.item(row))
            if point.y() < r.top() or (point.y() <= r.bottom() and point.x() < r.center().x()):
                return row
        return self.count()

    def dragEnterEvent(self, event):
        event.accept() if event.source() is self else event.ignore()       # files go to the window

    def dragMoveEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        super().dragMoveEvent(event)                                  # scrolls near the edges
        self._gap = self.gap_at(event.position().toPoint())
        self.viewport().update()
        event.accept()

    def dragLeaveEvent(self, event):
        self._gap = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._gap = None
        self.viewport().update()
        if event.source() is self:
            event.setDropAction(Qt.DropAction.IgnoreAction)           # the list is rebuilt, nothing is moved by Qt
            event.accept()
            self.moved.emit(self.chosen(), self.gap_at(event.position().toPoint()))

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._gap is None or not self.count():
            return
        last = self._gap >= self.count()
        r = self.visualItemRect(self.item(self.count() - 1 if last else self._gap))
        x = r.right() + 1 if last else r.left()
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.current.accent_soft), 3, cap=Qt.PenCapStyle.RoundCap))
        p.drawLine(x, r.top() + 8, x, r.bottom() - 8)
        p.end()
