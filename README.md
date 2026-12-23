<div align="center">

<img src="docs/readme-icon.png" width="110" alt="Document Desk icon">

# Document Desk

**Read PDF, Word, Excel and PowerPoint files as Markdown in the terminal, and cut, split and join PDF pages in a window. Arabic comes out in reading order.**

[![CI](https://github.com/AbdelRahman-Madboly/pdf-to-markdown/actions/workflows/ci.yml/badge.svg)](https://github.com/AbdelRahman-Madboly/pdf-to-markdown/actions/workflows/ci.yml)
![Version](https://img.shields.io/badge/version-2.0.1-blue)
![License](https://img.shields.io/badge/license-MIT-blue)
![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Ubuntu-E95420?logo=ubuntu&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/UI-PySide6-41CD52?logo=qt&logoColor=white)
![Java](https://img.shields.io/badge/needs-Java%2017-ED8B00?logo=openjdk&logoColor=white)

[Install](#install) · [In the terminal](#in-the-terminal) · [In the window](#in-the-window) · [Arabic](#arabic) · [Security](#security) · [Limits](#limits)

<img src="docs/screenshots/01-pages.png" width="760" alt="The window with the pages of a PDF, two of them selected">

</div>

## Why Document Desk

Most converters turn a long document into one long text, and most of them return Arabic reversed. Document Desk
shows the size and the headings first, so only the part that is needed has to be read, keeps what it converted,
and puts Arabic back in reading order. The same engine sits behind a window for the everyday jobs on PDF pages.

It started as PDF to Markdown Converter, which is still here as version 1.

## Install

```bash
sudo apt install openjdk-17-jre poppler-utils libreoffice-writer bubblewrap
git clone https://github.com/AbdelRahman-Madboly/pdf-to-markdown.git
cd pdf-to-markdown
./install.sh
```

It needs [uv](https://docs.astral.sh/uv/) and no root of its own. The installer adds the `tomd` and `document-desk` commands
to `~/.local/bin`, a menu entry and a Desktop icon; both run from this folder, so run it again after moving the
folder. Old `.xls` and `.ppt` files also need OnlyOffice Desktop Editors.

## In the terminal

```bash
tomd report.pdf                       # size and headings; a short file is printed whole
tomd report.pdf --pages 3-7,10        # only these pages
tomd report.docx --full               # everything
tomd report.xlsx --out report.md      # a copy, with its pictures in report-images/

tomd extract report.pdf 3-7 -o part.pdf    # these pages as a new PDF
tomd remove report.pdf 2,5 -o short.pdf    # all but these pages
tomd split report.pdf --every 10 -o parts/ # or --at 4,9: a new file from each of these pages
tomd merge a.pdf b.docx -o both.pdf
tomd clean                                 # forget the kept conversions
```

It reads PDF, Word, Excel, PowerPoint, OpenDocument text, RTF, CSV, HTML and EPUB files.

## In the window

Open a file with **Open…**, by dropping it on the window, from **Recent**, or with "Open with" in Files.

| To do | How |
|---|---|
| Select pages | Click, Ctrl+click, Shift+click, or drag a box |
| Cut pages out | **Cut out** or Delete |
| Keep only some pages | Select them, **Save selected…** |
| Reorder | Drag them, or Alt+Left and Alt+Right |
| Turn | **Turn left**, **Turn right** |
| Split into files | **Split…**: every so many pages, or at the selected pages |
| Join files | **Add file…** puts another file after the selected page |
| Get the text | The **Markdown** page follows the pages as they are now |

The opened file never changes unless you save over it, and that asks first. Pages of a Word file are saved as PDF.

## Arabic

<img src="docs/screenshots/02-arabic-markdown.png" width="760" alt="An Arabic PDF as Markdown, read from the right">

<sub>Both screenshots show made-up documents.</sub>

PDF files store Arabic in many ways, and most converters return it reversed or with lam-alef swapped. `tomd` puts the
letters, lines, numbers, brackets and table columns back in reading order, and keeps English lines with Arabic names
the right way round. In tests against the Word originals, 98-100% of the words of PDFs made by Chrome and Word came out
right, and 93% for one made by LibreOffice. When more than 8% of the words look missing, or many are in pieces, it says so.

## Security

- **Your documents stay on your computer.** Nothing is uploaded and there is no account or telemetry. The network is
  used once, by the setup, to download the Python packages pinned in `uv.lock`.
- **Documents are treated as untrusted.** Word files are opened by LibreOffice without network (with bubblewrap), with
  macros off and links closed. Files that unpack to more than the memory holds are refused, and a PDF that never
  finishes is given up after five minutes.
- **A page that was cut is gone.** Links, bookmarks and form fields that lead to it are removed from the saved file, and
  so is what was typed in those fields.
- **Kept conversions are private.** They sit in `~/.cache/tomd`, readable by you only, for 30 days. `tomd clean` removes them.

Cutting pages is not redaction: text covered by a black box on a page you keep is still in the file.
To report a problem privately, see [SECURITY.md](SECURITY.md).

## Limits

- No text recognition: pages that are scans or pictures are listed, not read.
- A file locked with a password has to be saved without it first.
- Pictures that a Word file only links to stay missing, because it is opened without network.
- Dates, section numbers and ranges in Arabic text stay the way round they are printed, so "3-7 days" can read "7-3".
- Some PDFs, LibreOffice ones with justified lines above all, hold Arabic words in pieces. The Word file such a PDF came
  from reads better.
- Repeated page headers and footers are kept once, and `tomd` says how many it left out.
- Very large workbooks, from about 100 MB unpacked, are refused: save the sheet you need as CSV.
- Linux only, tested on Ubuntu.

## Develop

```bash
uv sync
uv run python -m pytest -q
```

The tests make their own documents, print them with Chrome and LibreOffice, and convert them for real. They run on every
push. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) says where things are.

## Built with

[opendataloader-pdf](https://github.com/opendataloader-project/opendataloader-pdf) (Apache-2.0),
[MarkItDown](https://github.com/microsoft/markitdown) (MIT), [pypdf](https://github.com/py-pdf/pypdf) (BSD),
[openpyxl](https://openpyxl.readthedocs.io) (MIT), [python-bidi](https://github.com/MeirKriheli/python-bidi) (LGPL),
[Qt for Python](https://doc.qt.io/qtforpython-6/) (LGPL). Keeping converted files is an idea from
[doc2md](https://github.com/luckmattos/doc2md).

## License

MIT, see [LICENSE](LICENSE).

## Author

Designed and built by **Abdel Rahman Mohamad EL-Sayed** ([@AbdelRahman-Madboly](https://github.com/AbdelRahman-Madboly)).
