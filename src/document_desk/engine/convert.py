"""Any supported document to Markdown: checks the file, then hands it to the converter for its format."""
from __future__ import annotations

import copy
import re
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import DocError


@dataclass
class Converted:
    markdown: str
    count: int = 0                                       # pages, slides or sheets in the document
    unit: str = ""                                       # "pages", "slides", "sheets" or "" when it has none
    empty: list[int] = field(default_factory=list)       # pages without text, counted from 1
    warnings: list[str] = field(default_factory=list)
    repeats: int = 0                                     # page headers and footers left out after the first


WORD = frozenset({".docx", ".doc", ".odt", ".rtf"})
LARGEST_TEXT = 100_000_000         # bytes of text, unpacked: a workbook takes 24 times that in memory, and a minute
LARGEST_FILE = 500_000_000         # and of the whole document, pictures included
BLOCK = 1 << 20
# How pictures, sounds, films and fonts start. No XML reader accepts a part that starts like this.
MEDIA = re.compile(rb"\x89PNG|\xff\xd8\xff|GIF8|BM|II\*\0|MM\0\*|\x01\0\0\0.{36} EMF|\xd7\xcd\xc6\x9a|RIFF|ID3|\xff\xfb"
                   rb"|\0\0..ftyp|\x1aE\xdf\xa3|OTTO|\0\x01\0\0|wOF[F2]", re.S)
SUPPORTED = WORD | {".pdf", ".pptx", ".ppt", ".xlsx", ".xlsm", ".xls", ".csv", ".html", ".htm", ".epub"}


def check(src: Path) -> None:
    if not src.is_file():
        raise DocError(f"{src.name} was not found.")
    if src.suffix.lower() not in SUPPORTED:
        raise DocError(f"{src.name}: {src.suffix or 'a file without an ending'} is not a format this tool reads.")
    if src.stat().st_size == 0:
        raise DocError(f"{src.name} is empty.")


def check_unpacked(src: Path) -> None:
    """Most of these formats are ZIP files, and a few kilobytes can be made to unpack to more than the memory holds.
    So it is unpacked once and counted: neither its name, nor those of its parts, nor the sizes it claims are proof."""
    if not zipfile.is_zipfile(src):
        return
    text = everything = 0
    try:
        with zipfile.ZipFile(src) as archive:
            for claimed in archive.infolist():
                if claimed.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise zipfile.BadZipFile("packed in a way that office files are not")
                part = copy.copy(claimed)
                part.file_size = LARGEST_FILE + 1                    # else reading stops at the size it claims
                with archive.open(part) as stream:
                    block = stream.read(BLOCK)
                    # the reader for e-books takes whatever the book lists as a chapter, so nothing is exempt there
                    start = block.lstrip(b"\xef\xbb\xbf\xff\xfe\0 \t\r\n")
                    is_text = src.suffix.lower() == ".epub" or start.startswith(b"<") or not MEDIA.match(block)
                    while block:
                        everything += len(block)
                        text += len(block) if is_text else 0
                        if text > LARGEST_TEXT or everything > LARGEST_FILE:
                            raise DocError(f"{src.name} was not opened: it unpacks to more than this tool can read safely." + (
                                " Save the sheet you need as CSV and open that." if src.suffix.lower() in {".xlsx", ".xlsm", ".xls"} else ""))
                        block = stream.read(BLOCK)
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, ValueError, RuntimeError, NotImplementedError) as error:
        raise DocError(f"{src.name} is damaged or is not the format its name says.") from error


def convert(src: Path, out_dir: Path, pages: list[int] | None = None) -> Converted:
    """Pictures are saved in out_dir/images. pages counts from 0 and works on PDF files only."""
    from . import office, pdf, sheets
    check(src)
    out_dir.mkdir(parents=True, exist_ok=True)
    kind = src.suffix.lower()
    if pages is not None and kind != ".pdf":
        raise DocError(f"{src.name}: choosing pages works on PDF files only.")
    check_unpacked(src)
    if kind == ".pdf":
        result = pdf.to_markdown(src, out_dir, pages)
    elif kind == ".csv":
        result = sheets.csv_to_markdown(src)
    elif kind in {".xlsx", ".xlsm", ".xls"}:
        result = sheets.to_markdown(src)
    else:
        result = office.to_markdown(src, out_dir)
    result.markdown = without_codes(result.markdown)
    return result


def without_codes(text: str) -> str:
    """Control codes in a document or its name could move the cursor or retitle the terminal it is printed in."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)


def word_to_pdf(src: Path, out_dir: Path) -> Path:
    from . import office
    check(src)
    check_unpacked(src)
    return office.with_libreoffice(src, "pdf", out_dir)
