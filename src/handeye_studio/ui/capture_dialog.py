"""Live hardware acquisition dialog: RealSense preview + LiteArm poses."""

from __future__ import annotations

import datetime as _dt
import time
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
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.boards import BoardSpec, detect_board, draw_overlay
from ..core.calibration import pose_diversity
from ..core.capture import CaptureRecord, CaptureSession
from ..core.dataset import MODE_EN_LABELS, MODE_EYE_IN_HAND, MODE_LABELS
from ..core.geometry import make_T, rpy_to_R
from ..core.hardware import (
    CameraDevice,
    CameraIntrinsics,
    LiteArmRobot,
    find_litearm_port,
    litearm_available,
    format_pose,
    list_cameras_for_backend,
    preferred_resolution,
    orbbec_available,
    realsense_available,
)
from ..core.intrinsics import (camera_identity_matches, default_intrinsics_dir,
                                list_saved_intrinsics, match_saved)
from . import theme
from .camera_worker import CameraWorker
from .widgets import (
    Card,
    ImageCanvas,
    PageHeader,
    badge,
    glyph_pixmap,
    hline,
)

RECOMMENDED_CAPTURES = 10


def _bgr_to_pixmap(image: np.ndarray, width: int, height: int) -> QPixmap:
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    rgb = np.ascontiguousarray(rgb)
    h, w, ch = rgb.shape
    qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(qimg).scaled(
        width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation
    )


def _find_resolution_index(combo, size) -> int:
    if size is None:
        return -1
    target = tuple(size)
    for i in range(combo.count()):
        data = combo.itemData(i)
        if data is not None and tuple(data) == target:
            return i
    return -1


