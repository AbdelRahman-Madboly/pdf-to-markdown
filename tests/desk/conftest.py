from concurrent.futures import ThreadPoolExecutor

import make
import pytest
from pypdf import PdfWriter


@pytest.fixture(scope="session")
def files(tmp_path_factory):
    """The documents most tests read, made once."""
    if not (make.CHROME and make.SOFFICE):
        pytest.skip("needs Chrome and LibreOffice")
    folder = tmp_path_factory.mktemp("files")
    made = {
        "arabic.docx": make.word_file(folder / "arabic.docx", make.ARABIC, rtl=True, picture=True),
        "english.docx": make.word_file(folder / "english.docx", make.ENGLISH),
    }
    with ThreadPoolExecutor(3) as pool:
        jobs = {f"office-{name}.pdf": pool.submit(make.save_as, folder / f"{name}.docx", "pdf", folder)
                for name in ("arabic", "english")}
        jobs["chrome-arabic.pdf"] = pool.submit(make.print_with_chrome, folder / "chrome-arabic.pdf", make.ARABIC, True)
        made |= {name: job.result() for name, job in jobs.items()}
    blank = PdfWriter()
    blank.append(str(made["office-english.pdf"]))
    blank.add_blank_page(300, 300)
    blank.append(str(made["office-english.pdf"]))
    made["gap.pdf"] = folder / "gap.pdf"
    blank.write(str(made["gap.pdf"]))
    return made


@pytest.fixture(autouse=True)
def _private_paths(tmp_path, monkeypatch):
    """No test reads or writes the real settings or the kept conversions."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("DOCUMENT_DESK_CONFIG", str(tmp_path / "config" / "settings.json"))
    monkeypatch.setenv("TOMD_CACHE", str(tmp_path / "kept"))
