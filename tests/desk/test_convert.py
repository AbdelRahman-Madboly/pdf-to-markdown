"""Documents in, Markdown out: real converters on documents whose text is known."""
import re
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import make
import pytest
from docx import Document
from docx.oxml import parse_xml
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from document_desk.engine import convert as converting
from document_desk.engine import office, pdf
from document_desk.engine.convert import SUPPORTED, convert, word_to_pdf
from document_desk.errors import DocError


@pytest.fixture(scope="session")
def converted(files, tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    return {name: convert(path, out / name) for name, path in files.items()} | {"folder": out}


@pytest.mark.parametrize("name", ["chrome-arabic.pdf", "office-arabic.pdf", "arabic.docx"])
def test_arabic_keeps_its_words_heading_and_table(converted, name):
    text = converted[name].markdown
    assert make.found(make.ARABIC, text) >= 0.97
    assert re.search(r"^#+ .*دليل تركيب", text, re.M)
    assert re.search(r"^\| ?:?-", text, re.M)


@pytest.mark.parametrize("name", ["chrome-arabic.pdf", "arabic.docx"])
def test_arabic_sentences_read_in_order(converted, name):
    assert "يجب قراءة الدليل كاملا قبل البدء، لأن ترتيب الخطوات مهم للسلامة" in converted[name].markdown


@pytest.mark.parametrize("name", ["office-english.pdf", "english.docx"])
def test_english_is_complete_and_not_cut_into_lines(converted, name):
    assert make.found(make.ENGLISH, converted[name].markdown) == 1
    assert make.ENGLISH["paragraphs"][0] in converted[name].markdown


def test_pdf_pages_are_marked_and_pages_without_text_are_named(converted):
    result = converted["gap.pdf"]
    assert re.findall(r"^<!-- page (\d+) -->$", result.markdown, re.M) == ["1", "2", "3"]
    assert (result.count, result.unit, result.empty) == (3, "pages", [2])


def test_text_that_is_the_same_on_two_pages_is_not_lost(converted):
    assert converted["gap.pdf"].markdown.count(make.ENGLISH["paragraphs"][0]) == 2


def test_a_page_header_is_kept_once_and_page_numbers_go():
    page = "<!-- page {0} -->\n\nACME report\n\nBody {1}\n\nSame line\n\nEnd {1}\n\nPage {0} of 4"
    text = pdf.headers_once("\n\n".join(page.format(n, "abcd"[n - 1]) for n in range(1, 5)), 4)
    assert text.count("ACME report") == 1 and text.count("of 4") == 1
    assert text.count("Same line") == 4 and all(f"Body {c}" in text and f"End {c}" in text for c in "abcd")


def test_a_header_with_a_number_that_is_also_a_page_number():
    text = "\n\n".join(f"<!-- page {n} -->\n\nTender no. 4\n\nBody {'abcdefg'[n]}" for n in range(1, 7))
    assert pdf.headers_once(text, 6).count("Tender no. 4") == 1


def test_totals_at_the_foot_of_each_page_all_stay():
    text = "\n\n".join(f"<!-- page {n} -->\n\nItems {n}{n}\n\nTotal {n}50" for n in range(1, 6))
    assert pdf.headers_once(text, 5) == text


def test_a_heading_or_an_amount_on_every_page_is_not_a_page_header():
    """One invoice to a page: the number in the heading happens to be the page's."""
    page = "<!-- page {0} -->\n\nACME Ltd\n\n# Invoice {0}\n\nFor {1}\n\nTotal due: 500 EGP\n\nPage {0} of 4"
    text = pdf.headers_once("\n\n".join(page.format(n, "abcd"[n - 1]) for n in range(1, 5)), 4)
    assert all(f"# Invoice {n}" in text for n in range(1, 5)) and text.count("Total due: 500 EGP") == 4
    assert text.count("ACME Ltd") == 1 and text.count("of 4") == 1


def test_a_few_arabic_words_on_an_english_page_are_repaired(tmp_path):
    lines = ["Bill to: شركة النور للتجارة", "Payment goes from Ahmed Ali أحمد علي to Mona Samir منى سمير within ten days."]
    page = make.print_with_chrome(tmp_path / "invoice.pdf", {"title": "Invoice", "paragraphs": lines, "table": [["Part", "5"]]})
    text = convert(page, tmp_path / "out").markdown
    assert all(line in text for line in lines)


def test_words_that_the_pdf_itself_has_in_pieces_are_reported(converted, files, tmp_path):
    """LibreOffice stretches a justified Arabic line by moving letters apart, and both readers see spaces there."""
    source = make.word_file(tmp_path / "justified.docx", {**make.ARABIC, "paragraphs": make.ARABIC["paragraphs"] * 3},
                            rtl=True, justified=True)
    result = convert(make.save_as(source, "pdf", tmp_path), tmp_path / "out")
    assert any("in pieces" in w for w in result.warnings)
    assert not any("in pieces" in w for w in converted["chrome-arabic.pdf"].warnings)


def test_missing_words_are_counted_even_when_letters_swap_places():
    assert pdf.lost_share("one two three العلاج", "one two three العالج") == 0
    assert pdf.lost_share("one two three four", "one two") == 0.5


def _scan_with_text(path):
    writer = PdfWriter()
    page = writer.add_blank_page(400, 400)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 14 Tf 3 Tr 40 300 Td (words read by a scanner and laid behind the picture) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.write(str(path))
    return path


def test_a_scan_with_a_text_layer_is_read(tmp_path):
    result = convert(_scan_with_text(tmp_path / "ocr.pdf"), tmp_path / "out")
    assert "words read by a scanner" in result.markdown and result.warnings == []


def test_only_the_asked_pages_are_converted(files, tmp_path):
    result = convert(files["gap.pdf"], tmp_path, pages=[2])
    assert re.findall(r"<!-- page (\d+) -->", result.markdown) == ["3"]
    assert make.found(make.ENGLISH, result.markdown) == 1 and result.count == 3


def test_a_picture_in_a_word_file_becomes_a_file(converted):
    text = converted["arabic.docx"].markdown
    link = re.search(r"!\[.*?\]\((images/.+?)\)", text)
    assert (converted["folder"] / "arabic.docx" / link[1]).read_bytes().startswith(b"\x89PNG")
    assert "base64" not in text


def test_text_the_word_converter_drops_is_reported(tmp_path):
    document = Document()
    document.add_paragraph("Shown.")
    document.add_paragraph()._p.append(parse_xml(
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:object>'
        "<w:t>inside a drawn shape that is lost</w:t></w:object></w:r>"))
    document.save(tmp_path / "shape.docx")
    result = convert(tmp_path / "shape.docx", tmp_path / "out")
    assert "drawn shape" in result.markdown or any("missing" in w for w in result.warnings)


def test_an_old_word_file_converts_like_a_new_one(files, tmp_path):
    old = make.save_as(files["arabic.docx"], "doc", tmp_path)
    assert make.found(make.ARABIC, convert(old, tmp_path / "out").markdown) >= 0.97


def test_a_word_file_prints_to_pdf(files, tmp_path):
    assert word_to_pdf(files["english.docx"], tmp_path).read_bytes().startswith(b"%PDF")


def _locked(path):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt("secret")
    writer.write(str(path))


def _scan(path):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.write(str(path))


@pytest.mark.parametrize(("name", "build", "says"), [
    ("locked.pdf", _locked, "password"),
    ("scan.pdf", _scan, "no text"),
    ("damaged.pdf", lambda p: p.write_bytes(b"%PDF-1.7\nnot really"), "damaged"),
    ("empty.pdf", lambda p: p.write_bytes(b""), "empty"),
    ("wrong.docx", lambda p: p.write_bytes(b"%PDF-1.7 a PDF by another name"), "damaged"),
    ("wrong.xlsx", lambda p: p.write_bytes(b"plain text"), "damaged"),
    ("notes.xyz", lambda p: p.write_text("hello"), ".xyz"),
    ("missing.pdf", lambda p: None, "not found"),
])
def test_a_file_that_cannot_be_read_says_why_in_one_line(tmp_path, name, build, says):
    build(tmp_path / name)
    with pytest.raises(DocError) as error:
        convert(tmp_path / name, tmp_path / "out")
    assert says in str(error.value) and "\n" not in str(error.value) and name in str(error.value)


def test_the_formats_in_the_design_are_supported():
    assert {".pdf", ".docx", ".doc", ".odt", ".rtf", ".pptx", ".ppt", ".xlsx", ".xls", ".csv", ".html",
            ".epub"} <= SUPPORTED


@pytest.mark.parametrize("sandbox", [True, False])
def test_a_word_file_cannot_make_libreoffice_call_the_internet(tmp_path, monkeypatch, sandbox):
    if not sandbox:                                      # a system without bwrap has only the profile settings
        monkeypatch.setattr(office, "_no_network", tuple)
    calls = []

    class Listener(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            self.send_error(404)
        do_HEAD = do_OPTIONS = do_PROPFIND = do_GET

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Listener)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        document = Document()
        document.add_paragraph("A letter with a picture that lives somewhere else.")
        document.add_picture(str(make.png(tmp_path / "p.png")))
        document.save(tmp_path / "in.docx")
        link = f"http://127.0.0.1:{server.server_port}/tracker.png"
        with zipfile.ZipFile(tmp_path / "in.docx") as old, zipfile.ZipFile(tmp_path / "letter.docx", "w") as new:
            for name in old.namelist():
                data = old.read(name)
                if name == "word/document.xml":
                    data = data.replace(b"r:embed=", b"r:link=")
                if name == "word/_rels/document.xml.rels":
                    data = data.replace(b'Target="media/image1.png"', f'Target="{link}" TargetMode="External"'.encode())
                new.writestr(name, data)
        assert word_to_pdf(tmp_path / "letter.docx", tmp_path / "out").stat().st_size
        assert calls == []
    finally:
        server.shutdown()


def test_onlyoffice_is_not_used_when_the_network_cannot_be_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(office, "_no_network", tuple)
    monkeypatch.setattr(office, "ONLYOFFICE", make.png(tmp_path / "stands-in"))
    (tmp_path / "old.xls").write_bytes(b"something")
    with pytest.raises(DocError, match=r"old\.xls.*bubblewrap"):
        convert(tmp_path / "old.xls", tmp_path / "out")


def _swollen(path, part="word/document.xml", kind=zipfile.ZIP_DEFLATED, start=b"<w:document>"):
    with zipfile.ZipFile(path, "w", kind) as archive:
        archive.writestr(part, start + b" " * 1_100_000)
    return path


@pytest.mark.parametrize(("name", "part"), [
    ("a.docx", "word/document.xml"), ("a.xlsx", "xl/worksheets/sheet1.xml"), ("a.pptx", "ppt/slide.xml"), ("a.epub", "a.html"),
    ("a.docx", "word/media/picture.png"), ("a.docx", "word/document"),        # the document says which part is its text
    ("a.doc", "word/document.xml"), ("a.rtf", "word/document.xml")])          # and programs look inside, not at the name
def test_a_small_file_that_unpacks_to_a_huge_one_is_refused(tmp_path, monkeypatch, name, part):
    monkeypatch.setattr(converting, "LARGEST_TEXT", 1_000_000)
    source = _swollen(tmp_path / name, part)
    assert source.stat().st_size < 5000
    with pytest.raises(DocError, match="unpacks to"):
        convert(source, tmp_path / "out")
    if source.suffix in converting.WORD:
        with pytest.raises(DocError, match="unpacks to"):
            word_to_pdf(source, tmp_path / "out")


@pytest.mark.parametrize("start", ['<?xml version="1.0"?><a>'.encode("cp037"), b"{", b"\x00\x01", b"<!--ftyp--><a>", b"\xef\xbb\xbf\n<a>"])
def test_text_is_counted_whatever_it_starts_with(tmp_path, monkeypatch, start):
    """XML can be written in encodings where its first letter is not a "<" byte."""
    monkeypatch.setattr(converting, "LARGEST_TEXT", 1_000_000)
    with pytest.raises(DocError, match="unpacks to"):
        convert(_swollen(tmp_path / "a.docx", start=start), tmp_path / "out")


def test_a_chapter_that_starts_like_a_picture_is_counted(tmp_path, monkeypatch):
    monkeypatch.setattr(converting, "LARGEST_TEXT", 1_000_000)
    with pytest.raises(DocError, match="unpacks to"):
        convert(_swollen(tmp_path / "a.epub", "chapter.png", start=b"\x89PNG\r\n"), tmp_path / "out")


@pytest.mark.parametrize("name", ["a.docx", "a.pptx", "a.epub", "a.odt"])
def test_an_archive_with_an_office_name_is_not_opened_as_an_archive(tmp_path, name):
    inner = tmp_path / "inner.zip"
    with zipfile.ZipFile(inner, "w") as archive:
        archive.writestr("page.html", "<p>hidden inside</p>")
    with zipfile.ZipFile(tmp_path / name, "w") as archive:
        archive.write(inner, "inner.zip")
        archive.writestr("notes.html", "<p>beside it</p>")
    with pytest.raises(DocError, match="damaged"):
        convert(tmp_path / name, tmp_path / "out")


def test_the_size_a_file_claims_is_not_believed(tmp_path, monkeypatch):
    monkeypatch.setattr(converting, "LARGEST_TEXT", 1_000_000)
    source = _swollen(tmp_path / "liar.docx")
    data = source.read_bytes()
    size = (1_100_000 + len(b"<w:document>")).to_bytes(4, "little")
    assert data.count(size) == 2
    source.write_bytes(data.replace(size, (100).to_bytes(4, "little")))
    assert zipfile.ZipFile(source).infolist()[0].file_size == 100
    with pytest.raises(DocError, match="unpacks to"):
        convert(source, tmp_path / "out")


def test_a_large_workbook_is_refused_with_a_way_out(tmp_path, monkeypatch):
    monkeypatch.setattr(converting, "LARGEST_TEXT", 1_000_000)
    with pytest.raises(DocError, match="Save the sheet you need as CSV"):
        convert(_swollen(tmp_path / "a.xlsx", "xl/worksheets/sheet1.xml"), tmp_path / "out")


def test_an_unusual_way_of_packing_is_refused(tmp_path):
    with pytest.raises(DocError, match="damaged"):
        convert(_swollen(tmp_path / "odd.docx", kind=zipfile.ZIP_LZMA), tmp_path / "out")


def test_large_pictures_do_not_count_as_text(tmp_path, monkeypatch, files):
    monkeypatch.setattr(converting, "LARGEST_TEXT", 1_000_000)
    source = tmp_path / "pictures.docx"
    source.write_bytes(files["arabic.docx"].read_bytes())
    with zipfile.ZipFile(source, "a") as archive:
        archive.writestr("word/media/large.png", b"\x89PNG\r\n" + b"\x01" * 3_000_000)
    assert "دليل تركيب" in convert(source, tmp_path / "out").markdown


def test_a_pdf_that_never_finishes_is_given_up(files, tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "LONGEST", 0.05)
    with pytest.raises(DocError, match="took too long"):
        convert(files["office-english.pdf"], tmp_path / "out")


def test_a_missing_program_is_named_with_the_command_that_installs_it(files, tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(DocError, match="sudo apt install poppler-utils"):
        convert(files["office-english.pdf"], tmp_path / "out")
