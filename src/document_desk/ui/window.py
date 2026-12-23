"""The Document Desk window: a sidebar, the Pages and Markdown pages, and one line that says what happened."""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, QThreadPool
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QFrame, QHBoxLayout, QMainWindow, QMessageBox,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import settings
from ..config import APP_NAME
from ..engine import pages as paging
from ..engine import files, store
from ..engine.convert import WORD, check, word_to_pdf
from ..engine.document import Document
from ..errors import DocError
from . import icons, theme
from .markdown_view import MarkdownPage
from .pages_view import PagesPage, SplitDialog
from .widgets import Elided, Work, button, label, plain_tip, tint

OPENS = WORD | {".pdf"}


def question(parent: QWidget, text: str) -> QMessageBox:
    """Plain text: a file name with tags in it must not change what is being asked."""
    yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
    box = QMessageBox(QMessageBox.Icon.Question, APP_NAME, "", yes | no, parent)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(text)
    box.setDefaultButton(no)
    return box


def _private_folder() -> Path:
    """For copies of open files. A window that was killed could not remove its own, so that is done here."""
    for old in Path(tempfile.gettempdir()).glob("document-desk-*"):
        owner = re.fullmatch(r"document-desk-(\d+)-\w+", old.name)
        if owner and not Path("/proc", owner[1]).exists():
            shutil.rmtree(old, ignore_errors=True)
    return Path(tempfile.mkdtemp(prefix=f"document-desk-{os.getpid()}-"))


def _default_runners(win) -> dict:
    kinds = f"PDF and Word ({' '.join('*' + e for e in sorted(OPENS))})"

    def start() -> str:
        return str(win.doc.original.parent if win.doc else Path.home())

    def save_name(title: str, suggested: str) -> str:
        return QFileDialog.getSaveFileName(win, title, suggested, options=QFileDialog.Option.DontConfirmOverwrite)[0]

    def ask_split(count: int, chosen: list[int]) -> list[int] | None:
        box = SplitDialog(win, count, chosen)
        tint(box)
        return box.starts() if box.exec() == QDialog.DialogCode.Accepted else None
    return {"confirm": lambda text: question(win, text).exec() == QMessageBox.StandardButton.Yes,
            "pick_file": lambda title: QFileDialog.getOpenFileName(win, title, start(), kinds)[0],
            "pick_dir": lambda at: QFileDialog.getExistingDirectory(win, "Choose a folder", at),
            "save_name": save_name, "ask_split": ask_split}


