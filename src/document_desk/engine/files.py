"""Saving files so that a full disk, a crash or a link in the way never costs what was there."""
from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO


def replace(dst: Path, write: Callable[[BinaryIO], object]) -> None:
    """Writes beside dst and moves into place: dst is either what it was or the whole new file. A link there
    is replaced, not followed."""
    mode = dst.stat().st_mode & 0o777 if dst.exists() else 0o666 & ~_umask()
    fd, name = tempfile.mkstemp(prefix=".", suffix=".part", dir=dst.parent)
    half = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            write(stream)
        half.chmod(mode)
        half.replace(dst)
    except BaseException:
        half.unlink(missing_ok=True)
        raise


def stamp(path: Path) -> tuple[int, int] | None:
    """Changes when the file does; None when there is no file."""
    try:
        now = path.stat()
        return now.st_mtime_ns, now.st_size
    except OSError:
        return None


def _umask() -> int:
    """Read, not changed for a moment to see it: other threads may be creating files."""
    status = Path("/proc/self/status").read_text()
    return int(re.search(r"(?m)^Umask:\s*([0-7]+)", status)[1], 8)
