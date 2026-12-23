"""Conversions kept on disk, so a document is converted once and then read in parts."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote

from ..errors import DocError
from . import arabic
from . import files
from .convert import Converted, check, convert, without_codes

VERSION = "2"              # raise it when the converters change what they write, so old entries are not used
KEEP_DAYS = 30


@dataclass
class Entry:
    path: Path
    markdown: str
    info: Converted        # its markdown is left empty: the text is in the file
    fresh: bool            # converted just now


def root() -> Path:
    if env := os.environ.get("TOMD_CACHE"):
        return Path(env)
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "tomd"


def _key(src: Path, pages: list[int] | None) -> str:
    with src.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256")
    digest.update(f"|{VERSION}|{src.suffix.lower()}|{sorted(set(pages)) if pages is not None else ''}".encode())
    return digest.hexdigest()[:20]


def _read(folder: Path) -> Entry | None:
    try:
        info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
        path = next(folder.glob("*.md"))
        entry = Entry(path, path.read_text(encoding="utf-8"), Converted("", **info), False)
        os.utime(folder / "info.json")
        return entry
    except (OSError, ValueError, TypeError, StopIteration):
        return None


@contextmanager
def _one_at_a_time() -> Iterator[None]:
    """Conversions wait for each other, across programs too: each may start Java or LibreOffice."""
    with (root() / ".lock").open("w") as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def get(src: Path, pages: list[int] | None = None) -> Entry:
    check(src)
    base = root()
    try:
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        base.chmod(0o700)
        (base / ".lock").touch(mode=0o600)
    except OSError as error:
        raise DocError(f"The converted text cannot be kept in {base}: {error.strerror}.") from error
    try:
        folder = base / _key(src, pages)
    except OSError as error:
        raise DocError(f"{src.name} cannot be opened: {error.strerror}.") from error
    if entry := _read(folder):
        return entry
    with _one_at_a_time():
        if entry := _read(folder):                       # another program converted it while this one waited
            return entry
        _drop_leftovers()
        work = Path(tempfile.mkdtemp(prefix="new-", dir=base))
        try:
            result = convert(src, work, pages)
            (work / f"{without_codes(src.stem)[:80]}.md").write_text(result.markdown.rstrip("\n") + "\n", encoding="utf-8")
            info = asdict(result)
            del info["markdown"]
            (work / "info.json").write_text(json.dumps(info), encoding="utf-8")
            for path in work.rglob("*"):
                path.chmod(0o700 if path.is_dir() else 0o600)
            shutil.rmtree(folder, ignore_errors=True)
            work.rename(folder)
        except BaseException:
            shutil.rmtree(work, ignore_errors=True)
            raise
        clean(KEEP_DAYS)
    entry = _read(folder)
    if not entry:
        raise DocError(f"{src.name} was converted but could not be kept in {base}.")
    entry.fresh = True
    return entry


def _drop_leftovers() -> None:
    """What conversions that were killed left behind. Only for whoever holds the lock: nothing else is running."""
    for folder in root().glob("new-*"):
        shutil.rmtree(folder, ignore_errors=True)


def clean(older_than_days: int | None = None) -> int:
    """Removes entries not used for that long, or all of them. Returns how many."""
    base, gone = root(), 0
    if not base.is_dir():
        return 0
    if older_than_days is None:
        with (base / ".lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                _drop_leftovers()
            except BlockingIOError:                       # a conversion is running, and its folder is one of them
                pass
    limit = time.time() - (older_than_days or 0) * 86400
    for folder in [p for p in base.iterdir() if re.fullmatch(r"[0-9a-f]{20}", p.name)]:
        info = folder / "info.json"
        if older_than_days is None or not info.exists() or info.stat().st_mtime < limit:
            shutil.rmtree(folder, ignore_errors=True)
            gone += 1
    return gone


def _pictures_for(dst: Path) -> Path:
    return dst.with_name(f"{dst.stem}-images")


def in_the_way(entry: Entry, dst: Path) -> list[Path]:
    """What saving a copy there would replace or write into."""
    places = [dst, _pictures_for(dst)] if "](images/" in entry.markdown else [dst]
    return [p for p in places if os.path.lexists(p)]


def save_copy(entry: Entry, dst: Path, force: bool = False) -> Path:
    """The Markdown somewhere else, with its pictures beside it in "<name>-images"."""
    beside, text = _pictures_for(dst), entry.markdown
    taken = in_the_way(entry, dst)
    if taken and not force:
        raise DocError(f"{taken[0].name} already exists.")
    if beside in taken and (beside.is_symlink() or not beside.is_dir()):
        raise DocError(f"{dst.name} was not saved: {beside.name} is in the way and is not a folder.")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if "](images/" in text:
            text = text.replace("](images/", f"]({quote(beside.name)}/")
            beside.mkdir(exist_ok=True)
            for picture in (entry.path.parent / "images").iterdir():
                data = picture.read_bytes()
                files.replace(beside / picture.name, lambda out, data=data: out.write(data))
        files.replace(dst, lambda out: out.write(text.encode("utf-8")))
    except OSError as error:
        raise DocError(f"{dst.name} was not saved: {error.strerror}.") from error
    return dst


def outline(markdown: str, limit: int = 60) -> list[tuple[int, str]]:
    """Headings with their line numbers, the deepest left out first when there are too many. A document
    without headings gives the first words of each page instead."""
    lines = markdown.split("\n")
    found = [(n, line) for n, line in enumerate(lines, 1) if re.match(r"#{1,6} \S", line)]
    if not found:
        for n, line in enumerate(lines, 1):
            if m := re.fullmatch(r"<!-- (page|slide) (\d+) -->", line):
                words = next((x for x in lines[n:] if x.strip()), "")
                found.append((n, f"{m[1]} {m[2]}: " + ("" if words.startswith("<!--") else words)))
    depth = 6
    while len(found) > limit and depth > 1:
        kept = [(n, h) for n, h in found if not h.startswith("#" * depth + " ")]
        found, depth = kept or found, depth - 1
    return [(n, h if len(h) <= 90 else h[:89] + "…") for n, h in found[:limit]]


def about_tokens(text: str) -> int:
    """A rough count, from what real sessions were charged: 0.8 a letter for Arabic, 2.7 letters each for the rest.
    Rounded, so it does not look exact."""
    heavy = len(arabic.ARABIC.findall(text))
    count = heavy * 0.8 + (len(text) - heavy) / 2.7
    step = 10 if count < 1000 else 100 if count < 10000 else 1000
    return max(step, round(count / step) * step)
