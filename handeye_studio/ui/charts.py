"""Calibration charts: residual small multiples and a custom 3D scene."""

from __future__ import annotations

import math
import sys
from pathlib import Path

# Some ROS/desktop Python installs preload a system ``mpl_toolkits`` that does
# not match the user-site Matplotlib.  Keep Matplotlib's namespace coherent.
for _name in [
    k for k in sys.modules if k == "mpl_toolkits" or k.startswith("mpl_toolkits.")
]:
    sys.modules.pop(_name, None)
_shim_path = Path(__file__).resolve().parents[2] / "_shims"
if _shim_path.is_dir() and str(_shim_path) not in sys.path:
    sys.path.insert(0, str(_shim_path))

import matplotlib

matplotlib.use("Qt5Agg")

import numpy as np
from matplotlib import font_manager, rcParams
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from PyQt5.QtCore import QPoint, QPointF, QRectF, QSize, Qt
from PyQt5.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PyQt5.QtWidgets import QSizePolicy, QWidget

from ..core.boards import BoardSpec
from ..core.calibration import HandEyeSolution
from ..core.dataset import MODE_EYE_IN_HAND
from . import theme

_available_fonts = {font.name for font in font_manager.fontManager.ttflist}
for _font_name in (
    "Noto Sans CJK SC",
    "Noto Sans CJK JP",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "DejaVu Sans",
):
    if _font_name in _available_fonts:
        rcParams["font.family"] = [_font_name]
        break
rcParams["axes.unicode_minus"] = False

MPL_BG = theme.SURFACE
MPL_PANEL = "#F4F7FB"
MPL_TEXT = theme.TEXT_SOFT
MPL_MUTED = theme.MUTED
MPL_GRID = "#E4E9F0"


def _soften_axes(ax) -> None:
    ax.set_facecolor(MPL_PANEL)
    for spine in ax.spines.values():
        spine.set_color(MPL_GRID)
    ax.tick_params(colors=MPL_MUTED, labelsize=8, length=3, width=0.7)
    ax.yaxis.label.set_color(MPL_MUTED)
    ax.xaxis.label.set_color(MPL_MUTED)


