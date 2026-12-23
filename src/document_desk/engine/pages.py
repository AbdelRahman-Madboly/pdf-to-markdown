"""PDF pages as a list: cutting, ordering, turning and joining are changes to the list, written by one function."""
from __future__ import annotations

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfWriter
from pypdf.errors import PyPdfError
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NameObject

from ..errors import DocError
from . import files
from .pdf import open_pdf


@dataclass(frozen=True)
class PageRef:
    source: Path
    index: int             # from 0
    turn: int = 0          # degrees clockwise, on top of how the page already is


def refs(pdf: Path) -> list[PageRef]:
    return [PageRef(pdf, i) for i in range(len(open_pdf(pdf).pages))]


def parse_ranges(text: str, count: int) -> list[int]:
    """"3-7,10" as indexes from 0, in the order written, each page once. "4-" runs to the end."""
    wrong = DocError(f'"{text}" is not a page range here: write it like 2-4,7. The document has {count} pages.')
    out: list[int] = []
    for part in text.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:(-)\s*(\d+)?)?\s*", part)
        if not m:
            raise wrong
        first = int(m[1])
        last = int(m[3]) if m[3] else count if m[2] else first
        if not 1 <= first <= last <= count:
            raise wrong
        out += [p - 1 for p in range(first, last + 1) if p - 1 not in out]
    return out


def write(pages: Sequence[PageRef], dst: Path, force: bool = False) -> Path:
    """Saves the pages as dst, which may also be where they come from."""
    if not pages:
        raise DocError(f"{dst.name} was not saved: there are no pages left.")
    if os.path.lexists(dst) and not force:
        raise DocError(f"{dst.name} already exists.")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        files.replace(dst, _put_together(pages).write)
    except RecursionError as error:
        raise DocError(f"{dst.name} was not saved: the PDF it comes from is built in a way that cannot be read.") from error
    except (OSError, PyPdfError) as error:
        raise DocError(f"{dst.name} was not saved: {getattr(error, 'strerror', None) or error}.") from error
    return dst


def _put_together(pages: Sequence[PageRef]) -> PdfWriter:
    """The pages with the bookmarks, links and form fields that belong to them, and nothing of the pages left out."""
    times: dict[tuple[Path, int], int] = {}
    places: dict[tuple[Path, int], list[int]] = {}        # each file is read once for each time its pages repeat
    for at, ref in enumerate(pages):
        nth = times[ref.source, ref.index] = times.get((ref.source, ref.index), 0) + 1
        places.setdefault((ref.source, nth), []).append(at)
    writer = PdfWriter()
    order: list[int] = []
    counts: dict[Path, int] = {}
    for (source, _), ats in places.items():
        reader = open_pdf(source)
        writer.append(reader, pages=[pages[at].index for at in ats])
        order += ats
        counts[source] = len(reader.pages)
        if len({ref.source for ref in pages}) == 1 and reader.metadata:
            writer.add_metadata({k: v for k, v in reader.metadata.items() if isinstance(v, str)})
    kids = writer._root_object["/Pages"]["/Kids"]
    in_order = [kid for _, kid in sorted(zip(order, kids, strict=True), key=lambda pair: pair[0])]
    kids.clear()
    kids.extend(in_order)
    writer.flattened_pages = [kid.get_object() for kid in in_order]
    for ref, page in zip(pages, writer.flattened_pages, strict=True):
        if ref.turn % 360:
            page.rotate(ref.turn % 360)
            page.rotation %= 360
    _keep_shown_fields(writer, whole=len(counts) == 1 and len({ref.index for ref in pages}) == sum(counts.values()))
    kept = {kid.idnum for kid in in_order}
    for number, item in enumerate(writer._objects, 1):    # a link or a form can still lead to a page left out
        if number not in kept and isinstance(item, DictionaryObject) and item.get("/Type") == "/Page":
            item.clear()
    writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    return writer


def _is_field(item) -> bool:
    return isinstance(item, DictionaryObject) and (
        "/FT" in item or item.get("/Subtype") == "/Widget"
        or (isinstance(item.get("/T"), str) and ("/V" in item or "/Kids" in item)))


def _keep_shown_fields(writer: PdfWriter, whole: bool) -> None:
    """Only the form fields that the pages show, and those they belong to. The form's own lists, or a button that
    resets it, also lead to fields of pages left out, and what was typed there would stay in the file."""
    def numbers(refs) -> list[int]:
        refs = refs.get_object() if refs is not None else None
        return [r.idnum for r in refs if isinstance(r, IndirectObject)] if isinstance(refs, ArrayObject) else []

    fields = {n: item for n, item in enumerate(writer._objects, 1) if _is_field(item)}
    above: dict[int, set[int]] = {}
    for number, field in fields.items():
        for kid in numbers(field.get("/Kids")):
            above.setdefault(kid, set()).add(number)
        parent = field.raw_get("/Parent") if "/Parent" in field else None
        if isinstance(parent, IndirectObject):
            above.setdefault(number, set()).add(parent.idnum)
    kept: set[int] = set()
    todo = [n for page in writer.flattened_pages for n in numbers(page.get("/Annots"))]
    while todo:                                           # each field once, however the form is built
        number = todo.pop()
        if number not in kept:
            kept.add(number)
            todo += above.get(number, ())
    for number, field in fields.items():
        if number not in kept:
            field.clear()
        elif "/Kids" in field:
            field[NameObject("/Kids")] = _only(field["/Kids"], kept)
    form = writer._root_object.get("/AcroForm")
    form = form.get_object() if form is not None else None
    if isinstance(form, DictionaryObject):
        for name in ("/Fields", "/CO"):
            if name in form:
                form[NameObject(name)] = _only(form[name], kept)
        if not whole:
            form.pop("/XFA", None)                        # a second copy of the whole form, typed text included


def _only(refs, kept: set[int]) -> ArrayObject:
    refs = refs.get_object()
    return ArrayObject(r for r in refs if isinstance(r, IndirectObject) and r.idnum in kept) if isinstance(
        refs, ArrayObject) else ArrayObject()


def starts_every(count: int, every: int) -> list[int]:
    if every < 1:
        raise DocError("A part needs at least one page.")
    return list(range(every, count, every))


def split(pages: Sequence[PageRef], starts: Sequence[int], folder: Path, stem: str) -> list[Path]:
    """One file for the pages before the first start, then one from each start. Nothing is written when any
    of the names is taken."""
    edges = [0, *sorted(s for s in set(starts) if 0 < s < len(pages)), len(pages)]
    if len(edges) < 3:
        raise DocError("That leaves the document in one part: choose a page after the first one.")
    names = [folder / f"{stem}-{n}.pdf" for n in range(1, len(edges))]
    if taken := next((n for n in names if n.exists()), None):
        raise DocError(f"{taken.name} already exists: choose another folder.")
    return [write(pages[a:b], name) for a, b, name in zip(edges, edges[1:], names, strict=False)]
