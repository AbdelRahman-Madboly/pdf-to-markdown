"""Put the app icon into an icon theme at every size: render_icons.py <theme dir>

assets/document-desk.png is the .svg next to it drawn at 1024 px by Chrome; Qt does not draw its shadows:
  google-chrome --headless=new --default-background-color=00000000 --window-size=1024,1024 \
    --screenshot=assets/document-desk.png assets/document-desk.svg
"""
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

ART = Path(__file__).resolve().parent.parent / "assets" / "document-desk.png"
NAME = "mytools-pdf-to-markdown"

if __name__ == "__main__":
    art = QImage(str(ART))
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        out = Path(sys.argv[1]) / f"{size}x{size}" / "apps" / f"{NAME}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        small = art.scaled(size, size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        if small.isNull() or not small.save(str(out)):
            sys.exit(f"could not write {out}")
