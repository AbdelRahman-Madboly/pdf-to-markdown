"""Cutting, splitting, joining and turning pages, checked by reading the saved files back."""
import time

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    StreamObject,
    TextStringObject,
)

from document_desk.engine import pages
from document_desk.engine.pages import PageRef
from document_desk.errors import DocError


def pdf(path, widths):
    """Each page has its own width, so a page can be told from the others."""
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width, 200)
    writer.write(str(path))
    return path


def widths(path):
    return [int(p.mediabox.width) for p in PdfReader(str(path)).pages]


@pytest.fixture
def five(tmp_path):
    return pdf(tmp_path / "five.pdf", [101, 102, 103, 104, 105])


@pytest.mark.parametrize(("text", "indexes"), [("3", [2]), ("2-4", [1, 2, 3]), ("1, 4-5", [0, 3, 4]), ("5,1", [4, 0]),
                                               ("2-3,3", [1, 2]), ("4-", [3, 4])])
def test_ranges_as_people_write_them(text, indexes):
    assert pages.parse_ranges(text, 5) == indexes


@pytest.mark.parametrize("text", ["3-999", "0", "7", "4-2", "x", "", "1-2-3", "-"])
def test_a_wrong_range_says_how_many_pages_there_are(text):
    with pytest.raises(DocError, match="5 pages"):
        pages.parse_ranges(text, 5)


def test_pages_are_kept_reordered_and_turned(five, tmp_path):
    r = pages.refs(five)
    out = pages.write([r[4], r[0], PageRef(five, 1, 90)], tmp_path / "out.pdf")
    assert widths(out) == [105, 101, 102]
    assert [p.rotation for p in PdfReader(str(out)).pages] == [0, 0, 90]


def test_a_page_already_turned_turns_further(five, tmp_path):
    once = pages.write([PageRef(five, 0, 90)], tmp_path / "once.pdf")
    twice = pages.write([PageRef(once, 0, 270)], tmp_path / "twice.pdf")
    assert PdfReader(str(twice)).pages[0].rotation == 0


def test_two_files_join(five, tmp_path):
    other = pdf(tmp_path / "other.pdf", [301, 302])
    assert widths(pages.write(pages.refs(five)[:1] + pages.refs(other), tmp_path / "out.pdf")) == [101, 301, 302]


def test_split_every_two_pages(five, tmp_path):
    made = pages.split(pages.refs(five), pages.starts_every(5, 2), tmp_path / "parts", "five")
    assert [p.name for p in made] == ["five-1.pdf", "five-2.pdf", "five-3.pdf"]
    assert [widths(p) for p in made] == [[101, 102], [103, 104], [105]]


def test_split_before_chosen_pages(five, tmp_path):
    assert [widths(p) for p in pages.split(pages.refs(five), [3], tmp_path, "part")] == [[101, 102, 103], [104, 105]]


def test_split_writes_nothing_when_one_part_exists(five, tmp_path):
    (tmp_path / "part-2.pdf").write_text("mine")
    with pytest.raises(DocError, match="part-2.pdf"):
        pages.split(pages.refs(five), [2], tmp_path, "part")
    assert not (tmp_path / "part-1.pdf").exists() and (tmp_path / "part-2.pdf").read_text() == "mine"


def test_an_existing_file_is_kept_unless_forced(five, tmp_path):
    other = pdf(tmp_path / "other.pdf", [301])
    with pytest.raises(DocError, match="other.pdf already exists"):
        pages.write(pages.refs(five), other)
    assert widths(other) == [301]
    assert widths(pages.write(pages.refs(five), other, force=True)) == [101, 102, 103, 104, 105]


def test_a_file_can_be_saved_over_itself(five):
    pages.write(pages.refs(five)[1:3], five, force=True)
    assert widths(five) == [102, 103]


def test_a_failure_halfway_leaves_the_old_file_and_no_scraps(five, monkeypatch):
    before = five.read_bytes()

    def fail(self, stream):
        stream.write(b"%PDF-half")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(PdfWriter, "write", fail)
    with pytest.raises(DocError, match="No space left"):
        pages.write(pages.refs(five)[:1], five, force=True)
    assert five.read_bytes() == before and [p.name for p in five.parent.iterdir()] == ["five.pdf"]


def test_no_pages_left_is_refused(tmp_path):
    with pytest.raises(DocError, match="no pages"):
        pages.write([], tmp_path / "out.pdf")


