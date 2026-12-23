"""tomd: a document as Markdown, its size and headings first; and PDF pages cut, split and joined."""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from .engine import pages as paging
from .engine import store
from .engine.convert import SUPPORTED, WORD, without_codes, word_to_pdf
from .engine.pdf import open_pdf
from .errors import DocError

SHORT = 2000                   # tokens: up to here the text is printed instead of an outline


def _count(n: int, unit: str) -> str:
    return f"{n:,} {unit[:-1] if n == 1 else unit}"


def _list(numbers: list[int]) -> str:
    shown = [str(n) for n in numbers[:20]]
    if len(numbers) > 20:
        shown.append(f"{len(numbers) - 20} more")
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"


def _show(name: str, args) -> None:
    src = Path(name)
    wanted = None
    if args.pages:
        store.check(src)
        wanted = paging.parse_ranges(args.pages, len(open_pdf(src).pages)) if src.suffix.lower() == ".pdf" else []
    entry = store.get(src, wanted)
    info, tokens = entry.info, store.about_tokens(entry.markdown)
    facts = [_count(info.count, info.unit)] if info.unit else []
    print(f"{without_codes(src.name)}: {', '.join([*facts, f'about {tokens:,} tokens'])}")
    if args.out:
        print(f"Saved {without_codes(str(store.save_copy(entry, Path(args.out), args.force)))}")
    else:
        print(f"Markdown: {entry.path}")
    if info.empty:
        word, verb = ("Page", "has") if len(info.empty) == 1 else ("Pages", "have")
        print(f"{word} {_list(info.empty)} {verb} no text (pictures or scans).")
    if info.repeats:
        print(f"Page headers and footers are kept once: {_count(info.repeats, 'repeats')} left out.")
    for warning in info.warnings:
        print(f"Note: {warning}")
    if args.full or (tokens <= SHORT and not args.out):
        print(f"\n{entry.markdown}")
    elif not args.out:
        for line, heading in store.outline(entry.markdown):
            print(f"{line:6}  {heading}")


def _pages_of(name: str, work: Path) -> list[paging.PageRef]:
    src = Path(name)
    store.check(src)
    if src.suffix.lower() in WORD:
        src = word_to_pdf(src, Path(tempfile.mkdtemp(dir=work)))
    elif src.suffix.lower() != ".pdf":
        raise DocError(f"{src.name}: only PDF and Word files have pages to cut.")
    return paging.refs(src)


def _change_pages(args, work: Path) -> None:
    if args.command == "merge":
        found = [ref for name in args.files for ref in _pages_of(name, work)]
    else:
        found = _pages_of(args.file, work)
    if args.command == "split":
        starts = (paging.starts_every(len(found), args.every) if args.every is not None
                  else paging.parse_ranges(args.at, len(found)))
        folder = Path(args.out) if args.out else Path(args.file).parent
        for path in paging.split(found, starts, folder, Path(args.file).stem):
            print(f"Saved {without_codes(str(path))}: {_count(len(paging.refs(path)), 'pages')}.")
        return
    if args.command in {"extract", "remove"}:
        chosen = paging.parse_ranges(args.pages, len(found))
        found = [found[i] for i in chosen] if args.command == "extract" else [
            ref for i, ref in enumerate(found) if i not in chosen]
    path = paging.write(found, Path(args.out), args.force)
    print(f"Saved {without_codes(str(path))}: {_count(len(found), 'pages')}.")


def _parser(command: str) -> argparse.ArgumentParser:
    if command == "show":
        p = argparse.ArgumentParser(prog="tomd", description=__doc__, epilog=(
            "other commands: tomd extract FILE 3-7 -o OUT | tomd remove FILE 3-7 -o OUT | "
            "tomd split FILE --every 5 | tomd split FILE --at 4,9 | tomd merge A B -o OUT | tomd clean. "
            f"Reads {' '.join(sorted(SUPPORTED))}"))
        p.add_argument("files", nargs="+", metavar="FILE")
        p.add_argument("--pages", help="only these pages of a PDF, such as 3-7,12")
        p.add_argument("--full", action="store_true", help="print the whole text, however long")
        p.add_argument("--out", metavar="FILE.md", help="also save the Markdown here")
        p.add_argument("--force", action="store_true", help="write over an existing file")
        return p
    p = argparse.ArgumentParser(prog=f"tomd {command}")
    if command == "merge":
        p.add_argument("files", nargs="+", metavar="FILE")
    elif command != "clean":
        p.add_argument("file", metavar="FILE")
    if command in {"extract", "remove"}:
        p.add_argument("pages", metavar="PAGES", help="such as 3-7,12")
    if command == "split":
        how = p.add_mutually_exclusive_group(required=True)
        how.add_argument("--every", type=int, metavar="N", help="a new file every N pages")
        how.add_argument("--at", metavar="PAGES", help="a new file from each of these pages")
        p.add_argument("-o", "--out", metavar="FOLDER", help="where the parts go, beside the file if not given")
    elif command != "clean":
        p.add_argument("-o", "--out", required=True, metavar="OUT.pdf")
        p.add_argument("--force", action="store_true", help="write over an existing file")
    return p


def _run(argv: list[str]) -> int:
    command = argv[0] if argv and argv[0] in {"extract", "remove", "split", "merge", "clean"} else "show"
    rest = argv if command == "show" else argv[1:]
    args = _parser(command).parse_args([f"./{a}" if a.startswith("-") and Path(a).is_file() else a for a in rest])
    args.command = command
    if command == "clean":
        print(f"Removed {_count(store.clean(), 'kept conversions')}.")
        return 0
    if command != "show":
        with tempfile.TemporaryDirectory(prefix="tomd-") as work:
            _change_pages(args, Path(work))
        return 0
    if args.out and len(args.files) > 1:
        raise DocError("--out takes one document at a time.")
    failed = 0
    for i, name in enumerate(args.files):
        if i:
            print()
        try:
            _show(name, args)
        except DocError as error:
            failed = _say(error)
    return failed


def _say(error: DocError) -> int:
    sys.stdout.flush()
    hint = " Add --force to write over it." if str(error).endswith("already exists.") else ""
    print(f"tomd: {without_codes(str(error))}{hint}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        code = _run(sys.argv[1:] if argv is None else argv)
        sys.stdout.flush()
        return code
    except DocError as error:
        return _say(error)
    except BrokenPipeError:                              # "tomd x | head" has read enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
