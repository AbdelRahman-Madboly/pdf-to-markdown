#!/usr/bin/env bash
# Install (or update) Document Desk and the tomd command for the current user. No root needed; safe to run again.
# Both run from this folder: this adds the commands, the menu entry and the Desktop icon.
set -euo pipefail

REPO="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
BIN="$HOME/.local/bin"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
LAUNCHER="$DESKTOP_DIR/Document Desk.desktop"
say() { printf '==> %s\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Run as your normal user, not with sudo." >&2; exit 1; }
UV="$BIN/uv"; [ -x "$UV" ] || UV="$(command -v uv)" || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }
need() { command -v "$1" >/dev/null || echo "note: $1 is missing; $2: sudo apt install $3"; }
need java "PDF files cannot be converted" openjdk-17-jre
need pdftotext "PDF files cannot be converted" poppler-utils
need soffice "Word files cannot be opened in the window" libreoffice-writer
need bwrap "Word files are opened without the extra network block, and .xls and .ppt not at all" bubblewrap

say "Python environment"
(cd "$REPO" && "$UV" sync --quiet)
"$REPO/packaging/fetch-qt-library.sh" || echo "Could not fetch libxcb-cursor; run: sudo apt install libxcb-cursor0" >&2

say "Icon"
"$REPO/.venv/bin/python" "$REPO/packaging/render_icons.py" "$ICONS"
gtk-update-icon-cache -q -f -t "$ICONS" 2>/dev/null || true

say "Commands, menu entry and Desktop icon"
mkdir -p "$APPS" "$BIN"
ln -sfn "$REPO/bin/tomd" "$BIN/tomd"
ln -sfn "$REPO/bin/document-desk" "$BIN/document-desk"
# MimeType puts it under "Open with"; it does not become the program that opens these files on a double click.
cat > "$APPS/document-desk.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Document Desk
GenericName=PDF Pages
Comment=Open PDF and Word files, cut, split and reorder their pages, save them as Markdown
Exec="$REPO/bin/document-desk" %f
Icon=mytools-pdf-to-markdown
Terminal=false
Categories=Office;
Keywords=pdf;word;docx;cut;split;merge;pages;markdown;
MimeType=application/pdf;application/msword;application/vnd.openxmlformats-officedocument.wordprocessingml.document;
StartupNotify=true
StartupWMClass=Document Desk
DESKTOP
if [ -d "$DESKTOP_DIR" ]; then
  install -m 0755 "$APPS/document-desk.desktop" "$LAUNCHER"
  gio set "$LAUNCHER" metadata::trusted true 2>/dev/null || true    # GNOME opens only entries marked as trusted
fi

# What version 1 put there, and only if it is still that
OLD="$BIN/pdf-to-markdown-converter"
if grep -qs "$REPO/pdf_to_markdown_converter.py" "$OLD"; then
  for entry in "$APPS/pdf-to-markdown-converter.desktop" "$DESKTOP_DIR/PDF to Markdown Converter.desktop"; do
    if grep -qs "^Exec=$OLD\$" "$entry"; then rm -f "$entry"; fi
  done
  rm -f "$OLD"
fi
update-desktop-database -q "$APPS" 2>/dev/null || true
say "Done. Open Document Desk from the Desktop or the app menu; run tomd in a terminal."
