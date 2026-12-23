"""Saving in place."""
import os

import pytest

from document_desk.engine import files


def test_a_new_file_gets_the_usual_rights_without_touching_those_of_other_work(tmp_path, monkeypatch):
    """Changing the umask to read it would change it for every thread that is writing a file just then."""
    before = os.umask(0o027)
    try:
        with monkeypatch.context() as m:
            m.setattr(os, "umask", lambda _mask: pytest.fail("the umask was changed"))
            files.replace(tmp_path / "new.md", lambda out: out.write(b"x"))
    finally:
        os.umask(before)
    assert (tmp_path / "new.md").stat().st_mode & 0o777 == 0o640


def test_a_failed_save_leaves_the_old_file_and_no_rest(tmp_path):
    old = tmp_path / "old.md"
    old.write_text("old")

    def full(out):
        out.write(b"half")
        raise OSError(28, "No space left on device")
    with pytest.raises(OSError, match="No space"):
        files.replace(old, full)
    assert old.read_text() == "old" and [p.name for p in tmp_path.iterdir()] == ["old.md"]
