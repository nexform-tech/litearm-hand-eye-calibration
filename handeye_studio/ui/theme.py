"""Colour tokens, fonts and the application stylesheet."""

from __future__ import annotations

from PyQt5.QtGui import QColor, QFont, QFontDatabase

BG = "#080D13"
BG_DEEP = "#060A0F"
SURFACE = "#0F1721"
SURFACE_ALT = "#111C27"
SURFACE_HI = "#162230"
LINE = "#1E2B38"
LINE_HI = "#2A3948"
TEXT = "#E6EEF7"
TEXT_SOFT = "#BAC9D8"
MUTED = "#7F92A5"
MUTED_DIM = "#5A6B7C"
ACCENT = "#35D6C2"
ACCENT_HOVER = "#55E4D2"
ACCENT_DIM = "#1C6F67"
ACCENT_WASH = "#11312F"
BLUE = "#5A9CFF"
AMBER = "#F4B85A"
AMBER_WASH = "#2C2416"
RED = "#FF7070"
RED_WASH = "#2D191C"
GREEN = "#6EE7B7"
GREEN_WASH = "#122B26"

FONT_UI = "Noto Sans CJK SC"
FONT_MONO = "DejaVu Sans Mono"

STATUS_TONES = {
    "通过": (GREEN, GREEN_WASH),
    "误差超限": (AMBER, AMBER_WASH),
    "角点不足": (AMBER, AMBER_WASH),
    "已排除": (MUTED, "#18222C"),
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
    color: #E6EEF7;
    font-family: "__FONT__";
    font-size: 13px;
}
QMainWindow, QWidget#Root, QDialog {
    background: #080D13;
}
QFrame#Header {
    background: #0B1119;
    border-bottom: 1px solid #1E2B38;
}
QFrame#Footer {
    background: #090F16;
    border-top: 1px solid #17232F;
}
QFrame[card="true"] {
    background: #0F1721;
    border: 1px solid #1E2B38;
    border-radius: 12px;
}
QFrame[panel="true"] {
    background: #0C141D;
    border: 1px solid #1C2936;
    border-radius: 10px;
}
QFrame#Sidebar {
    background: #0A1017;
    border-right: 1px solid #192631;
}
QFrame#Divider {
    background: #22303D;
    max-width: 1px;
    min-width: 1px;
}
QFrame[step="true"] {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
}
QFrame[step="true"]:hover {
    background: #0E1720;
    border-color: #1B2834;
}
QFrame[step="true"][active="true"] {
    background: #101E26;
    border: 1px solid #24433F;
}
QLabel {
    background: transparent;
}
QLabel[kicker="true"] {
    color: #5E8D88;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 2px;
}
QLabel[title="true"] {
    color: #EAF2FA;
    font-size: 22px;
    font-weight: 700;
}
QLabel[section="true"] {
    color: #E6EEF7;
    font-size: 14px;
    font-weight: 600;
}
QLabel[muted="true"] {
    color: #7F92A5;
    font-size: 12px;
}
QLabel[dim="true"] {
    color: #5A6B7C;
    font-size: 11px;
}
QLabel[mono="true"] {
    font-family: "DejaVu Sans Mono";
    font-size: 12px;
}
QLabel[accent="true"] {
    color: #35D6C2;
}
QLabel[value="true"] {
    color: #F1F7FD;
    font-size: 26px;
    font-weight: 700;
}
QLabel[unit="true"] {
    color: #7F92A5;
    font-size: 11px;
}
QPushButton {
    background: #16212C;
    border: 1px solid #2A3947;
    border-radius: 8px;
    color: #DDE8F3;
    font-weight: 500;
    padding: 7px 14px;
    min-height: 20px;
}
QPushButton:hover {
    background: #1C2A37;
    border-color: #3A4C5D;
}
QPushButton:pressed {
    background: #121D27;
}
QPushButton[variant="primary"] {
    background: #35D6C2;
    border: 1px solid #35D6C2;
    color: #061410;
    font-weight: 700;
}
QPushButton[variant="primary"]:hover {
    background: #55E4D2;
    border-color: #55E4D2;
}
QPushButton[variant="primary"]:pressed {
    background: #27B9A8;
}
QPushButton[variant="ghost"] {
    background: transparent;
    border: 1px solid transparent;
    color: #8FA2B4;
}
QPushButton[variant="ghost"]:hover {
    background: #121D27;
    border-color: #22313E;
    color: #DDE8F3;
}
QPushButton[variant="danger"] {
    background: #2D191C;
    border: 1px solid #563039;
    color: #FF9B9B;
}
QPushButton[variant="danger"]:hover {
    background: #3A1E23;
    border-color: #70404A;
}
QPushButton[variant="small"] {
    padding: 4px 10px;
    min-height: 16px;
    font-size: 12px;
    border-radius: 7px;
}
QPushButton:disabled {
    background: #101822;
    border-color: #1B2732;
    color: #516170;
}
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: #8FA2B4;
    padding: 5px;
}
QToolButton:hover {
    background: #16222D;
    color: #E6EEF7;
}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #0A131C;
    border: 1px solid #233240;
    border-radius: 7px;
    color: #E6EEF7;
    padding: 6px 9px;
    min-height: 20px;
    selection-background-color: #1F6F66;
    selection-color: #F5FFFC;
}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {
    border-color: #34495B;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border: 1px solid #35D6C2;
    background: #0B1720;
}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    color: #5A6B7C;
    background: #0C131A;
    border-color: #1A2530;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #101A24;
    border: 1px solid #2A3A49;
    border-radius: 7px;
    padding: 4px;
    selection-background-color: #16413D;
    selection-color: #EDFFFC;
    outline: 0;
}
QSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 16px;
    background: transparent;
    border: 0;
}
QCheckBox {
    color: #AFC0D0;
    spacing: 7px;
    font-size: 12px;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 4px;
    border: 1px solid #344758;
    background: #0A131B;
}
QCheckBox::indicator:hover {
    border-color: #35D6C2;
}
QCheckBox::indicator:checked {
    background: #35D6C2;
    border-color: #35D6C2;
}
QTableWidget, QTableView {
    background: #0B131C;
    alternate-background-color: #0D1620;
    border: 1px solid #1D2A37;
    border-radius: 8px;
    gridline-color: #17232F;
    selection-background-color: #143B37;
    selection-color: #EFFFFC;
    color: #D6E2EE;
}
QTableWidget::item, QTableView::item {
    padding: 4px 8px;
    border: none;
}
QTableWidget::item:selected, QTableView::item:selected {
    background: #143B37;
    color: #F2FFFC;
}
QHeaderView::section {
    background: #0E1822;
    color: #75899C;
    border: none;
    border-bottom: 1px solid #22303C;
    padding: 7px 8px;
    font-size: 11px;
    font-weight: 600;
}
QTableCornerButton::section {
    background: #0E1822;
    border: none;
}
QTabWidget::pane {
    background: transparent;
    border: none;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: #7F92A5;
    padding: 7px 13px;
    margin-right: 3px;
    border: 1px solid transparent;
    border-radius: 7px;
    font-size: 12px;
}
QTabBar::tab:hover {
    color: #C4D2E0;
    background: #121D27;
}
QTabBar::tab:selected {
    color: #35D6C2;
    background: #102522;
    border-color: #1D4A45;
    font-weight: 600;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #2A3947;
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #3A4C5D;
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
    background: #2A3947;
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
    background: #14212C;
}
QProgressBar {
    background: #0B141D;
    border: 1px solid #22303D;
    border-radius: 5px;
    text-align: center;
    color: #9FB1C2;
    font-size: 10px;
    max-height: 8px;
}
QProgressBar::chunk {
    background: #35D6C2;
    border-radius: 4px;
}
QToolTip {
    background: #15222E;
    color: #E6EEF7;
    border: 1px solid #344758;
    border-radius: 6px;
    padding: 6px 8px;
}
QMenu {
    background: #101A24;
    border: 1px solid #2A3A49;
    border-radius: 8px;
    padding: 5px;
}
QMenu::item {
    padding: 7px 22px 7px 12px;
    border-radius: 5px;
}
QMenu::item:selected {
    background: #173B37;
}
QMessageBox {
    background: #0F1721;
}
QFileDialog {
    background: #0F1721;
}
"""
