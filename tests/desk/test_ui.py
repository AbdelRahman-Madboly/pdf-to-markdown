"""The window, used the way its owner does, with the file and question boxes answered by the test."""
import time

import pytest

pytest.importorskip("PySide6")
from pypdf import PdfReader
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_pages import pdf, widths

from document_desk import settings
from document_desk.ui.window import MainWindow


def wait(cond, seconds=20):
    app, end = QApplication.instance(), time.time() + seconds
    while not cond() and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert cond(), "waited too long"


class Answers:
    """What the owner would answer, and what was asked."""

    def __init__(self):
        self.asked, self.yes, self.name, self.folder, self.file, self.starts = [], True, "", "", "", None

    def runners(self):
        return {"confirm": lambda text: (self.asked.append(text), self.yes)[1],
                "save_name": lambda title, start: self.name or start, "pick_dir": lambda start: self.folder,
                "pick_file": lambda title: self.file, "ask_split": lambda count, chosen: self.starts}


@pytest.fixture
def answers():
    return Answers()


@pytest.fixture
def window(answers):
    QApplication.instance() or QApplication([])
    made = []

    def make(path=None):
        w = MainWindow(settings.load(), answers.runners())
        made.append(w)
        w.resize(1280, 800)
        w.show()
        if path:
            w.open_file(path)
            wait(lambda: w.doc is not None and not w.busy)
        return w
    yield make
    for w in made:
        w.wait_for_work()
        w.doc = None
        w.close()


@pytest.fixture
def five(tmp_path):
    return pdf(tmp_path / "five pages.pdf", [101, 102, 103, 104, 105])


def order(w):
    return [p.index + 1 for p in w.doc.pages]


def test_an_empty_window_says_how_to_start(window):
    w = window()
    assert "drop" in w.pages.empty_text.text() and w.pages.empty.isVisible()
    w.show_page("Markdown")
    assert w.markdown.empty.isVisible() and not w.markdown.b_copy.isEnabled()


def test_a_pdf_opens_with_all_its_pages(window, five):
    w = window(five)
    assert w.pages.grid.count() == 5 and w.pages.title.text() == "five pages.pdf"
    assert "5 pages" in w.pages.sub.text() and not w.pages.empty.isVisible()
    wait(lambda: w.pages.view.document().pageCount() == 5)


def test_a_word_file_opens_and_says_it_saves_as_pdf(window, files):
    w = window(files["english.docx"])
    assert w.pages.grid.count() >= 1 and "PDF" in w.pages.sub.text()


def test_cut_and_undo(window, five):
    w = window(five)
    assert not w.pages.b_cut.isEnabled()
    w.pages.grid.select([1, 2])
    assert "2 pages selected" in w.status.text() and "2-3" in w.status.text()
    w.pages.b_cut.click()
    assert order(w) == [1, 4, 5] and w.pages.grid.count() == 3
    wait(lambda: w.pages.view.document().pageCount() == 3)
    w.pages.b_undo.click()
    assert order(w) == [1, 2, 3, 4, 5] and not w.pages.b_undo.isEnabled()