def rich(path):
    """Three pages with text, bookmarks, a title, links between pages, and one form field shown on pages 2 and 3."""
    writer = PdfWriter()
    for n in range(1, 4):
        page = writer.add_blank_page(100 + n, 200)
        stream = DecodedStreamObject()
        stream.set_data(f"BT (words of page {n}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_metadata({"/Title": "The contract"})
    chapter = writer.add_outline_item("One", 0)
    writer.add_outline_item("Two", 1, parent=chapter)
    writer.add_outline_item("Three", 2)
    for target in (1, 2):
        writer.add_annotation(0, Link(rect=(0, 0, 50, 50), target_page_index=target))
    field = DictionaryObject({NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("name"),
                              NameObject("/V"): TextStringObject("Mona")})
    kids, whole = ArrayObject(), writer._add_object(field)
    for n in (1, 2):
        kids.append(writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
            NameObject("/Parent"): whole, NameObject("/P"): writer.pages[n].indirect_reference,
            NameObject("/Rect"): ArrayObject([FloatObject(x) for x in (0, 0, 50, 20)])})))
        writer.pages[n][NameObject("/Annots")] = ArrayObject([kids[-1]])
    field[NameObject("/Kids")] = kids
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(DictionaryObject({NameObject("/Fields"): ArrayObject([whole])}))
    writer.write(str(path))
    return path


def inside(path):
    """Every stream in the file, whether or not a page still shows it."""
    reader = PdfReader(str(path))
    found = [reader.get_object(n) for n in range(1, reader.trailer["/Size"])]
    return b" ".join(o.get_data() for o in found if isinstance(o, StreamObject))


def bookmarks(items):
    return [bookmarks(i) if isinstance(i, list) else i.title for i in items]


def test_a_page_that_was_cut_is_nowhere_in_the_saved_file(tmp_path):
    source = pages.refs(rich(tmp_path / "rich.pdf"))
    saved = pages.write(source[:2], tmp_path / "cut.pdf")
    assert b"words of page 2" in inside(saved) and b"words of page 3" not in inside(saved)
    links = [a.get_object() for a in PdfReader(str(saved)).pages[0].get("/Annots", [])]
    assert len(links) == 1                                      # the one to page 2 still works
    assert b"words of page 1" not in inside(pages.write(source[1:], tmp_path / "rest.pdf"))


def test_bookmarks_title_and_form_stay_with_their_pages(tmp_path):
    source = pages.refs(rich(tmp_path / "rich.pdf"))
    whole = PdfReader(str(pages.write(source, tmp_path / "same.pdf")))
    assert bookmarks(whole.outline) == ["One", ["Two"], "Three"] and whole.metadata.title == "The contract"
    assert whole.get_form_text_fields() == {"name": "Mona"}
    cut = PdfReader(str(pages.write([source[1], source[0]], tmp_path / "cut.pdf")))
    assert [int(p.mediabox.width) for p in cut.pages] == [102, 101]
    assert "Three" not in str(bookmarks(cut.outline)) and "Two" in str(bookmarks(cut.outline))
    two = next(i for i in _flat(cut.outline) if i.title == "Two")
    assert cut.get_destination_page_number(two) == 0 and cut.get_form_text_fields() == {"name": "Mona"}


def _flat(items):
    return [x for i in items for x in (_flat(i) if isinstance(i, list) else [i])]


def test_the_same_page_twice_and_pages_of_two_files_in_turn(five, tmp_path):
    other = pdf(tmp_path / "other.pdf", [201, 202])
    a, b = pages.refs(five), pages.refs(other)
    saved = pages.write([a[0], b[1], a[2], b[0], a[0], PageRef(five, 0, 90)], tmp_path / "mix.pdf")
    assert widths(saved) == [101, 202, 103, 201, 101, 101]
    assert [p.rotation for p in PdfReader(str(saved)).pages] == [0, 0, 0, 0, 0, 90]


