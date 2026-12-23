"""The tomd command as it is typed."""
import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader
from test_pages import pdf, widths

from document_desk import cli


@pytest.fixture
def tomd(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TOMD_CACHE", str(tmp_path / "cache"))
    monkeypatch.chdir(tmp_path)

    def run(*argv):
        code = cli.main([str(a) for a in argv])
        out = capsys.readouterr()
        return code, out.out, out.err
    return run


@pytest.fixture
def long_csv(tmp_path):
    path = tmp_path / "قائمة طويلة.csv"
    path.write_text("Name,Count\n" + "\n".join(f"Part number {i},{i}" for i in range(3000)))
    return path


def test_a_short_document_is_printed_whole(tomd, tmp_path):
    (tmp_path / "a b.csv").write_text("Name,Count\nBoard,3\n")
    code, out, err = tomd("a b.csv")
    assert (code, err) == (0, "") and out.startswith("a b.csv: about ") and "|Board|3|" in out


def test_a_long_document_gives_its_size_and_place_but_not_its_text(tomd, long_csv):
    code, out, _ = tomd(long_csv)
    assert code == 0 and "about 26,000 tokens" in out and "Part number 7" not in out and len(out) < 400
    path = Path(next(line for line in out.splitlines() if line.startswith("Markdown: ")).removeprefix("Markdown: "))
    assert path.is_absolute() and "Part number 7" in path.read_text()


def test_full_prints_everything(tomd, long_csv):
    assert "Part number 2999" in tomd(long_csv, "--full")[1]


def test_chosen_pages_and_pages_without_text(tomd, files):
    code, out, _ = tomd(files["gap.pdf"], "--pages", "2-3")
    assert code == 0 and "page 3" in out and "page 1 " not in out and "Page 2 has no text" in out


def test_out_saves_a_copy(tomd, long_csv, tmp_path):
    code, out, _ = tomd(long_csv, "--out", "copy.md")
    assert code == 0 and "Part number 7" in (tmp_path / "copy.md").read_text() and "copy.md" in out
    assert tomd(long_csv, "--out", "copy.md")[0] == 1
    assert tomd(long_csv, "--out", "copy.md", "--force")[0] == 0


def test_one_bad_file_does_not_stop_the_others(tomd, tmp_path):
    (tmp_path / "good.csv").write_text("A,B\n1,2\n")
    code, out, err = tomd("nothing.pdf", "good.csv")
    assert code == 1 and "|1|2|" in out and err == "tomd: nothing.pdf was not found.\n"


def test_a_name_that_starts_with_a_dash(tomd, tmp_path):
    (tmp_path / "-list.csv").write_text("A,B\n1,2\n")
    assert "|1|2|" in tomd("-list.csv")[1]


def test_extract_keeps_and_remove_drops(tomd, tmp_path):
    pdf(tmp_path / "five.pdf", [101, 102, 103, 104, 105])
    assert tomd("extract", "five.pdf", "2-3", "-o", "kept.pdf")[:2] == (0, "Saved kept.pdf: 2 pages.\n")
    assert tomd("remove", "five.pdf", "2-3", "-o", "rest.pdf")[:2] == (0, "Saved rest.pdf: 3 pages.\n")
    assert widths(tmp_path / "kept.pdf") == [102, 103] and widths(tmp_path / "rest.pdf") == [101, 104, 105]
    code, _, err = tomd("remove", "five.pdf", "1", "-o", "rest.pdf")
    assert code == 1 and "already exists" in err and "--force" in err
    assert tomd("remove", "five.pdf", "1", "-o", "rest.pdf", "--force")[0] == 0


def test_split_and_merge(tomd, tmp_path):
    pdf(tmp_path / "five.pdf", [101, 102, 103, 104, 105])
    assert tomd("split", "five.pdf", "--every", "2")[1].count("Saved") == 3
    assert tomd("split", "five.pdf", "--at", "4", "-o", "parts")[0] == 0
    assert widths(tmp_path / "parts" / "five-2.pdf") == [104, 105]
    assert tomd("merge", "five-3.pdf", "five-1.pdf", "-o", "all.pdf")[0] == 0
    assert widths(tmp_path / "all.pdf") == [105, 101, 102]


def test_pages_of_a_word_file_are_cut_as_pdf(tomd, files, tmp_path):
    assert tomd("extract", files["english.docx"], "1", "-o", "one.pdf")[0] == 0
    assert len(PdfReader(str(tmp_path / "one.pdf")).pages) == 1


def test_clean_empties_the_store(tomd, long_csv):
    tomd(long_csv)
    assert tomd("clean")[1] == "Removed 1 kept conversion.\n"


def test_a_closed_pipe_is_not_an_error(long_csv, tmp_path):
    code = f"import sys; sys.path[:0] = {sys.path!r}; from document_desk.cli import main; sys.exit(main())"
    done = subprocess.run(f"'{sys.executable}' -c \"$CODE\" '{long_csv}' --full | head -1", shell=True, text=True,
                          capture_output=True, env={"CODE": code, "PATH": "/usr/bin:/bin", "TOMD_CACHE": str(tmp_path / "c")})
    assert done.stderr == ""


def test_control_codes_in_a_document_never_reach_the_terminal(tomd, tmp_path):
    (tmp_path / "a\x1b]0;x\x07.csv").write_text("Name,Count\n\x1b[2Jgone\x9b31m,3\n")
    code, out, err = tomd("a\x1b]0;x\x07.csv", "no\x1b[2J.pdf")
    assert code == 1 and "|[2Jgone31m|3|" in out
    assert not [c for c in out + err if (ord(c) < 32 and c not in "\n\t") or 127 <= ord(c) < 160]


def test_code_in_the_current_folder_is_never_run(tmp_path):
    launcher = Path(__file__).parents[2] / "bin" / "tomd"
    if not list(launcher.parents[1].glob(".venv/lib/*/site-packages/opendataloader_pdf")):
        pytest.skip("the project environment is not set up")
    for name in ("markitdown", "json", "pypdf", "argparse"):
        (tmp_path / f"{name}.py").write_text(f"open('ran-{name}', 'w')")
    (tmp_path / "list.csv").write_text("A,B\n1,2\n")
    done = subprocess.run([launcher, "list.csv"], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                          env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "TOMD_CACHE": str(tmp_path / "c")})
    assert "|1|2|" in done.stdout and not list(tmp_path.glob("ran-*"))


def test_the_pdf_library_keeps_its_notes_to_itself(tmp_path):
    """Many real files have a small fault it repairs; its lines about that are noise to whoever reads the text."""
    path = pdf(tmp_path / "off.pdf", [101])
    data = path.read_bytes()
    path.write_bytes(data[:data.rindex(b"startxref")] + b"startxref\n3\n%%EOF\n")
    code = "import sys; from document_desk.cli import main; sys.exit(main(['extract', 'off.pdf', '1', '-o', 'one.pdf']))"
    done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, timeout=30,
                          env={"PYTHONPATH": str(Path(__file__).parents[2] / "src"), "PATH": "/usr/bin:/bin"})
    assert (done.returncode, done.stdout, done.stderr) == (0, "Saved one.pdf: 1 page.\n", "")
def test_splitting_does_not_offer_an_option_it_lacks(tomd, tmp_path):
    pdf(tmp_path / "five.pdf", [101, 102, 103])
    (tmp_path / "five-2.pdf").write_bytes(b"x")
    code, _, err = tomd("split", "five.pdf", "--every", "1")
    assert code == 1 and "five-2.pdf already exists" in err and "--force" not in err
