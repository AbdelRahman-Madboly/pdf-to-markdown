"""An open document: its pages in the order they will be saved, and the way back."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

from . import files
from .pages import PageRef, refs


class Document:
    def __init__(self, original: Path, pdf: Path, stamp: tuple[int, int] | None = None):
        """stamp is that of the original from before it was read."""
        self.original = original                       # what the owner opened, a Word file perhaps
        self.pages: tuple[PageRef, ...] = tuple(refs(pdf))
        self._opened = self.pages
        self._stamp = stamp or files.stamp(original)
        self._first = (original, self.pages, self._stamp)
        self._before: list[tuple[PageRef, ...]] = []

    @property
    def changed(self) -> bool:
        return self.pages != self._opened

    @property
    def can_undo(self) -> bool:
        return bool(self._before)

    def _set(self, pages: Iterable[PageRef]) -> None:
        if (new := tuple(pages)) != self.pages:
            self._before.append(self.pages)
            self.pages = new

    def saved_as(self, path: Path) -> None:
        """The pages as they are now are safe in this file, which the window shows from here on."""
        self.original, self._opened, self._stamp = path, self.pages, files.stamp(path)

    @property
    def changed_on_disk(self) -> bool:
        """By another program: what is there now is not what this document was read from or saved as."""
        now = files.stamp(self.original)
        return now is not None and now != self._stamp

    @property
    def text_file(self) -> Path | None:
        """A file with exactly these pages. The Word file they came from is better than the PDF saved from it."""
        first, pages, stamp = self._first
        if self.pages == pages and files.stamp(first) == stamp:
            return first
        return None if self.changed or self.changed_on_disk else self.original

    def undo(self) -> None:
        if self._before:
            self.pages = self._before.pop()

    def remove(self, rows: Iterable[int]) -> bool:
        """False, and nothing cut, when that would leave no page."""
        gone = set(rows)
        left = [p for i, p in enumerate(self.pages) if i not in gone]
        if left:
            self._set(left)
        return bool(left)

    def turn(self, rows: Iterable[int], degrees: int) -> None:
        chosen = set(rows)
        self._set(replace(p, turn=(p.turn + degrees) % 360) if i in chosen else p for i, p in enumerate(self.pages))

    def move(self, rows: Iterable[int], to: int) -> list[int]:
        """Puts the pages, together and in order, before the page now at `to`. Returns where they are now."""
        chosen = sorted(set(rows))
        at = to - sum(1 for r in chosen if r < to)
        rest = [p for i, p in enumerate(self.pages) if i not in chosen]
        self._set([*rest[:at], *(self.pages[r] for r in chosen), *rest[at:]])
        return list(range(at, at + len(chosen)))

    def add(self, pdf: Path, at: int | None = None) -> list[int]:
        new = refs(pdf)
        at = len(self.pages) if at is None else at
        self._set([*self.pages[:at], *new, *self.pages[at:]])
        return list(range(at, at + len(new)))
