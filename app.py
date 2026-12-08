#!/usr/bin/env python3
"""HandEye Studio application entry point."""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

# Allow launching from any working directory.
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QApplication, QMessageBox

from handeye_studio.core.dataset import MODE_EYE_IN_HAND, normalize_mode
from handeye_studio.ui import theme
from handeye_studio.ui.main_window import MainWindow


def make_app_icon(size: int = 128) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    rect = pix.rect().adjusted(4, 4, -4, -4)
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0, QColor("#173A36"))
    grad.setColorAt(1, QColor("#0A141A"))
    p.setBrush(grad)
    p.setPen(QPen(QColor("#2C615A"), 2))
    p.drawRoundedRect(rect, 28, 28)
    p.setPen(QPen(QColor(theme.ACCENT), 6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    inset = size * 0.23
    length = size * 0.13
    for x, y, dx, dy in (
        (inset, inset, 1, 1),
        (size - inset, inset, -1, 1),
        (inset, size - inset, 1, -1),
        (size - inset, size - inset, -1, -1),
    ):
        p.drawLine(int(x), int(y + dy * length), int(x), int(y))
        p.drawLine(int(x), int(y), int(x + dx * length), int(y))
    p.setBrush(QColor("#0A1C1E"))
    p.setPen(QPen(QColor(theme.ACCENT), 3))
    p.drawEllipse(pix.rect().center(), int(size * 0.17), int(size * 0.17))
    p.setBrush(QColor(theme.ACCENT))
    p.setPen(Qt.NoPen)
    p.drawEllipse(pix.rect().center(), int(size * 0.055), int(size * 0.055))
    p.end()
    return QIcon(pix)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HandEye Studio — 手眼标定工作台")
    parser.add_argument("--dataset", help="启动后自动载入的数据集文件夹或 manifest")
    parser.add_argument(
        "--mode",
        choices=("eye_in_hand", "eye_to_hand", "eih", "eth"),
        help="初始标定方式（数据集自带模式时以数据集为准）",
    )
    return parser.parse_args(argv)


def install_exception_hook(app: QApplication) -> None:
    original_hook = sys.excepthook

    def hook(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        print(text, file=sys.stderr)
        try:
            box = QMessageBox()
            box.setWindowTitle("程序错误")
            box.setIcon(QMessageBox.Critical)
            box.setText("应用遇到未处理的错误，详情已输出到终端。")
            box.setDetailedText(text)
            box.exec_()
        except Exception:
            pass
        original_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = hook


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv[:1])
    app.setApplicationName("HandEye Studio")
    app.setApplicationDisplayName("手眼标定工作台")
    app.setOrganizationName("HandEye Studio")
    app.setWindowIcon(make_app_icon())
    theme.apply_theme(app)
    install_exception_hook(app)

    window = MainWindow()
    window.setWindowIcon(make_app_icon())
    if args.mode:
        mode = normalize_mode(args.mode) or MODE_EYE_IN_HAND
        window.initial_mode(mode)
    window.show()

    if args.dataset:
        QTimer.singleShot(250, lambda: window.load_dataset_path(args.dataset))

    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