def form(path):
    """A form over two pages: a field of its own on each, and a group with one field on each. The values also stand in
    the order of calculation and in the XML copy that some programs add."""
    writer = PdfWriter()
    for n in (1, 2):
        writer.add_blank_page(100 + n, 200)
    group = writer._add_object(DictionaryObject({NameObject("/T"): TextStringObject("group"), NameObject("/Kids"): ArrayObject()}))
    top = ArrayObject([group])
    for n, value in enumerate(("OPEN", "SECRET")):
        look = DecodedStreamObject()
        look.set_data(f"({value} drawn) Tj".encode())
        for name in ("alone", "grouped"):
            field = writer._add_object(DictionaryObject({
                NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
                NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject(f"{name}{n}"),
                NameObject("/V"): TextStringObject(f"{value} {name}"), NameObject("/P"): writer.pages[n].indirect_reference,
                NameObject("/AP"): DictionaryObject({NameObject("/N"): writer._add_object(look)}),
                NameObject("/Rect"): ArrayObject([FloatObject(x) for x in (0, 0, 50, 20)])}))
            writer.pages[n].setdefault(NameObject("/Annots"), ArrayObject()).append(field)
            if name == "grouped":
                field.get_object()[NameObject("/Parent")] = group
                group.get_object()["/Kids"].append(field)
            else:
                top.append(field)
    xml = DecodedStreamObject()
    xml.set_data(b"<alone0>OPEN alone</alone0><alone1>SECRET alone</alone1>")
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(DictionaryObject({
        NameObject("/Fields"): top, NameObject("/CO"): ArrayObject([top[1], top[2], *group.get_object()["/Kids"]]),
        NameObject("/XFA"): writer._add_object(xml)}))
    writer.write(str(path))
    return path


def everything(path):
    reader = PdfReader(str(path))
    return " ".join(repr(reader.get_object(n)) for n in range(1, reader.trailer["/Size"])) + inside(path).decode("latin1")


def test_what_was_typed_on_a_page_that_was_cut_is_gone_too(tmp_path):
    source = pages.refs(form(tmp_path / "form.pdf"))
    cut = pages.write(source[:1], tmp_path / "cut.pdf")
    assert "OPEN" in everything(cut) and "SECRET" not in everything(cut)
    assert PdfReader(str(cut)).get_form_text_fields(full_qualified_name=True) == {
        "alone0": "OPEN alone", "group.grouped0": "OPEN grouped"}
    whole = everything(pages.write(source, tmp_path / "whole.pdf"))
    assert "SECRET alone" in whole and "<alone1>" in whole and "/CO" in whole


def test_forms_of_two_files_keep_only_what_their_pages_show(tmp_path):
    a, b = pages.refs(form(tmp_path / "a.pdf")), pages.refs(form(tmp_path / "b.pdf"))
    assert "SECRET" not in everything(pages.write([b[0], a[0]], tmp_path / "both.pdf"))


@pytest.mark.parametrize("has_form", [True, False])
def test_a_button_does_not_bring_along_the_fields_it_resets(tmp_path, has_form):
    writer = PdfWriter(clone_from=str(form(tmp_path / "form.pdf")))
    away = writer.pages[1]["/Annots"]
    button = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Btn"), NameObject("/T"): TextStringObject("reset"),
        NameObject("/Rect"): ArrayObject([FloatObject(x) for x in (0, 0, 9, 9)]),
        NameObject("/A"): DictionaryObject({NameObject("/S"): NameObject("/ResetForm"), NameObject("/Fields"): ArrayObject(away)})}))
    writer.pages[0]["/Annots"].append(button)
    if has_form:
        writer._root_object["/AcroForm"]["/Fields"].append(button)
    else:
        del writer._root_object["/AcroForm"]
    writer.write(str(tmp_path / "button.pdf"))
    cut = everything(pages.write(pages.refs(tmp_path / "button.pdf")[:1], tmp_path / "cut.pdf"))
    assert "OPEN" in cut and "reset" in cut and "SECRET" not in cut


@pytest.mark.parametrize(("levels", "times"), [(21, 2), (3000, 1)])
def test_a_badly_built_form_does_not_hang_or_crash(tmp_path, levels, times):
    """Each field lists the next one, twice or very deep: following every path would never end."""
    writer = PdfWriter(clone_from=str(form(tmp_path / "form.pdf")))
    chain = [writer._add_object(DictionaryObject({NameObject("/T"): TextStringObject(f"f{n}")})) for n in range(levels)]
    for here, below in zip(chain, chain[1:]):
        here.get_object()[NameObject("/Kids")] = ArrayObject([below] * times)
        below.get_object()[NameObject("/Parent")] = here
    writer.pages[0]["/Annots"][0].get_object()[NameObject("/Parent")] = chain[-1]
    chain[-1].get_object()[NameObject("/Kids")] = ArrayObject([writer.pages[0]["/Annots"][0]])
    writer._root_object["/AcroForm"]["/Fields"].append(chain[0])
    writer.write(str(tmp_path / "odd.pdf"))
    start = time.process_time()
    try:
        assert "SECRET" not in everything(pages.write(pages.refs(tmp_path / "odd.pdf")[:1], tmp_path / "cut.pdf"))
    except DocError:                                            # one plain sentence is a fair answer too
        assert not (tmp_path / "cut.pdf").exists()
    assert time.process_time() - start < 3
