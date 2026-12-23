"""The repair of Arabic that a PDF engine returns in the order it is drawn."""
import arabic_reshaper
import pytest
from bidi.algorithm import get_display
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from document_desk.engine import arabic


def drawn(text):
    """What the PDF engine returns for a line: joined letter shapes, left to right as they are drawn."""
    return get_display(arabic_reshaper.reshape(text), base_dir="R")


@pytest.mark.parametrize("text", [
    "الدليل الشامل لمشروع عداد الليزر",
    "العلاج والصلاحيات والإطلاق",
    "قائمة المكونات (0 – 99) من CD4026",
    "السعر 12,500 جنيه بتاريخ 23/12/2026",
])
def test_a_drawn_line_reads_as_it_was_written(text):
    assert drawn(text) != text
    assert arabic.fix_line(drawn(text)) == text


@pytest.mark.parametrize("latin", ["16-pin", "1000 Mbps", "3.5-inch"])
def test_a_number_before_an_english_word_keeps_its_place(latin):
    # drawn this way round only when the writer kept the pair left to right
    line = f"{drawn('للتوصيل')} ({latin}) {drawn('رجل')}"
    assert arabic.fix_line(line) == f"رجل ({latin}) للتوصيل"


@pytest.mark.parametrize("mark", ["# ", "### ", "- ", "> "])
def test_markdown_marks_stay_in_front(mark):
    assert arabic.fix_line(mark + drawn("قائمة المكونات")) == mark + "قائمة المكونات"


def test_table_cells_are_repaired_one_by_one():
    row = f"|{drawn('العدد الإجمالي')}|3 {drawn('قطع')}<br>{drawn('احتياطي')}|CD4033|"
    assert arabic.fix_line(row) == "|العدد الإجمالي|قطع 3 احتياطي|CD4033|"


@pytest.mark.parametrize("line", ["|---|:-:|", "Plain English (0 – 99).", "", "<!-- page 3 -->"])
def test_lines_without_arabic_are_untouched(line):
    assert arabic.fix_line(line) == line


def test_farsi_letter_shapes_become_arabic_unless_the_text_is_farsi():
    assert arabic.tidy("ﻲﻓ ﻞﯿﻟﺪﻟا") == "الدليل في"
    assert "ی" in arabic.tidy(drawn("گزارش نهایی پروژه"))


def test_a_date_stays_the_way_round_it_is_printed():
    assert arabic.fix_line("23-12-2026 " + drawn("بتاريخ")) == "بتاريخ 23-12-2026"


def test_a_vowel_mark_with_no_letter_before_it_is_dropped():
    assert arabic.fix_line("دادﻋّ") == "عداد"


def test_lines_of_a_paragraph_join_in_reading_order_and_the_rest_stays():
    text = "\n".join(["# " + drawn("العنوان"), "", drawn("السطر الأول من الفقرة"), drawn("والسطر الثاني"), "",
                      "- " + drawn("بند أول"), "- " + drawn("بند ثان"), "", "|" + drawn("خلية") + "|B|", "|---|---|"])
    assert arabic.tidy(text) == "\n".join(["# العنوان", "", "السطر الأول من الفقرة والسطر الثاني", "", "- بند أول",
                                           "- بند ثان", "", "|B|خلية|", "|---|---|"])


def _pdf_with_labels(path, cmap):
    writer = PdfWriter()
    page = writer.add_blank_page(200, 200)
    stream = DecodedStreamObject()
    stream.set_data(cmap)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/ToUnicode"): writer._add_object(stream)})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    writer.write(path)


def test_two_letter_arabic_labels_are_turned_round_and_nothing_else(tmp_path):
    src, dst = tmp_path / "a.pdf", tmp_path / "b.pdf"
    _pdf_with_labels(src, b"2 beginbfchar\n<0012> <06440627>\n<0013> <00660069>\n<0014> <0628>\nendbfchar")
    assert arabic.relabel(src, dst) == 1
    font = PdfReader(dst).pages[0]["/Resources"]["/Font"]["/F1"]
    data = font["/ToUnicode"].get_data()
    assert b"<0012> <06270644>" in data
    assert b"<0013> <00660069>" in data and b"<0014> <0628>" in data


def test_lines_inside_a_cell_read_top_to_bottom():
    # the engine writes a line break in a cell as <br>, sometimes escaped, and an empty line as two
    cell = "&lt;br&gt;".join([drawn("السطر الأول"), drawn("والثاني")]) + "<br><br>" + drawn("فقرة")
    assert arabic.tidy(f"|{cell}|A|") == "|A|السطر الأول والثاني<br>فقرة|"


