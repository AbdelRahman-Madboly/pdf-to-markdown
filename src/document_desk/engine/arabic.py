"""Arabic from a PDF engine comes in the order it is drawn, in joined letter shapes. This puts it back.

relabel() works on the PDF before the engine reads it, tidy() on the Markdown that comes out.
"""
from __future__ import annotations

import re
import unicodedata
from itertools import groupby
from pathlib import Path

from bidi.algorithm import get_display
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

_AR = "\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefc"
ARABIC = re.compile(f"[{_AR}]")
# Persian and Urdu letters that Arabic never uses: with them present, their yeh and kaf are meant
FARSI = re.compile("[پچژگٹڈڑے]")
FARSI_SHAPES = {0x6CC: 0x64A, 0x6BE: 0x647, 0x6A9: 0x643}      # drawn with a Farsi shape, written as Arabic
# "16-pin", "1000 Mbps": a line can only be drawn this way round when the writer kept the pair left to right
NUMBER_THEN_LATIN = re.compile(f"[0-9][^{_AR}\n]*[A-Za-z](?:[^{_AR}\n]*[A-Za-z0-9])?")
# and "3-1", a section, date or phone number: what the page shows is what its writer checked
AS_PRINTED = re.compile(rf"{NUMBER_THEN_LATIN.pattern}|\d+(?:[-–]\d+)+")
BRACKETS = str.maketrans("()[]{}", ")(][}{")
CLOSES_A_START = re.compile(r"(?:(?<=\s)|^)[)\]}](?=[^\s.,،؛:؟!)\]}])")        # " )word" can only be an opening one
OPENS_AN_END = re.compile(r"(?<=[^\s(\[{])[(\[{](?=[\s.,،؛:؟!]|$)")            # and "word( " a closing one
LOOSE_SPACE = re.compile(r"(?<=[(\[]) +(?=[^\s)\]])|(?<=[^\s(\[]) +(?=[)\]])|(?<=\S) +(?=[.،؛؟!](?:\s|$))")
LOOSE_MARK = re.compile("(?<![\u0620-\u06ff])[\u064b-\u0652\u0670]+")
WORD = "[\u0620-\u064a]+"
# whole words of one or two letters; any other piece that short is a word the page has in pieces
SHORT_WORDS = frozenset("و في من ما لا عن أو أن إن هو هي كل كم قد لم لن ثم أي إذ بل ذو ذا ذي أم يد كي مع بك به له لك لي "
                        "بي هل سم مم كم كج جم حد خط".split())
# English words that join other words. One right beside Arabic means the sentence around both is English
JOINING = "to|from|of|and|the|on|at|by|for|with|within|is|are|was|has|have|will|shall|must|that|which|not|or|as|in"
JOINS_ARABIC = re.compile(rf"[{_AR}][^\w\n]*\b(?:{JOINING})\b|\b(?:{JOINING})\b[^\w\n]*[{_AR}]")
TABLE_RULE = re.compile(r"^\|[ :|-]+\|?$")
ENDS_A_SENTENCE = re.compile(r"[.؟!؛:]\s*$")
STANDS_ALONE = re.compile(r"^\s*(?:#|\||[-*+] |\d+(?:[.)]| [-–]) |>|<!--|!\[|```)")


def relabel(src: Path, dst: Path) -> int:
    """Word and LibreOffice label one drawn letter such as lam-alef with two characters in reading order,
    inside a line that is otherwise in drawing order. Turn those labels round; returns how many."""
    turned = 0

    def turn(m: re.Match) -> str:
        nonlocal turned
        units = [m[1][i:i + 4] for i in range(0, len(m[1]), 4)]
        if len(units) < 2 or len(m[1]) % 4 or not all(0x600 <= int(u, 16) <= 0x6FF for u in units):
            return m[0]
        turned += 1
        return "<" + "".join(reversed(units)) + ">"

    writer = PdfWriter(clone_from=str(src))
    for ref in list(writer._objects):
        font = ref.get_object() if ref is not None else None
        if not (isinstance(font, dict) and "/ToUnicode" in font):
            continue
        labels = font["/ToUnicode"].get_object()
        if hasattr(labels, "get_data"):
            new = DecodedStreamObject()
            new.set_data(re.sub(r"<([0-9A-Fa-f]+)>", turn, labels.get_data().decode("latin1")).encode("latin1"))
            font[NameObject("/ToUnicode")] = writer._add_object(new)
    writer.write(str(dst))
    return turned


