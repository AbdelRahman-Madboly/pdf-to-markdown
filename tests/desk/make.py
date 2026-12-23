"""Documents for the tests, made here so that the right answer is known. Nothing real in them."""
import html
import re
import shutil
import struct
import subprocess
import unicodedata
import zlib
from pathlib import Path

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
SOFFICE = shutil.which("soffice")

ARABIC = {
    "title": "دليل تركيب وحدة القياس",
    "paragraphs": [
        "يشرح هذا الدليل خطوات تركيب وحدة القياس داخل المختبر، بداية من فحص المكونات ثم توصيل الطاقة، "
        "وصولا إلى الاختبار النهائي. يجب قراءة الدليل كاملا قبل البدء، لأن ترتيب الخطوات مهم للسلامة.",
        "العلاج الأول لأي خلل هو فصل الطاقة والانتظار 30 ثانية. لا تستخدم الأدوات المعدنية أثناء التشغيل، "
        "ولا تفتح الغلاف إلا بعد الإطلاق الكامل للضغط. الأسعار والصلاحيات مذكورة في الجدول التالي.",
        "تعمل الوحدة مع متحكم ESP32 وشاشة من نوع OLED، وتستهلك 5 وات (0.5 أمبير تقريبا) في الوضع العادي.",
    ],
    "table": [["المكون", "العدد الإجمالي", "ملاحظات الشراء"],
              ["لوحة التحكم الرئيسية", "3", "الأفضل من مورد محلي لتقليل الأيام اللازمة للاستلام"],
              ["حساس الحرارة", "12", "إصدار الألومنيوم فقط"]],
}
ENGLISH = {
    "title": "Installing the measuring unit",
    "paragraphs": [
        "This guide explains how to install the measuring unit in the laboratory, starting with the inspection "
        "of the parts and ending with the final test. Read the whole guide first, because the order matters.",
        "If anything fails, disconnect the power and wait for thirty seconds before trying the last step again.",
    ],
    "table": [["Part", "Count", "Notes"], ["Main board", "3", "Buy locally"], ["Heat sensor", "12", "Aluminium only"]],
}


def text_of(content) -> str:
    return "\n".join([content["title"], *content["paragraphs"], *(" ".join(row) for row in content["table"])])


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", re.sub("[\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", text))
    return re.findall(r"[^\W_]+", re.sub(r"<!--.*?-->|!\[.*?\]\(.*?\)|<br>", " ", text))


def found(content, markdown: str) -> float:
    """The share of the source's words that the Markdown has."""
    left = words(markdown)
    hits = 0
    source = words(text_of(content))
    for word in source:
        if word in left:
            left.remove(word)
            hits += 1
    return hits / len(source)


def word_file(path: Path, content, rtl: bool = False, picture: bool = False, justified: bool = False) -> Path:
    document = docx.Document()

    def direct(paragraph):
        if rtl:
            paragraph._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
            for run in paragraph.runs:
                run._r.get_or_add_rPr().append(OxmlElement("w:rtl"))
    direct(document.add_heading(content["title"], 1))
    for text in content["paragraphs"]:
        paragraph = document.add_paragraph(text)
        direct(paragraph)
        if justified:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    table = document.add_table(rows=0, cols=len(content["table"][0]), style="Table Grid")
    for row in content["table"]:
        for cell, text in zip(table.add_row().cells, row, strict=True):
            cell.paragraphs[0].add_run(text)
            direct(cell.paragraphs[0])
    if picture:
        document.add_picture(str(png(path.with_suffix(".png"))))
    document.save(path)
    return path


def png(path: Path, side: int = 60) -> Path:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\xc0\x20\x30" * side for _ in range(side))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return path


def print_with_chrome(path: Path, content, rtl: bool = False) -> Path:
    cells = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>" for row in content["table"])
    page = path.with_suffix(".html")
    page.write_text(f"""<!doctype html><meta charset=utf-8><html dir={'rtl' if rtl else 'ltr'}>
<style>body{{font:14px sans-serif;width:520px}} td{{border:1px solid #000;padding:6px;width:150px}}</style>
<h1>{html.escape(content['title'])}</h1>{''.join(f'<p>{html.escape(p)}</p>' for p in content['paragraphs'])}
<table style="border-collapse:collapse">{cells}</table></html>""", encoding="utf-8")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", f"--user-data-dir={path.parent / 'chrome'}",
                    "--no-pdf-header-footer", f"--print-to-pdf={path}", page.as_uri()],
                   check=True, capture_output=True, timeout=40)
    return path


def save_as(source: Path, kind: str, folder: Path) -> Path:
    """The document saved by LibreOffice in another format, "pdf" included."""
    subprocess.run([SOFFICE, f"-env:UserInstallation={(folder / f'office-{source.stem}').as_uri()}", "--headless",
                    "--convert-to", kind, "--outdir", str(folder), str(source)],
                   check=True, capture_output=True, timeout=60)
    return folder / f"{source.stem}.{kind}"
