"""Markdown: the document as text, following the pages as they are now."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QTextOption
from PySide6.QtWidgets import QTextEdit

from ..engine.store import Entry
from .widgets import Page, button, label

if TYPE_CHECKING:
    from .window import MainWindow


class MarkdownPage(Page):
    def __init__(self, win: "MainWindow"):
        super().__init__("Markdown", "The text of the document, with its headings and tables.")
        self.win = win
        self.entry: Entry | None = None
        self.b_copy = button("Copy", "copy")
        self.b_save = button("Save as…", "save", "primary")
        self.b_copy.clicked.connect(self.copy)
        self.b_save.clicked.connect(win.save_markdown)
        for b in (self.b_copy, self.b_save):
            self.head.addWidget(b, 0, Qt.AlignmentFlag.AlignBottom)
        self.empty = label("Open a document and its text will show up here.", "muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text = QTextEdit()                                   # unlike QPlainTextEdit, it starts Arabic at the right
        self.text.setReadOnly(True)
        self.text.setAcceptRichText(False)
        self.text.setAccessibleName("Markdown text")
        option = QTextOption()
        option.setTextDirection(Qt.LayoutDirection.LayoutDirectionAuto)       # each paragraph its own way
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.text.document().setDefaultTextOption(option)
        self.lay.addWidget(self.empty, 1)
        self.lay.addWidget(self.text, 1)
        self.show_entry(None)

    def show_entry(self, entry: Entry | None) -> None:
        self.entry = entry
        self.text.setPlainText(entry.markdown if entry else "")
        self.text.setVisible(entry is not None)
        self.empty.setVisible(entry is None)
        for b in (self.b_copy, self.b_save):
            b.setEnabled(entry is not None)
        if entry:
            self.sub.setText(f"{self.win.doc.original.name} · {len(entry.markdown.split()):,} words")

    def copy(self) -> None:
        if self.entry:
            QGuiApplication.clipboard().setText(self.text.toPlainText())
            self.win.say("Copied.")