class ResidualChart(FigureCanvasQTAgg):
    def __init__(self, parent=None):
        fig = Figure(figsize=(5.4, 3.35), dpi=100, facecolor=MPL_BG)
        super().__init__(fig)
        self.setParent(parent)
        self.setMinimumHeight(270)
        self._labels: list[str] = []
        self._mm: list[float] = []
        self._deg: list[float] = []
        self.clear_view()

    def clear_view(self) -> None:
        self.figure.clear()
        self.figure.patch.set_facecolor(MPL_BG)
        ax = self.figure.add_subplot(111)
        ax.set_facecolor(MPL_BG)
        ax.axis("off")
        ax.text(
            0.5,
            0.54,
            "暂无可绘制的残差数据",
            ha="center",
            va="center",
            color=MPL_MUTED,
            fontsize=11,
            transform=ax.transAxes,
        )
        ax.text(
            0.5,
            0.43,
            "完成求解后，这里会逐姿态显示误差",
            ha="center",
            va="center",
            color=theme.MUTED_DIM,
            fontsize=9,
            transform=ax.transAxes,
        )
        self.draw_idle()

    def set_residuals(
        self,
        residual_mm: list[float],
        residual_deg: list[float],
        labels: list[str],
        *,
        method: str,
    ) -> None:
        self._mm = list(residual_mm)
        self._deg = list(residual_deg)
        self._labels = list(labels)
        self.figure.clear()
        self.figure.patch.set_facecolor(MPL_BG)
        if not residual_mm:
            self.clear_view()
            return

        ax1 = self.figure.add_axes([0.10, 0.58, 0.87, 0.33])
        ax2 = self.figure.add_axes([0.10, 0.13, 0.87, 0.33])
        for ax in (ax1, ax2):
            _soften_axes(ax)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.grid(axis="y", color=MPL_GRID, linewidth=0.6, alpha=0.75)
            ax.set_axisbelow(True)

        x = np.arange(len(residual_mm))
        med_mm = float(np.median(residual_mm))
        med_deg = float(np.median(residual_deg))
        ax1.bar(
            x, residual_mm, width=0.68, color=theme.ACCENT, edgecolor="none", zorder=3
        )
        ax2.bar(
            x, residual_deg, width=0.68, color=theme.ROTATION, edgecolor="none", zorder=3
        )
        ax1.axhline(
            med_mm,
            color=theme.ACCENT,
            linewidth=0.9,
            linestyle=(0, (4, 3)),
            alpha=0.6,
            zorder=2,
        )
        ax2.axhline(
            med_deg,
            color=theme.ROTATION,
            linewidth=0.9,
            linestyle=(0, (4, 3)),
            alpha=0.6,
            zorder=2,
        )
        ax1.set_title(
            f"平移残差  中位 {med_mm:.2f} mm",
            loc="left",
            color=MPL_TEXT,
            fontsize=10,
            pad=9,
            fontweight="semibold",
        )
        ax2.set_title(
            f"旋转残差  中位 {med_deg:.3f}°",
            loc="left",
            color=MPL_TEXT,
            fontsize=10,
            pad=9,
            fontweight="semibold",
        )
        ax1.set_ylabel("mm", fontsize=8)
        ax2.set_ylabel("deg", fontsize=8)

        tick_labels = []
        for label in self._labels:
            stem = Path(label).stem
            tick_labels.append(stem if stem else label)
        ax1.set_xticks(x)
        ax2.set_xticks(x)
        ax1.tick_params(labelbottom=False, bottom=False)
        ax2.set_xticklabels(tick_labels, rotation=0)
        ax2.tick_params(axis="x", labelsize=7.5)
        if len(x) > 10:
            for i, tick in enumerate(ax2.get_xticklabels()):
                if i % 2:
                    tick.set_visible(False)
        max_mm = max(residual_mm)
        max_deg = max(residual_deg)
        ax1.set_ylim(0, max_mm * 1.22 + 1e-6)
        ax2.set_ylim(0, max_deg * 1.22 + 1e-6)
        if len(x) == 1:
            ax1.set_xlim(-0.7, 0.7)
            ax2.set_xlim(-0.7, 0.7)
        else:
            ax1.set_xlim(-0.6, len(x) - 0.4)
            ax2.set_xlim(-0.6, len(x) - 0.4)

        ax1.text(
            0.995,
            0.94,
            f"{method} · {len(x)} 组有效位姿",
            transform=ax1.transAxes,
            ha="right",
            va="top",
            color=MPL_MUTED,
            fontsize=8,
        )
        self.figure.subplots_adjust(left=0.10, right=0.975, top=0.93, bottom=0.14)
        self.draw_idle()


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _color(hex_value: str, alpha: int = 255) -> QColor:
    c = QColor(hex_value)
    c.setAlpha(alpha)
    return c


