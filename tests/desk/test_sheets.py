"""Excel and CSV files as short tables."""
import datetime
import time

import openpyxl
import pytest

from document_desk.engine.convert import convert


@pytest.fixture
def book(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Prices"
    sheet["B3"], sheet["C3"], sheet["E3"] = "Item", "Price", "Date"
    sheet["B4"], sheet["C4"], sheet["E4"] = "Board | main", 12.50, datetime.datetime(2026, 12, 23)
    sheet["B6"], sheet["C6"] = "الإجمالي", "=C4*2"
    second = book.create_sheet("Notes")
    second["A1"] = "two\nlines"
    second["B1"] = 0.1 + 0.2
    book.create_sheet("Nothing")
    path = tmp_path / "book.xlsx"
    book.save(path)
    return path


def test_a_workbook_is_one_short_table_per_sheet(book, tmp_path):
    result = convert(book, tmp_path / "out")
    assert result.markdown == "\n".join([
        "## Prices", "", "|Item|Price|Date|", "|---|---|---|", "|Board \\| main|12.5|2026-12-23|",
        "|الإجمالي|=C4*2||", "", "## Notes", "", "|two lines|0.3|", "|---|---|", "", "## Nothing", "", "(empty)"])
    assert (result.count, result.unit) == (3, "sheets")
    assert any("formula" in w for w in result.warnings)


@pytest.mark.parametrize(("encoding", "separator"), [("utf-8-sig", ","), ("cp1256", ";")])
def test_a_csv_file_reads_in_arabic(tmp_path, encoding, separator):
    path = tmp_path / "list.csv"
    path.write_bytes(f"الاسم{separator}العدد\r\nلوحة{separator}3\r\n".encode(encoding))
    assert convert(path, tmp_path / "out").markdown == "|الاسم|العدد|\n|---|---|\n|لوحة|3|"


def test_a_stray_cell_far_down_costs_nothing(tmp_path):
    """Excel keeps a cell that once had a space in it, and a table padded down to it fills the memory."""
    book = openpyxl.Workbook()
    book.active.append(["Part", "Count"])
    book.active.append(["Board", 3])
    book.active["T60000"] = " "
    book.save(tmp_path / "stray.xlsx")
    start = time.process_time()
    text = convert(tmp_path / "stray.xlsx", tmp_path / "out").markdown
    assert text.endswith("|Part|Count|\n|---|---|\n|Board|3|") and time.process_time() - start < 1.5


def test_a_very_long_cell_in_a_csv_file_is_read(tmp_path):
    (tmp_path / "long.csv").write_text("Name,Text\nA," + "x" * 200_000)
    assert "x" * 200_000 in convert(tmp_path / "long.csv", tmp_path / "out").markdown
