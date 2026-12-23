# Architecture

```text
bin/tomd, bin/document-desk    Launchers; set the environment up when it is missing
src/document_desk/
  cli.py                       The tomd command
  engine/                      No window code; every function raises DocError with one plain sentence
    convert.py                 Which converter a file goes to
    pdf.py                     opendataloader-pdf, page marks, repeated headers, the missing-words check
    arabic.py                  Arabic back into reading order: relabel() before the engine, tidy() after it
    office.py                  Word, PowerPoint, HTML, EPUB with MarkItDown; old formats through an office program
    sheets.py                  Excel and CSV as tables
    pages.py                   PDF pages as a list of PageRef, written by one function
    document.py                The open document: that list, with undo
    store.py                   Kept conversions, copies, outlines
    files.py                   Saving in place without risking the old file
  ui/                          The window (PySide6)
    window.py                  Opening, saving, background work, sidebar
    pages_view.py, page_grid.py, markdown_view.py
    theme.py, icons.py, widgets.py    The look shared with the other tools
packaging/                     Icon sizes, and a Qt library Ubuntu leaves out
tests/desk/                    make.py makes the documents the tests read
```

## Rules

- `engine/` never imports `ui/` or Qt.
- Documents are untrusted: office programs run without network, with macros and links off; file names and text never
  reach the terminal or a question box as control codes or HTML.
- The PDF engine starts Java, limited to 1 GB, and one conversion runs at a time, so a small laptop does not run out
  of memory.
- The window works on private copies, off its own thread, through `MainWindow.run()`. Dialogs come in through `runners`,
  so the tests can answer them.
- A change that makes conversions come out differently raises `store.VERSION`, which drops the kept ones.