class CaptureDialog(QDialog):
    """Modal capture workspace.  Read poses by default, with optional zero-gravity teaching."""

    def __init__(
        self,
        parent,
        *,
        mode: str,
        board: BoardSpec,
        project_root: Path,
        min_corners: int = 8,
        max_reproj_px: float = 2.0,
        K: np.ndarray | None = None,
        dist: np.ndarray | None = None,
        intrinsics_size: tuple[int, int] | None = None,
        intrinsics_ready: bool = False,
        intrinsics_source: str = "",
        intrinsics_meta: dict | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"现场采集 · {MODE_LABELS.get(mode, mode)}")
        self.setWindowIcon(parent.windowIcon() if parent is not None else QIcon())
        self.setModal(True)
        self.setMinimumSize(1100, 720)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(1280, avail.width() - 80), min(920, avail.height() - 80))
        else:
            self.resize(1280, 840)

        self.mode = mode
        self.board = board
        self.project_root = Path(project_root)
        self.min_corners = int(min_corners)
        self.max_reproj_px = float(max_reproj_px)
        self.K = None if K is None else np.asarray(K, dtype=float).copy()
        self.dist = None if dist is None else np.asarray(dist, dtype=float).copy()
        self.intrinsics_size = intrinsics_size
        self.intrinsics_ready = bool(intrinsics_ready)
        self.intrinsics_source = intrinsics_source
        self.intrinsics_meta = intrinsics_meta or {}
        self._page_model = (self.K, self.dist, self.intrinsics_size, self.intrinsics_ready,
                            self.intrinsics_source, self.intrinsics_meta)
        self._saved_models = list_saved_intrinsics(default_intrinsics_dir(self.project_root))
        self.result_folder: Path | None = None

        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self._session_folder = (
            self.project_root / "captures" / f"{mode}_{stamp}"
        )
        self.session: CaptureSession | None = None
        self._camera_worker: CameraWorker | None = None
        self._camera_info: CameraIntrinsics | None = None
        self._camera_connected = False
        self._camera_starting = False
        self._camera_stopping = False
        self._camera_error_text = ""
        self._latest_frame: np.ndarray | None = None
        self._latest_obs = None
        self._last_detect_at = 0.0
        self._frame_times: list[float] = []
        self._last_fps_update = 0.0
        self._first_frame = True
        self._camera_watchdog = QTimer(self)
        self._camera_watchdog.setSingleShot(True)
        self._camera_watchdog.timeout.connect(self._camera_watchdog_fired)

        self._litearm_ok = litearm_available()
        self._robot = LiteArmRobot()
        self._robot_connected = False
        self._robot_connecting = False
        self._tcp: list[float] | None = None
        self._pose_errors = 0
        self._last_pose_at = 0.0
        self._last_pose_T: np.ndarray | None = None
        self._pose_timer = QTimer(self)
        self._pose_timer.setInterval(260)
        self._pose_timer.timeout.connect(self._poll_pose)

        self._thumbnails: list[QWidget] = []
        self._cleaned = False
        self._accepted = False

        self._build_ui()
        self._refresh_cameras()
        meta_backend = str(self.intrinsics_meta.get("backend") or "")
        meta_path = str(self.intrinsics_meta.get("path") or "")
        if not meta_backend and meta_path.startswith("/dev/video"):
            meta_backend = "uvc"
        if meta_backend in ("uvc", "orbbec") and self._current_backend() != meta_backend:
            try:
                if list_cameras_for_backend(meta_backend):
                    index = self.camera_backend.findData(meta_backend)
                    if index >= 0:
                        self.camera_backend.setCurrentIndex(index)
            except Exception:
                pass
        if (
            self._current_backend() == "realsense"
            and self.camera_serial.currentData() is None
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
        if not self._litearm_ok:
            self.robot_hint.setText(
                "当前 Python 环境找不到 litearm SDK；数据导入与标定仍可正常使用。"
            )
        self._update_actions()
        self._update_hint()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(12)

        header = PageHeader(
            "LIVE ACQUISITION",
            "现场采集",
            "连接相机和机械臂，待机械臂停稳后采集图像和末端位姿。",
        )
        self.mode_badge = badge(MODE_EN_LABELS.get(self.mode, self.mode), "accent")
        header.add_action(self.mode_badge)
        close_btn = QPushButton("关闭")
        close_btn.setProperty("variant", "ghost")
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self.reject)
        header.add_action(close_btn)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        outer.addLayout(body, 1)

        left = QVBoxLayout()
        left.setSpacing(10)
        body.addLayout(left, 66)
        left.addWidget(self._build_live_card(), 1)
        left.addWidget(self._build_gallery_card())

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
        right.addWidget(self._build_connection_card())
        right.addWidget(self._build_capture_card())
        right.addStretch(1)
        body.addWidget(right_scroll)
        outer.addWidget(self._build_action_bar())

    def _build_action_bar(self) -> QFrame:
        bar = QFrame()
        bar.setProperty("panel", True)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(13, 8, 13, 8)
        layout.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        self.capture_hint = QLabel("")
        self.capture_hint.setWordWrap(True)
        self.capture_hint.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 9px;"
        )
        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px;"
        )
        texts.addWidget(self.capture_hint)
        texts.addWidget(self.message_label)
        layout.addLayout(texts, 1)

        self.undo_button = QPushButton("撤销上一张")
        self.undo_button.setProperty("variant", "ghost")
        self.undo_button.setProperty("small", True)
        self.undo_button.clicked.connect(self._undo_last)
        layout.addWidget(self.undo_button)

        self.finish_button = QPushButton("完成并载入标定")
        self.finish_button.setObjectName("finish_button")
        self.finish_button.setIcon(
            QIcon(glyph_pixmap("arrow-right", theme.TEXT_SOFT, 16))
        )
        self.finish_button.clicked.connect(self._finish)
        layout.addWidget(self.finish_button)

        self.capture_button = QPushButton("采集当前视角")
        self.capture_button.setObjectName("capture_button")
        self.capture_button.setProperty("variant", "primary")
        self.capture_button.setIcon(
            QIcon(glyph_pixmap("camera", "#FFFFFF", 18))
        )
        self.capture_button.setMinimumSize(174, 40)
        self.capture_button.setCursor(Qt.PointingHandCursor)
        self.capture_button.clicked.connect(self._capture_current)
        layout.addWidget(self.capture_button)
        return bar

    def _build_live_card(self) -> Card:
        card = Card("实时画面", margins=(13, 11, 13, 12), spacing=8)
        self.fps_badge = badge("0 fps", "neutral")
        self.resolution_badge = badge("—", "neutral")
        self.overlay_check = QCheckBox("检测叠加")
        self.overlay_check.setChecked(True)
        self.overlay_check.stateChanged.connect(lambda _v: self._render_live())
        card.header_actions.addWidget(self.overlay_check)
        card.header_actions.addWidget(self.fps_badge)
        card.header_actions.addWidget(self.resolution_badge)

        self.canvas = ImageCanvas()
        self.canvas.setMinimumHeight(300)
        self.canvas.set_placeholder("连接相机后显示实时画面")
        card.body.addWidget(self.canvas, 1)

        info = QFrame()
        info.setProperty("panel", True)
        info_layout = QHBoxLayout(info)
        info_layout.setContentsMargins(11, 7, 11, 7)
        info_layout.setSpacing(7)
        self.detect_badge = badge("等待相机", "neutral")
        self.corners_badge = badge("角点 —", "neutral")
        self.reproj_badge = badge("误差 —", "neutral")
        info_layout.addWidget(self.detect_badge)
        info_layout.addWidget(self.corners_badge)
        info_layout.addWidget(self.reproj_badge)
        info_layout.addStretch(1)
        self.intrinsics_label = QLabel("相机内参将在连接后读取")
        self.intrinsics_label.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px;"
        )
        info_layout.addWidget(self.intrinsics_label)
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

    def _build_gallery_card(self) -> Card:
        card = Card("已采集视角", margins=(13, 10, 13, 11), spacing=7)
        self.count_badge = badge("0 组", "neutral")
        card.header_actions.addWidget(self.count_badge)

        self.gallery_scroll = QScrollArea()
        self.gallery_scroll.setWidgetResizable(True)
        self.gallery_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.gallery_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.gallery_scroll.setFixedHeight(91)
        self.gallery_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        self.gallery_scroll.viewport().setAutoFillBackground(False)
        self.gallery_widget = QWidget()
        self.gallery_widget.setStyleSheet("background: transparent;")
        self.gallery_layout = QHBoxLayout(self.gallery_widget)
        self.gallery_layout.setContentsMargins(0, 0, 0, 0)
        self.gallery_layout.setSpacing(7)
        self.gallery_layout.addStretch(1)
        self.gallery_scroll.setWidget(self.gallery_widget)
        card.body.addWidget(self.gallery_scroll)
        self.gallery_placeholder = QLabel("采集的视角会以缩略图显示在这里")
        self.gallery_placeholder.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px;"
        )
        self.gallery_layout.insertWidget(0, self.gallery_placeholder)
        return card

    def _build_connection_card(self) -> Card:
        card = Card("硬件连接", margins=(13, 10, 13, 10), spacing=7)

        # Camera ----------------------------------------------------------------
        cam_head = QHBoxLayout()
        cam_head.setSpacing(7)
        cam_title = QLabel("相机")
        cam_title.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px; font-weight: 600;"
        )
        cam_head.addWidget(cam_title)
        cam_head.addStretch(1)
        self.camera_badge = badge("未连接", "neutral")
        cam_head.addWidget(self.camera_badge)
        card.body.addLayout(cam_head)

        self.camera_backend = QComboBox()
        self.camera_backend.addItem("Intel RealSense", "realsense")
        self.camera_backend.addItem("USB 相机 / UVC", "uvc")
        self.camera_backend.addItem("Orbbec（Gemini 等）", "orbbec")
        self.camera_backend.currentIndexChanged.connect(self._backend_changed)
        card.body.addWidget(self.camera_backend)

        camera_row = QHBoxLayout()
        camera_row.setSpacing(6)
        self.camera_serial = QComboBox()
        self.camera_serial.setMinimumWidth(150)
        self.camera_serial.currentIndexChanged.connect(self._device_changed)
        camera_row.addWidget(self.camera_serial, 1)
        self.refresh_camera = QPushButton()
        self.refresh_camera.setIcon(QIcon(glyph_pixmap("refresh", theme.MUTED, 15)))
        self.refresh_camera.setFixedWidth(32)
        self.refresh_camera.setToolTip("重新扫描相机")
        self.refresh_camera.clicked.connect(self._refresh_cameras)
        camera_row.addWidget(self.refresh_camera)
        card.body.addLayout(camera_row)

        camera_cfg = QHBoxLayout()
        camera_cfg.setSpacing(6)
        self.camera_resolution = QComboBox()
        self.camera_resolution.currentIndexChanged.connect(self._resolution_changed)
        self.camera_fps = QComboBox()
        for fps in (30, 15, 6):
            self.camera_fps.addItem(f"{fps} fps", fps)
        camera_cfg.addWidget(self.camera_resolution, 1)
        camera_cfg.addWidget(self.camera_fps, 1)
        card.body.addLayout(camera_cfg)

        self.camera_button = QPushButton("连接相机")
        self.camera_button.setObjectName("camera_connect")
        self.camera_button.setIcon(QIcon(glyph_pixmap("camera", theme.TEXT_SOFT, 16)))
        self.camera_button.clicked.connect(self._toggle_camera)
        card.body.addWidget(self.camera_button)
        self.camera_hint = QLabel("")
        self.camera_hint.setWordWrap(True)
        self.camera_hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        card.body.addWidget(self.camera_hint)
        self.camera_intrinsics_hint = QLabel("")
        self.camera_intrinsics_hint.setWordWrap(True)
        self.camera_intrinsics_hint.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px;"
        )
        card.body.addWidget(self.camera_intrinsics_hint)

        card.body.addWidget(hline())

        # Robot -----------------------------------------------------------------
        robot_head = QHBoxLayout()
        robot_head.setSpacing(7)
        robot_title = QLabel("LiteArm 机械臂")
        robot_title.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px; font-weight: 600;"
        )
        robot_head.addWidget(robot_title)
        robot_head.addStretch(1)
        self.robot_badge = badge("未连接", "neutral")
        robot_head.addWidget(self.robot_badge)
        card.body.addLayout(robot_head)

        port_row = QHBoxLayout()
        port_row.setSpacing(6)
        self.port_edit = QLineEdit()
        self.port_edit.setPlaceholderText("留空自动检测串口")
        auto_port = find_litearm_port()
        if auto_port:
            self.port_edit.setPlaceholderText(f"自动检测：{auto_port}")
        port_row.addWidget(self.port_edit, 1)
        card.body.addLayout(port_row)

        self.robot_button = QPushButton("连接机械臂")
        self.robot_button.setObjectName("robot_connect")
        self.robot_button.setIcon(QIcon(glyph_pixmap("refresh", theme.TEXT_SOFT, 16)))
        self.robot_button.clicked.connect(self._toggle_robot)
        card.body.addWidget(self.robot_button)

        pose_panel = QFrame()
        pose_panel.setProperty("panel", True)
        pose_layout = QVBoxLayout(pose_panel)
        pose_layout.setContentsMargins(10, 7, 10, 7)
        pose_layout.setSpacing(2)
        pose_title = QLabel("T_base_flange")
        pose_title.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px; font-weight: 600;"
        )
        pose_layout.addWidget(pose_title)
        self.pose_pos = QLabel("—")
        self.pose_rpy = QLabel("—")
        for label in (self.pose_pos, self.pose_rpy):
            label.setStyleSheet(
                f"color: {theme.TEXT_SOFT}; font-size: 9px; "
                "font-family: 'DejaVu Sans Mono';"
            )
            pose_layout.addWidget(label)
        card.body.addWidget(pose_panel)

        zero_g_note = QLabel(
            "请先设定标定板的前馈参数，再使能机械臂。\n"
            "托住机械臂后，点击下方按钮并确认。"
        )
        zero_g_note.setWordWrap(True)
        zero_g_note.setStyleSheet(
            f"color: {theme.AMBER}; background: {theme.AMBER_WASH}; "
            "border: 1px solid #F2CF80; border-radius: 6px; padding: 7px 9px; "
            "font-size: 11px; font-weight: 600;"
        )
        card.body.addWidget(zero_g_note)
        self.zero_g_check = QPushButton("启动零重力（拖拽示教）")
        self.zero_g_check.setAutoDefault(False)
        self.zero_g_check.setCheckable(True)
        self.zero_g_check.setEnabled(False)
        self.zero_g_check.setMinimumHeight(42)
        self.zero_g_check.setStyleSheet("""
            QPushButton {
                background: #2563EB; color: white; border: 1px solid #1D4ED8;
                border-radius: 8px; padding: 8px; font-size: 14px; font-weight: 700;
            }
            QPushButton:hover { background: #1D4ED8; }
            QPushButton:pressed { background: #1E40AF; }
            QPushButton:checked { background: #B42318; border-color: #912018; }
            QPushButton:checked:hover { background: #912018; }
            QPushButton:disabled {
                background: #E2E8F0; color: #475569; border-color: #B4C2D4;
            }
        """)
        self.zero_g_check.clicked.connect(self._zero_g_changed)
        card.body.addWidget(self.zero_g_check)
        self.zero_g_warning = QLabel(
            "零重力已开启：机械臂失去位置保持力，请托住！关闭窗口会自动退出。"
        )
        self.zero_g_warning.setWordWrap(True)
        self.zero_g_warning.setStyleSheet(
            f"color: {theme.RED}; background: {theme.RED_WASH}; "
            "border: 1px solid #F3C9CA; border-radius: 6px; padding: 5px 8px; "
            "font-size: 9px; font-weight: 600;"
        )
        self.zero_g_warning.hide()
        card.body.addWidget(self.zero_g_warning)
        self.robot_hint = QLabel("只读连接 · 不会使能或主动移动机械臂")
        self.robot_hint.setWordWrap(True)
        self.robot_hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        card.body.addWidget(self.robot_hint)
        return card

    def _build_capture_card(self) -> Card:
        card = Card("采集控制", margins=(14, 12, 14, 12), spacing=8)
        self.instruction = QLabel("")
        self.instruction.setWordWrap(True)
        self.instruction.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px;"
        )
        card.body.addWidget(self.instruction)
        self.board_label = QLabel("自动识别标准板或旧版 5×5 内角点板")
        self.board_label.setWordWrap(True)
        self.board_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 9px;")
        card.body.addWidget(self.board_label)
        threshold = QLabel(
            f"采集阈值：≥ {self.min_corners} 角点 · ≤ {self.max_reproj_px:.2f} px"
        )
        threshold.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        card.body.addWidget(threshold)

        folder_row = QHBoxLayout()
        folder_row.setSpacing(5)
        self.folder_edit = QLineEdit(str(self._session_folder))
        self.folder_edit.setReadOnly(True)
        self.folder_edit.setToolTip(str(self._session_folder))
        self.folder_edit.setCursorPosition(0)
        self.folder_edit.setStyleSheet(
            f"QLineEdit {{ color: {theme.MUTED}; font-size: 9px; padding: 4px 7px; }}"
        )
        folder_row.addWidget(self.folder_edit, 1)
        self.folder_button = QPushButton("选择")
        self.folder_button.setProperty("variant", "small")
        self.folder_button.clicked.connect(self._choose_folder)
        folder_row.addWidget(self.folder_button)
        card.body.addLayout(folder_row)

        count_row = QHBoxLayout()
        self.capture_count = QLabel("0 / 推荐 10")
        self.capture_count.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px;"
        )
        count_row.addWidget(self.capture_count)
        count_row.addStretch(1)
        self.diversity_label = QLabel("姿态覆盖 —")
        self.diversity_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px;"
        )
        count_row.addWidget(self.diversity_label)
        card.body.addLayout(count_row)
        self.progress = QProgressBar()
        self.progress.setRange(0, RECOMMENDED_CAPTURES)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        card.body.addWidget(self.progress)

        if self.mode == MODE_EYE_IN_HAND:
            self.instruction.setText(
                "标定板固定在台面，手持/示教移动末端相机。每个视角停稳后再采集。"
            )
        else:
            self.instruction.setText(
                "相机固定不动，移动装有标定板的末端。每个视角停稳后再采集。"
            )
        return card

    # -------------------------------------------------------------- cameras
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
        self._refresh_camera_hints()
        self._update_actions()

    def _update_resolution_choices(self) -> None:
        device = self.camera_serial.currentData()
        backend = self._current_backend()
        previous = self.camera_resolution.currentData()
        self.camera_resolution.blockSignals(True)
        self.camera_resolution.clear()
        sizes: list[tuple[int, int]] = []
        if backend in ("uvc", "orbbec") and isinstance(device, CameraDevice):
            sizes = list(device.resolutions)
        else:
            sizes = [(640, 480), (848, 480), (960, 540), (1280, 720)]
        if not sizes:
            sizes = [(640, 480), (1280, 720)]
        for w, h in sizes:
            self.camera_resolution.addItem(f"{w} × {h}", (int(w), int(h)))
        chosen = None
        if backend == "uvc" and isinstance(device, CameraDevice):
            identifier = self._selected_device_identifier()
            if self._page_model[2] in sizes and camera_identity_matches(self._page_model[5], backend, identifier):
                chosen = self._page_model[2]
            else:
                for record in self._saved_models:
                    size = (record.width, record.height)
                    if size in sizes and match_saved([record], backend, identifier, size, live_name=device.name):
                        chosen = size
                        break
        if chosen is None and previous in sizes:
            chosen = previous
        if chosen is None:
            chosen = preferred_resolution(sizes) or sizes[0]
        index = _find_resolution_index(self.camera_resolution, chosen)
        if index >= 0:
            self.camera_resolution.setCurrentIndex(index)
        self.camera_resolution.blockSignals(False)

    def _page_intrinsics_valid(self) -> bool:
        return bool(
            self.intrinsics_ready
            and self.K is not None
            and self.dist is not None
            and self.intrinsics_size is not None
        )

    def _selected_size(self) -> tuple[int, int] | None:
        data = self.camera_resolution.currentData()
        return None if data is None else (int(data[0]), int(data[1]))

    def _selected_device_identifier(self) -> str:
        device = self.camera_serial.currentData()
        if not isinstance(device, CameraDevice):
            return ""
        return str(device.path if device.backend == "uvc" else device.serial)

    def _expected_device_path(self) -> str:
        meta = self.intrinsics_meta or {}
        return str(
            meta.get("path") or meta.get("serial") or meta.get("device") or ""
        ).strip()

    def _selected_device_matches_intrinsics(self) -> bool:
        """Strict match: saved intrinsics must name *this* camera.

        No identity means no match.  A calibration recorded for another
        device (or an unlabelled file) must never be used to override a
        RealSense's factory intrinsics.
        """
        device = self.camera_serial.currentData()
        if not isinstance(device, CameraDevice):
            return False
        return camera_identity_matches(
            self.intrinsics_meta,
            device.backend,
            self._selected_device_identifier(),
        )

    def _intrinsics_must_match_device(self) -> bool:
        return self.intrinsics_source != "json" or bool(self._expected_device_path())

    def _intrinsics_from_other_device(self) -> bool:
        """True when device-bound intrinsics cannot be verified for this camera."""
        if not self._intrinsics_must_match_device():
            return False
        device = self.camera_serial.currentData()
        if not isinstance(device, CameraDevice):
            return False
        if not self._expected_device_path():
            return True  # saved/calibrated but unlabelled: cannot verify
        return not self._selected_device_matches_intrinsics()

    def _refresh_cameras(self) -> None:
        if self._camera_connected or self._camera_starting:
            return
        backend = self._current_backend()
        self.camera_serial.blockSignals(True)
        self.camera_serial.clear()
        self.camera_badge.setText("未连接")
        self.camera_badge.set_tone("neutral")
        self.camera_warning.hide()
        try:
            devices = list_cameras_for_backend(backend)
        except Exception as exc:  # noqa: BLE001
            self.camera_serial.addItem("相机枚举失败", None)
            self.camera_hint.setText(str(exc))
            self.camera_badge.setText("不可用")
            self.camera_badge.set_tone("bad")
            self.camera_serial.blockSignals(False)
            self._update_resolution_choices()
            self._refresh_camera_hints()
            self._update_actions()
            return
        if backend == "realsense" and not realsense_available():
            self.camera_serial.addItem("未安装 pyrealsense2", None)
            self.camera_hint.setText(
                "安装 pyrealsense2 并检查 USB3 / udev 后可连接相机。"
            )
            self.camera_badge.setText("不可用")
            self.camera_badge.set_tone("bad")
        elif backend == "orbbec" and not orbbec_available():
            self.camera_serial.addItem("未安装 pyorbbecsdk", None)
            self.camera_hint.setText(
                "安装 Orbbec Python SDK（pyorbbecsdk）并检查 udev 规则后可连接相机。"
            )
            self.camera_badge.setText("不可用")
            self.camera_badge.set_tone("bad")
        elif not devices:
            if backend == "uvc":
                self.camera_serial.addItem("未发现 UVC 相机", None)
                self.camera_hint.setText(
                    "检查 /dev/video*、USB 连接和当前用户对 video 设备的访问权限。"
                )
            elif backend == "orbbec":
                self.camera_serial.addItem("未发现 Orbbec 相机", None)
                self.camera_hint.setText("检查 USB 线缆和相机连接，必要时重新插拔。")
            else:
                self.camera_serial.addItem("未发现 RealSense", None)
                self.camera_hint.setText("检查 USB3 线缆和设备是否被其他进程占用。")
            self.camera_badge.setText("未发现")
            self.camera_badge.set_tone("bad")
        else:
            for device in devices:
                self.camera_serial.addItem(device.label(), device)
            expected_path = self._expected_device_path()
            if expected_path:
                for i, device in enumerate(devices):
                    actual = device.path if device.backend == "uvc" else device.serial
                    if str(actual) == expected_path:
                        self.camera_serial.setCurrentIndex(i)
                        break
            if backend == "uvc":
                self.camera_hint.setText(
                    f"发现 {len(devices)} 台 UVC 相机，尚未启动视频流。"
                    "高分辨率建议使用 USB3 接口。"
                )
            elif backend == "orbbec":
                self.camera_hint.setText(
                    f"发现 {len(devices)} 台 Orbbec 相机，尚未启动视频流。"
                )
            else:
                self.camera_hint.setText(
                    f"发现 {len(devices)} 台 RealSense，尚未启动视频流。"
                )
        self.camera_serial.blockSignals(False)
        self._update_resolution_choices()
        self._refresh_camera_hints()
        self._update_actions()

    def _resolution_changed(self, _index):
        self._refresh_camera_hints()
        self._update_actions()

    def _refresh_camera_hints(self) -> None:
        if not self._camera_connected and not self._camera_starting:
            (self.K, self.dist, self.intrinsics_size, self.intrinsics_ready,
             self.intrinsics_source, self.intrinsics_meta) = self._page_model
            size = self._selected_size()
            if not (self._selected_device_matches_intrinsics() and self.intrinsics_size == size
                    and self.intrinsics_source in ("json", "calibrated")):
                record = match_saved(self._saved_models, self._current_backend(),
                                     self._selected_device_identifier(), size,
                                     live_name=getattr(self.camera_serial.currentData(), "name", ""))
                if record:
                    self.K, self.dist = record.K, record.dist
                    self.intrinsics_size, self.intrinsics_ready = size, True
                    self.intrinsics_source, self.intrinsics_meta = "saved", record.camera_meta()
                    self.intrinsics_meta["path"] = self._selected_device_identifier()

        backend = self._current_backend()
        device = self.camera_serial.currentData()
        if backend == "uvc":
            if not self._page_intrinsics_valid():
                self.camera_intrinsics_hint.setText(
                    "UVC 相机没有出厂内参。请先在“标定准备”页完成相机内参标定。"
                )
                self.camera_intrinsics_hint.setStyleSheet(
                    f"color: {theme.AMBER}; font-size: 9px;"
                )
            else:
                w, h = self.intrinsics_size
                source = {"saved": "本地自动匹配", "json": "导入文件", "calibrated": "现场标定",
                          "dataset": "数据集"}.get(self.intrinsics_source, "已配置")
                fx = self.K[0, 0]
                fy = self.K[1, 1]
                self.camera_intrinsics_hint.setText(
                    f"使用软件内参：{w}×{h} · fx {fx:.1f} · fy {fy:.1f}"
                    f"（{source}）"
                )
                self.camera_intrinsics_hint.setStyleSheet(
                    f"color: {theme.GREEN}; font-size: 9px;"
                )
            if isinstance(device, CameraDevice) and self._page_intrinsics_valid():
                if self._intrinsics_from_other_device():
                    expected = self.intrinsics_meta.get("name") or self._expected_device_path() or "另一台相机"
                    self.camera_intrinsics_hint.setText(
                        f"当前内参属于 {expected}；请选择对应相机，或重新标定。"
                    )
                    self.camera_intrinsics_hint.setStyleSheet(
                        f"color: {theme.AMBER}; font-size: 9px;"
                    )
                elif self._selected_size() != tuple(self.intrinsics_size):
                    self.camera_intrinsics_hint.setText(
                        f"内参标定分辨率 {self.intrinsics_size[0]}×"
                        f"{self.intrinsics_size[1]}，当前选择 "
                        f"{self._selected_size()[0]}×{self._selected_size()[1]}；"
                        "请重新标定或选择匹配分辨率。"
                    )
                    self.camera_intrinsics_hint.setStyleSheet(
                        f"color: {theme.AMBER}; font-size: 9px;"
                    )
        else:
            use_override = bool(
                self._page_intrinsics_valid()
                and self.intrinsics_size == self._selected_size()
                and self._selected_device_matches_intrinsics()
            )
            label = "RealSense" if backend == "realsense" else "Orbbec"
            if use_override and self.intrinsics_source != "factory":
                self.camera_intrinsics_hint.setText(
                    f"{label} 将使用软件内参（分辨率与当前流一致）"
                )
                self.camera_intrinsics_hint.setStyleSheet(
                    f"color: {theme.GREEN}; font-size: 9px;"
                )
            else:
                self.camera_intrinsics_hint.setText(
                    "RealSense 使用相机出厂内参。"
                    if backend == "realsense"
                    else "Orbbec 按彩色流配置读取并检查出厂内参。"
                )
                self.camera_intrinsics_hint.setStyleSheet(
                    f"color: {theme.MUTED_DIM}; font-size: 9px;"
                )

    def _toggle_camera(self) -> None:
        if self._camera_starting:
            return
        if self._camera_connected:
            if self.session is not None and self.session.count > 0:
                self._set_message("已有采集数据，不能断开或更换相机。", "warn")
                return
            self._stop_camera()
            return
        self._start_camera()

    def _start_camera(self) -> None:
        device = self.camera_serial.currentData()
        if not isinstance(device, CameraDevice):
            self._set_message("没有可连接的相机", "bad")
            return
        backend = self._current_backend()
        if backend == "uvc" and not self._page_intrinsics_valid():
            self._set_message(
                "UVC 相机需要先标定内参，请在“标定准备”页完成。", "warn"
            )
            return
        if backend == "uvc" and self._intrinsics_from_other_device():
            expected = self.intrinsics_meta.get("name") or self._expected_device_path() or "另一台相机"
            self._set_message(
                f"当前内参属于 {expected}，请选择对应相机或重新标定。", "warn"
            )
            return
        width, height = self.camera_resolution.currentData()
        if backend == "uvc" and self.intrinsics_size != (int(width), int(height)):
            self._set_message(
                "当前分辨率与软件内参标定分辨率不一致，请重新标定内参。", "warn"
            )
            return
        fps = self.camera_fps.currentData()
        use_K = None
        use_dist = None
        if (
            self._page_intrinsics_valid()
            and self.intrinsics_size == (int(width), int(height))
        ):
            # UVC has no factory model, so its page intrinsics are required.
            # RealSense keeps factory intrinsics unless the saved calibration
            # explicitly belongs to this exact device (serial match).
            if self.intrinsics_source != "factory" and (backend == "uvc" or self._selected_device_matches_intrinsics()):
                use_K = self.K
                use_dist = self.dist
        self._camera_starting = True
        self._camera_error_text = ""
        self.camera_badge.setText("启动中")
        self.camera_badge.set_tone("warn")
        self.camera_button.setText("正在连接…")
        self.camera_button.setEnabled(False)
        self._set_controls_enabled(False)
        label = {"uvc": "UVC", "orbbec": "Orbbec"}.get(backend, "RealSense")
        self._set_message(f"正在启动 {label} 视频流…", "neutral")
        QApplication.processEvents()

        worker = CameraWorker(
            backend,
            device,
            int(width),
            int(height),
            int(fps),
            K=use_K,
            dist=use_dist,
            intrinsics_size=self.intrinsics_size,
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
        self.camera_badge.setText("已连接")
        self.camera_badge.set_tone("good")
        self.camera_button.setText("断开相机")
        self.camera_button.setEnabled(True)
        self.camera_hint.setText(
            f"{info.name} · {info.serial} · {info.width}×{info.height} @ {info.fps}fps"
        )
        self.resolution_badge.setText(f"{info.width}×{info.height}")
        if info.model in ("user", "uvc") or self._current_backend() == "uvc":
            source = {"calibrated": "现场标定", "saved": "本地自动匹配",
                      "json": "已加载文件", "dataset": "数据集"}.get(self.intrinsics_source, "软件内参")
        else:
            source = "Orbbec SDK 内参" if self._current_backend() == "orbbec" else "RealSense 出厂内参"
        self.intrinsics_label.setText(
            f"fx {info.fx:.1f} · fy {info.fy:.1f} · {source}"
        )
        self._refresh_camera_hints()
        if info.warning and self._current_backend() in ("realsense", "orbbec"):
            self.intrinsics_label.setText("出厂内参不可用 · 仅预览")
        if info.warning:
            self.camera_warning.setText(info.warning)
            self.camera_warning.show()
        else:
            self.camera_warning.hide()
        self._first_frame = True
        self._set_message("相机已连接，等待画面…", "good")
        self._update_actions()

    def _on_camera_failed(self, message: str) -> None:
        self._camera_watchdog.stop()
        self._camera_error_text = message
        if self._camera_stopping:
            return
        self._camera_starting = False
        self._camera_connected = False
        self._stop_camera_worker_only()
        self._clear_live_state("相机连接失败")
        self.camera_badge.setText("连接失败")
        self.camera_badge.set_tone("bad")
        self.camera_button.setText("连接相机")
        self.camera_button.setEnabled(True)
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
        self.camera_button.setText("连接相机")
        self._set_controls_enabled(True)
        self._set_message("相机视频流已结束", "warn")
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
        self._latest_obs = None
        self._first_frame = True
        self.canvas.set_placeholder(placeholder)
        self.resolution_badge.setText("—")
        self.intrinsics_label.setText("相机内参将在连接后读取")
        self.camera_warning.hide()
        self.detect_badge.setText("等待相机")
        self.detect_badge.set_tone("neutral")
        self.corners_badge.setText("角点 —")
        self.reproj_badge.setText("误差 —")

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
        self._clear_live_state("连接相机后显示实时画面")
        self.camera_badge.setText("未连接")
        self.camera_badge.set_tone("neutral")
        self.camera_button.setText("连接相机")
        self._set_controls_enabled(True)
        self._update_actions()
        self._update_hint()

    def _set_controls_enabled(self, enabled: bool) -> None:
        locked = self.session is not None and self.session.count > 0
        can_edit = enabled and not locked
        self.camera_backend.setEnabled(can_edit)
        self.camera_serial.setEnabled(can_edit)
        self.camera_resolution.setEnabled(
            can_edit and self._current_backend() != "uvc"
        )
        self.camera_fps.setEnabled(can_edit)
        self.refresh_camera.setEnabled(can_edit)
        self.folder_button.setEnabled(not locked)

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
        if self._camera_info.warning and self._current_backend() in ("realsense", "orbbec"):
            self._latest_obs = None
            self.detect_badge.setText("待标定内参")
            self.detect_badge.set_tone("warn")
            self.canvas.set_bgr(frame, reset_view=self._first_frame)
            self._first_frame = False
            self._update_actions()
            self._update_hint()
            return
        if now - self._last_detect_at >= 1.0 / 8.0:
            self._last_detect_at = now
            try:
                self._latest_obs = detect_board(
                    frame,
                    self.board if self.session else None,
                    self._camera_info.K,
                    self._camera_info.dist,
                    min_corners=4,
                )
            except Exception:
                self._latest_obs = None
            self._update_detection_badges()
        self._render_live()
        self._update_actions()
        self._update_hint()

    def _render_live(self) -> None:
        if self._latest_frame is None or self._camera_info is None:
            return
        image = self._latest_frame
        if self.overlay_check.isChecked():
            try:
                image = draw_overlay(
                    image,
                    self._latest_obs,
                    self._camera_info.K,
                    self._camera_info.dist,
                    axis_length_m=0.04,
                )
            except Exception:
                pass
        self.canvas.set_bgr(image, reset_view=self._first_frame)
        self._first_frame = False

    def _update_detection_badges(self) -> None:
        obs = self._latest_obs
        if self._camera_info is None:
            return
        if obs is None:
            self.detect_badge.setText("未检测到板卡")
            self.detect_badge.set_tone("bad")
            self.corners_badge.setText("角点 —")
            self.corners_badge.set_tone("neutral")
            self.reproj_badge.setText("误差 —")
            self.reproj_badge.set_tone("neutral")
            return
        self.board = obs.board
        self.board_label.setText(self.board.describe())
        self.corners_badge.setText(f"{obs.n_corners}/{obs.board.corner_count} 角点")
        self.reproj_badge.setText(f"{obs.reproj_px:.2f} px")
        enough = obs.n_corners >= self.min_corners
        good_error = obs.reproj_px <= self.max_reproj_px
        if enough and good_error:
            self.detect_badge.setText("板卡可用")
            self.detect_badge.set_tone("good")
        elif not enough:
            self.detect_badge.setText("角点不足")
            self.detect_badge.set_tone("warn")
        else:
            self.detect_badge.setText("误差偏高")
            self.detect_badge.set_tone("warn")
        self.corners_badge.set_tone("good" if enough else "warn")
        self.reproj_badge.set_tone("good" if good_error else "warn")

    # ---------------------------------------------------------------- robot
    def _toggle_robot(self) -> None:
        if self._robot_connecting:
            return
        if self._robot_connected:
            self._disconnect_robot()
            return
        self._connect_robot()

    def _connect_robot(self) -> None:
        if not self._litearm_ok:
            QMessageBox.warning(
                self,
                "机械臂 SDK 不可用",
                "当前 Python 环境找不到 litearm。请安装 SDK 或设置 PYTHONPATH。",
            )
            return
        port = self.port_edit.text().strip() or None
        self._robot_connecting = True
        self.robot_badge.setText("连接中")
        self.robot_badge.set_tone("warn")
        self.robot_button.setText("正在连接…")
        self.robot_button.setEnabled(False)
        self.port_edit.setEnabled(False)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            self._robot.connect(port)
            self._robot_connected = True
            self.robot_badge.setText("已连接")
            self.robot_badge.set_tone("good")
            self.robot_button.setText("断开机械臂")
            self.robot_button.setEnabled(True)
            self.zero_g_check.setEnabled(True)
            self.robot_hint.setText(
                f"只读连接 · {self._robot.port} · 不会主动运动机械臂"
            )
            self._pose_errors = 0
            self._pose_timer.start()
            self._poll_pose()
            self._update_actions()
            self._update_hint()
        except Exception as exc:  # noqa: BLE001
            self._robot_connected = False
            self.robot_badge.setText("连接失败")
            self.robot_badge.set_tone("bad")
            self.robot_button.setText("连接机械臂")
            self.robot_button.setEnabled(True)
            self.port_edit.setEnabled(True)
            self.robot_hint.setText(str(exc))
            QMessageBox.warning(self, "机械臂连接失败", str(exc))
        finally:
            QApplication.restoreOverrideCursor()
            self._robot_connecting = False

    def _disconnect_robot(self, *, silent: bool = False) -> None:
        self._pose_timer.stop()
        self._robot.zero_g_stop()
        self._robot.disconnect()
        self._robot_connected = False
        self._tcp = None
        self._last_pose_T = None
        self.robot_badge.setText("未连接")
        self.robot_badge.set_tone("neutral")
        self.robot_button.setText("连接机械臂")
        self.robot_button.setEnabled(True)
        self.port_edit.setEnabled(True)
        self._show_zero_g_state(False)
        self.zero_g_check.setEnabled(False)
        self.pose_pos.setText("—")
        self.pose_rpy.setText("—")
        self.robot_hint.show()
        self.robot_hint.setText("只读连接 · 不会使能或主动移动机械臂")
        self._update_actions()
        self._update_hint()
        if not silent:
            self._set_message("机械臂已断开", "neutral")

    def _poll_pose(self) -> None:
        if not self._robot_connected:
            return
        try:
            tcp = self._robot.read_tcp(timeout=0.18)
        except Exception as exc:  # noqa: BLE001
            self._pose_errors += 1
            if self._pose_errors >= 4:
                self._pose_timer.stop()
                self.robot_badge.setText("读取异常")
                self.robot_badge.set_tone("bad")
                self._set_message(f"读取机械臂位姿失败：{exc}", "bad")
                QTimer.singleShot(0, lambda: self._disconnect_robot(silent=True))
            return
        if tcp is None:
            self._pose_errors += 1
            if self._pose_errors == 1:
                self.pose_pos.setText("等待 get_tcp() 反馈…")
            if self._pose_errors >= 8:
                self._set_message("机械臂 get_tcp() 持续无反馈", "warn")
                self._pose_errors = 0
            return
        self._pose_errors = 0
        self._tcp = tcp
        try:
            self._last_pose_T = make_T(rpy_to_R(tcp[3:6]), tcp[:3])
        except Exception:
            self._last_pose_T = None
        self._last_pose_at = time.monotonic()
        pos, rpy = format_pose(tcp)
        self.pose_pos.setText(pos)
        self.pose_rpy.setText(rpy)
        self._update_actions()
        self._update_hint()

    def _show_zero_g_state(self, active: bool) -> None:
        self.zero_g_check.setChecked(active)
        self.zero_g_check.setText("关闭零重力" if active else "启动零重力（拖拽示教）")
        self.robot_hint.setVisible(not active)
        self.zero_g_warning.setVisible(active)

    def _zero_g_changed(self, checked: bool) -> None:
        if not self._robot_connected:
            self._show_zero_g_state(False)
            return
        if checked:
            # Display the active state only after confirmation and SDK success.
            self.zero_g_check.setChecked(False)
            answer = QMessageBox.question(
                self,
                "启动零重力模式？",
                "请确认已设定标定板的前馈参数，且机械臂已使能。\n\n"
                "零重力模式会让机械臂失去位置保持力，可能因重力下落。\n"
                "请先托住机械臂，再继续。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes or not self._robot_connected:
                return
            try:
                self._robot.zero_g_start()
                self._show_zero_g_state(True)
                self._set_message("零重力拖拽已开启，请托住机械臂", "warn")
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "zero-g 开启失败", str(exc))
        else:
            self._robot.zero_g_stop()
            self._show_zero_g_state(False)
            self._set_message("零重力拖拽已关闭", "neutral")

    # -------------------------------------------------------------- capture
    def _choose_folder(self) -> None:
        if self.session is not None:
            self._set_message("已有采集数据，不能更改保存目录。", "warn")
            return
        start = str(self._session_folder.parent)
        chosen = QFileDialog.getExistingDirectory(self, "选择采集保存目录", start)
        if not chosen:
            return
        folder = Path(chosen).expanduser()
        if folder.exists() and any(folder.iterdir()):
            stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
            folder = folder / f"{self.mode}_{stamp}"
        self._session_folder = folder.resolve()
        self.folder_edit.setText(str(self._session_folder))
        self.folder_edit.setToolTip(str(self._session_folder))
        self.folder_edit.setCursorPosition(0)
        self._set_message("保存目录已更新", "neutral")

    def _capture_current(self) -> None:
        if self._latest_frame is None or self._camera_info is None:
            self._set_message("没有可用的相机画面", "bad")
            return
        if self._camera_info.warning and self._current_backend() in ("realsense", "orbbec"):
            self._set_message(self._camera_info.warning, "bad")
            return
        if not self._robot_connected:
            self._set_message("请连接机械臂以读取末端位姿。", "bad")
            return
        if self._camera_worker is None or not self._camera_connected:
            self._set_message("相机尚未就绪", "bad")
            return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            tcp = self._robot.read_tcp(timeout=0.5)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self._set_message(f"读取位姿失败：{exc}", "bad")
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()
        if tcp is None or len(tcp) < 6:
            self._set_message("get_tcp() 返回空，拒绝采集", "bad")
            return

        if self._pose_changed_significantly(tcp):
            self._set_message("机械臂仍在移动，请停稳后重试", "warn")
            return

        obs = None
        try:
            obs = detect_board(
                self._latest_frame,
                self.board,
                self._camera_info.K,
                self._camera_info.dist,
                min_corners=self.min_corners,
            )
        except Exception:
            obs = None
        if obs is None:
            self._set_message(
                f"未检测到满足 {self.min_corners} 角点的标定板，拒绝采集", "warn"
            )
            return
        if obs.reproj_px > self.max_reproj_px:
            self._set_message(
                f"重投影 {obs.reproj_px:.2f} px 超过阈值，拒绝采集", "warn"
            )
            return
        if self.session is None:
            try:
                self.session = CaptureSession(
                    self._session_folder,
                    self.mode,
                    self.board,
                    self._camera_info,
                )
            except Exception as exc:  # noqa: BLE001
                self._set_message(f"创建采集目录失败：{exc}", "bad")
                return
        T = make_T(rpy_to_R(tcp[3:6]), tcp[:3])
        try:
            record = self.session.add(
                self._latest_frame,
                tcp,
                T,
                obs,
            )
        except Exception as exc:  # noqa: BLE001
            self._set_message(f"保存失败：{exc}", "bad")
            return
        self._last_pose_T = T
        self._last_pose_at = time.monotonic()
        self._add_thumbnail(record)
        self._refresh_gallery_state()
        self._set_message(
            f"已采集 #{record.index} · {obs.n_corners}/{obs.board.corner_count} 角点 · "
            f"{obs.reproj_px:.2f} px",
            "good",
        )
        self._update_actions()
        self._update_hint()

    def _pose_changed_significantly(self, current: list[float]) -> bool:
        if self._last_pose_T is None:
            return False
        if time.monotonic() - self._last_pose_at > 2.0:
            return False
        try:
            prev = self._last_pose_T
            dt = np.linalg.norm(np.asarray(current[:3]) - prev[:3, 3])
            dR = rpy_to_R(current[3:6]).T @ prev[:3, :3]
            angle = np.degrees(
                np.arccos(np.clip((np.trace(dR) - 1.0) / 2.0, -1.0, 1.0))
            )
        except Exception:
            return False
        return dt > 0.003 or angle > 0.35

    def _undo_last(self) -> None:
        if self.session is None or self.session.count == 0:
            return
        record = self.session.undo_last()
        if record is None:
            return
        widget = self._thumbnails.pop() if self._thumbnails else None
        if widget is not None:
            self.gallery_layout.removeWidget(widget)
            widget.deleteLater()
        self._refresh_gallery_state()
        self._set_message(f"已撤销采集 #{record.index}", "neutral")
        self._update_actions()

    def _add_thumbnail(self, record: CaptureRecord) -> None:
        self.gallery_placeholder.hide()
        frame = cv2.imread(str(record.image_path))
        if frame is None:
            return
        holder = QFrame()
        holder.setProperty("panel", True)
        holder.setFixedSize(112, 82)
        box = QVBoxLayout(holder)
        box.setContentsMargins(4, 4, 4, 4)
        box.setSpacing(1)
        image = QLabel()
        image.setAlignment(Qt.AlignCenter)
        image.setPixmap(_bgr_to_pixmap(frame, 100, 56))
        box.addWidget(image)
        caption = QLabel(f"#{record.index} · {record.reproj_px:.2f}px")
        caption.setAlignment(Qt.AlignCenter)
        caption.setStyleSheet(f"color: {theme.MUTED}; font-size: 8px;")
        box.addWidget(caption)
        self.gallery_layout.insertWidget(len(self._thumbnails), holder)
        self._thumbnails.append(holder)
        QTimer.singleShot(
            0,
            lambda: self.gallery_scroll.horizontalScrollBar().setValue(
                self.gallery_scroll.horizontalScrollBar().maximum()
            ),
        )

    def _refresh_gallery_state(self) -> None:
        count = self.session.count if self.session is not None else 0
        self.count_badge.setText(f"{count} 组")
        tone = "good" if count >= RECOMMENDED_CAPTURES else "warn" if count >= 3 else "neutral"
        self.count_badge.set_tone(tone)
        self.capture_count.setText(f"{count} / 推荐 {RECOMMENDED_CAPTURES}")
        self.progress.setValue(min(count, RECOMMENDED_CAPTURES))
        if count == 0:
            self.gallery_placeholder.show()
        if self.session is not None and count >= 2:
            poses = [r.T_base_flange for r in self.session.captures]
            diversity = pose_diversity(poses)
            color = {
                "充分": theme.GREEN,
                "一般": theme.AMBER,
                "偏低": theme.RED,
            }.get(diversity.level, theme.MUTED)
            self.diversity_label.setText(
                f"姿态覆盖 {diversity.level} · 最大 {diversity.max_deg:.0f}°"
            )
            self.diversity_label.setStyleSheet(
                f"color: {color}; font-size: 9px; font-weight: 600;"
            )
        else:
            self.diversity_label.setText("姿态覆盖 —")
            self.diversity_label.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 9px;"
            )

    def _update_actions(self) -> None:
        locked = self.session is not None and self.session.count > 0
        backend = self._current_backend()
        uvc_ready = (
            self._page_intrinsics_valid()
            and self._selected_size() == tuple(self.intrinsics_size or ())
            and (self._selected_device_matches_intrinsics() or
                 (self.intrinsics_source == "json" and not self._expected_device_path()))
        )
        if not self._camera_starting:
            camera_available = isinstance(
                self.camera_serial.currentData(), CameraDevice
            )
            editable = not self._camera_connected and not locked
            self.camera_backend.setEnabled(editable)
            self.camera_serial.setEnabled(camera_available and editable)
            self.camera_resolution.setEnabled(
                camera_available and editable
            )
            self.camera_fps.setEnabled(camera_available and editable)
            self.refresh_camera.setEnabled(editable)
            self.folder_button.setEnabled(not locked)
        if self._camera_connected:
            self.camera_button.setText("断开相机")
            self.camera_button.setEnabled(not locked)
            self.camera_button.setToolTip("")
        elif self._camera_starting:
            self.camera_button.setText("正在连接…")
            self.camera_button.setEnabled(False)
            self.camera_button.setToolTip("")
        else:
            self.camera_button.setText("连接相机")
            can_connect = isinstance(
                self.camera_serial.currentData(), CameraDevice
            ) and not locked
            if backend == "uvc":
                can_connect = can_connect and uvc_ready
                self.camera_button.setToolTip(
                    "" if uvc_ready else "UVC 相机需要先标定内参，并选择标定分辨率"
                )
            else:
                self.camera_button.setToolTip("")
            self.camera_button.setEnabled(can_connect)
        if self._robot_connected:
            self.robot_button.setText("断开机械臂")
            self.robot_button.setEnabled(True)
            self.zero_g_check.setEnabled(True)
        else:
            self.robot_button.setText("连接机械臂")
            self.robot_button.setEnabled(
                self._litearm_ok and not self._robot_connecting
            )
            self.zero_g_check.setEnabled(False)
        count = self.session.count if self.session is not None else 0
        self.undo_button.setEnabled(count > 0)
        self.finish_button.setEnabled(count >= 3)
        self.finish_button.setToolTip(
            "" if count >= 3 else "至少采集 3 组后才能载入标定"
        )
        self.capture_button.setEnabled(self._can_capture())
        self.capture_button.setToolTip(
            "" if self._can_capture() else "采集需要相机画面、有效的末端位姿和可用标定板"
        )

    def _can_capture(self) -> bool:
        if (
            not self._camera_connected
            or not self._robot_connected
            or self._latest_frame is None
            or self._camera_info is None
            or (self._camera_info.warning and self._current_backend() in ("realsense", "orbbec"))
            or self._latest_obs is None
        ):
            return False
        if self._current_backend() == "uvc":
            if not self._page_intrinsics_valid():
                return False
            if self.intrinsics_size != (
                self._camera_info.width,
                self._camera_info.height,
            ):
                return False
        obs = self._latest_obs
        return (
            obs.n_corners >= self.min_corners
            and obs.reproj_px <= self.max_reproj_px
        )

    def _update_hint(self) -> None:
        if self._current_backend() == "uvc" and not self._page_intrinsics_valid():
            text = "UVC 相机需要先标定内参，请到“标定准备”页操作。"
        elif not self._camera_connected:
            text = "请先连接相机。"
        elif self._camera_info and self._camera_info.warning and self._current_backend() in ("realsense", "orbbec"):
            text = self._camera_info.warning
        elif not self._robot_connected:
            text = "请连接机械臂以读取末端位姿。"
        elif self._latest_obs is None:
            text = "请让整板正对相机、靠近并对焦，避开反光。"
        elif self._latest_obs.n_corners < self.min_corners:
            text = f"角点不足：需要 ≥ {self.min_corners} 个。"
        elif self._latest_obs.reproj_px > self.max_reproj_px:
            text = f"重投影 {self._latest_obs.reproj_px:.2f} px 超过阈值。"
        else:
            text = "已就绪。请停稳机械臂后点击采集。"
        self.capture_hint.setText(text)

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

    # -------------------------------------------------------------- finish
    def _finish(self) -> None:
        if self.session is None or self.session.count < 3:
            QMessageBox.warning(self, "数据不足", "至少需要 3 组采集数据。")
            return
        count = self.session.count
        if count < RECOMMENDED_CAPTURES:
            answer = QMessageBox.question(
                self,
                "视角数量偏少",
                f"当前只有 {count} 组有效视角，推荐 {RECOMMENDED_CAPTURES} 组以上。\n"
                "仍然完成并载入标定吗？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        try:
            self.session.finalize()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "无法完成采集", str(exc))
            return
        self.result_folder = self.session.folder
        self._accepted = True
        self.accept()

    def reject(self) -> None:
        if self.session is not None and self.session.count > 0 and not self._accepted:
            answer = QMessageBox.question(
                self,
                "退出采集？",
                f"已采集 {self.session.count} 组，文件保存在：\n"
                f"{self.session.folder}\n\n"
                "退出后不会自动载入；之后仍可从“标定准备”页选择该文件夹。",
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
        self._pose_timer.stop()
        if self._robot_connected:
            self._disconnect_robot(silent=True)
        self._stop_camera()
