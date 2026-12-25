"""Interactive camera-intrinsic calibration dialog."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PyQt5.QtCore import QTimer, Qt
from PyQt5.QtGui import QIcon, QImage, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.boards import (
    BoardCorrespondences,
    BoardSpec,
    detect_board_points,
    draw_correspondences,
)
from ..core.hardware import (
    CameraDevice,
    CameraIntrinsics,
    list_cameras_for_backend,
    preferred_resolution,
    orbbec_available,
    realsense_available,
)
from ..core.intrinsics import (
    uvc_identity,
    IntrinsicResult,
    build_intrinsics_payload,
    calibrate_camera_intrinsics,
    save_intrinsics_payload,
)
from . import theme
from .camera_worker import CameraWorker
from .widgets import (
    Card,
    ImageCanvas,
    PageHeader,
    badge,
    glyph_pixmap,
)

MIN_CORNERS = 8
MIN_VIEWS = 5
RECOMMENDED_VIEWS = 12


def _find_resolution_index(combo, size) -> int:
    if size is None:
        return -1
    target = tuple(size)
    for i in range(combo.count()):
        data = combo.itemData(i)
        if data is not None and tuple(data) == target:
            return i
    return -1


@dataclass
class _IntrinsicView:
    corr: BoardCorrespondences
    image: np.ndarray


def _bgr_pixmap(image: np.ndarray, width: int, height: int) -> QPixmap:
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    rgb = np.ascontiguousarray(rgb)
    h, w, ch = rgb.shape
    qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(qimg).scaled(
        width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation
    )


class IntrinsicsDialog(QDialog):
    """Calibrate a camera's pinhole intrinsics from live board views."""

    def __init__(self, parent, *, board: BoardSpec, project_root: Path):
        super().__init__(parent)
        self.setWindowTitle("相机内参标定")
        self.setWindowIcon(parent.windowIcon() if parent is not None else QIcon())
        self.setModal(True)
        self.setMinimumSize(1080, 720)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(1240, avail.width() - 80), min(880, avail.height() - 80))
        else:
            self.resize(1240, 840)

        self.board = board
        self.project_root = Path(project_root)
        self.result_data: dict | None = None
        self._views: list[_IntrinsicView] = []
        self._thumbnails: list[QWidget] = []
        self._result: IntrinsicResult | None = None
        self._result_payload: dict | None = None
        self._camera_worker: CameraWorker | None = None
        self._camera_info: CameraIntrinsics | None = None
        self._camera_name = ""
        self._camera_path = ""
        self._camera_backend_used = ""
        self._camera_connected = False
        self._camera_starting = False
        self._camera_stopping = False
        self._camera_error_text = ""
        self._latest_frame: np.ndarray | None = None
        self._latest_corr: BoardCorrespondences | None = None
        self._last_detect_at = 0.0
        self._first_frame = True
        self._camera_watchdog = QTimer(self)
        self._camera_watchdog.setSingleShot(True)
        self._camera_watchdog.timeout.connect(self._camera_watchdog_fired)
        self._frame_times: list[float] = []
        self._last_fps_update = 0.0
        self._cleaned = False
        self._accepted = False

        self._build_ui()
        self._refresh_cameras()
        if (
            self._current_backend() == "realsense"
            and self.camera_device.currentData() is None
        ):
            for fallback in ("orbbec", "uvc"):
                try:
                    if list_cameras_for_backend(fallback):
                        index = self.camera_backend.findData(fallback)
                        if index >= 0:
                            self.camera_backend.setCurrentIndex(index)
                        break
                except Exception:
                    continue
        self._update_actions()
        self._update_hint()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(11)

        header = PageHeader(
            "CAMERA INTRINSICS",
            "相机内参标定",
            "固定内参目标（焦距、主点、畸变），移动相机或标定板采集多个不同姿态，"
            "然后求解并应用到标定流程。",
        )
        close_btn = QPushButton("关闭")
        close_btn.setProperty("variant", "ghost")
        close_btn.clicked.connect(self.reject)
        header.add_action(close_btn)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)

        left = QVBoxLayout()
        left.setSpacing(10)
        body.addLayout(left, 62)
        left.addWidget(self._build_live_card(), 1)
        left.addWidget(self._build_views_card())

        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        right_scroll.setFixedWidth(394)
        right_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        right_scroll.viewport().setAutoFillBackground(False)
        right_content = QWidget()
        right_content.setStyleSheet("background: transparent;")
        right_scroll.setWidget(right_content)
        right = QVBoxLayout(right_content)
        right.setContentsMargins(0, 0, 3, 0)
        right.setSpacing(10)
        right.addWidget(self._build_camera_card())
        right.addWidget(self._build_result_card())
        right.addStretch(1)
        body.addWidget(right_scroll)

        outer.addWidget(self._build_action_bar())

    def _build_live_card(self) -> Card:
        card = Card("实时画面", margins=(13, 11, 13, 12), spacing=8)
        self.fps_badge = badge("0 fps", "neutral")
        self.resolution_badge = badge("—", "neutral")
        card.header_actions.addWidget(self.fps_badge)
        card.header_actions.addWidget(self.resolution_badge)
        self.canvas = ImageCanvas()
        self.canvas.setMinimumHeight(300)
        self.canvas.set_placeholder("连接相机后显示标定板角点")
        card.body.addWidget(self.canvas, 1)
        info = QFrame()
        info.setProperty("panel", True)
        info_layout = QHBoxLayout(info)
        info_layout.setContentsMargins(11, 7, 11, 7)
        info_layout.setSpacing(7)
        self.detect_badge = badge("等待相机", "neutral")
        self.corners_badge = badge("角点 —", "neutral")
        info_layout.addWidget(self.detect_badge)
        info_layout.addWidget(self.corners_badge)
        info_layout.addStretch(1)
        hint = QLabel("尽量让标定板覆盖画面不同区域，并改变倾斜角度")
        hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        info_layout.addWidget(hint)
        card.body.addWidget(info)
        self.camera_warning = QLabel("")
        self.camera_warning.setWordWrap(True)
        self.camera_warning.setStyleSheet(
            f"color: {theme.AMBER}; background: {theme.AMBER_WASH}; "
            "border: 1px solid #F2C86B; border-radius: 6px; padding: 5px 8px; "
            "font-size: 9px;"
        )
        self.camera_warning.hide()
        card.body.addWidget(self.camera_warning)
        return card

    def _build_views_card(self) -> Card:
        card = Card("标定图像", margins=(13, 10, 13, 11), spacing=7)
        self.views_badge = badge("0 张", "neutral")
        card.header_actions.addWidget(self.views_badge)
        self.undo_button = QPushButton("撤销")
        self.undo_button.setProperty("variant", "ghost")
        self.undo_button.setProperty("small", True)
        self.undo_button.clicked.connect(self._undo_view)
        card.header_actions.addWidget(self.undo_button)
        self.clear_button = QPushButton("清空")
        self.clear_button.setProperty("variant", "ghost")
        self.clear_button.setProperty("small", True)
        self.clear_button.clicked.connect(self._clear_views)
        card.header_actions.addWidget(self.clear_button)

        self.views_scroll = QScrollArea()
        self.views_scroll.setWidgetResizable(True)
        self.views_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.views_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.views_scroll.setFixedHeight(91)
        self.views_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        self.views_scroll.viewport().setAutoFillBackground(False)
        self.views_widget = QWidget()
        self.views_widget.setStyleSheet("background: transparent;")
        self.views_layout = QHBoxLayout(self.views_widget)
        self.views_layout.setContentsMargins(0, 0, 0, 0)
        self.views_layout.setSpacing(7)
        self.views_layout.addStretch(1)
        self.views_scroll.setWidget(self.views_widget)
        card.body.addWidget(self.views_scroll)
        self.views_placeholder = QLabel("采集的标定图像会显示在这里")
        self.views_placeholder.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px;"
        )
        self.views_layout.insertWidget(0, self.views_placeholder)
        return card

    def _build_camera_card(self) -> Card:
        card = Card("相机", margins=(13, 10, 13, 10), spacing=7)
        self.camera_badge = badge("未连接", "neutral")
        card.header_actions.addWidget(self.camera_badge)

        self.camera_backend = QComboBox()
        self.camera_backend.addItem("Intel RealSense", "realsense")
        self.camera_backend.addItem("USB 相机 / UVC", "uvc")
        self.camera_backend.addItem("Orbbec（Gemini 等）", "orbbec")
        self.camera_backend.currentIndexChanged.connect(self._backend_changed)
        card.body.addWidget(self.camera_backend)

        device_row = QHBoxLayout()
        device_row.setSpacing(6)
        self.camera_device = QComboBox()
        self.camera_device.setMinimumWidth(150)
        self.camera_device.currentIndexChanged.connect(self._device_changed)
        device_row.addWidget(self.camera_device, 1)
        self.refresh_button = QPushButton()
        self.refresh_button.setIcon(QIcon(glyph_pixmap("refresh", theme.MUTED, 15)))
        self.refresh_button.setFixedWidth(32)
        self.refresh_button.clicked.connect(self._refresh_cameras)
        device_row.addWidget(self.refresh_button)
        card.body.addLayout(device_row)

        camera_cfg = QHBoxLayout()
        camera_cfg.setSpacing(6)
        self.camera_resolution = QComboBox()
        self.camera_fps = QComboBox()
        for fps in (30, 15, 6):
            self.camera_fps.addItem(f"{fps} fps", fps)
        camera_cfg.addWidget(self.camera_resolution, 1)
        camera_cfg.addWidget(self.camera_fps, 1)
        card.body.addLayout(camera_cfg)

        self.connect_button = QPushButton("连接相机")
        self.connect_button.setObjectName("intrinsics_camera_connect")
        self.connect_button.setIcon(QIcon(glyph_pixmap("camera", theme.TEXT_SOFT, 16)))
        self.connect_button.clicked.connect(self._toggle_camera)
        card.body.addWidget(self.connect_button)
        self.camera_hint = QLabel("")
        self.camera_hint.setWordWrap(True)
        self.camera_hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        card.body.addWidget(self.camera_hint)
        return card

    def _build_result_card(self) -> Card:
        card = Card("内参求解", margins=(13, 10, 13, 10), spacing=7)
        self.result_quality = badge("尚未求解", "neutral")
        card.header_actions.addWidget(self.result_quality)
        self.views_text = QLabel(f"0 / 推荐 {RECOMMENDED_VIEWS} 张")
        self.views_text.setStyleSheet(f"color: {theme.MUTED}; font-size: 9px;")
        card.body.addWidget(self.views_text)
        self.progress = QProgressBar()
        self.progress.setRange(0, RECOMMENDED_VIEWS)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        card.body.addWidget(self.progress)
        self.result_text = QLabel("至少采集 5 张图像后求解；建议 10–15 张。")
        self.result_text.setWordWrap(True)
        self.result_text.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px; line-height: 1.45;"
        )
        self.result_text.setTextFormat(Qt.RichText)
        card.body.addWidget(self.result_text)
        self.fix_k3 = QCheckBox("固定 k3（推荐，更稳定）")
        self.fix_k3.setChecked(True)
        self.fix_k3.setToolTip(
            "视角数量有限时，k3 容易过拟合；固定为 0 通常更稳定。"
        )
        self.fix_k3.stateChanged.connect(self._fix_k3_changed)
        card.body.addWidget(self.fix_k3)
        note = QLabel(
            "提示：标准内参模型为针孔 + k1/k2/p1/p2/k3。"
            "图像分辨率必须与后续采集一致。"
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        card.body.addWidget(note)
        return card

    def _build_action_bar(self) -> QFrame:
        bar = QFrame()
        bar.setProperty("panel", True)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(13, 8, 13, 8)
        layout.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.action_hint = QLabel("")
        self.action_hint.setWordWrap(True)
        self.action_hint.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 9px;"
        )
        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px;"
        )
        texts.addWidget(self.action_hint)
        texts.addWidget(self.message_label)
        layout.addLayout(texts, 1)

        self.solve_button = QPushButton("求解内参")
        self.solve_button.setIcon(QIcon(glyph_pixmap("grid", theme.TEXT_SOFT, 16)))
        self.solve_button.clicked.connect(self._solve)
        layout.addWidget(self.solve_button)

        self.capture_button = QPushButton("采集当前视角")
        self.capture_button.setObjectName("intrinsics_capture")
        self.capture_button.setProperty("variant", "primary")
        self.capture_button.setIcon(QIcon(glyph_pixmap("camera", "#FFFFFF", 18)))
        self.capture_button.setMinimumSize(174, 40)
        self.capture_button.clicked.connect(self._capture_view)
        layout.addWidget(self.capture_button)

        self.apply_button = QPushButton("应用内参")
        self.apply_button.setObjectName("intrinsics_apply")
        self.apply_button.setIcon(QIcon(glyph_pixmap("check", theme.TEXT_SOFT, 16)))
        self.apply_button.clicked.connect(self._apply)
        layout.addWidget(self.apply_button)
        return bar

    # ------------------------------------------------------------- cameras
    def _current_backend(self) -> str:
        return str(self.camera_backend.currentData() or "realsense")

    def _backend_changed(self, _index: int) -> None:
        if self._camera_connected or self._camera_starting:
            return
        self._refresh_cameras()
        self._update_actions()

    def _device_changed(self, _index: int) -> None:
        if self._camera_connected or self._camera_starting:
            return
        self._update_resolution_choices()
        self._update_actions()

    def _update_resolution_choices(self) -> None:
        backend = self._current_backend()
        device = self.camera_device.currentData()
        previous = self.camera_resolution.currentData()
        self.camera_resolution.blockSignals(True)
        self.camera_resolution.clear()
        sizes: list[tuple[int, int]]
        if backend in ("uvc", "orbbec") and isinstance(device, CameraDevice):
            sizes = list(device.resolutions)
        else:
            sizes = [(640, 480), (848, 480), (960, 540), (1280, 720)]
        if not sizes:
            sizes = [(640, 480), (1280, 720)]
        for w, h in sizes:
            self.camera_resolution.addItem(f"{w} × {h}", (int(w), int(h)))
        chosen = (
            previous
            if previous in sizes
            else (preferred_resolution(sizes) or sizes[0])
        )
        index = _find_resolution_index(self.camera_resolution, chosen)
        if index >= 0:
            self.camera_resolution.setCurrentIndex(index)
        self.camera_resolution.blockSignals(False)

    def _refresh_cameras(self) -> None:
        if self._camera_connected or self._camera_starting:
            return
        backend = self._current_backend()
        self.camera_device.blockSignals(True)
        self.camera_device.clear()
        self.camera_badge.setText("未连接")
        self.camera_badge.set_tone("neutral")
        try:
            devices = list_cameras_for_backend(backend)
        except Exception as exc:  # noqa: BLE001
            self.camera_device.addItem("相机枚举失败", None)
            self.camera_hint.setText(str(exc))
            self.camera_badge.setText("不可用")
            self.camera_badge.set_tone("bad")
            self.camera_device.blockSignals(False)
            self._update_resolution_choices()
            self._update_actions()
            return
        if backend == "realsense" and not realsense_available():
            self.camera_device.addItem("未安装 pyrealsense2", None)
            self.camera_hint.setText("安装 pyrealsense2 后可标定 RealSense 内参。")
            self.camera_badge.setText("不可用")
            self.camera_badge.set_tone("bad")
        elif backend == "orbbec" and not orbbec_available():
            self.camera_device.addItem("未安装 pyorbbecsdk", None)
            self.camera_hint.setText(
                "安装 Orbbec Python SDK（pyorbbecsdk）后可连接相机。"
            )
            self.camera_badge.setText("不可用")
            self.camera_badge.set_tone("bad")
        elif not devices:
            self.camera_device.addItem(
                {
                    "uvc": "未发现 UVC 相机",
                    "orbbec": "未发现 Orbbec 相机",
                }.get(backend, "未发现 RealSense"),
                None,
            )
            self.camera_hint.setText("检查相机连接和访问权限。")
            self.camera_badge.setText("未发现")
            self.camera_badge.set_tone("bad")
        else:
            for device in devices:
                self.camera_device.addItem(device.label(), device)
            self.camera_hint.setText(
                f"发现 {len(devices)} 台相机，尚未启动视频流。"
                + (" 高分辨率建议使用 USB3 接口。" if backend == "uvc" else "")
            )
        self.camera_device.blockSignals(False)
        self._update_resolution_choices()
        self._update_actions()

    def _toggle_camera(self) -> None:
        if self._camera_starting:
            return
        if self._camera_connected:
            if self._views:
                self._set_message("已有标定图像，不能断开或更换相机。", "warn")
                return
            self._stop_camera()
        else:
            self._start_camera()

    def _start_camera(self) -> None:
        device = self.camera_device.currentData()
        if not isinstance(device, CameraDevice):
            self._set_message("没有可连接的相机", "bad")
            return
        width, height = self.camera_resolution.currentData()
        fps = self.camera_fps.currentData()
        self._camera_starting = True
        self.camera_badge.setText("启动中")
        self.camera_badge.set_tone("warn")
        self.connect_button.setText("正在连接…")
        self.connect_button.setEnabled(False)
        self._set_controls_enabled(False)
        self._set_message("正在启动相机…", "neutral")
        QApplication.processEvents()

        worker = CameraWorker(
            self._current_backend(),
            device,
            int(width),
            int(height),
            int(fps),
            parent=self,
        )
        self._camera_worker = worker
        worker.cameraOpened.connect(self._on_camera_opened)
        worker.frameReady.connect(self._on_frame)
        worker.failed.connect(self._on_camera_failed)
        worker.finished.connect(self._on_camera_thread_finished)
        worker.start()
        self._camera_watchdog.start(10000)
        self._update_actions()

    def _camera_watchdog_fired(self) -> None:
        if self._camera_starting:
            message = "相机启动超时。请降低分辨率、检查 USB3 连接或更换相机。"
        elif self._camera_connected:
            message = "相机超过 5 秒没有返回画面，视频流可能已中断。"
        else:
            return
        self._on_camera_failed(message)

    def _on_camera_opened(self, info: CameraIntrinsics) -> None:
        if self._camera_worker is None:
            return
        self._camera_starting = False
        self._camera_connected = True
        self._camera_watchdog.start(5000)
        self._camera_info = info
        self._camera_name = info.name
        self._camera_path = info.serial
        self._camera_backend_used = self._current_backend()
        self.camera_badge.setText("已连接")
        self.camera_badge.set_tone("good")
        self.connect_button.setText("断开相机")
        self.connect_button.setEnabled(True)
        self.camera_hint.setText(
            f"{info.name} · {info.serial} · {info.width}×{info.height} @ {info.fps}fps"
        )
        self.resolution_badge.setText(f"{info.width}×{info.height}")
        if self._current_backend() == "realsense" and info.warning:
            self.camera_warning.setText(info.warning)
            self.camera_warning.show()
        else:
            self.camera_warning.hide()
        self._first_frame = True
        self._set_message("相机已连接，等待标定板…", "good")
        self._update_actions()

    def _on_camera_failed(self, message: str) -> None:
        self._camera_watchdog.stop()
        if self._camera_stopping:
            return
        self._camera_error_text = message
        self._camera_starting = False
        self._camera_connected = False
        self._stop_camera_worker_only()
        self._clear_live_state("相机连接失败")
        self.camera_badge.setText("连接失败")
        self.camera_badge.set_tone("bad")
        self.connect_button.setText("连接相机")
        self.connect_button.setEnabled(True)
        self._set_controls_enabled(True)
        self._set_message(message, "bad")
        self._update_actions()
        QMessageBox.warning(self, "相机连接失败", message)

    def _on_camera_thread_finished(self) -> None:
        if self._camera_stopping or self._camera_worker is None:
            return
        self._camera_watchdog.stop()
        if self.sender() is self._camera_worker:
            self._camera_worker = None
        self._camera_connected = False
        self._camera_starting = False
        self._clear_live_state("相机视频流已结束")
        self.camera_badge.setText("已断开")
        self.camera_badge.set_tone("warn")
        self.connect_button.setText("连接相机")
        self._set_controls_enabled(True)
        self._update_actions()

    def _stop_camera_worker_only(self) -> None:
        worker = self._camera_worker
        self._camera_worker = None
        self._camera_stopping = True
        try:
            if worker is not None:
                worker.stop()
        finally:
            self._camera_stopping = False

    def _clear_live_state(self, placeholder: str) -> None:
        self._camera_info = None
        self._latest_frame = None
        self._latest_corr = None
        self._first_frame = True
        self.canvas.set_placeholder(placeholder)
        self.resolution_badge.setText("—")
        self.camera_warning.hide()
        self.detect_badge.setText("等待相机")
        self.detect_badge.set_tone("neutral")
        self.corners_badge.setText("角点 —")

    def _stop_camera(self) -> None:
        self._camera_watchdog.stop()
        self._camera_stopping = True
        worker = self._camera_worker
        self._camera_worker = None
        try:
            if worker is not None:
                worker.stop()
        finally:
            self._camera_stopping = False
        self._camera_connected = False
        self._camera_starting = False
        self._clear_live_state("连接相机后显示标定板角点")
        self.camera_badge.setText("未连接")
        self.camera_badge.set_tone("neutral")
        self.connect_button.setText("连接相机")
        self._set_controls_enabled(True)
        self._update_actions()
        self._update_hint()

    # --------------------------------------------------------------- frames
    def _on_frame(self, frame: np.ndarray) -> None:
        if self._camera_info is None:
            return
        self._latest_frame = frame
        self._camera_watchdog.start(5000)
        now = time.monotonic()
        self._frame_times.append(now)
        if len(self._frame_times) > 30:
            self._frame_times = self._frame_times[-30:]
        if now - self._last_fps_update > 0.7:
            self._last_fps_update = now
            if len(self._frame_times) >= 2:
                elapsed = self._frame_times[-1] - self._frame_times[0]
                fps = (len(self._frame_times) - 1) / elapsed if elapsed > 0 else 0
                self.fps_badge.setText(f"{fps:.0f} fps")
                self.fps_badge.set_tone("good" if fps >= 8 else "warn")
        if now - self._last_detect_at >= 1.0 / 8.0:
            self._last_detect_at = now
            try:
                self._latest_corr = detect_board_points(
                    frame, self.board if self._views else None, min_corners=4
                )
            except Exception:
                self._latest_corr = None
            self._update_detect_badges()
        self._render_live()
        self._update_actions()
        self._update_hint()

    def _render_live(self) -> None:
        if self._latest_frame is None:
            return
        image = draw_correspondences(self._latest_frame, self._latest_corr)
        self.canvas.set_bgr(image, reset_view=self._first_frame)
        self._first_frame = False

    def _update_detect_badges(self) -> None:
        corr = self._latest_corr
        if corr is None:
            self.detect_badge.setText("未检测到板卡")
            self.detect_badge.set_tone("bad")
            self.corners_badge.setText("角点 —")
            self.corners_badge.set_tone("neutral")
            return
        enough = corr.n_corners >= MIN_CORNERS
        self.detect_badge.setText("板卡可用" if enough else "角点不足")
        self.detect_badge.set_tone("good" if enough else "warn")
        self.corners_badge.setText(f"{corr.board.layout_name} · {corr.n_corners}/{corr.board.corner_count} 角点")
        self.corners_badge.set_tone("good" if enough else "warn")

    # --------------------------------------------------------------- views
    def _capture_view(self) -> None:
        if self._latest_frame is None or self._camera_info is None:
            self._set_message("没有可用的相机画面", "bad")
            return
        corr = None
        try:
            corr = detect_board_points(
                self._latest_frame, self.board if self._views else None, min_corners=MIN_CORNERS
            )
        except Exception:
            corr = None
        if corr is None:
            self._set_message(
                f"未检测到至少 {MIN_CORNERS} 个角点，拒绝采集", "warn"
            )
            return
        self.board = corr.board
        image = self._latest_frame.copy()
        self._views.append(_IntrinsicView(corr=corr, image=image))
        self._add_thumbnail(image, corr)
        self._invalidate_result()
        self._refresh_view_state()
        self._set_message(
            f"已采集第 {len(self._views)} 张 · {corr.board.layout_name} · {corr.n_corners}/{corr.board.corner_count} 角点", "good"
        )
        self._update_actions()
        self._update_hint()

    def _add_thumbnail(self, image: np.ndarray, corr: BoardCorrespondences) -> None:
        self.views_placeholder.hide()
        holder = QFrame()
        holder.setProperty("panel", True)
        holder.setFixedSize(112, 82)
        box = QVBoxLayout(holder)
        box.setContentsMargins(4, 4, 4, 4)
        box.setSpacing(1)
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignCenter)
        image_label.setPixmap(_bgr_pixmap(image, 100, 56))
        box.addWidget(image_label)
        caption = QLabel(f"#{len(self._views) - 1} · {corr.n_corners} pts")
        caption.setAlignment(Qt.AlignCenter)
        caption.setStyleSheet(f"color: {theme.MUTED}; font-size: 8px;")
        box.addWidget(caption)
        self.views_layout.insertWidget(len(self._thumbnails), holder)
        self._thumbnails.append(holder)
        QTimer.singleShot(
            0,
            lambda: self.views_scroll.horizontalScrollBar().setValue(
                self.views_scroll.horizontalScrollBar().maximum()
            ),
        )

    def _undo_view(self) -> None:
        if not self._views:
            return
        self._views.pop()
        widget = self._thumbnails.pop() if self._thumbnails else None
        if widget is not None:
            self.views_layout.removeWidget(widget)
            widget.deleteLater()
        self._invalidate_result()
        self._refresh_view_state()
        self._set_message("已撤销上一张", "neutral")
        self._update_actions()

    def _clear_views(self) -> None:
        if not self._views:
            return
        answer = QMessageBox.question(
            self,
            "清空标定图像",
            f"确定清空 {len(self._views)} 张标定图像吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        for widget in self._thumbnails:
            self.views_layout.removeWidget(widget)
            widget.deleteLater()
        self._thumbnails.clear()
        self._views.clear()
        self.views_placeholder.show()
        self._invalidate_result()
        self._refresh_view_state()
        self._set_message("已清空标定图像", "neutral")
        self._update_actions()

    def _refresh_view_state(self) -> None:
        count = len(self._views)
        self.views_badge.setText(f"{count} 张")
        self.views_text.setText(f"{count} / 推荐 {RECOMMENDED_VIEWS} 张")
        self.progress.setValue(min(count, RECOMMENDED_VIEWS))
        self.views_badge.set_tone(
            "good" if count >= RECOMMENDED_VIEWS else "warn" if count >= MIN_VIEWS else "neutral"
        )

    def _invalidate_result(self) -> None:
        self._result = None
        self._result_payload = None
        self.result_quality.setText("尚未求解")
        self.result_quality.set_tone("neutral")
        self.result_text.setText(
            f"已采集 {len(self._views)} 张。至少 {MIN_VIEWS} 张后可求解。"
        )
        self._update_actions()

    def _fix_k3_changed(self, _state: int) -> None:
        if self._result is not None:
            self._invalidate_result()
            self._set_message("内参模型已修改，请重新求解", "warn")

    # --------------------------------------------------------------- solve
    def _solve(self) -> None:
        if len(self._views) < MIN_VIEWS:
            self._set_message(f"至少需要 {MIN_VIEWS} 张标定图像", "warn")
            return
        image = self._views[0].image
        image_size = (int(image.shape[1]), int(image.shape[0]))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = calibrate_camera_intrinsics(
                [v.corr for v in self._views],
                image_size,
                fix_k3=self.fix_k3.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self._set_message(f"求解失败：{exc}", "bad")
            QMessageBox.warning(self, "内参求解失败", str(exc))
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()
        self._result = result
        self._result_payload = build_intrinsics_payload(
            result,
            camera_name=self._camera_name,
            camera_path=self._camera_path,
            board=self.board,
        )
        tone = {
            "优秀": "good",
            "良好": "accent",
            "可用": "warn",
            "偏低": "bad",
        }.get(result.quality, "neutral")
        self.result_quality.setText(f"{result.quality} · {result.rms_px:.3f} px")
        self.result_quality.set_tone(tone)
        dist_text = " ".join(f"{v: .5f}" for v in result.dist)
        fx, fy = result.K[0, 0], result.K[1, 1]
        cx, cy = result.K[0, 2], result.K[1, 2]
        worst = max(result.per_view_errors) if result.per_view_errors else 0.0
        warning = ""
        if result.dist.size and float(np.max(np.abs(result.dist))) > 1.0:
            warning = (
                f"<br><span style='color:{theme.AMBER};font-size:8px'>"
                "畸变系数偏大，建议增加不同倾角、不同距离和画面边缘的标定视角。</span>"
            )
        self.result_text.setText(
            f"<b>RMS</b> {result.rms_px:.3f} px · <b>最差视角</b> {worst:.3f} px<br>"
            f"fx {fx:.2f} · fy {fy:.2f}<br>"
            f"cx {cx:.2f} · cy {cy:.2f}<br>"
            f"<span style='color:{theme.MUTED};font-size:8px'>"
            f"dist {dist_text}</span>{warning}"
        )
        self._update_actions()
        self._set_message(
            f"内参求解完成：RMS {result.rms_px:.3f} px（{result.quality}）",
            "good" if result.quality in ("优秀", "良好") else "warn",
        )


    # --------------------------------------------------------------- apply
    def _apply(self) -> None:
        if self._result is None or self._result_payload is None:
            return
        meta = {
            "backend": self._camera_backend_used,
            "name": self._camera_name,
            "path": self._camera_path,
            "width": self._result.width,
            "height": self._result.height,
        }
        payload = dict(self._result_payload)
        payload["camera"]["name"] = self._camera_name
        payload["camera"]["path"] = self._camera_path
        payload["camera"]["backend"] = self._camera_backend_used
        if self._camera_backend_used == "uvc":
            payload["camera"]["uvc_id"] = uvc_identity(self._camera_path)
        try:
            written = save_intrinsics_payload(
                self.project_root,
                payload,
                camera_name=self._camera_name,
                width=self._result.width,
                height=self._result.height,
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "保存内参失败", str(exc))
            return
        self.result_data = {
            "K": self._result.K,
            "dist": self._result.dist,
            "width": self._result.width,
            "height": self._result.height,
            "rms": self._result.rms_px,
            "meta": meta,
            "path": written,
            "payload": payload,
        }
        self._accepted = True
        self.accept()

    # --------------------------------------------------------------- state
    def _update_actions(self) -> None:
        count = len(self._views)
        locked = count > 0
        if not self._camera_starting:
            editable = not self._camera_connected and not locked
            self.camera_backend.setEnabled(editable)
            self.camera_device.setEnabled(
                isinstance(self.camera_device.currentData(), CameraDevice)
                and editable
            )
            self.camera_resolution.setEnabled(editable)
            self.camera_fps.setEnabled(editable)
            self.refresh_button.setEnabled(editable)
        if self._camera_connected:
            self.connect_button.setText("断开相机")
            self.connect_button.setEnabled(not locked)
        elif self._camera_starting:
            self.connect_button.setText("正在连接…")
            self.connect_button.setEnabled(False)
        else:
            self.connect_button.setText("连接相机")
            self.connect_button.setEnabled(
                isinstance(self.camera_device.currentData(), CameraDevice)
            )
        self.undo_button.setEnabled(count > 0)
        self.clear_button.setEnabled(count > 0)
        self.solve_button.setEnabled(count >= MIN_VIEWS)
        self.capture_button.setEnabled(
            self._camera_connected
            and self._latest_frame is not None
            and self._latest_corr is not None
            and self._latest_corr.n_corners >= MIN_CORNERS
        )
        self.apply_button.setEnabled(self._result is not None)
        self.views_text.setText(f"{count} / 推荐 {RECOMMENDED_VIEWS} 张")

    def _set_controls_enabled(self, enabled: bool) -> None:
        locked = len(self._views) > 0
        can_edit = enabled and not locked
        self.camera_backend.setEnabled(can_edit)
        self.camera_device.setEnabled(can_edit)
        self.camera_resolution.setEnabled(can_edit)
        self.camera_fps.setEnabled(can_edit)
        self.refresh_button.setEnabled(can_edit)

    def _update_hint(self) -> None:
        if not self._camera_connected:
            self.action_hint.setText("连接相机后可采集标定图像。")
        elif self._latest_corr is None:
            self.action_hint.setText("请让整板正对相机、靠近并对焦，避开反光。")
        elif self._latest_corr.n_corners < MIN_CORNERS:
            self.action_hint.setText(f"角点不足：需要至少 {MIN_CORNERS} 个。")
        elif len(self._views) < MIN_VIEWS:
            self.action_hint.setText(
                f"已就绪。至少采集 {MIN_VIEWS} 张，建议 {RECOMMENDED_VIEWS} 张不同姿态。"
            )
        else:
            self.action_hint.setText("可继续采集，或点击“求解内参”。")

    def _set_message(self, text: str, tone: str = "neutral") -> None:
        color = {
            "neutral": theme.MUTED,
            "good": theme.GREEN,
            "warn": theme.AMBER,
            "bad": theme.RED,
        }.get(tone, theme.MUTED)
        self.message_label.setText(text)
        self.message_label.setStyleSheet(
            f"color: {color}; font-size: 9px; font-weight: 500;"
        )

    # --------------------------------------------------------------- close
    def reject(self) -> None:
        if self._views and not self._accepted:
            answer = QMessageBox.question(
                self,
                "退出内参标定？",
                f"已采集 {len(self._views)} 张图像但尚未应用内参，退出后本次数据不会保留。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        super().reject()

    def done(self, result: int) -> None:
        self._cleanup()
        super().done(result)

    def _cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        self._stop_camera()