def test_the_keyboard_does_it_too(window, five):
    w = window(five)
    w.activateWindow()
    w.pages.grid.setFocus()
    w.pages.grid.select([0])
    QTest.keyClick(w.pages.grid, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    assert order(w) == [2, 1, 3, 4, 5] and w.pages.grid.chosen() == [1]
    QTest.keyClick(w.pages.grid, Qt.Key.Key_Delete)
    assert order(w) == [2, 3, 4, 5]
    QTest.keySequence(w, QKeySequence.StandardKey.Undo)
    assert order(w) == [2, 1, 3, 4, 5]


def test_dragging_pages_reorders_them(window, five):
    w = window(five)
    w.pages.grid.select([3, 4])
    w.pages.grid.moved.emit([3, 4], 0)
    assert order(w) == [4, 5, 1, 2, 3] and w.pages.grid.chosen() == [0, 1]


def test_the_place_a_page_is_dropped(window, five):
    w = window(five)
    first, last = (w.pages.grid.visualItemRect(w.pages.grid.item(i)) for i in (0, 4))
    assert w.pages.grid.gap_at(first.center() - QPointF(first.width() / 3, 0).toPoint()) == 0
    assert w.pages.grid.gap_at(first.center() + QPointF(first.width() / 3, 0).toPoint()) == 1
    assert w.pages.grid.gap_at(last.bottomRight() + QPointF(20, 200).toPoint()) == 5


def test_all_pages_cannot_be_cut(window, five):
    w = window(five)
    w.pages.grid.select(range(5))
    w.pages.b_cut.click()
    assert w.pages.grid.count() == 5 and "at least one page" in w.status.text()


def test_turn_and_save_as_a_new_file(window, five, answers, tmp_path):
    w = window(five)
    w.pages.grid.select([0])
    w.pages.b_right.click()
    w.pages.grid.select([4])
    w.pages.b_cut.click()
    assert w.windowTitle().startswith("*")
    w.pages.b_save.click()
    saved = tmp_path / "five pages-edited.pdf"
    wait(lambda: saved.exists() and not w.busy)
    assert widths(saved) == [101, 102, 103, 104] and PdfReader(str(saved)).pages[0].rotation == 90
    assert widths(five) == [101, 102, 103, 104, 105] and answers.asked == []
    assert not w.doc.changed and w.pages.title.text() == saved.name and "Saved" in w.status.text()


def test_saving_over_the_original_asks_and_no_means_no(window, five, answers):
    w = window(five)
    w.pages.grid.select([0])
    w.pages.b_cut.click()
    answers.name, answers.yes = str(five), False
    w.pages.b_save.click()
    w.wait_for_work()
    assert len(answers.asked) == 1 and "original" in answers.asked[0] and len(widths(five)) == 5 and w.doc.changed
    answers.yes = True
    w.pages.b_save.click()
    wait(lambda: not w.busy)
    assert widths(five) == [102, 103, 104, 105]


def test_a_name_without_an_ending_becomes_a_pdf(window, five, answers, tmp_path):
    w = window(five)
    w.pages.grid.select([1, 3])
    answers.name = str(tmp_path / "chosen")
    w.pages.b_some.click()
    wait(lambda: (tmp_path / "chosen.pdf").exists() and not w.busy)
    assert widths(tmp_path / "chosen.pdf") == [102, 104] and order(w) == [1, 2, 3, 4, 5]


def test_split(window, five, answers, tmp_path):
    w = window(five)
    answers.starts, answers.folder = [2, 4], str(tmp_path / "parts")
    w.pages.b_split.click()
    wait(lambda: "Saved 3 files" in w.status.text())
    assert [widths(tmp_path / "parts" / f"five pages-{n}.pdf") for n in (1, 2, 3)] == [[101, 102], [103, 104], [105]]
    w.pages.b_split.click()
    wait(lambda: "already exists" in w.status.text())


def test_adding_a_file_after_the_selected_page(window, five, answers, tmp_path):
    w = window(five)
    answers.file = str(pdf(tmp_path / "other.pdf", [201, 202]))
    w.pages.grid.select([0])
    w.pages.b_add.click()
    wait(lambda: w.pages.grid.count() == 7 and not w.busy)
    assert [p.source.stem == "other" or p.index for p in w.doc.pages][:4] == [0, True, True, 1]
    assert w.pages.grid.chosen() == [1, 2]


def test_a_locked_file_leaves_the_open_one_alone(window, five, tmp_path):
    from test_convert import _locked
    w = window(five)
    _locked(tmp_path / "locked.pdf")
    w.open_file(tmp_path / "locked.pdf")
    wait(lambda: "password" in w.status.text())
    assert w.doc.original == five and w.pages.b_open.isEnabled()


def test_closing_or_opening_with_changes_asks(window, five, answers, tmp_path):
    w = window(five)
    w.pages.grid.select([0])
    w.pages.b_cut.click()
    answers.yes = False
    assert not w.close() and w.isVisible()
    w.open_file(pdf(tmp_path / "other.pdf", [201]))
    assert len(answers.asked) == 2 and w.doc.original == five
    answers.yes = True
    assert w.close()


def test_a_file_dropped_on_the_window_opens(window, five):
    w = window()
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(five))])
    w.dropEvent(QDropEvent(QPointF(50, 50), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier))
    wait(lambda: w.doc is not None and w.doc.original == five)


def test_markdown_follows_the_pages(window, files, tmp_path, answers):
    w = window(files["gap.pdf"])
    w.show_page("Markdown")
    wait(lambda: "page 3" in w.markdown.text.toPlainText())
    assert "Page 2" in w.status.text() and "words" in w.markdown.sub.text()
    w.show_page("Pages")
    w.pages.grid.select([1, 2])
    w.pages.b_cut.click()
    w.show_page("Markdown")
    wait(lambda: "page 1" in w.markdown.text.toPlainText() and "page 3" not in w.markdown.text.toPlainText())
    w.markdown.b_copy.click()
    assert QApplication.clipboard().text() == w.markdown.text.toPlainText()
    answers.name = str(tmp_path / "notes")
    w.markdown.b_save.click()
    wait(lambda: (tmp_path / "notes.md").exists())


def test_a_word_file_gives_its_own_text_not_that_of_its_pdf(window, files):
    w = window(files["arabic.docx"])
    w.show_page("Markdown")
    wait(lambda: "دليل تركيب" in w.markdown.text.toPlainText())
    assert "<!-- page" not in w.markdown.text.toPlainText()