def test_an_english_cell_beside_arabic_loses_its_line_breaks_too():
    assert arabic.tidy("|the doctor&lt;br&gt;commission|" + drawn("خلية") + "|") == "|the doctor commission|خلية|"


def test_joined_latin_letters_become_plain_ones():
    assert arabic.tidy("The oﬃcial ﬁrst ﬂow") == "The official first flow"


@pytest.mark.parametrize("text", ["تستهلك 5 وات (0.5 أمبير تقريبا) في الوضع", "الشكل [2] ثم (3) فقط"])
def test_brackets_labelled_backwards_are_turned_round(text):
    # LibreOffice labels a bracket by what was typed, not by what is drawn
    assert arabic.fix_line(drawn(text).translate(str.maketrans("()[]", ")(]["))) == text


def test_a_bracket_open_across_lines_is_left_alone():
    assert arabic.fix_line(drawn("السطر الأول) والسطر (الثاني من الفقرة")) == "السطر الأول) والسطر (الثاني من الفقرة"
    assert arabic.fix_line(drawn("نهاية الجملة).")) == "نهاية الجملة)."


@pytest.mark.parametrize(("came_out", "right"), [
    ("الساعة 12:00 ا ظهر", "الساعة 12:00 ظهرا"), ("لا يتضمن ا أسعار", "لا يتضمن أسعارا"), ("موضعه ا", "موضعها"),
    ("الأولي ا مرور بتركيب", "الأولي مرورا بتركيب"), ("البند ا الأول", "البند ا الأول"), ("ا - مقدمة", "ا - مقدمة")])
def test_the_alef_of_a_tanween_goes_back_to_its_word(came_out, right):
    """The engine reads that alef as a word of its own, on the wrong side. No word has both it and "the"."""
    assert arabic.fix_line(drawn(came_out), known=arabic.word_keys(right)) == right


def test_the_second_reader_may_have_that_word_in_two_pieces():
    """pdftotext gives the drawn letter pair "را" as "ار", with a space before it."""
    known = arabic.word_keys("الساعة 12:00 ظه ار\nبحثية وأدوا ار إرشادية")
    assert arabic.fix_line(drawn("الساعة 12:00 ا ظهر"), known=known) == "الساعة 12:00 ظهرا"
    assert arabic.fix_line(drawn("بحثية ا وأدوار إرشادية"), known=known) == "بحثية وأدوارا إرشادية"


def test_an_alef_that_stands_alone_on_the_page_stays_alone():
    """Only the second reader of the page can tell which word a loose alef belongs to, or that it has none."""
    for text in ("الملحق ا", "فصيلة الدم ا موجب"):
        assert arabic.fix_line(drawn(text), known=arabic.word_keys(text)) == text
    assert arabic.fix_line(drawn("خلال 15 يوم ا من الاستلام"), known=arabic.word_keys("يوما من")) == "خلال 15 يوما من الاستلام"


@pytest.mark.parametrize("number", ["3-1", "8-2-1", "2026-12-23", "0100-555-0199"])
def test_numbers_with_hyphens_stay_as_the_page_shows_them(number):
    """Reversing them would turn section 8-2-1 into 1-2-8."""
    assert arabic.fix_line(f"### {drawn('نطاق التوريد')} {number}") == f"### {number} نطاق التوريد"
    assert arabic.fix_line(f"{drawn('أيام عمل')} {number} {drawn('خلال')}") == f"خلال {number} أيام عمل"
    assert arabic.fix_line(f"{number} {drawn('بتاريخ')}") == f"بتاريخ {number}"


@pytest.mark.parametrize(("came_out", "right"), [
    ("إدارة المخزن )الأصناف والموردون", "إدارة المخزن (الأصناف والموردون"),        # the pair spans two lines
    ("والجرد السنوي(، والجمع", "والجرد السنوي)، والجمع"),
    ("نظام إدارة المخزن( WMS) ونظام", "نظام إدارة المخزن (WMS) ونظام"), ("(الأمل )بهذا الاسم", "(الأمل) بهذا الاسم"),
    ("تطبيقا المحمول )Android و iOS( معا", "تطبيقا المحمول (Android و iOS) معا"),
    ("الطلب رقم ( 4) لعام", "الطلب رقم (4) لعام"), ("الجمعية (الأمل ) التعاونية", "الجمعية (الأمل) التعاونية"),
    ("الباقات الثلاث .", "الباقات الثلاث."), ("1) البند الأول", "1) البند الأول"), ("الدالة f(x) هنا", "الدالة f(x) هنا")])
def test_brackets_and_full_stops_sit_as_on_the_page(came_out, right):
    assert arabic.straighten(came_out) == right


