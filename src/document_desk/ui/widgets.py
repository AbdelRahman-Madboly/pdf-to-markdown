"""The pieces both pages are built from, the same ones as in Video Collector and Laptop Doctor."""
from __future__ import annotations

import html
import re
import traceback

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..errors import DocError
from . import icons


class Signals(QObject):
    done = Signal(object)


class Work(QRunnable):
    """Runs fn on the thread pool. Kept alive here until its done signal has been delivered, so a
    window closing mid-task never frees the signals while the worker still uses them."""

    alive: set = set()

    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, Signals()
        self.setAutoDelete(False)

    def run(self):
        try:
            result = self.fn()
        except DocError as e:                        # a sentence for the owner
            result = e
        except Exception as e:                       # shown, never a crash
            result = e
            traceback.print_exc()
        try:
            self.signals.done.emit(result)
        except RuntimeError:                         # the window is gone; nothing to tell
            Work.alive.discard(self)


def plain_tip(text: str) -> str:
    """Tooltip text exactly as it is: Qt reads a tooltip that looks like HTML as HTML."""
    return f"<qt>{html.escape(text)}</qt>" if text else ""


class Wrapped(QLabel):
    """Text over several lines that never widens its page: a long link may break anywhere."""

    def __init__(self, text: str = ""):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._text = text
        super().setText(re.sub(r"[!-~]{24,}", lambda m: "\u200b".join(re.findall(".{1,8}", m.group())), text))

    def text(self) -> str:
        return self._text

    def minimumSizeHint(self) -> QSize:
        return QSize(40, self.fontMetrics().height())


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lab = Wrapped(text) if wrap else QLabel(text)
    lab.setTextFormat(Qt.PlainText)                  # file names can hold anything: never read as HTML
    if name:
        lab.setObjectName(name)
    return lab


class Elided(QLabel):
    """One line that shortens in the middle instead of widening the page; the whole text is the tooltip."""

    def __init__(self, text: str = "", name: str = "muted"):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(name)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(plain_tip(text))

    def minimumSizeHint(self) -> QSize:
        return QSize(40, super().minimumSizeHint().height())

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), int(self.alignment()),
                   self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width()))


def button(text: str, icon: str = "", name: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setProperty("lineIcon", icon)
    b.setCursor(Qt.PointingHandCursor)
    b.setIconSize(icons.BUTTON)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    return b


def tint(root: QWidget) -> None:
    """Redraw the line icons of every button under root in the current theme's colours."""
    for b in root.findChildren(QPushButton):
        if (name := b.property("lineIcon")):
            b.setIcon(icons.icon(name, {"primary": "white", "ghost": "muted"}.get(b.objectName(), "text")))


def card(margins: tuple = (18, 16, 18, 16), spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


class Page(QWidget):
    """A title with its actions on the right, then whatever fills the rest of the window."""

    def __init__(self, title: str, sub: str = ""):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(28, 22, 28, 10)
        self.lay.setSpacing(16)
        self.head = QHBoxLayout()
        self.head.setSpacing(10)
        names = QVBoxLayout()
        names.setSpacing(2)
        self.title, self.sub = Elided(title, "title"), Elided(sub)
        self.title.setFixedHeight(44)                # Arabic letters are taller: the page must not jump
        self.sub.setFixedHeight(20)
        names.addWidget(self.title)
        names.addWidget(self.sub)
        self.head.addLayout(names, 1)
        self.lay.addLayout(self.head)