def _matched(text: str) -> bool:
    open_ones = []
    for c in re.findall(r"[()\[\]{}]", text):
        if c in "([{":
            open_ones.append(c)
        elif not open_ones or open_ones.pop() != c.translate(BRACKETS):
            return False
    return not open_ones


def _well_spaced(text: str) -> int:
    """How many brackets have their space outside and their text inside."""
    return len(re.findall(r"(?:(?<=\s)|^)[(\[{]|[(\[{](?=\S)|(?<=\S)[)\]}]|[)\]}](?=[\s.,،؛:؟!]|$)", text))


def straighten(text: str) -> str:
    """Brackets the way round they are drawn, and no space inside them or before a full stop. LibreOffice labels a
    bracket by what was typed, others by what is drawn; the words around it tell which way it has to face."""
    if not _matched(text):
        turned = text.translate(BRACKETS)
        if _matched(turned) and _well_spaced(turned) > _well_spaced(text):
            text = turned
        else:
            text = CLOSES_A_START.sub(lambda m: m[0].translate(BRACKETS), text)
            text = OPENS_AN_END.sub(lambda m: m[0].translate(BRACKETS), text)
    text = re.sub(r"(?<=[^\s(\[])([(\[]) +(?=[^\s)\]])", r" \1", text)                 # "word( LMS)"
    text = re.sub(r"(?<=[^\s(\[]) +([)\]])(?=[^\s.,،؛:؟!)\]])", r"\1 ", text)
    return LOOSE_SPACE.sub("", text)


def word_keys(text: str) -> frozenset[str]:
    """The Arabic words of a text, each as its letters in alphabetical order: pdftotext swaps some of them."""
    plain = re.sub("[\u0640\u064b-\u0652]", "", unicodedata.normalize("NFKC", text)).translate(FARSI_SHAPES)
    found = re.findall(WORD, plain)
    # it also cuts "ظهرا" in two, "ظه ار". Two letters that are no word belong to the word before them; a single
    # one may stand alone on the page, as in "الملحق ا"
    found += [m[1] + m[2] for m in re.finditer(rf"(?<![\u0620-\u064a])(?=({WORD}) ([\u0620-\u064a]{{2}})(?![\u0620-\u064a]))", plain)
              if m[2] not in SHORT_WORDS]
    return frozenset("".join(sorted(word)) for word in found)


def _join_alefs(text: str, known: frozenset[str]) -> str:
    """The alef that ends a word with tanween is at times read as a word of its own: "ا ظهر" for "ظهرا". It goes
    back to a neighbour only when that makes a word the second reader saw on the page."""
    parts = text.split(" ")
    for i in [i for i, part in enumerate(parts) if part == "ا"]:
        choices = []
        for at in (i + 1, i - 1):
            m = re.match(WORD, parts[at] or "") if 0 <= at < len(parts) else None
            if m and (at > i or m.end() == len(parts[at])) and "".join(sorted(m[0] + "ا")) in known:
                choices.append(("".join(sorted(m[0])) in known, at, m.end()))
        if choices:
            _, at, end = min(choices, key=lambda c: c[0])            # a neighbour that is no word without it comes first
            parts[at], parts[i] = f"{parts[at][:end]}ا{parts[at][end:]}", None
    return " ".join(p for p in parts if p is not None)


def from_left(lines: list[str], english: bool) -> bool:
    """Whether a paragraph or cell, still as it is drawn, is English with Arabic in it. Turned round the wrong way,
    "from A to B" becomes "to B from A"."""
    text = "\n".join(lines)
    ours, theirs = len(re.findall(f"[{_AR}]+", text)), re.findall("[A-Za-z]{2,}", text)
    if not ours or not theirs or (not english and ours > 3 * len(theirs)):
        return False
    if JOINS_ARABIC.search(text):
        return True
    ends = sum(bool(re.search(r"[.,:;!?]\s*$", line)) - bool(re.match(r"\s*[.,:;!?،؛؟]", line)) for line in lines)
    if ends:
        return ends > 0
    in_a_sentence = sum(word.islower() for word in theirs)            # names in an Arabic sentence have capitals
    return in_a_sentence >= max(2, ours) or (english and len(theirs) >= ours)


def _fix(text: str, farsi: bool, left: bool, known: frozenset[str]) -> str:
    if not ARABIC.search(text):
        return text
    kept: list[str] = []

    def hold(m: re.Match) -> str:                 # one private letter stands in for the pair, so it moves as one
        kept.append(m[0])
        return chr(0xE000 + len(kept) - 1)

    text = get_display(text if left else AS_PRINTED.sub(hold, text), base_dir="L" if left else "R")
    text = re.sub("[\ue000-\uf8ff]", lambda m: kept[ord(m[0]) - 0xE000] if ord(m[0]) - 0xE000 < len(kept) else m[0], text)
    text = unicodedata.normalize("NFKC", text)
    text = LOOSE_MARK.sub("", text if farsi else text.translate(FARSI_SHAPES))
    return straighten(_join_alefs(text, known))


