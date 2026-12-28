"""Colour tokens, fonts and the application stylesheet."""

from __future__ import annotations

from PyQt5.QtGui import QColor, QFont, QFontDatabase

BG = "#F6F7F9"
BG_DEEP = "#F6F7F9"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F1F4F9"
SURFACE_HI = "#F1F4F9"
LINE = "#E4E9F0"
LINE_HI = "#CBD5E1"
TEXT = "#17212F"
TEXT_SOFT = "#3C4A5C"
MUTED = "#46596F"
MUTED_DIM = "#5D6B7D"
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D4ED8"
ACCENT_DIM = "#2563EB"
ACCENT_WASH = "#EAF2FF"
BLUE = "#2563EB"
ROTATION = "#7354C5"
AMBER = "#8A6410"
AMBER_WASH = "#FFF7E2"
RED = "#C62B30"
RED_WASH = "#FDECEC"
GREEN = "#137A44"
GREEN_WASH = "#EAF7EF"

FONT_UI = "Noto Sans CJK SC"
FONT_MONO = "DejaVu Sans Mono"

STATUS_TONES = {
    "通过": (GREEN, GREEN_WASH),
    "误差超限": (AMBER, AMBER_WASH),
    "角点不足": (AMBER, AMBER_WASH),
    "已排除": (MUTED, "#F1F4F9"),
    "未检测": (RED, RED_WASH),
}


def ui_font(size: int = 13, weight: int = 400) -> QFont:
    font = QFont(FONT_UI, size)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def mono_font(size: int = 12, weight: int = 400) -> QFont:
    font = QFont(FONT_MONO, size)
    font.setPixelSize(size)
    font.setWeight(weight)
    font.setStyleHint(QFont.Monospace)
    return font


def color(hex_value: str, alpha: int | None = None) -> QColor:
    c = QColor(hex_value)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def available_font_family(preferred: str = FONT_UI) -> str:
    families = set(QFontDatabase().families())
    for candidate in (preferred, "Source Han Sans SC", "WenQuanYi Micro Hei", "Arial"):
        if candidate in families:
            return candidate
    return "Sans Serif"


def apply_theme(app) -> None:
    app.setStyle("Fusion")
    family = available_font_family()
    app.setFont(ui_font(13))
    app.setStyleSheet(STYLESHEET.replace("__FONT__", family))


