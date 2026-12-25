"""Small custom widgets shared by the calibration pages."""

from __future__ import annotations

import cv2
import numpy as np
from PyQt5.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt5.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme


def set_prop(widget: QWidget, name: str, value) -> None:
    widget.setProperty(name, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def hline() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFixedHeight(1)
    line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return line


def badge(text: str, tone: str = "neutral") -> "Badge":
    return Badge(text, tone)


class Badge(QLabel):
    def __init__(self, text: str = "", tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        styles = {
            "neutral": (theme.MUTED, "#F4F7FB", theme.LINE_HI),
            "accent": (theme.ACCENT, theme.ACCENT_WASH, "#CDDCFA"),
            "good": (theme.GREEN, theme.GREEN_WASH, "#C6E9D3"),
            "warn": (theme.AMBER, theme.AMBER_WASH, "#F2C86B"),
            "bad": (theme.RED, theme.RED_WASH, "#F3C9CA"),
            "blue": (theme.BLUE, "#EAF2FF", "#CDDCFA"),
        }
        fg, bg, border = styles.get(tone, styles["neutral"])
        self.setStyleSheet(
            f"QLabel {{ color: {fg}; background: {bg}; border: 1px solid {border}; "
            "border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: 600; }"
        )


def _pen(painter: QPainter, color: str, width: float = 1.8) -> None:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)


def paint_glyph(
    painter: QPainter,
    name: str,
    rect: QRectF,
    color: str = theme.TEXT_SOFT,
    width: float = 1.7,
) -> None:
    """Draw a minimal line icon inside ``rect``."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    _pen(painter, color, width)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    cx, cy = x + w / 2, y + h / 2

    if name == "folder":
        path = QPainterPath()
        path.moveTo(x + w * 0.10, y + h * 0.28)
        path.lineTo(x + w * 0.42, y + h * 0.28)
        path.lineTo(x + w * 0.50, y + h * 0.38)
        path.lineTo(x + w * 0.90, y + h * 0.38)
        path.lineTo(x + w * 0.90, y + h * 0.78)
        path.lineTo(x + w * 0.10, y + h * 0.78)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "refresh":
        painter.drawArc(
            QRectF(x + w * 0.18, y + h * 0.18, w * 0.64, h * 0.64),
            40 * 16,
            280 * 16,
        )
        painter.drawLine(
            QPointF(x + w * 0.79, y + h * 0.13), QPointF(x + w * 0.82, y + h * 0.33)
        )
        painter.drawLine(
            QPointF(x + w * 0.82, y + h * 0.33), QPointF(x + w * 0.62, y + h * 0.30)
        )
    elif name == "play":
        path = QPainterPath()
        path.moveTo(x + w * 0.32, y + h * 0.22)
        path.lineTo(x + w * 0.76, y + h * 0.50)
        path.lineTo(x + w * 0.32, y + h * 0.78)
        path.closeSubpath()
        painter.setBrush(QBrush(QColor(color)))
        painter.drawPath(path)
    elif name in ("download", "upload"):
        direction = 1 if name == "download" else -1
        top = y + h * 0.18 if direction == 1 else y + h * 0.24
        bottom = y + h * 0.62 if direction == 1 else y + h * 0.68
        painter.drawLine(QPointF(cx, top), QPointF(cx, bottom))
        tip_y = bottom if direction == 1 else top
        painter.drawLine(
            QPointF(cx - w * 0.13, tip_y - direction * h * 0.13),
            QPointF(cx, tip_y),
        )
        painter.drawLine(
            QPointF(cx + w * 0.13, tip_y - direction * h * 0.13),
            QPointF(cx, tip_y),
        )
        painter.drawLine(
            QPointF(x + w * 0.22, y + h * 0.80), QPointF(x + w * 0.78, y + h * 0.80)
        )
    elif name == "copy":
        painter.drawRoundedRect(
            QRectF(x + w * 0.16, y + h * 0.16, w * 0.48, h * 0.58), 2, 2
        )
        painter.drawRoundedRect(
            QRectF(x + w * 0.36, y + h * 0.28, w * 0.48, h * 0.58), 2, 2
        )
    elif name == "camera":
        painter.drawRoundedRect(
            QRectF(x + w * 0.10, y + h * 0.28, w * 0.80, h * 0.52), 3, 3
        )
        painter.drawEllipse(QPointF(cx, cy + h * 0.04), w * 0.18, w * 0.18)
        painter.drawLine(
            QPointF(x + w * 0.30, y + h * 0.28),
            QPointF(x + w * 0.37, y + h * 0.18),
        )
        painter.drawLine(
            QPointF(x + w * 0.37, y + h * 0.18),
            QPointF(x + w * 0.57, y + h * 0.18),
        )
        painter.drawLine(
            QPointF(x + w * 0.57, y + h * 0.18),
            QPointF(x + w * 0.64, y + h * 0.28),
        )
    elif name == "check":
        painter.drawLine(
            QPointF(x + w * 0.20, y + h * 0.53), QPointF(x + w * 0.42, y + h * 0.74)
        )
        painter.drawLine(
            QPointF(x + w * 0.42, y + h * 0.74), QPointF(x + w * 0.82, y + h * 0.28)
        )
    elif name == "arrow-right":
        painter.drawLine(
            QPointF(x + w * 0.20, y + h * 0.50), QPointF(x + w * 0.80, y + h * 0.50)
        )
        painter.drawLine(
            QPointF(x + w * 0.62, y + h * 0.31), QPointF(x + w * 0.82, y + h * 0.50)
        )
        painter.drawLine(
            QPointF(x + w * 0.62, y + h * 0.69), QPointF(x + w * 0.82, y + h * 0.50)
        )
    elif name == "sliders":
        for row, position in ((0.29, 0.36), (0.71, 0.64)):
            level = y + row * h
            knob = x + position * w
            radius = w * 0.115
            painter.drawLine(QPointF(x + w * 0.1, level), QPointF(knob - radius, level))
            painter.drawLine(QPointF(knob + radius, level), QPointF(x + w * 0.9, level))
            painter.drawEllipse(QPointF(knob, level), radius, radius)
    elif name == "grid":
        painter.drawRoundedRect(
            QRectF(x + w * 0.16, y + h * 0.16, w * 0.68, h * 0.68), 2, 2
        )
        painter.drawLine(
            QPointF(cx, y + h * 0.16), QPointF(cx, y + h * 0.84)
        )
        painter.drawLine(
            QPointF(x + w * 0.16, cy), QPointF(x + w * 0.84, cy)
        )
    elif name == "image":
        painter.drawRoundedRect(
            QRectF(x + w * 0.14, y + h * 0.18, w * 0.72, h * 0.64), 3, 3
        )
        painter.drawEllipse(QPointF(x + w * 0.36, y + h * 0.37), w * 0.06, w * 0.06)
        path = QPainterPath()
        path.moveTo(x + w * 0.20, y + h * 0.76)
        path.lineTo(x + w * 0.43, y + h * 0.50)
        path.lineTo(x + w * 0.58, y + h * 0.66)
        path.lineTo(x + w * 0.72, y + h * 0.50)
        path.lineTo(x + w * 0.82, y + h * 0.76)
        painter.drawPath(path)
    elif name == "warning":
        path = QPainterPath()
        path.moveTo(cx, y + h * 0.16)
        path.lineTo(x + w * 0.88, y + h * 0.82)
        path.lineTo(x + w * 0.12, y + h * 0.82)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(cx, y + h * 0.40), QPointF(cx, y + h * 0.60))
        painter.drawPoint(QPointF(cx, y + h * 0.70))
    elif name == "x":
        painter.drawLine(
            QPointF(x + w * 0.25, y + h * 0.25), QPointF(x + w * 0.75, y + h * 0.75)
        )
        painter.drawLine(
            QPointF(x + w * 0.75, y + h * 0.25), QPointF(x + w * 0.25, y + h * 0.75)
        )
    painter.restore()


def glyph_pixmap(name: str, color: str, size: int = 20) -> QPixmap:
    ratio = 2
    pix = QPixmap(size * ratio, size * ratio)
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    paint_glyph(painter, name, QRectF(2, 2, size - 4, size - 4), color, 1.8)
    painter.end()
    return pix


def glyph_label(name: str, color: str, size: int = 20) -> QLabel:
    label = QLabel()
    label.setPixmap(glyph_pixmap(name, color, size))
    label.setFixedSize(size, size)
    label.setScaledContents(True)
    return label


class LogoMark(QWidget):
    def __init__(self, size: int = 42, parent=None):
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0, QColor("#EAF2FF"))
        grad.setColorAt(1, QColor("#F4F7FB"))
        p.setBrush(QBrush(grad))
        _pen(p, "#CDDCFA", 1.0)
        p.drawRoundedRect(rect, 11, 11)

        accent = QColor(theme.ACCENT)
        _pen(p, theme.ACCENT, 2.0)
        w = self.width()
        inset = 10.0
        length = 6.0
        # Four camera-viewfinder brackets.
        p.drawLine(QPointF(inset, inset + length), QPointF(inset, inset))
        p.drawLine(QPointF(inset, inset), QPointF(inset + length, inset))
        p.drawLine(QPointF(w - inset - length, inset), QPointF(w - inset, inset))
        p.drawLine(QPointF(w - inset, inset), QPointF(w - inset, inset + length))
        p.drawLine(
            QPointF(inset, self.height() - inset - length),
            QPointF(inset, self.height() - inset),
        )
        p.drawLine(
            QPointF(inset, self.height() - inset),
            QPointF(inset + length, self.height() - inset),
        )
        p.drawLine(
            QPointF(w - inset - length, self.height() - inset),
            QPointF(w - inset, self.height() - inset),
        )
        p.drawLine(
            QPointF(w - inset, self.height() - inset),
            QPointF(w - inset, self.height() - inset - length),
        )
        p.setBrush(QBrush(QColor("#EAF2FF")))
        p.drawEllipse(QPointF(w / 2, self.height() / 2), 7.0, 7.0)
        p.setBrush(QBrush(accent))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(w / 2, self.height() / 2), 2.4, 2.4)


class ModeSwitch(QWidget):
    modeChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(332, 62)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        from ..core.dataset import MODE_EYE_IN_HAND, MODE_EYE_TO_HAND

        self._eih = MODE_EYE_IN_HAND
        self._eth = MODE_EYE_TO_HAND
        self._mode = MODE_EYE_IN_HAND
        self._slide = 0.0
        self._hover = -1
        self._anim = QPropertyAnimation(self, b"slide", self)
        self._anim.setDuration(190)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_slide(self) -> float:
        return self._slide

    def set_slide(self, value: float) -> None:
        self._slide = float(value)
        self.update()

    slide = pyqtProperty(float, fget=get_slide, fset=set_slide)

    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str, *, animate: bool = True) -> None:
        from ..core.dataset import normalize_mode

        mode = normalize_mode(mode) or self._eih
        if mode == self._mode:
            self.update()
            return
        self._mode = mode
        target = 0.0 if mode == self._eih else 1.0
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._slide)
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self.set_slide(target)

    def _half_at(self, x: float) -> int:
        return 0 if x < self.width() / 2 else 1

    def mouseMoveEvent(self, event) -> None:
        hover = self._half_at(event.pos().x())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        target = self._eih if event.pos().x() < self.width() / 2 else self._eth
        if target != self._mode:
            self.set_mode(target)
            self.modeChanged.emit(target)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        outer = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setBrush(QColor("#E4ECFA"))
        _pen(p, theme.LINE, 1.0)
        p.drawRoundedRect(outer, 12, 12)

        pad = 4.0
        half = (self.width() - 2 * pad) / 2.0
        pill = QRectF(pad + self._slide * half, pad, half, self.height() - 2 * pad)
        p.setBrush(QColor(theme.ACCENT))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(pill, 9, 9)

        labels = [
            (self._eih, "眼在手上", "EYE-IN-HAND"),
            (self._eth, "眼在手外", "EYE-TO-HAND"),
        ]
        for i, (mode, title, subtitle) in enumerate(labels):
            selected = mode == self._mode
            cell = QRectF(pad + i * half, pad, half, self.height() - 2 * pad)
            main_color = QColor("#FFFFFF" if selected else theme.TEXT_SOFT)
            sub_color = QColor("#FFFFFF" if selected else theme.MUTED_DIM)
            font = QFont(theme.FONT_UI)
            font.setPixelSize(17)
            font.setWeight(QFont.DemiBold)
            p.setFont(font)
            p.setPen(main_color)
            p.drawText(
                QRectF(cell.x(), cell.y() + 4, cell.width(), 26),
                Qt.AlignHCenter | Qt.AlignVCenter,
                title,
            )
            font2 = QFont(theme.FONT_UI)
            font2.setPixelSize(10)
            font2.setWeight(QFont.DemiBold)
            font2.setLetterSpacing(QFont.AbsoluteSpacing, 0.9)
            p.setFont(font2)
            p.setPen(sub_color)
            p.drawText(
                QRectF(cell.x(), cell.y() + 31, cell.width(), 16),
                Qt.AlignHCenter | Qt.AlignVCenter,
                subtitle,
            )


class SetupDiagram(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "eye_in_hand"
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        ground_y = h - 23.0
        # Faint work surface.
        p.setPen(QPen(QColor("#C3CBD6"), 1.0, Qt.DashLine))
        p.drawLine(QPointF(16, ground_y), QPointF(w - 16, ground_y))

        if self.mode == "eye_in_hand":
            self._draw_board(p, QPointF(w * 0.19, ground_y - 8))
            self._draw_arm(p, base=QPointF(w * 0.78, ground_y), camera=QPointF(w * 0.53, h * 0.43))
            self._draw_camera(p, QPointF(w * 0.53, h * 0.43), QColor("#EAF2FF"))
            self._label(p, "标定板固定", QRectF(w * 0.05, 8, 120, 16), theme.MUTED)
            self._label(
                p, "相机随末端运动", QRectF(w * 0.55, 8, w * 0.40, 16), theme.ACCENT, right=True
            )
            # Motion arc.
            p.setPen(QPen(QColor(theme.ACCENT), 1.2, Qt.DashLine))
            p.drawArc(QRectF(w * 0.39, h * 0.18, 118, 58), 200 * 16, 100 * 16)
        else:
            self._draw_arm(p, base=QPointF(w * 0.80, ground_y), camera=QPointF(w * 0.58, h * 0.44))
            self._draw_board(p, QPointF(w * 0.55, h * 0.35), small=True)
            # Fixed camera on a tripod at the left.
            cx, cy = w * 0.16, h * 0.39
            p.setPen(QPen(QColor(theme.MUTED), 1.6))
            p.drawLine(QPointF(cx - 13, ground_y), QPointF(cx, cy + 11))
            p.drawLine(QPointF(cx + 13, ground_y), QPointF(cx, cy + 11))
            p.drawLine(QPointF(cx, ground_y), QPointF(cx, cy + 11))
            self._draw_camera(p, QPointF(cx, cy), QColor("#EAF2FF"))
            self._label(p, "相机固定", QRectF(w * 0.05, h - 20, 100, 16), theme.MUTED)
            self._label(
                p, "标定板随末端运动", QRectF(w * 0.55, 8, w * 0.40, 16), theme.ACCENT, right=True
            )
            p.setPen(QPen(QColor(theme.ACCENT), 1.1, Qt.DashLine))
            p.drawLine(QPointF(cx + 26, cy), QPointF(w * 0.49, h * 0.40))

    def _label(
        self,
        p: QPainter,
        text: str,
        rect: QRectF,
        color: str,
        *,
        right: bool = False,
    ) -> None:
        font = QFont(theme.FONT_UI)
        font.setPixelSize(10)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(rect, (Qt.AlignRight if right else Qt.AlignLeft) | Qt.AlignVCenter, text)

    def _draw_camera(self, p: QPainter, center: QPointF, body: QColor) -> None:
        rect = QRectF(center.x() - 15, center.y() - 10, 30, 20)
        p.setBrush(body)
        p.setPen(QPen(QColor("#CDDCFA"), 1.2))
        p.drawRoundedRect(rect, 4, 4)
        p.setBrush(QColor("#CDDCFA"))
        p.setPen(QPen(QColor(theme.ACCENT), 1.1))
        p.drawEllipse(center, 5.0, 5.0)
        p.setBrush(QColor(theme.ACCENT))
        p.setPen(Qt.NoPen)
        p.drawEllipse(center, 1.8, 1.8)

    def _draw_arm(self, p: QPainter, *, base: QPointF, camera: QPointF) -> None:
        # A stylised three-link arm.
        j1 = QPointF(base.x() - 3, base.y() - 34)
        j2 = QPointF(base.x() - 58, base.y() - 62)
        j3 = QPointF(camera.x() + 23, camera.y() - 19)
        p.setPen(QPen(QColor("#C3CBD6"), 5.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(base, j1)
        p.drawLine(j1, j2)
        p.drawLine(j2, j3)
        p.drawLine(j3, QPointF(camera.x() + 13, camera.y()))
        p.setBrush(QColor("#F4F7FB"))
        p.setPen(QPen(QColor("#5D6B7D"), 1.2))
        for point in (j1, j2, j3):
            p.drawEllipse(point, 5.0, 5.0)
        # Base.
        p.setBrush(QColor("#C3CBD6"))
        p.setPen(QPen(QColor("#5D6B7D"), 1.3))
        p.drawRoundedRect(QRectF(base.x() - 23, base.y() - 6, 46, 8), 2, 2)
        p.setBrush(QColor("#C3CBD6"))
        p.drawEllipse(QPointF(base.x(), base.y() - 10), 13, 5)

    def _draw_board(self, p: QPainter, center: QPointF, *, small: bool = False) -> None:
        w = 56 if small else 66
        h = 40 if small else 47
        rect = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)
        transform = p.transform()
        p.translate(rect.center())
        p.rotate(-7 if not small else -22)
        p.translate(-rect.center())
        p.setBrush(QColor("#3C4A5C"))
        p.setPen(QPen(QColor("#5D6B7D"), 1.0))
        p.drawRect(rect)
        cols, rows = 4, 3
        cell_w, cell_h = w / cols, h / rows
        p.setPen(Qt.NoPen)
        for r in range(rows):
            for c in range(cols):
                if (r + c) % 2 == 0:
                    p.setBrush(QColor("#C3CBD6"))
                    cell = QRectF(
                        rect.x() + c * cell_w, rect.y() + r * cell_h, cell_w, cell_h
                    )
                    p.drawRect(cell.adjusted(0.5, 0.5, -0.5, -0.5))
        p.setTransform(transform)


class StepItem(QFrame):
    clicked = pyqtSignal(int)

    def __init__(self, number: int, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        self.number = number
        self.setProperty("step", True)
        self.setProperty("active", False)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(54)
        self._state = "none"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)
        self.number_label = QLabel(f"{number:02d}")
        self.number_label.setFixedSize(30, 30)
        self.number_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.number_label, 0, Qt.AlignTop)

        text_box = QVBoxLayout()
        text_box.setSpacing(1)
        self.title_label = QLabel(title)
        self.title_label.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 11px;")
        text_box.addWidget(self.title_label)
        text_box.addWidget(self.subtitle_label)
        layout.addLayout(text_box, 1)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 11px; font-weight: 600;"
        )
        self.status_label.setAlignment(Qt.AlignRight | Qt.AlignTop)
        layout.addWidget(self.status_label, 0, Qt.AlignTop)
        self._update_number_style()

    def set_active(self, active: bool) -> None:
        set_prop(self, "active", active)
        if active:
            self.title_label.setStyleSheet(
                f"color: {theme.TEXT}; font-size: 13px; font-weight: 600;"
            )
        else:
            self.title_label.setStyleSheet(
                f"color: {theme.TEXT_SOFT}; font-size: 13px; font-weight: 600;"
            )
        self._update_number_style()

    def set_status(self, state: str, text: str = "") -> None:
        self._state = state
        self.status_label.setText(text)
        colors = {
            "done": theme.ACCENT,
            "active": theme.ACCENT,
            "ready": theme.MUTED,
            "warn": theme.AMBER,
            "none": theme.MUTED_DIM,
            "bad": theme.RED,
        }
        self.status_label.setStyleSheet(
            f"color: {colors.get(state, theme.MUTED_DIM)}; font-size: 11px; font-weight: 600;"
        )
        self._update_number_style()
        self.update()

    def _update_number_style(self) -> None:
        if self._state == "done":
            style = (
                f"background: {theme.ACCENT_WASH}; color: {theme.ACCENT}; "
                f"border: 1px solid #CDDCFA; border-radius: 15px; font-size: 11px; font-weight: 700;"
            )
            self.number_label.setText("✓")
        elif self._state in ("active", "ready"):
            style = (
                f"background: #F4F7FB; color: {theme.TEXT if self.property('active') else theme.TEXT_SOFT}; "
                f"border: 1px solid {theme.LINE_HI}; border-radius: 15px; font-size: 11px; font-weight: 700;"
            )
            self.number_label.setText(f"{self.number:02d}")
        elif self._state == "warn":
            style = (
                f"background: {theme.AMBER_WASH}; color: {theme.AMBER}; "
                f"border: 1px solid #F2C86B; border-radius: 15px; font-size: 11px; font-weight: 700;"
            )
            self.number_label.setText(f"{self.number:02d}")
        else:
            style = (
                f"background: #F4F7FB; color: {theme.MUTED_DIM}; "
                f"border: 1px solid #E4E9F0; border-radius: 15px; font-size: 11px; font-weight: 700;"
            )
            self.number_label.setText(f"{self.number:02d}")
        self.number_label.setStyleSheet(style)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.number)
        super().mousePressEvent(event)


class PageHeader(QWidget):
    def __init__(self, kicker: str, title: str, subtitle: str, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.kicker = QLabel(kicker)
        self.kicker.setProperty("kicker", True)
        self.kicker.hide()

        row = QHBoxLayout()
        row.setSpacing(12)
        self.title = QLabel(title)
        self.title.setProperty("title", True)
        row.addWidget(self.title)
        row.addStretch(1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        row.addLayout(self.actions)
        layout.addLayout(row)

        self.subtitle = QLabel(subtitle)
        self.subtitle.setProperty("muted", True)
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget)


class Card(QFrame):
    def __init__(
        self,
        title: str | None = None,
        subtitle: str | None = None,
        *,
        icon: str | None = None,
        margins: tuple[int, int, int, int] = (17, 15, 17, 16),
        spacing: int = 11,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("card", True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(*margins)
        outer.setSpacing(spacing)
        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(7)
        if title:
            header = QHBoxLayout()
            header.setSpacing(8)
            title_label = QLabel(title)
            title_label.setProperty("section", True)
            if icon:
                mark = glyph_label(icon, theme.ACCENT, 26)
                mark.setStyleSheet(f"background: {theme.ACCENT_WASH}; border-radius: 7px;")
                header.addWidget(mark)
                title_label.setStyleSheet("font-size: 16px; font-weight: 600;")
            header.addWidget(title_label)
            header.addStretch(1)
            header.addLayout(self.header_actions)
            outer.addLayout(header)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setProperty("muted", True)
            subtitle_label.setWordWrap(True)
            outer.addWidget(subtitle_label)
        self.body = QVBoxLayout()
        self.body.setSpacing(spacing)
        outer.addLayout(self.body)


class MetricCard(Card):
    def __init__(
        self,
        title: str,
        unit: str = "",
        hint: str = "",
        *,
        accent: str = theme.ACCENT,
        parent=None,
    ):
        super().__init__(margins=(15, 10, 15, 10), spacing=4, parent=parent)
        self.setFixedHeight(100)
        top = QHBoxLayout()
        top.setSpacing(7)
        dot = QFrame()
        dot.setFixedSize(5, 5)
        dot.setStyleSheet(f"background: {accent}; border-radius: 2px;")
        top.addWidget(dot)
        label = QLabel(title)
        label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; font-weight: 600;"
        )
        top.addWidget(label)
        top.addStretch(1)
        self.body.addLayout(top)

        value_row = QHBoxLayout()
        value_row.setSpacing(5)
        self.value = QLabel("—")
        self.value.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 26px; font-weight: 700;"
        )
        value_row.addWidget(self.value)
        self.unit = QLabel(unit)
        self.unit.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; font-weight: 500; padding-top: 8px;"
        )
        value_row.addWidget(self.unit, 0, Qt.AlignBottom)
        value_row.addStretch(1)
        self.body.addLayout(value_row)
        self.hint = QLabel(hint)
        self.hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 11px;")
        self.body.addWidget(self.hint)

    def set_value(self, value: str, hint: str | None = None) -> None:
        self.value.setText(value)
        if hint is not None:
            self.hint.setText(hint)


class MatrixView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        from PyQt5.QtWidgets import QHeaderView, QTableWidget

        self.table = QTableWidget(4, 4, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.table)
        self.table.setHorizontalHeaderLabels(["0", "1", "2", "3"])
        self.table.setVerticalHeaderLabels(["0", "1", "2", "3"])
        self.table.horizontalHeader().setStretchLastSection(False)
        for c in range(4):
            self.table.horizontalHeader().setSectionResizeMode(
                c, QHeaderView.Stretch
            )
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.verticalHeader().setFixedWidth(28)
        self.table.horizontalHeader().setFixedHeight(24)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setFixedHeight(4 * 28 + 24 + 2)

    def set_matrix(self, matrix: np.ndarray) -> None:
        from PyQt5.QtWidgets import QTableWidgetItem

        arr = np.asarray(matrix, dtype=float)
        for r in range(4):
            for c in range(4):
                value = float(arr[r, c])
                text = f"{value: .4f}"
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                font = theme.mono_font(10)
                item.setFont(font)
                if c == 3 and r < 3:
                    item.setForeground(QColor(theme.ACCENT))
                elif abs(value) < 1e-12:
                    item.setForeground(QColor(theme.MUTED_DIM))
                else:
                    item.setForeground(QColor(theme.TEXT_SOFT))
                self.table.setItem(r, c, item)


class ImageCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._image: QImage | None = None
        self._zoom = 1.0
        self._pan = QPointF(0, 0)
        self._last_pos: QPoint | None = None
        self._placeholder = "尚未载入图像"
        self.setMinimumSize(360, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.OpenHandCursor)
        self.setMouseTracking(True)

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        self._image = None
        self.update()

    def set_bgr(self, image: np.ndarray | None, *, reset_view: bool = True) -> None:
        if image is None:
            self._image = None
        else:
            if image.ndim == 2:
                image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            rgb = np.ascontiguousarray(rgb)
            h, w, ch = rgb.shape
            self._image = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()
        if reset_view:
            self._zoom = 1.0
            self._pan = QPointF(0, 0)
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.update()

    def wheelEvent(self, event) -> None:
        if self._image is None:
            return
        delta = event.angleDelta().y()
        factor = 1.15 if delta > 0 else 1 / 1.15
        self._zoom = max(0.5, min(6.0, self._zoom * factor))
        if self._zoom <= 1.01:
            self._pan = QPointF(0, 0)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._image is not None:
            self._last_pos = event.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._last_pos is not None and self._zoom > 1.01:
            delta = event.pos() - self._last_pos
            self._pan += QPointF(delta.x(), delta.y())
            self._last_pos = event.pos()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._last_pos = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, _event) -> None:
        self._zoom = 1.0
        self._pan = QPointF(0, 0)
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setBrush(QColor("#F4F7FB"))
        p.setPen(QPen(QColor(theme.LINE), 1.0))
        p.drawRoundedRect(rect, 10, 10)

        clip = QPainterPath()
        clip.addRoundedRect(rect.adjusted(1, 1, -1, -1), 9, 9)
        p.setClipPath(clip)

        if self._image is None:
            p.setPen(QColor(theme.MUTED_DIM))
            p.setFont(theme.ui_font(12))
            p.drawText(self.rect(), Qt.AlignCenter, self._placeholder)
            # Subtle corner brackets.
            p.setPen(QPen(QColor("#C3CBD6"), 1.0))
            p.drawLine(18, 18, 42, 18)
            p.drawLine(18, 18, 18, 42)
            p.drawLine(self.width() - 18, self.height() - 18, self.width() - 42, self.height() - 18)
            p.drawLine(self.width() - 18, self.height() - 18, self.width() - 18, self.height() - 42)
            return

        iw, ih = self._image.width(), self._image.height()
        fit = min((self.width() - 24) / iw, (self.height() - 24) / ih)
        scale = max(0.01, fit * self._zoom)
        target_w, target_h = iw * scale, ih * scale
        x = (self.width() - target_w) / 2 + self._pan.x()
        y = (self.height() - target_h) / 2 + self._pan.y()
        target = QRectF(x, y, target_w, target_h)
        p.drawImage(target, self._image)

        if self._zoom > 1.01:
            p.setClipping(False)
            p.setBrush(QColor(255, 255, 255, 230))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(
                QRectF(self.width() - 102, self.height() - 30, 90, 20), 5, 5
            )
            p.setPen(QColor(theme.MUTED))
            p.setFont(theme.ui_font(9))
            p.drawText(
                QRectF(self.width() - 102, self.height() - 30, 90, 20),
                Qt.AlignCenter,
                f"{self._zoom * 100:.0f}%  ·  双击复位",
            )


class Toast(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setObjectName("Toast")
        self.setStyleSheet(
            "QFrame#Toast { background: #FFFFFF; border: 1px solid #C3CBD6; "
            "border-radius: 10px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 9, 15, 9)
        layout.setSpacing(9)
        self.icon = glyph_label("check", theme.ACCENT, 16)
        layout.addWidget(self.icon)
        self.label = QLabel("")
        self.label.setStyleSheet("font-size: 12px; color: #17212F;")
        layout.addWidget(self.label)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._effect.setOpacity(0.0)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(180)
        self._anim.finished.connect(self._fade_finished)
        self._fade_mode = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self.hide()

    def show_message(self, text: str, tone: str = "good", duration: int = 2600) -> None:
        self.label.setText(text)
        icon_name = "check" if tone == "good" else "warning" if tone == "warn" else "x"
        icon_color = (
            theme.GREEN if tone == "good" else theme.AMBER if tone == "warn" else theme.RED
        )
        self.icon.setPixmap(glyph_pixmap(icon_name, icon_color, 16))
        self.adjustSize()
        self.resize(max(self.sizeHint().width(), 220), self.sizeHint().height())
        parent = self.parentWidget()
        if parent:
            x = (parent.width() - self.width()) // 2
            y = parent.height() - self.height() - 46
            self.move(x, y)
        self.show()
        self.raise_()
        self._fade_mode = False
        self._anim.stop()
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._timer.start(duration)

    def _fade_out(self) -> None:
        self._fade_mode = True
        self._anim.stop()
        self._anim.setStartValue(self._effect.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _fade_finished(self) -> None:
        if self._fade_mode and self._effect.opacity() < 0.05:
            self.hide()


class EmptyState(QWidget):
    def __init__(
        self,
        title: str,
        text: str,
        *,
        icon: str = "image",
        action_text: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(9)
        layout.addStretch(1)
        icon_holder = QLabel()
        icon_holder.setPixmap(glyph_pixmap(icon, theme.MUTED, 34))
        icon_holder.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_holder)
        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 15px; font-weight: 600;"
        )
        layout.addWidget(self.title_label)
        self.text_label = QLabel(text)
        self.text_label.setAlignment(Qt.AlignCenter)
        self.text_label.setWordWrap(True)
        self.text_label.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 11px;")
        layout.addWidget(self.text_label)
        if action_text:
            from PyQt5.QtWidgets import QPushButton

            self.action = QPushButton(action_text)
            self.action.setCursor(Qt.PointingHandCursor)
            holder = QHBoxLayout()
            holder.addStretch(1)
            holder.addWidget(self.action)
            holder.addStretch(1)
            layout.addSpacing(4)
            layout.addLayout(holder)
        else:
            self.action = None
        layout.addStretch(1)

    def set_content(self, title: str, text: str, action_text: str | None = None) -> None:
        self.title_label.setText(title)
        self.text_label.setText(text)
        if self.action is not None and action_text is not None:
            self.action.setText(action_text)


class DatasetDropZone(QFrame):
    pathDropped = pyqtSignal(str)
    browseRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DatasetDrop")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(102)
        self._loaded = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("选择数据集文件夹")
        self.setToolTip("点击选择文件夹，或拖入文件夹（Ctrl+O）")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(5)
        layout.addStretch()
        self.icon_holder = QLabel()
        self.title = QLabel()
        self.subtitle = QLabel()
        self.meta = QLabel()
        for label in (self.icon_holder, self.title, self.subtitle, self.meta):
            label.setTextFormat(Qt.PlainText)
            label.setAlignment(Qt.AlignCenter)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            label.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
            layout.addWidget(label)
        self.title.setStyleSheet(f"color: {theme.ACCENT}; font-size: 16px; font-weight: 600;")
        self.title.setWordWrap(True)
        self.subtitle.setWordWrap(True)
        layout.addStretch()
        self.clear()

    def _apply_style(self) -> None:
        border = "solid" if self._loaded else "dashed"
        self.setStyleSheet(
            f"QFrame#DatasetDrop {{ background: #F8FBFF; border: 1px {border} #AAC4F6; border-radius: 10px; }}"
            "QFrame#DatasetDrop:hover, QFrame#DatasetDrop:focus { background: #EAF2FF; border-color: #2563EB; }"
        )

    def set_dataset(self, name: str, meta: str) -> None:
        self._loaded = True
        self.title.setText(name)
        self.subtitle.setText(meta)
        self.meta.show()
        self.icon_holder.setPixmap(glyph_pixmap("check", theme.GREEN, 28))
        self._apply_style()

    def clear(self) -> None:
        self._loaded = False
        self.title.setText("点击选择或拖入数据集文件夹")
        self.subtitle.setText("支持 capture.json、poses.csv 或 manifest 清单")
        self.meta.hide()
        self.icon_holder.setPixmap(glyph_pixmap("folder", theme.ACCENT, 32))
        self._apply_style()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.browseRequested.emit()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            event.accept()
            self.browseRequested.emit()
            return
        super().mousePressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet(
                "QFrame#DatasetDrop { background: #EAF7EF; border: 1px dashed #2563EB; "
                "border-radius: 10px; }"
            )

    def dragLeaveEvent(self, event) -> None:
        self._apply_style()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._apply_style()
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path:
                self.pathDropped.emit(path)
                event.acceptProposedAction()


class QualityBanner(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(52)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedSize(20, 20)
        layout.addWidget(self.icon)
        self.text = QLabel("")
        self.text.setStyleSheet("font-size: 12px;")
        self.text.setWordWrap(True)
        layout.addWidget(self.text, 1)
        self.meta = QLabel("")
        self.meta.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        layout.addWidget(self.meta, 0, Qt.AlignRight)
        self.set_quality("良好", theme.ACCENT, "标定完成")

    def set_quality(self, title: str, color: str, detail: str) -> None:
        self.icon.setPixmap(glyph_pixmap("check" if color != theme.AMBER else "warning", color, 20))
        self.text.setText(f"<span style='color:{color};font-weight:700'>{title}</span>"
                          f"<span style='color:{theme.TEXT_SOFT}'> · {detail}</span>")
        self.setStyleSheet(
            f"QFrame {{ background: {theme.SURFACE_ALT}; border: 1px solid {theme.LINE}; "
            f"border-left: 3px solid {color}; border-radius: 9px; }}"
        )

    def set_meta(self, text: str, color: str = theme.MUTED) -> None:
        self.meta.setText(text)
        self.meta.setStyleSheet(f"color: {color}; font-size: 11px;")
