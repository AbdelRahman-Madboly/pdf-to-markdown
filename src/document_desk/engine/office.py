"""Word, PowerPoint, web pages and e-books with MarkItDown; the old formats are brought up to date first."""
from __future__ import annotations

import base64
import binascii
import html
import re
import shutil
import subprocess
import tempfile
import unicodedata
import zipfile
from collections import Counter
from functools import cache
from pathlib import Path

from ..errors import DocError
from .convert import Converted, check_unpacked

ONLYOFFICE = Path("/opt/onlyoffice/desktopeditors/converter/x2t")
MODERN = {".doc": "docx", ".odt": "docx", ".rtf": "docx", ".ppt": "pptx", ".xls": "xlsx"}


# A document can link to pictures on somebody's server or carry macros. It is only being read here, so its links
# stay closed and its macros never run.
SAFE_PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" \
oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" \
oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" \
oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" \
oor:op="fuse"><value>0</value></prop></item>
</oor:items>
"""


@cache
def _no_network() -> tuple[str, ...]:
    """What to put before a command so that it has no network, or nothing when this system cannot do it."""
    wrap = ("bwrap", "--die-with-parent", "--unshare-net", "--dev-bind", "/", "/", "--")
    try:
        return wrap if subprocess.run([*wrap, "true"], capture_output=True, timeout=10).returncode == 0 else ()
    except (OSError, subprocess.TimeoutExpired):
        return ()


def with_libreoffice(src: Path, kind: str, out_dir: Path) -> Path:
    """Its own profile folder lets it run while LibreOffice is open on the desktop."""
    if not shutil.which("soffice"):                 # with bwrap in front its absence would look like a bad file
        raise DocError(f"{src.name} needs LibreOffice: sudo apt install libreoffice-writer")
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tomd-office-") as profile:
        (Path(profile) / "user").mkdir()
        (Path(profile) / "user" / "registrymodifications.xcu").write_text(SAFE_PROFILE, encoding="utf-8")
        try:
            subprocess.run([*_no_network(), "soffice", f"-env:UserInstallation={Path(profile).as_uri()}", "--headless",
                            "--convert-to", kind, "--outdir", str(out_dir), str(src.absolute())],
                           capture_output=True, timeout=180, check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            raise DocError(f"{src.name} is damaged or LibreOffice cannot open it.") from error
    made = out_dir / f"{src.stem}.{kind}"
    if not made.is_file():
        raise DocError(f"{src.name} is damaged or LibreOffice cannot open it.")
    return made


def modern(src: Path, out_dir: Path) -> Path:
    """An old format as its modern one. LibreOffice has only Writer here, so slides and sheets go through
    the converter that comes with OnlyOffice."""
    kind = MODERN[src.suffix.lower()]
    if kind == "docx":
        made = with_libreoffice(src, kind, out_dir)
        check_unpacked(made)
        return made
    if not ONLYOFFICE.is_file():
        raise DocError(f"{src.name}: this old format needs OnlyOffice. Save it as .{kind} and try again.")
    if not _no_network():                               # it has no setting of its own that keeps links closed
        raise DocError(f"{src.name}: this old format is opened without network only, and that needs bubblewrap: "
                       "sudo apt install bubblewrap")
    made = out_dir / f"{src.stem}.{kind}"
    try:
        subprocess.run([*_no_network(), str(ONLYOFFICE), str(src.absolute()), str(made)], cwd=ONLYOFFICE.parent,
                       capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        pass
    if not made.is_file() or not made.stat().st_size:
        raise DocError(f"{src.name} is damaged or cannot be opened.")
    check_unpacked(made)
    return made


def to_markdown(src: Path, out_dir: Path) -> Converted:
    with tempfile.TemporaryDirectory(prefix="tomd-") as tmp:
        source = modern(src, Path(tmp)) if src.suffix.lower() in MODERN else src
        text = _markitdown(source, src.name)
        text = re.sub(r"\n{3,}", "\n\n", _save_pictures(text, out_dir / "images")).strip()
        result = Converted(text)
        if source.suffix.lower() == ".pptx":
            result.count, result.unit = len(re.findall(r"^<!-- Slide number: \d+ -->$", text, re.M)), "slides"
            result.markdown = re.sub(r"^<!-- Slide number: (\d+) -->$", r"<!-- slide \1 -->", text, flags=re.M)
        elif source.suffix.lower() == ".docx" and (lost := _lost_words(source, text)) > 0.02:
            result.warnings.append(f"About {lost:.0%} of the words are missing here, probably from text boxes or shapes.")
    if not text:
        raise DocError(f"{src.name} has no text.")
    return result


def _markitdown(source: Path, name: str) -> str:
    from markitdown import MarkItDown, converters
    if source.suffix.lower() in {".docx", ".pptx", ".epub"} and not zipfile.is_zipfile(source):
        raise DocError(f"{name} is damaged or is not the format its name says.")      # else it is read as plain text
    try:
        # only the reader for this format: with all of them, a file it refuses is tried as an archive, a feed or plain text
        reader = MarkItDown(enable_builtins=False, enable_plugins=False)
        reader.register_converter({".docx": converters.DocxConverter, ".pptx": converters.PptxConverter,
                                   ".epub": converters.EpubConverter}.get(source.suffix.lower(), converters.HtmlConverter)())
        return reader.convert_local(str(source), keep_data_uris=True).text_content
    except Exception as error:                 # it wraps every library's own errors in its own
        raise DocError(f"{name} is damaged or is not the format its name says.") from error


def _save_pictures(text: str, folder: Path) -> str:
    """Pictures come embedded as text, thousands of letters each: save them as files and link those."""
    names: dict[bytes, str] = {}

    def link(m: re.Match) -> str:
        try:
            data = base64.b64decode(m["data"], validate=True)
        except (binascii.Error, ValueError):
            return ""
        if data in names:
            return ""
        kind = {"jpeg": "jpg", "svg+xml": "svg", "x-emf": "emf", "x-wmf": "wmf"}.get(m["kind"], m["kind"])
        names[data] = f"picture-{len(names) + 1}.{kind}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / names[data]).write_bytes(data)
        return f"![{' '.join(m['alt'].split())[:60]}](images/{names[data]})"
    return re.sub(r"!\[(?P<alt>[^\]]*)\]\(data:image/(?P<kind>[\w.+-]+);base64,(?P<data>[^)\s]*)[^)]*\)", link, text)


def _lost_words(docx: Path, text: str) -> float:
    """The share of the document's own words that did not make it into the Markdown."""
    with zipfile.ZipFile(docx) as archive:
        raw = archive.read("word/document.xml").decode("utf-8", "replace")
    raw = re.sub(r"<mc:Fallback>.*?</mc:Fallback>", "", raw, flags=re.S)          # a second copy of each shape
    lines = ("".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", p)) for p in raw.split("</w:p>"))
    source = _words(html.unescape("\n".join(lines)))
    return sum((source - _words(text)).values()) / max(1, sum(source.values()))


def _words(text: str) -> Counter:
    return Counter(re.findall(r"[^\W_]{2,}", unicodedata.normalize("NFKC", text)))