STYLESHEET = """
* {
    outline: none;
}
QWidget {
    color: #17212F;
    font-family: "__FONT__";
    font-size: 13px;
}
QMainWindow, QWidget#Root, QDialog {
    background: #F6F7F9;
}
QFrame#Header {
    background: #FFFFFF;
    border-bottom: 1px solid #E4E9F0;
}
QFrame#Footer {
    background: #FFFFFF;
    border-top: 1px solid #E4E9F0;
}
QFrame[card="true"] {
    background: #FFFFFF;
    border: 1px solid #E4E9F0;
    border-radius: 12px;
}
QFrame[panel="true"] {
    background: #F4F7FB;
    border: 1px solid #E4E9F0;
    border-radius: 10px;
}
QFrame#Sidebar {
    background: #F4F7FB;
    border-right: 1px solid #E4E9F0;
}
QFrame#Divider {
    background: #E4E9F0;
    max-width: 1px;
    min-width: 1px;
}
QFrame[step="true"] {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
}
QFrame[step="true"]:hover {
    background: #F4F7FB;
    border-color: #F4F7FB;
}
QFrame[step="true"][active="true"] {
    background: #EAF2FF;
    border: 1px solid #CDDCFA;
}
QLabel {
    background: transparent;
}
QLabel[kicker="true"] {
    color: #46596F;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 2px;
}
QLabel[title="true"] {
    color: #17212F;
    font-size: 22px;
    font-weight: 700;
}
QLabel[section="true"] {
    color: #17212F;
    font-size: 14px;
    font-weight: 600;
}
QLabel[muted="true"] {
    color: #46596F;
    font-size: 12px;
}
QLabel[dim="true"] {
    color: #5D6B7D;
    font-size: 11px;
}
QLabel[mono="true"] {
    font-family: "DejaVu Sans Mono";
    font-size: 12px;
}
QLabel[accent="true"] {
    color: #2563EB;
}
QLabel[value="true"] {
    color: #17212F;
    font-size: 26px;
    font-weight: 700;
}
QLabel[unit="true"] {
    color: #46596F;
    font-size: 11px;
}
QPushButton {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 8px;
    color: #17212F;
    font-weight: 500;
    padding: 7px 14px;
    min-height: 20px;
}
QPushButton:hover {
    background: #F4F7FB;
    border-color: #94A3B8;
}
QPushButton:pressed {
    background: #F4F7FB;
}
QPushButton[variant="primary"] {
    background: #2563EB;
    border: 1px solid #2563EB;
    color: #FFFFFF;
    font-weight: 700;
}
QPushButton[variant="primary"]:hover {
    background: #1D4ED8;
    border-color: #1D4ED8;
}
QPushButton[variant="primary"]:pressed {
    background: #1E40AF;
}
QPushButton[variant="ghost"] {
    background: transparent;
    border: 1px solid transparent;
    color: #46596F;
}
QPushButton[variant="ghost"]:hover {
    background: #F4F7FB;
    border-color: #C3CBD6;
    color: #17212F;
}
QPushButton[variant="danger"] {
    background: #FDECEC;
    border: 1px solid #F3C9CA;
    color: #C62B30;
}
QPushButton[variant="danger"]:hover {
    background: #FADADA;
    border-color: #F3C9CA;
}
QPushButton[variant="small"] {
    padding: 4px 10px;
    min-height: 16px;
    font-size: 12px;
    border-radius: 7px;
}
QPushButton:disabled {
    background: #F1F4F9;
    border-color: #F4F7FB;
    color: #6B7787;
}
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: #46596F;
    padding: 5px;
}
QToolButton:hover {
    background: #F4F7FB;
    color: #17212F;
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 7px;
    color: #17212F;
    padding: 6px 9px;
    min-height: 20px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {
    border-color: #94A3B8;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #2563EB;
    background: #FFFFFF;
}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    color: #5D6B7D;
    background: #F4F7FB;
    border-color: #F4F7FB;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1px solid #C3CBD6;
    border-radius: 7px;
    padding: 4px;
    selection-background-color: #EAF2FF;
    selection-color: #1D4ED8;
    outline: 0;
}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 16px;
    background: transparent;
    border: 0;
}
QCheckBox {
    color: #3C4A5C;
    spacing: 7px;
    font-size: 12px;
}
QTableWidget, QTableView {
    background: #FFFFFF;
    alternate-background-color: #F4F7FB;
    border: 1px solid #E4E9F0;
    border-radius: 8px;
    gridline-color: #E4E9F0;
    selection-background-color: #EAF2FF;
    selection-color: #1D4ED8;
    color: #3C4A5C;
}
QTableWidget::item, QTableView::item {
    padding: 4px 8px;
    border: none;
}
QTableWidget::item:selected, QTableView::item:selected {
    background: #EAF2FF;
    color: #1D4ED8;
}
QHeaderView::section {
    background: #F4F7FB;
    color: #5D6B7D;
    border: none;
    border-bottom: 1px solid #E4E9F0;
    padding: 7px 8px;
    font-size: 11px;
    font-weight: 600;
}
QTableCornerButton::section {
    background: #F4F7FB;
    border: none;
}
QTabWidget::pane {
    background: transparent;
    border: none;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: #46596F;
    padding: 7px 13px;
    margin-right: 3px;
    border: 1px solid transparent;
    border-radius: 7px;
    font-size: 12px;
}
QTabBar::tab:hover {
    color: #3C4A5C;
    background: #F4F7FB;
}
QTabBar::tab:selected {
    color: #2563EB;
    background: #EAF2FF;
    border-color: #CDDCFA;
    font-weight: 600;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollArea > QWidget > QWidget {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
    height: 0px;
}
QScrollBar:horizontal {
    background: transparent;
    height: 9px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 4px;
    min-width: 28px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none;
    width: 0px;
}
QSplitter::handle {
    background: transparent;
}
QSplitter::handle:hover {
    background: #F4F7FB;
}
QProgressBar {
    background: #F4F7FB;
    border: 1px solid #E4E9F0;
    border-radius: 5px;
    text-align: center;
    color: #46596F;
    font-size: 11px;
    max-height: 8px;
}
QProgressBar::chunk {
    background: #2563EB;
    border-radius: 4px;
}
QToolTip {
    background: #FFFFFF;
    color: #17212F;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 8px;
}
QMenu {
    background: #FFFFFF;
    border: 1px solid #C3CBD6;
    border-radius: 8px;
    padding: 5px;
}
QMenu::item {
    padding: 7px 22px 7px 12px;
    border-radius: 5px;
}
QMenu::item:selected {
    background: #EAF2FF;
}
QMessageBox {
    background: #FFFFFF;
}
QFileDialog {
    background: #FFFFFF;
}
"""
