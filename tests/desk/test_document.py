"""The open document: a list of pages with undo."""
import pytest
from test_pages import pdf

from document_desk.engine.document import Document


@pytest.fixture
def doc(tmp_path):
    path = pdf(tmp_path / "five.pdf", [101, 102, 103, 104, 105])
    return Document(path, path)


def order(doc):
    return [p.index + 1 for p in doc.pages]


def test_cut_and_undo(doc):
    assert not doc.changed
    doc.remove([1, 2])
    assert order(doc) == [1, 4, 5] and doc.changed and doc.can_undo
    doc.undo()
    assert order(doc) == [1, 2, 3, 4, 5] and not doc.changed and not doc.can_undo


@pytest.mark.parametrize(("rows", "to", "result", "now_at"), [
    ([0], 3, [2, 3, 1, 4, 5], [2]), ([3, 4], 0, [4, 5, 1, 2, 3], [0, 1]), ([0, 2], 5, [2, 4, 5, 1, 3], [3, 4]),
    ([1, 3], 2, [1, 2, 4, 3, 5], [1, 2])])
def test_pages_move_together_to_where_they_are_dropped(doc, rows, to, result, now_at):
    assert doc.move(rows, to) == now_at and order(doc) == result


def test_a_move_that_changes_nothing_is_not_a_change(doc):
    doc.move([1], 1)
    doc.move([1], 2)
    assert not doc.changed and not doc.can_undo


def test_turning_goes_round(doc):
    for _ in range(3):
        doc.turn([0], 90)
    assert doc.pages[0].turn == 270 and doc.pages[1].turn == 0
    doc.turn([0], 90)
    assert not doc.changed and doc.can_undo


def test_another_file_is_added_after_a_page_or_at_the_end(doc, tmp_path):
    other = pdf(tmp_path / "other.pdf", [201, 202])
    assert doc.add(other, 1) == [1, 2]
    assert [p.source.name for p in doc.pages] == ["five.pdf", "other.pdf", "other.pdf"] + ["five.pdf"] * 4
    assert doc.add(other) == [7, 8]


def test_all_pages_cannot_be_cut(doc):
    assert not doc.remove(range(5)) and order(doc) == [1, 2, 3, 4, 5]


def test_after_saving_there_is_nothing_to_lose_but_undo_still_works(doc, tmp_path):
    doc.remove([0])
    doc.saved_as(tmp_path / "new.pdf")
    assert not doc.changed and doc.original.name == "new.pdf"
    doc.undo()
    assert doc.changed and len(doc.pages) == 5
