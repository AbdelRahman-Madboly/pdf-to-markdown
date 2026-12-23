"""PDF to Markdown with opendataloader-pdf, and the Arabic repair around it."""
from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from ..errors import DocError
from . import arabic
from .convert import Converted

logging.getLogger("pypdf").setLevel(logging.CRITICAL)      # it repairs small faults and says so on every one

LONGEST = 300              # seconds for the engine; 600 pages take about 12
LOST = 0.08                # share of missing words worth a warning
IN_PIECES = 0.06           # and of Arabic words in pieces
PAGE_NUMBER = re.compile(r"(?i)\bpage\b|صفحة|# ?(?:/|of|من) ?#|^\W*#\W*$|[|•·—–-] ?#\W*$|^\W*# ?[|•·—–-]")
AMOUNT = re.compile(r"(?i)(?:EGP|USD|EUR|SAR|AED|LE|[$€£])\s?\d|\d\s?(?:EGP|USD|EUR|SAR|AED|LE\b|[$€£%]|جنيه|ج\.م|ريال|درهم|دولار)"
                    r"|\b(?:sub)?total\b|الإجمالي|المجموع")


def open_pdf(src: Path) -> PdfReader:
    """The file, or a sentence saying why it cannot be read."""
    try:
        reader = PdfReader(str(src))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocError(f"{src.name} is locked with a password. Save a copy without it and try again.")
        len(reader.pages)
        return reader
    except DocError:
        raise
    except (PyPdfError, OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        raise DocError(f"{src.name} is damaged or is not a PDF file.") from error


def _page_texts(src: Path, count: int) -> list[str]:
    """What pdftotext sees on each page: quick, and enough to know which pages have text and in which script."""
    try:
        done = subprocess.run(["pdftotext", "-q", str(src.absolute()), "-"], capture_output=True, timeout=120)
    except FileNotFoundError as error:
        raise DocError("pdftotext is missing, and PDF files need it: sudo apt install poppler-utils") from error
    except subprocess.TimeoutExpired as error:
        raise DocError(f"{src.name} took too long to read and was given up.") from error
    texts = done.stdout.decode("utf-8", "replace").split("\f")[:count]
    return texts + [""] * (count - len(texts))


def _run_engine(src: Path, out: Path, images: Path, pages: list[int] | None, lines: bool) -> str:
    import opendataloader_pdf
    os.environ.setdefault("JAVA_TOOL_OPTIONS", "-Xmx1g")          # else it takes a quarter of the memory
    options = {"pages": ",".join(str(p + 1) for p in pages)} if pages is not None else {}
    opendataloader_pdf.convert(
        input_path=[str(src)], output_dir=str(out), format=["markdown"], quiet=True, keep_line_breaks=lines,
        markdown_page_separator="<!-- page %page-number% -->", image_output="external", image_dir=str(images),
        include_header_footer=True, timeout=LONGEST, **options)        # else it drops any text that two pages share
    made = list(out.glob("*.md"))
    return made[0].read_text(encoding="utf-8") if made else ""


def to_markdown(src: Path, out_dir: Path, pages: list[int] | None) -> Converted:
    count = len(open_pdf(src).pages)
    wanted = sorted(set(pages)) if pages is not None else list(range(count))
    texts = _page_texts(src, count)
    empty = [p + 1 for p in wanted if not texts[p].strip()]
    if len(empty) == len(wanted):
        raise DocError(f"{src.name} has no text: its pages are scans or pictures. Look at them as pictures instead.")
    page_text = "\n".join(texts[p] for p in wanted)
    is_arabic = bool(arabic.ARABIC.search(page_text))
    with tempfile.TemporaryDirectory(prefix="tomd-") as tmp:
        source = Path(tmp) / "in.pdf"                             # a plain name: Java never sees the real one
        if is_arabic:
            arabic.relabel(src, source)
        else:
            source.symlink_to(src.absolute())
        try:
            text = _run_engine(source, Path(tmp) / "out", out_dir / "images", pages and wanted, is_arabic)
        except FileNotFoundError as error:
            raise DocError("Java is missing, and PDF files need it: sudo apt install openjdk-17-jre") from error
        except subprocess.TimeoutExpired as error:
            raise DocError(f"{src.name} took too long to convert and was given up.") from error
        except subprocess.CalledProcessError as error:
            raise DocError(f"{src.name} could not be converted: the PDF engine stopped with an error.") from error
    if is_arabic or arabic.ARABIC.search(text):
        text = arabic.tidy(text, page_text)
    else:
        text = arabic.plain_letters(text)
    result = Converted("", count, "pages", empty)
    if (lost := lost_share(page_text, text)) > LOST:
        result.warnings.append(f"About {lost:.0%} of the words on the pages are missing or broken here. "
                               "Check anything that matters against the pages themselves.")
    if (broken := arabic.in_pieces(text)) > IN_PIECES:
        result.warnings.append(f"About {broken:.0%} of the Arabic words are in pieces, with spaces inside them, because the "
                               "PDF was made that way. Read the Word file it came from if there is one.")
    once = headers_once(text, count)
    result.repeats = _blocks(text) - _blocks(once)
    result.markdown = re.sub(r"\n{3,}", "\n\n", _short_links(once, out_dir)).strip()
    return result


def lost_share(reference: str, text: str) -> float:
    """The share of the reference's words that text lacks. The letters of a word count, not their order: the
    reference comes from pdftotext, which swaps the two letters of an Arabic lam-alef."""
    def words(t: str) -> Counter:
        t = re.sub(r"<!--.*?-->|&\w+;|[\u0640\u064b-\u0652\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ",
                   unicodedata.normalize("NFKC", t)).translate(arabic.FARSI_SHAPES)
        return Counter("".join(sorted(w)) for w in re.findall(r"[^\W_]{2,}", t))
    wanted = words(reference)
    return (wanted - words(text)).total() / max(1, wanted.total())


def _blocks(text: str) -> int:
    return sum(bool(block.strip()) for block in text.split("\n\n"))


def headers_once(text: str, count: int) -> str:
    """A line that opens or closes most pages is a page header or footer: keep the first and drop the rest.
    Lines count as the same when only the page's own number differs, but not a heading such as "Invoice 3", and an
    amount is never a header."""
    parts = re.split(r"(?m)^(<!-- page (\d+) -->)$", text)
    pages = [(int(parts[i + 1]), parts[i], [b for b in parts[i + 2].split("\n\n") if b.strip()])
             for i in range(1, len(parts), 3)]
    enough = max(3, len(pages) / 2)
    drop: set[tuple[int, int]] = set()                                # which page here, which block on it
    for from_top in (True, False):
        for depth in range(3):                                        # a header is rarely more than three lines
            lines = {}
            for i, (_, _, blocks) in enumerate(pages):
                if len(blocks) > depth:
                    at = depth if from_top else len(blocks) - 1 - depth
                    lines[i, at] = blocks[at].strip()
            exact = Counter(lines.values())
            for (i, at), line in lines.items():
                if exact[line] < enough and not re.match("#{1,4} ", line):
                    numbered = re.sub(rf"\b(?:{pages[i][0]}|{count})\b", "#", re.sub("^#+ ", "", line))
                    if PAGE_NUMBER.search(numbered):
                        lines[i, at] = numbered
            times = Counter(lines.values())
            repeated = {b for b, n in times.items() if n >= enough and not b.startswith(("|", "![")) and not AMOUNT.search(b)}
            if not repeated:
                break
            seen: set[str] = set()
            for place, line in lines.items():
                if line in seen:
                    drop.add(place)
                elif line in repeated:
                    seen.add(line)
    if not drop:
        return text
    return "\n\n".join([*([parts[0].strip()] if parts[0].strip() else []), *(
        "\n\n".join([mark, *(b.strip("\n") for k, b in enumerate(blocks) if (i, k) not in drop)])
        for i, (_, mark, blocks) in enumerate(pages))])


def _short_links(text: str, out_dir: Path) -> str:
    """Links to the saved pictures relative to the Markdown file; a picture repeated on every page is
    kept once."""
    seen: set[bytes] = set()

    def link(m: re.Match) -> str:
        file = out_dir / "images" / Path(m[1]).name
        if not file.is_file():
            return ""
        data = file.read_bytes()
        if data in seen:
            file.unlink()
            return ""
        seen.add(data)
        return f"![](images/{file.name})"
    return re.sub(r"!\[[^\]]*\]\(([^)]+)\)", link, text)
