"""Kept conversions, the outline and the token estimate."""
import os
import stat
import time

import pytest

from document_desk.engine import convert as converter
from document_desk.engine import store
from document_desk.errors import DocError


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setenv("TOMD_CACHE", str(tmp_path / "cache"))
    return tmp_path / "cache"


@pytest.fixture
def sheet(tmp_path):
    path = tmp_path / "list.csv"
    path.write_text("Name,Count\nBoard,3\n")
    return path


@pytest.fixture
def runs(monkeypatch):
    """How many times a document was really converted."""
    made, real = [], converter.convert
    monkeypatch.setattr(store, "convert", lambda *a, **k: (made.append(a[0].name), real(*a, **k))[1])
    return made


def test_a_document_is_converted_once_even_under_a_new_name(cache, sheet, runs):
    first = store.get(sheet)
    copy = sheet.rename(sheet.with_name("renamed.csv"))
    second = store.get(copy)
    assert (first.fresh, second.fresh, runs) == (True, False, ["list.csv"])
    assert second.markdown == first.markdown == second.path.read_text()


def test_a_changed_document_converts_again(cache, sheet, runs):
    store.get(sheet)
    sheet.write_text("Name,Count\nBoard,4\n")
    assert "4" in store.get(sheet).markdown and len(runs) == 2


def test_what_is_known_about_a_document_is_kept(cache, files):
    first, second = store.get(files["gap.pdf"]), store.get(files["gap.pdf"])
    assert not second.fresh and second.info == first.info and second.info.empty == [2]


def test_chosen_pages_are_kept_apart_from_the_whole(cache, files):
    whole, part = store.get(files["gap.pdf"]), store.get(files["gap.pdf"], [0])
    assert part.fresh and part.path != whole.path and len(part.markdown) < len(whole.markdown)


def test_only_the_owner_can_read_kept_files(cache, files):
    entry = store.get(files["arabic.docx"])
    for path in [cache, *cache.rglob("*")]:
        assert stat.S_IMODE(path.stat().st_mode) == (0o700 if path.is_dir() else 0o600), path
    assert list(entry.path.parent.glob("images/*"))


def test_a_failed_conversion_leaves_nothing(cache, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.7\nno")
    with pytest.raises(DocError):
        store.get(bad)
    assert [p.name for p in cache.iterdir() if p.is_dir()] == []


def test_entries_unused_for_thirty_days_go(cache, sheet, tmp_path):
    old = store.get(sheet).path.parent
    for name, days in (("a", 29), ("b", 31)):
        other = tmp_path / f"{name}.csv"
        other.write_text(name)
        kept = store.get(other).path.parent
        then = time.time() - days * 86400
        os.utime(kept / "info.json", (then, then))
    assert store.clean(30) == 1 and old.exists()
    assert store.clean() == 2 and not old.exists()


def test_using_an_entry_makes_it_young_again(cache, sheet):
    info = store.get(sheet).path.parent / "info.json"
    os.utime(info, (0, 0))
    store.get(sheet)
    assert store.clean(30) == 0


def test_a_saved_copy_brings_its_pictures(cache, files, tmp_path):
    out = store.save_copy(store.get(files["arabic.docx"]), tmp_path / "my notes.md")
    link = out.read_text().split("](")[1].split(")")[0]
    assert link == "my%20notes-images/picture-1.png" and (tmp_path / "my notes-images" / "picture-1.png").is_file()
    with pytest.raises(DocError, match="already exists"):
        store.save_copy(store.get(files["arabic.docx"]), out)


def test_the_outline_gives_line_numbers():
    assert store.outline("# One\n\ntext\n## Two\n#hash\n") == [(1, "# One"), (4, "## Two")]


def test_a_long_outline_drops_the_deepest_headings_first():
    text = "\n".join(f"# {i}\n" + "\n".join(f"## {i}.{j}" for j in range(9)) for i in range(10))
    assert [h for _, h in store.outline(text, limit=20)] == [f"# {i}" for i in range(10)]
    assert len(store.outline("\n".join(f"# {i}" for i in range(99)), limit=20)) == 20


def test_without_headings_the_outline_is_the_pages():
    text = "<!-- page 1 -->\n\nFirst words here\n\n<!-- page 2 -->\n\nOther words"
    assert store.outline(text) == [(1, "page 1: First words here"), (5, "page 2: Other words")]


def test_token_estimates_are_rounded_and_count_arabic_heavier():
    assert store.about_tokens("word " * 4000) % 100 == 0
    assert store.about_tokens("كلمة " * 1000) > store.about_tokens("word " * 1000)


def test_a_link_in_the_way_is_never_followed(files, tmp_path):
    entry = store.get(files["arabic.docx"])
    for name in ("precious.txt", "precious.png"):
        (tmp_path / name).write_text("keep me")
    note, pictures = tmp_path / "notes.md", tmp_path / "notes-images"
    note.symlink_to(tmp_path / "precious.txt")
    pictures.mkdir()
    (pictures / "picture-1.png").symlink_to(tmp_path / "precious.png")
    assert store.in_the_way(entry, note) == [note, pictures]
    store.save_copy(entry, note, force=True)
    assert not note.is_symlink() and "picture-1.png" in note.read_text()
    assert [(tmp_path / n).read_text() for n in ("precious.txt", "precious.png")] == ["keep me", "keep me"]
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "more-images").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(DocError, match="more-images"):
        store.save_copy(entry, tmp_path / "more.md", force=True)
    assert not (tmp_path / "more.md").exists() and not list((tmp_path / "elsewhere").iterdir())
    dangling = tmp_path / "dangling.md"
    dangling.symlink_to(tmp_path / "nowhere.md")
    with pytest.raises(DocError, match="already exists"):
        store.save_copy(entry, dangling)


def test_the_kept_text_ends_its_last_line(files):
    """Without it, tools that read by line number skip the last paragraph."""
    entry = store.get(files["english.docx"])
    assert entry.path.read_text().endswith("\n") and not entry.path.read_text().endswith("\n\n")


@pytest.mark.parametrize(("text", "tokens"), [("The team reads the whole report before the meeting. " * 100, 1900),
                                              ("يقرأ الفريق التقرير كاملا قبل الاجتماع. " * 100, 2700)])
def test_the_size_is_not_told_too_small(text, tokens):
    """Measured in real sessions: about 2.7 letters of English a token, and 0.8 tokens for a letter of Arabic."""
    assert tokens * 0.85 <= store.about_tokens(text) <= tokens * 1.15


def test_what_a_killed_conversion_left_is_removed(files):
    """It can hold pictures from a private document."""
    store.root().mkdir(parents=True)
    for name in ("new-one", "new-two"):
        (store.root() / name / "images").mkdir(parents=True)
    store.get(files["english.docx"])
    assert not list(store.root().glob("new-*"))
    (store.root() / "new-three").mkdir()
    store.clean()
    assert not list(store.root().glob("new-*"))


def test_cleaning_leaves_a_conversion_that_is_running_alone(files):
    store.root().mkdir(parents=True)
    (store.root() / "new-running").mkdir()
    with store._one_at_a_time():
        store.clean()
        assert (store.root() / "new-running").exists()


def test_a_folder_that_cannot_be_written_is_said_in_one_line(files, tmp_path, monkeypatch):
    (tmp_path / "file").write_text("in the way")
    monkeypatch.setenv("TOMD_CACHE", str(tmp_path / "file" / "kept"))
    with pytest.raises(DocError, match="cannot be kept"):
        store.get(files["english.docx"])