def test_recent_files_are_there_after_a_restart_and_lost_ones_go(window, five, tmp_path):
    other = pdf(tmp_path / "other.pdf", [201])
    window(five)
    window(other)
    w = window()
    assert [b.toolTip().endswith(n) for b, n in zip(w.recent, ("other.pdf</qt>", "five pages.pdf</qt>"), strict=True)]
    other.unlink()
    w.recent[0].click()
    assert "not found" in w.status.text() and len(w.recent) == 1 and settings.load().recent == [str(five)]


def test_the_theme_is_remembered(window):
    w = window()
    assert settings.load().dark
    w.b_theme.click()
    assert not settings.load().dark and "Dark" in w.b_theme.text()


def test_saving_markdown_asks_about_the_pictures_folder_too(window, files, answers, tmp_path):
    w = window(files["arabic.docx"])
    w.show_page("Markdown")
    wait(lambda: w.markdown.entry is not None)
    (tmp_path / "notes-images").mkdir()
    answers.name, answers.yes = str(tmp_path / "notes.md"), False
    w.markdown.b_save.click()
    w.wait_for_work()
    assert "notes-images" in answers.asked[0] and not (tmp_path / "notes.md").exists()


def test_a_file_name_cannot_dress_up_a_question(window):
    from document_desk.ui.window import question
    box = question(window(), "Replace <b>nothing</b>?")
    assert box.textFormat() == Qt.TextFormat.PlainText and box.text() == "Replace <b>nothing</b>?"


def test_the_window_keeps_its_shape(window, tmp_path):
    w = window(pdf(tmp_path / "latin.pdf", [101]))
    before = w.pages.grid.mapTo(w, QPointF(0, 0).toPoint()).y()
    w.open_file(pdf(tmp_path / "العرض الفني.pdf", [101]))
    wait(lambda: "العرض" in w.pages.title.text() and not w.busy)
    QApplication.processEvents()
    assert w.pages.grid.mapTo(w, QPointF(0, 0).toPoint()).y() == before
    assert w.status.mapTo(w, QPointF(0, 0).toPoint()).x() == w.pages.title.mapTo(w, QPointF(0, 0).toPoint()).x()


def test_arabic_starts_at_the_right_and_english_at_the_left(window, files):
    w = window(files["arabic.docx"])
    w.show_page("Markdown")
    wait(lambda: w.markdown.entry is not None)
    w.markdown.text.setPlainText("دليل\nguide")
    QApplication.processEvents()
    blocks = w.markdown.text.document()
    first, second = (blocks.findBlockByNumber(n).layout().lineAt(0).naturalTextRect() for n in (0, 1))
    assert first.left() > w.markdown.text.viewport().width() / 2 and second.left() < 50


def test_copies_left_by_a_window_that_was_killed_are_removed(window, monkeypatch, tmp_path):
    import os
    import subprocess
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    gone = subprocess.Popen(["true"])
    gone.wait()
    left, used, other = (tmp_path / n for n in (f"document-desk-{gone.pid}-abc", f"document-desk-{os.getppid()}-abc",
                                                "document-desk-notes"))
    for folder in (left, used, other):
        folder.mkdir()
    w = window()
    assert not left.exists() and used.exists() and other.exists()
    assert w._folder.parent == tmp_path and w._folder.name.startswith(f"document-desk-{os.getpid()}-")


def test_selected_pages_cannot_replace_the_open_document(window, five, answers):
    """The window would still show five pages while the file has one."""
    w = window(five)
    w.pages.grid.select([1])
    answers.name = str(five)
    w.pages.b_some.click()
    w.wait_for_work()
    assert len(widths(five)) == 5 and "another name" in w.status.text() and w.status.objectName() == "fail"


def test_a_document_that_changed_on_disk_is_not_replaced_unasked(window, five, answers):
    w = window(five)
    w.pages.grid.select([0])
    w.pages.b_cut.click()
    pdf(five, [301, 302])
    answers.name, answers.yes = str(five), False
    w.pages.b_save.click()
    w.wait_for_work()
    assert "changed by another program" in answers.asked[0] and widths(five) == [301, 302]
    answers.yes = True
    w.pages.b_save.click()
    wait(lambda: not w.busy)
    w.pages.grid.select([0])
    w.pages.b_cut.click()
    w.pages.b_save.click()                                      # its own save is not another program's
    wait(lambda: not w.busy)
    assert "another program" not in answers.asked[-1] and widths(five) == [103, 104, 105]


def test_a_word_file_saved_as_pdf_still_gives_its_own_text(window, files, answers, tmp_path):
    w = window(files["arabic.docx"])
    answers.name = str(tmp_path / "printed.pdf")
    w.pages.b_save.click()
    wait(lambda: (tmp_path / "printed.pdf").exists() and not w.busy)
    w.show_page("Markdown")
    wait(lambda: "دليل تركيب" in w.markdown.text.toPlainText())
    assert "<!-- page" not in w.markdown.text.toPlainText()