class Scene3D(QWidget):
    """Lightweight orthographic 3D view rendered with QPainter.

    Drag to orbit, use the wheel to zoom, double-click to reset.  The scene
    shows the base, sampled end-effector positions, the camera frustum and the
    board surface in the same base frame as the solved transforms.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.OpenHandCursor)
        self._solution: HandEyeSolution | None = None
        self._poses: list[np.ndarray] = []
        self._mode = MODE_EYE_IN_HAND
        self._board: BoardSpec | None = None
        self._selected = 0
        self._yaw = -54.0
        self._pitch = 23.0
        self._zoom = 1.0
        self._drag_start: QPoint | None = None
        self._empty_message = "完成求解后显示基座、相机与标定板的空间关系"

    def sizeHint(self) -> QSize:
        return QSize(620, 320)

    def clear_view(self, message: str | None = None) -> None:
        self._solution = None
        if message:
            self._empty_message = message
        self.update()

    def plot_result(
        self,
        poses_base_flange: list[np.ndarray],
        board_poses_cam: list[np.ndarray],
        solution: HandEyeSolution,
        mode: str,
        board: BoardSpec,
        *,
        selected_index: int = 0,
    ) -> None:
        if not poses_base_flange:
            self.clear_view()
            return
        self._poses = [np.asarray(p, dtype=float) for p in poses_base_flange]
        self._solution = solution
        self._mode = mode
        self._board = board
        self._selected = max(0, min(selected_index, len(self._poses) - 1))
        self.update()

    # ------------------------------------------------------------- interaction
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._solution is not None:
            self._drag_start = event.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_start is None:
            return
        delta = event.pos() - self._drag_start
        self._yaw = (self._yaw + delta.x() * 0.55) % 360.0
        self._pitch = _clamp(self._pitch + delta.y() * 0.40, -78.0, 78.0)
        self._drag_start = event.pos()
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_start = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, _event) -> None:
        self._yaw, self._pitch, self._zoom = -54.0, 23.0, 1.0
        self.update()

    def wheelEvent(self, event) -> None:
        if self._solution is None:
            return
        self._zoom = _clamp(self._zoom * (1.12 if event.angleDelta().y() > 0 else 1 / 1.12), 0.5, 4.0)
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor("#F4F7FB"))
        grad.setColorAt(1.0, QColor("#F4F7FB"))
        p.fillRect(self.rect(), grad)
        if self._solution is None or self._board is None or not self._poses:
            self._draw_empty(p)
            p.end()
            return

        X = self._solution.X
        Z = self._solution.Z
        n = len(self._poses)
        if self._mode == MODE_EYE_IN_HAND:
            camera_poses = [pose @ X for pose in self._poses]
            board_poses = [Z] * n
        else:
            camera_poses = [Z] * n
            board_poses = [pose @ X for pose in self._poses]
        selected = self._selected
        sel_camera = camera_poses[selected]
        sel_board = board_poses[selected]
        board_w, board_h = self._board.physical_size_m()

        ee_points = np.array([pose[:3, 3] for pose in self._poses])
        cam_centers = np.array([T[:3, 3] for T in camera_poses])
        board_centers = np.array([T[:3, 3] for T in board_poses])
        raw_span = float(
            np.linalg.norm(
                np.ptp(
                    np.vstack([ee_points, cam_centers, board_centers]), axis=0
                )
            )
        )
        span = max(raw_span, 0.20)
        cam_size = _clamp(span * 0.075, 0.030, 0.090)
        axis_len = _clamp(span * 0.10, 0.050, 0.130)

        cam_corners = self._camera_corners(sel_camera, cam_size)
        board_corners = self._board_corners(sel_board, board_w, board_h)
        fit_points = np.vstack(
            [
                np.array([[0.0, 0.0, 0.0]]),
                ee_points,
                cam_centers,
                board_centers,
                cam_corners,
                board_corners,
            ]
        )
        projection = self._make_projection(fit_points)

        self._draw_grid(p, projection, fit_points)
        self._draw_ghost_frames(
            p, projection, camera_poses, board_poses, selected, board_w, board_h
        )
        self._draw_ee_points(p, projection, ee_points, selected)
        self._draw_board(p, projection, sel_board, board_w, board_h)
        self._draw_camera(p, projection, sel_camera, cam_size)
        self._draw_sightline(p, projection, sel_camera, sel_board)
        self._draw_base_axes(p, projection, axis_len)
        self._draw_labels(p, projection, sel_camera, sel_board, cam_size, board_w, board_h)
        self._draw_legend(p)
        self._draw_hint(p)
        p.end()

    def _draw_empty(self, p: QPainter) -> None:
        cx, cy = self.width() / 2, self.height() / 2
        size = 30.0
        # Simple wireframe cube.
        verts = {
            "flb": (cx - size, cy + size * 0.55),
            "frt": (cx + size * 0.90, cy + size * 0.05),
            "flt": (cx - size, cy - size * 0.05),
            "frb": (cx + size * 0.90, cy + size * 0.55),
        }
        p.setPen(QPen(_color(theme.MUTED_DIM, 180), 1.2))
        p.drawPolygon(
            QPolygonF(
                [
                    QPointF(*verts["flb"]),
                    QPointF(*verts["frb"]),
                    QPointF(*verts["frt"]),
                    QPointF(*verts["flt"]),
                ]
            )
        )
        p.drawLine(QPointF(*verts["flt"]), QPointF(cx - size * 0.15, cy - size * 0.55))
        p.drawLine(QPointF(*verts["flb"]), QPointF(cx - size * 0.15, cy + size * 0.05))
        p.drawLine(QPointF(*verts["frt"]), QPointF(cx - size * 0.15, cy - size * 0.55))
        p.drawLine(QPointF(*verts["frb"]), QPointF(cx - size * 0.15, cy + size * 0.05))
        p.drawLine(
            QPointF(cx - size * 0.15, cy - size * 0.55),
            QPointF(cx - size * 3 * 0.15, cy - size * 0.95),
        )

        title_font = QFont(theme.FONT_UI)
        title_font.setPixelSize(12)
        title_font.setWeight(QFont.DemiBold)
        p.setFont(title_font)
        p.setPen(QColor(theme.MUTED))
        p.drawText(
            QRectF(0, cy + 58, self.width(), 20),
            Qt.AlignHCenter | Qt.AlignVCenter,
            "3D 标定场景",
        )
        p.setFont(theme.ui_font(9))
        p.setPen(QColor(theme.MUTED_DIM))
        p.drawText(
            QRectF(30, cy + 78, self.width() - 60, 32),
            Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
            self._empty_message,
        )

    def _basis(self):
        yaw = math.radians(self._yaw)
        pitch = math.radians(self._pitch)
        view_dir = np.array(
            [
                math.cos(pitch) * math.cos(yaw),
                math.cos(pitch) * math.sin(yaw),
                math.sin(pitch),
            ],
            dtype=float,
        )
        right = np.cross(np.array([0.0, 0.0, 1.0]), view_dir)
        norm = np.linalg.norm(right)
        if norm < 1e-9:
            right = np.array([1.0, 0.0, 0.0])
        else:
            right /= norm
        up = np.cross(view_dir, right)
        up /= max(np.linalg.norm(up), 1e-9)
        return view_dir, right, up

    def _make_projection(self, points: np.ndarray):
        mins = points.min(axis=0)
        maxs = points.max(axis=0)
        center = (mins + maxs) / 2.0
        view_dir, right, up = self._basis()
        u = (points - center) @ right
        v = (points - center) @ up
        umin, umax = float(u.min()), float(u.max())
        vmin, vmax = float(v.min()), float(v.max())
        uspan = max(umax - umin, 0.15)
        vspan = max(vmax - vmin, 0.15)
        area = QRectF(38, 34, max(80, self.width() - 76), max(80, self.height() - 68))
        scale = min(area.width() / uspan, area.height() / vspan) * self._zoom
        uc = (umin + umax) / 2.0
        vc = (vmin + vmax) / 2.0
        ox = area.center().x()
        oy = area.center().y()

        def project(point: np.ndarray) -> QPointF:
            delta = np.asarray(point, dtype=float) - center
            return QPointF(
                ox + (float(delta @ right) - uc) * scale,
                oy - (float(delta @ up) - vc) * scale,
            )

        def depth(point: np.ndarray) -> float:
            return float((np.asarray(point, dtype=float) - center) @ view_dir)

        return project, depth, center, right, up, scale

    @staticmethod
    def _camera_corners(T: np.ndarray, size: float) -> np.ndarray:
        local = np.array(
            [
                [-0.62 * size, -0.45 * size, size],
                [0.62 * size, -0.45 * size, size],
                [0.62 * size, 0.45 * size, size],
                [-0.62 * size, 0.45 * size, size],
            ]
        )
        return (T[:3, :3] @ local.T).T + T[:3, 3]

    @staticmethod
    def _board_corners(T: np.ndarray, width: float, height: float) -> np.ndarray:
        local = np.array(
            [[0.0, 0.0, 0.0], [width, 0.0, 0.0], [width, height, 0.0], [0.0, height, 0.0]]
        )
        return (T[:3, :3] @ local.T).T + T[:3, 3]

    def _draw_grid(self, p: QPainter, projection, fit_points: np.ndarray) -> None:
        project, _depth, _center, _right, _up, _scale = projection
        mins = fit_points.min(axis=0)
        maxs = fit_points.max(axis=0)
        xmin, xmax = float(mins[0]), float(maxs[0])
        ymin, ymax = float(mins[1]), float(maxs[1])
        xspan = max(xmax - xmin, 0.20)
        yspan = max(ymax - ymin, 0.20)
        margin_x, margin_y = xspan * 0.18, yspan * 0.18
        xmin -= margin_x
        xmax += margin_x
        ymin -= margin_y
        ymax += margin_y
        step = self._nice_step(max(xspan, yspan) / 7.0)
        if step <= 0:
            return
        x0 = math.floor(xmin / step) * step
        y0 = math.floor(ymin / step) * step
        line_count = 0
        x = x0
        while x <= xmax + step * 0.5 and line_count < 40:
            major = abs(round(x / step)) % 5 == 0
            p.setPen(
                QPen(
                    _color(theme.LINE_HI, 70 if major else 36),
                    0.8,
                    Qt.SolidLine,
                )
            )
            p.drawLine(
                project(np.array([x, ymin, 0.0])),
                project(np.array([x, ymax, 0.0])),
            )
            x += step
            line_count += 1
        y = y0
        line_count = 0
        while y <= ymax + step * 0.5 and line_count < 40:
            major = abs(round(y / step)) % 5 == 0
            p.setPen(
                QPen(
                    _color(theme.LINE_HI, 70 if major else 36),
                    0.8,
                    Qt.SolidLine,
                )
            )
            p.drawLine(
                project(np.array([xmin, y, 0.0])),
                project(np.array([xmax, y, 0.0])),
            )
            y += step
            line_count += 1

    @staticmethod
    def _nice_step(target: float) -> float:
        if target <= 0:
            return 0.1
        exponent = math.floor(math.log10(target))
        base = target / (10**exponent)
        if base < 1.5:
            value = 1.0
        elif base < 3.5:
            value = 2.0
        elif base < 7.5:
            value = 5.0
        else:
            value = 10.0
        return value * (10**exponent)

    def _draw_ghost_frames(
        self,
        p: QPainter,
        projection,
        camera_poses: list[np.ndarray],
        board_poses: list[np.ndarray],
        selected: int,
        board_w: float,
        board_h: float,
    ) -> None:
        project, depth, *_ = projection
        n = len(camera_poses)
        if len(board_poses) > 1:
            for i, T in enumerate(board_poses):
                if i == selected:
                    continue
                if n > 8 and i % 2:
                    continue
                corners = self._board_corners(T, board_w, board_h)
                points = [project(c) for c in corners]
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(_color(theme.ACCENT, 34), 0.8))
                p.drawPolygon(QPolygonF(points))
        # Small camera markers, kept subtle so the selected frustum dominates.
        for i, T in enumerate(camera_poses):
            if i == selected:
                continue
            pt = project(T[:3, 3])
            p.setPen(Qt.NoPen)
            p.setBrush(_color(theme.BLUE, 80))
            p.drawEllipse(pt, 2.0, 2.0)

    def _draw_ee_points(
        self, p: QPainter, projection, ee_points: np.ndarray, selected: int
    ) -> None:
        project, *_ = projection
        for i, point in enumerate(ee_points):
            pt = project(point)
            if i == selected:
                p.setPen(QPen(_color(theme.TEXT, 180), 1.0))
                p.setBrush(_color(theme.TEXT_SOFT, 200))
                p.drawEllipse(pt, 3.2, 3.2)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(_color("#64748B", 145))
                p.drawEllipse(pt, 2.1, 2.1)

    def _draw_board(
        self,
        p: QPainter,
        projection,
        T: np.ndarray,
        board_w: float,
        board_h: float,
    ) -> None:
        project, *_ = projection
        corners = self._board_corners(T, board_w, board_h)
        points = [project(c) for c in corners]
        path = QPainterPath()
        path.addPolygon(QPolygonF(points))
        path.closeSubpath()
        p.setBrush(_color(theme.ACCENT, 34))
        p.setPen(QPen(_color(theme.ACCENT, 220), 1.7))
        p.drawPath(path)
        # Board normal.
        start = project(T[:3, 3])
        end = project(T[:3, 3] + T[:3, 2] * _clamp(board_w * 0.45, 0.035, 0.08))
        self._arrow(p, start, end, _color(theme.ACCENT, 170), 1.2, head=5.0)
        # In-plane axes.
        x_end = project(T[:3, 3] + T[:3, 0] * board_w * 0.24)
        y_end = project(T[:3, 3] + T[:3, 1] * board_h * 0.24)
        p.setPen(QPen(_color("#C62B30", 170), 1.0))
        p.drawLine(start, x_end)
        p.setPen(QPen(_color("#137A44", 170), 1.0))
        p.drawLine(start, y_end)

    def _draw_camera(
        self, p: QPainter, projection, T: np.ndarray, size: float
    ) -> None:
        project, *_ = projection
        origin = project(T[:3, 3])
        corners = [project(c) for c in self._camera_corners(T, size)]
        path = QPainterPath()
        path.moveTo(origin)
        for corner in corners:
            path.lineTo(corner)
        path.closeSubpath()
        p.setBrush(_color(theme.BLUE, 30))
        p.setPen(QPen(_color(theme.BLUE, 210), 1.4))
        p.drawPath(path)
        p.setBrush(_color(theme.BLUE, 45))
        p.setPen(QPen(_color(theme.BLUE, 230), 1.6))
        p.drawPolygon(QPolygonF(corners))
        p.setPen(Qt.NoPen)
        p.setBrush(_color(theme.BLUE, 230))
        p.drawEllipse(origin, 3.2, 3.2)
        # Optical axis.
        target = T[:3, 3] + T[:3, 2] * size * 1.45
        self._arrow(p, origin, project(target), _color(theme.BLUE, 150), 1.0, head=4.5)

    def _draw_sightline(self, p: QPainter, projection, camera: np.ndarray, board: np.ndarray) -> None:
        project, *_ = projection
        pen = QPen(_color(theme.ACCENT, 100), 0.9, Qt.DashLine)
        p.setPen(pen)
        p.drawLine(project(camera[:3, 3]), project(board[:3, 3]))

    def _draw_base_axes(self, p: QPainter, projection, length: float) -> None:
        project, *_ = projection
        origin = project(np.zeros(3))
        axes = [
            (np.array([length, 0.0, 0.0]), "#C62B30"),
            (np.array([0.0, length, 0.0]), "#137A44"),
            (np.array([0.0, 0.0, length]), "#2563EB"),
        ]
        for vec, color in axes:
            self._arrow(p, origin, project(vec), _color(color, 235), 1.9, head=6.0)
        p.setPen(QPen(_color(theme.TEXT, 220), 1.0))
        p.setBrush(_color(theme.TEXT, 230))
        p.drawEllipse(origin, 3.2, 3.2)
        font = QFont(theme.FONT_UI)
        font.setPixelSize(8)
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        for vec, color, label in (
            (axes[0][0], axes[0][1], "X"),
            (axes[1][0], axes[1][1], "Y"),
            (axes[2][0], axes[2][1], "Z"),
        ):
            pt = project(vec * 1.18)
            p.setPen(QColor(color))
            p.drawText(QRectF(pt.x() - 8, pt.y() - 8, 16, 16), Qt.AlignCenter, label)
        p.setFont(theme.ui_font(8))
        p.setPen(QColor(theme.MUTED_DIM))
        p.drawText(
            QRectF(origin.x() - 26, origin.y() + 7, 52, 14),
            Qt.AlignCenter,
            "BASE",
        )

    def _draw_labels(
        self,
        p: QPainter,
        projection,
        camera: np.ndarray,
        board: np.ndarray,
        cam_size: float,
        board_w: float,
        board_h: float,
    ) -> None:
        project, *_ = projection
        board_center = project(
            board[:3, 3]
            + board[:3, 0] * board_w / 2
            + board[:3, 1] * board_h / 2
        )
        cam_center = project(camera[:3, 3])
        self._label(p, board_center, "标定板", theme.ACCENT)
        self._label(p, cam_center, "相机", theme.BLUE)

    def _label(self, p: QPainter, anchor: QPointF, text: str, color: str) -> None:
        font = QFont(theme.FONT_UI)
        font.setPixelSize(9)
        font.setWeight(QFont.DemiBold)
        metrics = QFontMetricsF(font)
        width = metrics.horizontalAdvance(text) + 14
        height = metrics.height() + 4
        x = anchor.x() + 10
        y = anchor.y() - height - 8
        if x + width > self.width() - 10:
            x = anchor.x() - width - 10
        if y < 6:
            y = anchor.y() + 10
        if y + height > self.height() - 6:
            y = self.height() - height - 6
        rect = QRectF(x, y, width, height)
        p.setPen(QPen(_color(color, 90), 0.8))
        p.setBrush(_color("#FFFFFF", 222))
        p.drawRoundedRect(rect, 4, 4)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(rect, Qt.AlignCenter, text)

    def _draw_legend(self, p: QPainter) -> None:
        font = QFont(theme.FONT_UI)
        font.setPixelSize(9)
        p.setFont(font)
        metrics = QFontMetricsF(font)
        items = [
            (theme.TEXT, "基座", "line"),
            ("#64748B", "末端", "dot"),
            (theme.BLUE, "相机", "line"),
            (theme.ACCENT, "标定板", "patch"),
        ]
        x = 14.0
        y = 13.0
        for color, label, kind in items:
            if kind == "line":
                p.setPen(QPen(QColor(color), 1.6))
                p.drawLine(QPointF(x, y + 7), QPointF(x + 11, y + 7))
                x += 14
            elif kind == "dot":
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(color))
                p.drawEllipse(QPointF(x + 5, y + 7), 2.4, 2.4)
                x += 14
            else:
                p.setPen(QPen(_color(color, 200), 1.0))
                p.setBrush(_color(color, 60))
                p.drawRect(QRectF(x, y + 3, 11, 8))
                x += 15
            p.setPen(QColor(theme.MUTED))
            p.drawText(QPointF(x, y + 10), label)
            x += metrics.horizontalAdvance(label) + 16

    def _draw_hint(self, p: QPainter) -> None:
        font = QFont(theme.FONT_UI)
        font.setPixelSize(8)
        p.setFont(font)
        p.setPen(QColor(theme.MUTED_DIM))
        p.drawText(
            QRectF(10, self.height() - 23, self.width() - 20, 14),
            Qt.AlignRight | Qt.AlignVCenter,
            f"拖动旋转 · 滚轮缩放 {self._zoom * 100:.0f}% · 双击复位",
        )

    @staticmethod
    def _arrow(
        p: QPainter,
        start: QPointF,
        end: QPointF,
        color: QColor,
        width: float,
        *,
        head: float = 5.0,
    ) -> None:
        p.setPen(QPen(color, width))
        p.drawLine(start, end)
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        length = math.hypot(dx, dy)
        if length < 1e-6:
            return
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        tip = end
        base = QPointF(end.x() - ux * head, end.y() - uy * head)
        tri = QPolygonF(
            [
                tip,
                QPointF(base.x() + px * head * 0.48, base.y() + py * head * 0.48),
                QPointF(base.x() - px * head * 0.48, base.y() - py * head * 0.48),
            ]
        )
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(tri)