class MainWindow(QMainWindow):
    PAGES = {"Pages": ("pages", PagesPage), "Markdown": ("file", MarkdownPage)}

    def __init__(self, s: settings.Settings, runners: dict | None = None):
        super().__init__()
        self.settings = s
        self.doc: Document | None = None
        self.busy = False                                   # opening, saving, splitting or adding a file
        self._waiting = 0                                   # work not finished yet, of any kind
        self._shown = 0                                     # the newest preview asked for
        self._text_of: tuple | None = None                  # what the Markdown page shows or is working on
        self._folder = _private_folder()
        self.runners = {**_default_runners(self), **(runners or {})}
        theme.use(s.dark)
        self.setAcceptDrops(True)
        root = QWidget()
        root.setObjectName("root")
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.stack = QStackedWidget()
        self.status = Elided("")
        foot = QHBoxLayout()
        foot.setContentsMargins(28, 2, 28, 14)
        foot.addWidget(self.status)
        lay.addWidget(self._sidebar())
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.stack, 1)
        right.addLayout(foot)
        lay.addLayout(right, 1)
        self.setCentralWidget(root)
        self.pages, self.markdown = PagesPage(self), MarkdownPage(self)
        for page in (self.pages, self.markdown):
            self.stack.addWidget(page)
        for keys, fn in ((QKeySequence.StandardKey.Open, self.open_dialog), (QKeySequence.StandardKey.Save, self._save_shown)):
            QShortcut(QKeySequence(keys), self, activated=fn)
        self.show_page("Pages")
        self._fill_recent()
        self._apply_theme()
        self._retitle()

    # -- the frame
    def _sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(224)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 20, 14, 16)
        lay.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = label()
        logo.setPixmap(icons.app_icon().pixmap(38, 38))
        brand.addWidget(logo)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(label(APP_NAME, "brand"))
        words.addWidget(label("PDF and Word files", "small"))
        brand.addLayout(words, 1)
        lay.addLayout(brand)
        lay.addSpacing(18)
        group = QButtonGroup(self)
        self.nav = {}
        for i, (name, (icon, _cls)) in enumerate(self.PAGES.items(), 1):
            b = button(f"  {name}", name="nav", tip=f"Ctrl+{i}")
            b.setCheckable(True)
            b.setProperty("navIcon", icon)
            b.clicked.connect(lambda _=False, n=name: self.show_page(n))
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda n=name: self.show_page(n))
            group.addButton(b)
            self.nav[name] = b
            lay.addWidget(b)
        lay.addSpacing(18)
        self.recent_title = label("Recent", "small")
        self.recent_title.setContentsMargins(12, 0, 0, 4)
        lay.addWidget(self.recent_title)
        self.recent: list = []
        self.recent_lay = QVBoxLayout()
        self.recent_lay.setSpacing(0)
        lay.addLayout(self.recent_lay)
        lay.addStretch(1)
        self.b_theme = button("", "theme", "ghost")
        self.b_theme.clicked.connect(self._other_theme)
        lay.addWidget(self.b_theme)
        return side

    def _fill_recent(self) -> None:
        for b in self.recent:
            self.recent_lay.removeWidget(b)
            b.hide()
            b.deleteLater()
        self.recent = []
        for path in map(Path, self.settings.recent):
            b = button("", name="recent", tip=plain_tip(str(path)))
            b.setAccessibleName(f"Open {path.name}")
            b.setText(b.fontMetrics().elidedText(path.name, theme.MIDDLE, 164).replace("&", "&&"))
            b.clicked.connect(lambda _=False, p=path: self.open_file(p))
            self.recent_lay.addWidget(b)
            self.recent.append(b)
        self.recent_title.setVisible(bool(self.recent))

    def _other_theme(self) -> None:
        self.settings.dark = not self.settings.dark
        settings.save(self.settings)
        self._apply_theme()

    def _apply_theme(self) -> None:
        p = theme.use(self.settings.dark)
        self.setStyleSheet(theme.stylesheet(p))
        self.b_theme.setText("Light theme" if self.settings.dark else "Dark theme")
        tint(self)
        for b in self.nav.values():
            b.setIcon(icons.nav_icon(b.property("navIcon")))
        self.pages.tint(p.surface)
        self.pages.grid.viewport().update()

    def _retitle(self) -> None:
        changed = "*" if self.doc and self.doc.changed else ""
        self.setWindowTitle(f"{changed}{self.doc.original.name} - {APP_NAME}" if self.doc else APP_NAME)

    def show_page(self, name: str) -> None:
        self.stack.setCurrentWidget({"Pages": self.pages, "Markdown": self.markdown}[name])
        self.nav[name].setChecked(True)
        if name == "Markdown":
            self._convert()

    def say(self, text: str, bad: bool = False) -> None:
        self.status.setObjectName("fail" if bad else "muted")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setText(text)

    # -- work off the window's thread
    def run(self, fn, done) -> None:
        """fn() on the thread pool; done(result) back here, unless it failed: that is said on the status line."""
        work = Work(fn)
        Work.alive.add(work)
        self._waiting += 1

        def finish(result):
            Work.alive.discard(work)
            self._waiting -= 1
            if isinstance(result, DocError):
                self.say(str(result), bad=True)
                result = None
            elif isinstance(result, Exception):
                self.say(f"Something went wrong: {result}", bad=True)
                result = None
            done(result)
        work.signals.done.connect(finish)
        QThreadPool.globalInstance().start(work)

    def _busy_with(self, text: str, fn, done) -> None:
        """Work the owner waits for: one at a time, with the buttons off until it is over."""
        self.busy = True
        self.say(text)
        self.pages.sync()

        def finish(result):
            self.busy = False
            if result is not None:
                done(result)
            self.pages.sync()
        self.run(fn, finish)

    def wait_for_work(self, seconds: float = 60) -> None:
        end = time.monotonic() + seconds
        while self._waiting and time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.005)

    # -- opening
    def _as_pdf(self, path: Path) -> Path:
        """A private PDF copy: the file may change or move while its pages are open here."""
        check(path)
        if path.suffix.lower() not in OPENS:
            raise DocError(f"{path.name}: this window opens PDF and Word files.")
        folder = Path(tempfile.mkdtemp(dir=self._folder))
        if path.suffix.lower() in WORD:
            return word_to_pdf(path, folder)
        try:
            return Path(shutil.copyfile(path, folder / path.name))
        except OSError as error:
            raise DocError(f"{path.name} cannot be opened: {error.strerror}.") from error

    def _may_leave(self) -> bool:
        return not (self.doc and self.doc.changed) or self.runners["confirm"](
            f"The changes to {self.doc.original.name} are not saved. Leave without saving them?")

    def open_dialog(self) -> None:
        if not self.busy and (name := self.runners["pick_file"]("Open a PDF or Word file")):
            self.open_file(Path(name))

    def open_file(self, path: Path) -> None:
        if self.busy:
            return
        path = path.absolute()
        if not path.is_file():
            self.settings.forget(path)
            settings.save(self.settings)
            self._fill_recent()
            self.say(f"{path.name} was not found. It may have been moved or deleted.", bad=True)
            return
        if not self._may_leave():
            return

        def opened(doc: Document) -> None:
            self.doc = doc
            self.pages.grid.pictures.forget()
            self.settings.opened(path)
            settings.save(self.settings)
            self._fill_recent()
            self.say("")
            self.markdown.show_entry(None)
            self.pages_changed([])
            if self.stack.currentWidget() is self.markdown:
                self._convert()
        def read() -> Document:
            stamp = files.stamp(path)
            return Document(path, self._as_pdf(path), stamp)
        self._busy_with(f"Opening {path.name}…", read, opened)

    def add_dialog(self) -> None:
        if not self.doc or self.busy or not (name := self.runners["pick_file"]("Add a PDF or Word file")):
            return
        path, rows = Path(name), self.pages.grid.chosen()

        def added(pdf: Path) -> None:
            new = self.doc.add(pdf, rows[-1] + 1 if rows else None)
            self.pages_changed(new)
            self.say(f"Added {path.name}: {len(new)} page{'' if len(new) == 1 else 's'}.")

        def prepare() -> Path:
            pdf = self._as_pdf(path)
            paging.refs(pdf)                                # a locked or damaged file says so before anything changes
            return pdf
        self._busy_with(f"Adding {path.name}…", prepare, added)

    def dragEnterEvent(self, event) -> None:
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        if dropped := [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]:
            event.acceptProposedAction()
            self.open_file(Path(dropped[0]))

    # -- the document changed
    def pages_changed(self, chosen: list[int]) -> None:
        self.pages.refresh(chosen)
        self._retitle()
        self._preview(chosen)

    def _now_as_pdf(self) -> Path:
        """The pages as they are now, written to a private file."""
        folder = Path(tempfile.mkdtemp(dir=self._folder))
        return paging.write(self.doc.pages, folder / f"{self.doc.original.stem}.pdf")

    def _preview(self, chosen: list[int]) -> None:
        self._shown += 1
        turn, refs = self._shown, self.doc.pages
        folder = self._folder

        def draw() -> Path:
            return paging.write(refs, Path(tempfile.mkdtemp(dir=folder)) / "preview.pdf")

        def show(path: Path | None) -> None:
            if path is None or turn != self._shown:         # a newer one is on its way
                return
            view, old = self.pages.view, self.pages.view.document()
            at = chosen[0] if chosen else min(view.pageNavigator().currentPage(), len(refs) - 1)
            new = QPdfDocument(self.pages)
            new.load(str(path))
            view.setDocument(new)
            old.deleteLater()
            if at > 0:
                view.pageNavigator().jump(at, view.pageNavigator().currentLocation(), view.pageNavigator().currentZoom())
        self.run(draw, show)

    def _convert(self) -> None:
        """The Markdown of the pages as they are now. An unchanged document is read from its own file: a Word
        file gives better text than its PDF copy."""
        doc = self.doc
        if not doc or self._text_of == (doc.original, doc.pages):
            return
        self._text_of = wanted = (doc.original, doc.pages)
        self.markdown.show_entry(None)
        self.markdown.empty.setText("Converting…")

        def shown(entry: store.Entry | None) -> None:
            if self._text_of != wanted:
                return
            self.markdown.empty.setText("No text could be read from this document." if entry is None else "")
            if entry is None:
                self._text_of = None                        # coming back tries again
                return
            self.markdown.show_entry(entry)
            notes = list(entry.info.warnings)
            if entry.info.repeats:
                notes.append("Page headers and footers are kept once.")
            if empty := entry.info.empty:
                notes.insert(0, f"Page{'' if len(empty) == 1 else 's'} {', '.join(map(str, empty[:12]))}"
                                f"{' and more' if len(empty) > 12 else ''} without text: pictures or scans.")
            self.say(" ".join(notes))
        self.run(lambda: store.get(doc.text_file or self._now_as_pdf()), shown)

    # -- saving
    def _save_shown(self) -> None:
        self.save_markdown() if self.stack.currentWidget() is self.markdown else self.save()

    def _where(self, title: str, suggested: Path, ending: str, taken, whole: bool = True) -> Path | None:
        """The chosen place, once the owner agrees to lose what taken(place) finds there. Only the whole document
        may take the place of the open one."""
        if not (name := self.runners["save_name"](title, str(suggested))):
            return None
        dst = Path(name)
        if dst.suffix.lower() != ending:
            dst = dst.with_name(dst.name + ending)
        original = dst.resolve() == self.doc.original.resolve()
        if original and not whole:
            self.say(f"Choose another name: {dst.name} is the open document, and the pages that are not selected would "
                     "be lost.", bad=True)
            return None
        if found := taken(dst):
            names = " and ".join(p.name for p in found)
            text = (f"Replace the original {dst.name}? Pages you cut out will be gone from it for good." if original
                    else f"{names} already exist{'s' if len(found) == 1 else ''}. Replace {'it' if len(found) == 1 else 'them'}?")
            if original and self.doc.changed_on_disk:
                text = (f"{dst.name} was changed by another program after you opened it. Replace it with the pages shown "
                        "here? Those changes will be lost.")
            if not self.runners["confirm"](text):
                return None
        return dst

    def save(self, rows: list[int] | None = None) -> None:
        if not self.doc or self.busy or rows == []:
            return
        doc = self.doc
        refs = [doc.pages[r] for r in rows] if rows else list(doc.pages)
        name = f"{doc.original.stem}{'-pages' if rows else '' if doc.original.suffix.lower() in WORD else '-edited'}.pdf"
        dst = self._where("Save the selected pages" if rows else "Save as PDF", doc.original.with_name(name), ".pdf",
                          lambda p: [p] if os.path.lexists(p) else [], whole=not rows)
        if not dst:
            return

        def saved(path: Path) -> None:
            if not rows:
                doc.saved_as(path)
                self.settings.opened(path)
                settings.save(self.settings)
                self._fill_recent()
                self.pages.refresh(self.pages.grid.chosen())
                self._retitle()
            self.say(f"Saved {path.name}: {len(refs)} page{'' if len(refs) == 1 else 's'}.")
        self._busy_with(f"Saving {dst.name}…", lambda: paging.write(refs, dst, force=True), saved)

    def split(self) -> None:
        if not self.doc or self.busy:
            return
        doc = self.doc
        starts = self.runners["ask_split"](len(doc.pages), self.pages.grid.chosen())
        if not starts or not (folder := self.runners["pick_dir"](str(doc.original.parent))):
            return
        self._busy_with("Splitting…", lambda: paging.split(doc.pages, starts, Path(folder), doc.original.stem),
                        lambda made: self.say(f"Saved {len(made)} files in {folder}: {made[0].name} to {made[-1].name}."))

    def save_markdown(self) -> None:
        entry = self.markdown.entry
        if not entry or not self.doc:
            return
        if dst := self._where("Save as Markdown", self.doc.original.with_suffix(".md"), ".md",
                              lambda p: store.in_the_way(entry, p)):
            self.run(lambda: store.save_copy(entry, dst, force=True),
                     lambda path: path and self.say(f"Saved {path.name}."))

    def closeEvent(self, event) -> None:
        if not self._may_leave():
            event.ignore()
            return
        self.wait_for_work()
        shutil.rmtree(self._folder, ignore_errors=True)
        event.accept()
