"""Excel and CSV as short tables: no filler for empty cells, no empty rows or columns."""
from __future__ import annotations

import csv
import datetime
import io
import tempfile
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from ..errors import DocError
from .convert import Converted


csv.field_size_limit(50_000_000)             # its own limit is 131,072 letters in a cell


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.12g}"
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d" if value.time() == datetime.time() else "%Y-%m-%d %H:%M")
    return " ".join(str(value).split()).replace("|", "\\|")


def table(rows: list[list[str]]) -> str:
    rows = [row for row in rows if any(row)]
    if not rows:
        return "(empty)"
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    used = [i for i in range(width) if any(row[i] for row in rows)]
    lines = ["|" + "|".join(row[i] for i in used) + "|" for row in rows]
    return "\n".join([lines[0], "|" + "---|" * len(used), *lines[1:]])


def to_markdown(src: Path) -> Converted:
    from .office import modern
    with tempfile.TemporaryDirectory(prefix="tomd-") as tmp:
        source = modern(src, Path(tmp)) if src.suffix.lower() == ".xls" else src
        try:
            values = openpyxl.load_workbook(source, data_only=True)
            formulas = openpyxl.load_workbook(source)
        except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, TypeError, OSError) as error:
            raise DocError(f"{src.name} is damaged or is not an Excel file.") from error
    parts, uncounted = [], 0
    for sheet in values.worksheets:
        written = formulas[sheet.title]._cells               # only the cells the file has: one far down is no reason
        found: dict[int, dict[int, str]] = {}                # to go through all the empty ones before it
        for (row, column), cell in sorted(sheet._cells.items()):
            formula = written.get((row, column))
            missing = cell.value is None and formula is not None and formula.data_type == "f"
            uncounted += missing
            if text := _cell(getattr(formula.value, "text", formula.value) if missing else cell.value):
                found.setdefault(row, {})[column] = text
        columns = sorted({column for cells in found.values() for column in cells})
        parts.append(f"## {sheet.title}\n\n{table([[cells.get(c, '') for c in columns] for cells in found.values()])}")
    result = Converted("\n\n".join(parts), len(values.worksheets), "sheets")
    if uncounted:
        result.warnings.append(f"{uncounted} cells show their formula, because the file has no saved result for them.")
    return result


def csv_to_markdown(src: Path) -> Converted:
    raw = src.read_bytes()
    for encoding in ("utf-8-sig", "cp1256"):             # Excel on an Arabic Windows saves the second
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")
    first = text.split("\n", 1)[0]
    separator = max(",;\t|", key=first.count)
    return Converted(table([[_cell(c) for c in row] for row in csv.reader(io.StringIO(text), delimiter=separator)]))