def fix_line(line: str, farsi: bool = False, known: frozenset[str] = frozenset(), english: bool = False,
             left: bool | None = None) -> str:
    """One line of the engine's Markdown, back in reading order. known holds the words of the page as a second
    reader saw them; left says the line belongs to an English paragraph, and is found out here when not given."""
    if TABLE_RULE.match(line):
        return line
    if line.startswith("|"):
        return "|".join(_fix_cell(cell, farsi, known, english) for cell in line.replace("&lt;br&gt;", "<br>").split("|"))
    if not ARABIC.search(line):
        return line
    mark = re.match(r"\s*(?:#{1,6} |[-*+] |> )?", line)[0]
    text = line[len(mark):]
    return mark + _fix(text, farsi, from_left([text], english) if left is None else left, known)


def _fix_cell(cell: str, farsi: bool, known: frozenset[str], english: bool) -> str:
    """The engine marks a new line in a cell with <br> and a new paragraph with two of them."""
    left = from_left(cell.split("<br>"), english)
    return "<br>".join(" ".join(_fix(part, farsi, left, known) for part in paragraph.split("<br>"))
                       for paragraph in re.split(r"(?:<br>){2,}", cell))


def join_lines(lines: list[str]) -> str:
    """Lines of one paragraph on one line; headings, lists, tables and blank lines stay as they are. A line that
    ends its sentence stays apart as well: the engine gives a list as one paragraph, and there it ends an item."""
    out: list[str] = []
    open_paragraph = False
    for line in lines:
        alone = not line.strip() or bool(STANDS_ALONE.match(line))
        if open_paragraph and not alone and not ENDS_A_SENTENCE.search(out[-1]):
            out[-1] = f"{out[-1].rstrip()} {line.strip()}"
        else:
            out.append(line)
        open_paragraph = not alone
    return "\n".join(out)


def right_to_left(lines: list[str]) -> list[str]:
    """Rows of an Arabic table from their right column on, the way they are read; the engine starts at the left."""
    out: list[str] = []
    for is_table, group in groupby(lines, key=lambda line: line.startswith("|")):
        rows = list(group)
        if is_table and len(ARABIC.findall("".join(rows))) > len(re.findall("[A-Za-z]", "".join(rows))):
            rows = ["|" + "|".join(reversed(re.split(r"(?<!\\)\|", row.strip().strip("|")))) + "|" for row in rows]
        out += rows
    return out


def plain_letters(text: str) -> str:
    """"ﬁrst" as "first": a search for the word would miss it."""
    return re.sub("[\ufb00-\ufb06]", lambda m: unicodedata.normalize("NFKC", m[0]), text)


def is_persian(text: str) -> bool:
    """Persian has its own yeh and kaf. An Arabic page may have a word such as "جراچ", but also many words with a
    teh marbuta or the article "ال", which Persian hardly uses. The text is still as it is drawn: "ال" ends a word."""
    text = unicodedata.normalize("NFKC", text)
    return len(FARSI.findall(text)) > text.count("ة") + len(re.findall(rf"لا(?![{_AR}])", text))


def in_pieces(text: str) -> float:
    """The share of the Arabic words that are only one or two letters and no words: pieces of longer ones. A few
    may be abbreviations."""
    found = re.findall(WORD, text)
    pieces = sum(len(w) < 3 and w not in SHORT_WORDS for w in found)
    return pieces / len(found) if pieces >= 5 else 0


def tidy(markdown: str, page_text: str = "") -> str:
    """Every line repaired, then joined: joining first would leave the lines of a paragraph in reverse. page_text is
    what another reader made of the same pages."""
    markdown = plain_letters(markdown)
    farsi, known = is_persian(markdown), word_keys(page_text)
    english = len(re.findall("[A-Za-z]", markdown)) > len(ARABIC.findall(markdown))
    lines: list[str] = []
    for in_text, group in groupby(markdown.split("\n"), key=lambda x: bool(x.strip()) and not STANDS_ALONE.match(x)):
        paragraph = list(group)
        left = from_left(paragraph, english) if in_text else None
        lines += [fix_line(line, farsi, known, english, left) for line in paragraph]
    return join_lines(right_to_left(lines))
