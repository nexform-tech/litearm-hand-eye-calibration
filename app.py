#!/usr/bin/env python3
"""HandEye Studio application entry point."""

from __future__ import annotations

import argparse
import math
import os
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
    grad.setColorAt(0, QColor("#FFFFFF"))
    grad.setColorAt(1, QColor("#EAF2FF"))
    p.setBrush(grad)
    p.setPen(QPen(QColor("#CDDCFA"), 2))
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
    p.setBrush(QColor("#FFFFFF"))
    p.setPen(QPen(QColor(theme.ACCENT), 3))
    p.drawEllipse(pix.rect().center(), int(size * 0.17), int(size * 0.17))
    p.setBrush(QColor(theme.ACCENT))
    p.setPen(Qt.NoPen)
    p.drawEllipse(pix.rect().center(), int(size * 0.055), int(size * 0.055))
    p.end()
    return QIcon(pix)


# Logical layout size the UI is designed for (window 1420x900) plus room for
# the desktop panel, window title bar and a small margin.
DESIGN_SCREEN_WIDTH = 1500.0
DESIGN_SCREEN_HEIGHT = 1010.0


def create_application() -> QApplication:
    """Create the QApplication, re-exec'ing with a scale that fits the screen.

    HiDPI desktops can leave very few *logical* pixels (e.g. a 2560x1600 panel
    at 200% is 1280x800 logical), which clips the fixed 1420x900 layout.  The
    physical resolution is measured once and, when the desktop scale leaves
    too little room, Qt is restarted with QT_SCREEN_SCALE_FACTORS set so the
    whole interface fits.  A scale explicitly chosen by the user always wins.
    """
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if (
        os.environ.get("QT_SCALE_FACTOR")
        or os.environ.get("QT_SCREEN_SCALE_FACTORS")
        or os.environ.get("HANDEYE_SCALE_CHECKED")
    ):
        return QApplication(sys.argv[:1])

    probe = QApplication(sys.argv[:1])
    screen = probe.primaryScreen()
    if screen is not None:
        geometry = screen.geometry()
        dpr = float(screen.devicePixelRatio() or 1.0)
        factor = min(
            geometry.width() * dpr / DESIGN_SCREEN_WIDTH,
            geometry.height() * dpr / DESIGN_SCREEN_HEIGHT,
            dpr,
        )
        factor = math.floor(factor * 20.0) / 20.0  # 0.05 steps
        if 1.0 <= factor < dpr - 1e-3:
            env = dict(os.environ)
            env["QT_SCREEN_SCALE_FACTORS"] = f"{factor:.2f}"
            env["HANDEYE_SCALE_CHECKED"] = "1"
            os.execve(sys.executable, [sys.executable, *sys.argv], env)
    return probe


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
    app = create_application()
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
