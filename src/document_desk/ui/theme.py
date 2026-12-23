"""Design tokens and the Qt stylesheet: the same panels and type as Laptop Doctor, with this tool's red."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str
    sidebar: str
    surface: str
    surface2: str
    border: str
    text: str
    muted: str
    faint: str
    accent: str             # filled buttons and bars, under white text
    accent_soft: str        # accent as text or line on the background
    selected: str           # a chosen tile or row
    ok: str
    warn: str
    fail: str


DARK = Palette("dark", bg="#0b0f14", sidebar="#0f141b", surface="#141a22", surface2="#1a212b", border="#232c38",
               text="#e6edf3", muted="#8b98a8", faint="#647080", accent="#cf2545", accent_soft="#ff8fa3",
               selected="#3a1a23", ok="#3fb950", warn="#e3a008", fail="#ff7b72")
LIGHT = Palette("light", bg="#f4f6f9", sidebar="#ebeff4", surface="#ffffff", surface2="#f6f8fb", border="#d5dce5",
                text="#17202b", muted="#5b6878", faint="#77828f", accent="#c01f3f", accent_soft="#b01c39",
                selected="#fde8ec", ok="#1a7f37", warn="#946200", fail="#cf222e")

MIDDLE = Qt.TextElideMode.ElideMiddle
current: Palette = DARK


def use(dark: bool) -> Palette:
    global current
    current = DARK if dark else LIGHT
    return current


def stylesheet(p: Palette) -> str:
    return f"""
* {{ font-family: "Ubuntu Sans", "Ubuntu", sans-serif; font-size: 10pt; color: {p.text}; }}
QMainWindow, QDialog, QWidget#root, QWidget#page {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; padding: 5px 8px; }}

QFrame#sidebar {{ background: {p.sidebar}; border: none; border-right: 1px solid {p.border}; }}
QLabel#brand {{ font-size: 13pt; font-weight: 800; }}
QLabel#small {{ color: {p.muted}; font-size: 9pt; }}
QPushButton#nav {{ text-align: left; padding: 9px 12px; border: none; border-left: 3px solid transparent;
    border-radius: 9px; color: {p.muted}; font-weight: 600; background: transparent; }}
QPushButton#nav:hover {{ background: {p.surface2}; color: {p.text}; }}
QPushButton#nav:checked {{ background: {p.surface2}; color: {p.text}; border-left: 3px solid {p.accent_soft}; }}

QLabel#title {{ font-size: 19pt; font-weight: 800; }}
QLabel#section {{ font-size: 11pt; font-weight: 700; }}
QLabel#muted {{ color: {p.muted}; }}
QFrame#card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 14px; }}

QPushButton {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 8px; padding: 7px 14px;
    font-weight: 600; }}
QPushButton:hover, QPushButton:focus {{ border-color: {p.accent_soft}; }}
QPushButton:pressed {{ background: {p.border}; }}
QPushButton:disabled {{ color: {p.faint}; border-color: {p.border}; }}
QPushButton#primary {{ background: {p.accent}; border: 1px solid {p.accent}; color: #ffffff; }}
QPushButton#primary:hover, QPushButton#primary:focus {{ border-color: {p.text}; }}
QPushButton#primary:disabled {{ background: {p.border}; border-color: {p.border}; color: {p.muted}; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {p.muted}; padding: 5px 8px; }}
QFrame#sidebar QPushButton#ghost {{ text-align: left; padding: 7px 12px; }}
QPushButton#ghost:hover, QPushButton#ghost:focus {{ color: {p.accent_soft}; }}

QSpinBox, QTextEdit {{ background: {p.surface2}; border: 1px solid {p.border}; border-radius: 8px;
    selection-background-color: {p.accent}; selection-color: #ffffff; }}
QSpinBox {{ padding: 6px 10px; }}
QTextEdit {{ padding: 6px; }}
QSpinBox:focus, QTextEdit:focus {{ border-color: {p.accent_soft}; }}

QLabel#fail {{ color: {p.fail}; }}
QPushButton#recent {{ text-align: left; padding: 6px 12px; border: 1px solid transparent; border-radius: 8px;
    color: {p.muted}; font-weight: 400; background: transparent; }}
QPushButton#recent:hover, QPushButton#recent:focus {{ background: {p.surface2}; color: {p.text}; }}
QSplitter::handle {{ background: transparent; }}
QRadioButton {{ spacing: 8px; }}
QRadioButton:disabled {{ color: {p.faint}; }}

QListWidget {{ background: transparent; border: none; outline: none; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p.faint}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