def test_a_year_range_stays_as_printed():
    assert arabic.fix_line(f"{drawn('العام الدراسي')} 2027–2028") == "2027–2028 العام الدراسي"
    assert arabic.fix_line(f"2027–2028 {drawn('العام الدراسي')}") == "العام الدراسي 2027–2028"


def test_items_of_a_list_stay_apart():
    """The engine gives an Arabic list as one paragraph: only a line that ends its sentence can end an item."""
    lines = ["تصل عينة من كل نوع يطلبه", "العميل قبل الشراء.", "يشمل السعر النقل ورفع", "المخلفات."]
    assert arabic.tidy("\n".join(map(drawn, lines))) == (
        "تصل عينة من كل نوع يطلبه العميل قبل الشراء.\nيشمل السعر النقل ورفع المخلفات.")
    numbered = "\n".join(f"{drawn(text)} . {n}" for n, text in ((1, "توريد المنصة"), (2, "نقل البيانات")))
    assert arabic.tidy(numbered) == "1. توريد المنصة\n2. نقل البيانات"


def test_an_arabic_table_starts_with_its_right_column():
    rows = [["الإجمالي", "المخزن"], ["30", "الاستخدام العام"]]
    table = "\n".join(["|" + "|".join(map(drawn, rows[0])) + "|", "|---|---|", "|30|" + drawn("الاستخدام العام") + "|"])
    assert arabic.tidy(table) == "|المخزن|الإجمالي|\n|---|---|\n|الاستخدام العام|30|"
    mixed = f"|Part number|Supplier name|{drawn('السعر')}|\n|---|---|---|\n|CD4033|RAM Electronics|12|"
    assert arabic.tidy(mixed).startswith("|Part number|Supplier name|السعر|")


def from_left(text):
    """The same for a line of an English page: Arabic names in it are drawn right to left, the line is not."""
    if "|" in text:
        return "|".join(map(from_left, text.split("|")))
    return get_display(arabic_reshaper.reshape(text), base_dir="L")


@pytest.mark.parametrize("text", [
    "Payment goes from Ahmed Ali أحمد علي to Mona Samir منى سمير within ten days.",
    "Bill to: شركة النور للتجارة", "The buyer (المشتري) signs first, the seller (البائع) second",
    "|Connects sensor (الحساس) to screen (الشاشة)|5 V|"])
def test_an_english_line_with_arabic_names_keeps_its_order(text):
    for page in ("An English page about payments and parts.", drawn("صفحة عربية عن الدفعات والأجزاء والموردين")):
        assert arabic.tidy(f"{page}\n\n{from_left(text)}").endswith(text)


@pytest.mark.parametrize("text", ["منصة Learning Management System", "تراخيص Microsoft 365 و Microsoft Office",
                                  "يعمل على Windows 11 Pro.", "نظام Internet of Things للمصنع"])
def test_an_arabic_line_with_english_names_keeps_its_order(text):
    page = "صفحة عربية عن الدفعات والأجزاء والموردين"
    assert arabic.tidy(f"{drawn(page)}\n\n{drawn(text)}") == f"{page}\n\n{text}"


def test_an_english_paragraph_has_one_direction_for_all_its_lines():
    lines = ["The first instalment is paid by the company of Ahmed", "Ali أحمد علي", "to the office in Cairo."]
    assert arabic.tidy("\n".join(map(from_left, lines))) == " ".join(lines)


def test_one_foreign_letter_does_not_make_an_arabic_page_persian():
    text = "يقع الجراچ في الدور الأرضي بجوار المبنى الإداري"
    assert arabic.tidy(drawn(text).translate({0xFEF1: 0xFBFC, 0xFEF2: 0xFBFD, 0xFEF3: 0xFBFE, 0xFEF4: 0xFBFF})) == text


def test_words_in_pieces_are_counted():
    whole = "يشرح هذا الدليل خطوات تركيب وحدة القياس في المختبر من البداية و لا يحتاج إلى خبرة"
    assert arabic.in_pieces(whole) == 0
    assert arabic.in_pieces("يشر ح هذ ا الدلي ل خطو ات ترك يب وحد ة القيا س") > 0.3


def test_one_abbreviation_in_a_short_text_is_not_a_word_in_pieces():
    assert arabic.in_pieces("م. محمد زكريا، القاهرة") == 0


def test_lines_of_a_contents_list_stay_apart():
    lines = ["1 - خطاب التقديم", "2 - الملخص الفني", "14 - الدعم والضمان"]
    assert arabic.tidy("\n".join(map(drawn, lines))) == "\n".join(lines)
