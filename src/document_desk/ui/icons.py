"""Line icons on a 24 px grid, tinted with the current theme when drawn."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..config import APP_ICON, ICON_NAME
from . import theme

BUTTON = QSize(22, 17)

PATHS = {
    "pages": '<rect x="3" y="3" width="8" height="10" rx="1.5"/><rect x="13" y="11" width="8" height="10" rx="1.5"/>'
             '<path d="M15 3h4a2 2 0 0 1 2 2v2M9 21H5a2 2 0 0 1-2-2v-2"/>',
    "save": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/>'
            '<line x1="12" y1="15" x2="12" y2="3"/>',
    "cut": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><line x1="20" y1="4" x2="8.1" y2="15.9"/>'
           '<line x1="14.5" y1="14.5" x2="20" y2="20"/><line x1="8.1" y1="8.1" x2="12" y2="12"/>',
    "some": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="9 14.5 11.3 17 15.5 12"/>',
    "split": '<path d="M12 3v18" stroke-dasharray="3 3"/><polyline points="7 8 3 12 7 16"/><polyline points="17 8 21 12 17 16"/>',
    "add": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
           '<line x1="12" y1="11" x2="12" y2="18"/><line x1="8.5" y1="14.5" x2="15.5" y2="14.5"/>',
    "left": '<path d="M3 12a9 9 0 1 0 2.6-6.4"/><polyline points="3 3 3 9 9 9"/>',
    "right": '<path d="M21 12a9 9 0 1 1-2.6-6.4"/><polyline points="21 3 21 9 15 9"/>',
    "undo": '<path d="M4 9h10a6 6 0 0 1 0 12H9"/><polyline points="8 4 3 9 8 14"/>',
    "copy": '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
    "theme": '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
    "smaller": '<line x1="6" y1="12" x2="18" y2="12"/>',
    "larger": '<line x1="6" y1="12" x2="18" y2="12"/><line x1="12" y1="6" x2="12" y2="18"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>'
            '<line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/>',
    "check": '<polyline points="20 6 9 17 4 12"/>',
}


def pixmap(name: str, color: str, size: int = 18, ratio: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" color="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, role: str = "text") -> QIcon:
    """For a button: role is a colour of the current palette, or "white" for the filled ones. Drawn with
    some air on its right, which Qt leaves out between an icon and its text."""
    def drawn(color: str) -> QPixmap:
        mark = pixmap(name, color, BUTTON.height())
        out = QPixmap(BUTTON * 2)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        p.drawPixmap(0, 0, out.height(), out.height(), mark)
        p.end()
        out.setDevicePixelRatio(2)
        return out
    result = QIcon(drawn("#ffffff" if role == "white" else getattr(theme.current, role)))
    result.addPixmap(drawn(theme.current.faint), QIcon.Mode.Disabled)
    return result


def nav_icon(name: str) -> QIcon:
    out = QIcon(pixmap(name, theme.current.muted))
    out.addPixmap(pixmap(name, theme.current.accent_soft), QIcon.Mode.Normal, QIcon.State.On)
    return out


def app_icon() -> QIcon:
    return QIcon(str(APP_ICON)) if APP_ICON.exists() else QIcon.fromTheme(ICON_NAME)
