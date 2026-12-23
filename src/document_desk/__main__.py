"""The window: python -m document_desk [FILE]"""
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from . import settings
from .config import APP_NAME
from .ui import icons
from .ui.window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("document-desk")
    app.setWindowIcon(icons.app_icon())
    win = MainWindow(settings.load())
    room = app.primaryScreen().availableGeometry()
    win.resize(min(1320, room.width()), min(860, room.height() - 40))
    win.show()
    if len(sys.argv) > 1:
        win.open_file(Path(sys.argv[1]))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
