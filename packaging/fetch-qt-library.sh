#!/usr/bin/env bash
# Qt cannot open a window on X11 without libxcb-cursor. When the system lacks it, put a private copy from
# Ubuntu's own archive next to the Python environment; no root needed.
# The system-wide fix is: sudo apt install libxcb-cursor0
set -eu
REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
LIB="$REPO/.venv/extra-lib"
if /sbin/ldconfig -p | grep -q libxcb-cursor.so.0 || [ -e "$LIB/libxcb-cursor.so.0" ]; then exit 0; fi
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
apt-get download libxcb-cursor0 >/dev/null 2>&1
dpkg-deb -x libxcb-cursor0_*.deb x
mkdir -p "$LIB"
cp -a x/usr/lib/*/libxcb-cursor.so* "$LIB/"
