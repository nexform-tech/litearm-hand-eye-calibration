"""Step 1: dataset, camera intrinsics and calibration-board configuration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.boards import (
    BOARD_TYPES,
    DICTIONARIES,
    BoardSpec,
    render_board_image,
)
from ..core.dataset import MODE_EYE_IN_HAND, MODE_LABELS, Dataset, parse_intrinsics
from ..core.intrinsics import (
    SavedIntrinsics,
    default_intrinsics_dir,
    list_saved_intrinsics,
    load_saved_intrinsics,
)
from . import theme
from .widgets import (
    Card,
    DatasetDropZone,
    PageHeader,
    SetupDiagram,
    badge,
    glyph_pixmap,
)

PRESETS = [
    (
        "A4 ChArUco · 7×5 · 30/22 mm",
        dict(
            board_type="charuco",
            squares_x=7,
            squares_y=5,
            square_length_m=0.030,
            marker_length_m=0.022,
            dictionary="DICT_5X5_1000",
            legacy_pattern=False,
        ),
    ),
    (
        "ChArUco · 6×6 · 30/22.5 mm",
        dict(
            board_type="charuco",
            squares_x=6,
            squares_y=6,
            square_length_m=0.030,
            marker_length_m=0.0225,
            dictionary="DICT_4X4_50",
            legacy_pattern=False,
        ),
    ),
    (
        "ArUco 网格 · 3×6 · 22/10 mm",
        dict(
            board_type="aruco_grid",
            markers_x=3,
            markers_y=6,
            marker_length_m=0.022,
            marker_separation_m=0.010,
            dictionary="DICT_4X4_50",
        ),
    ),
]


def _field(label: str, widget: QWidget) -> QWidget:
    holder = QWidget()
    box = QVBoxLayout(holder)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(3)
    text = QLabel(label)
    text.setStyleSheet(f"color: {theme.MUTED}; font-size: 10px;")
    box.addWidget(text)
    box.addWidget(widget)
    return holder


def _spin(
    minimum: int, maximum: int, value: int, *, suffix: str = "", width: int = 68
) -> QSpinBox:
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setValue(value)
    box.setSuffix(suffix)
    box.setButtonSymbols(QAbstractSpinBox.NoButtons)
    box.setMinimumWidth(width)
    box.setAlignment(Qt.AlignRight)
    return box


def _dspin(
    minimum: float,
    maximum: float,
    value: float,
    *,
    decimals: int = 3,
    suffix: str = "",
    width: int = 76,
    step: float = 1.0,
) -> QDoubleSpinBox:
    box = QDoubleSpinBox()
    box.setRange(minimum, maximum)
    box.setDecimals(decimals)
    box.setValue(value)
    box.setSingleStep(step)
    box.setSuffix(suffix)
    box.setButtonSymbols(QAbstractSpinBox.NoButtons)
    box.setMinimumWidth(width)
    box.setAlignment(Qt.AlignRight)
    return box


class DataPage(QWidget):
    browseRequested = pyqtSignal()
    pathDropped = pyqtSignal(str)
    demoRequested = pyqtSignal(str)
    configRequested = pyqtSignal(object)
    captureRequested = pyqtSignal()
    intrinsicsCalibrationRequested = pyqtSignal()
    message = pyqtSignal(str, str)

    def __init__(
        self,
        project_root: str | Path | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.project_root = (
            Path(project_root).expanduser().resolve()
            if project_root is not None
            else Path(__file__).resolve().parents[2]
        )
        self.mode = MODE_EYE_IN_HAND
        self._custom_spec: BoardSpec | None = None
        self._dataset: Dataset | None = None
        self._intrinsics_source = "default"
        self._intrinsics_meta: dict[str, Any] | None = None
        self._calibration_rms: float | None = None
        self._saved_intrinsics: list[SavedIntrinsics] = []
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._refresh_preview)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        self.header = PageHeader(
            "STEP 01 / INPUT",
            "数据与板卡",
            "选择相机安装方式，导入图像与末端位姿，并核对内参和标定板尺寸。尺寸请以实物测量为准。",
        )
        self.status_badge = badge("等待数据", "neutral")
        self.header.add_action(self.status_badge)
        self.header_capture = QPushButton("现场采集")
        self.header_capture.setIcon(
            QIcon(glyph_pixmap("camera", theme.TEXT_SOFT, 16))
        )
        self.header_capture.setCursor(Qt.PointingHandCursor)
        self.header_capture.setToolTip("连接 LiteArm 机械臂和 RealSense / UVC 相机进行现场采集")
        self.header_capture.clicked.connect(self.captureRequested.emit)
        self.header.add_action(self.header_capture)
        self.apply_button = QPushButton("应用配置并检测")
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setCursor(Qt.PointingHandCursor)
        self.apply_button.clicked.connect(self._on_apply)
        self.header.add_action(self.apply_button)
        outer.addWidget(self.header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        grid = QHBoxLayout(content)
        grid.setContentsMargins(0, 0, 2, 0)
        grid.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(14)
        right = QVBoxLayout()
        right.setSpacing(14)
        grid.addLayout(left, 52)
        grid.addLayout(right, 48)

        left.addWidget(self._build_dataset_card())
        self.intrinsics_reminder = self._build_intrinsics_reminder()
        left.addWidget(self.intrinsics_reminder)
        left.addWidget(self._build_intrinsics_card())
        left.addWidget(self._build_capture_card())
        left.addStretch(1)

        right.addWidget(self._build_mode_card())
        right.addWidget(self._build_board_card())
        right.addStretch(1)

        self.refresh_saved_intrinsics()
        self.set_mode(self.mode)
        self._refresh_preview()

    # ------------------------------------------------------------------ UI
    def _build_dataset_card(self) -> Card:
        card = Card(
            "数据集",
            "每个样本包含一张图像和同一时刻的 T_base_flange（法兰在机器人基座中的位姿）。",
        )
        self.dropzone = DatasetDropZone()
        self.dropzone.browseRequested.connect(self.browseRequested.emit)
        self.dropzone.pathDropped.connect(self.pathDropped.emit)
        card.body.addWidget(self.dropzone)

        demo_row = QHBoxLayout()
        demo_row.setSpacing(7)
        hint = QLabel("没有采集数据？")
        hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 10px;")
        demo_row.addWidget(hint)
        demo_row.addStretch(1)
        self.demo_eih = QPushButton("眼在手上示例")
        self.demo_eih.setProperty("variant", "small")
        self.demo_eih.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: "
            f"{theme.MUTED}; padding: 3px 5px; font-size: 10px; }}"
            "QPushButton:hover { color: #35D6C2; }"
        )
        self.demo_eih.setCursor(Qt.PointingHandCursor)
        self.demo_eih.clicked.connect(lambda: self.demoRequested.emit(MODE_EYE_IN_HAND))
        demo_row.addWidget(self.demo_eih)
        sep = QLabel("·")
        sep.setStyleSheet(f"color: {theme.MUTED_DIM};")
        demo_row.addWidget(sep)
        self.demo_eth = QPushButton("眼在手外示例")
        self.demo_eth.setProperty("variant", "small")
        self.demo_eth.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: "
            f"{theme.MUTED}; padding: 3px 5px; font-size: 10px; }}"
            "QPushButton:hover { color: #35D6C2; }"
        )
        self.demo_eth.setCursor(Qt.PointingHandCursor)
        self.demo_eth.clicked.connect(lambda: self.demoRequested.emit("eye_to_hand"))
        demo_row.addWidget(self.demo_eth)
        card.body.addLayout(demo_row)

        self.warning_label = QLabel("")
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet(
            f"color: {theme.AMBER}; background: {theme.AMBER_WASH}; "
            "border: 1px solid #4C3B1D; border-radius: 7px; padding: 7px 9px; "
            "font-size: 10px;"
        )
        self.warning_label.hide()
        card.body.addWidget(self.warning_label)
        return card

    def _build_capture_card(self) -> QFrame:
        card = QFrame()
        card.setProperty("card", True)
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 14, 12)
        row.setSpacing(11)
        icon = QLabel()
        icon.setPixmap(glyph_pixmap("camera", theme.ACCENT, 28))
        icon.setFixedSize(32, 32)
        row.addWidget(icon, 0, Qt.AlignVCenter)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel("现场采集")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;"
        )
        subtitle = QLabel(
            "连接 LiteArm 机械臂与 RealSense / USB 相机，直接采集图像和末端位姿。"
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(f"color: {theme.MUTED}; font-size: 9px;")
        text.addWidget(title)
        text.addWidget(subtitle)
        row.addLayout(text, 1)
        self.open_capture_button = QPushButton("打开采集台")
        self.open_capture_button.setIcon(
            QIcon(glyph_pixmap("camera", theme.TEXT_SOFT, 15))
        )
        self.open_capture_button.setCursor(Qt.PointingHandCursor)
        self.open_capture_button.clicked.connect(self.captureRequested.emit)
        row.addWidget(self.open_capture_button, 0, Qt.AlignVCenter)
        return card

    def _build_mode_card(self) -> Card:
        card = Card("标定方式")
        self.mode_badge = badge("EYE-IN-HAND", "accent")
        card.header_actions.addWidget(self.mode_badge)
        self.diagram = SetupDiagram()
        card.body.addWidget(self.diagram)
        self.mode_description = QLabel("")
        self.mode_description.setWordWrap(True)
        self.mode_description.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px; line-height: 1.5;"
        )
        card.body.addWidget(self.mode_description)
        self.mode_checks = QHBoxLayout()
        self.mode_checks.setSpacing(6)
        card.body.addLayout(self.mode_checks)
        return card

    def _build_intrinsics_reminder(self) -> QFrame:
        """Amber banner shown until the camera intrinsics are determined.

        Hand-eye calibration is only as good as the intrinsics it starts
        from.  The banner appears while the fields still hold the built-in
        defaults and disappears as soon as a calibrated, saved, dataset or
        manually confirmed matrix is in place.
        """
        banner = QFrame()
        banner.setObjectName("IntrinsicsReminder")
        banner.setStyleSheet(
            "QFrame#IntrinsicsReminder { "
            f"background: {theme.AMBER_WASH}; "
            "border: 1px solid #4C3B1D; border-radius: 8px; }"
        )
        row = QHBoxLayout(banner)
        row.setContentsMargins(12, 9, 10, 9)
        row.setSpacing(9)

        icon = QLabel()
        icon.setPixmap(glyph_pixmap("warning", theme.AMBER, 18))
        icon.setFixedSize(20, 20)
        row.addWidget(icon, 0, Qt.AlignTop)

        text = QLabel(
            "<b>手眼标定前请先确定相机内参。</b>"
            "当前仍在使用默认内参，直接检测 / 求解会得到不可靠的结果。"
            "请先标定内参，或载入已保存 / 数据集自带的内参。"
        )
        text.setWordWrap(True)
        text.setTextFormat(Qt.RichText)
        text.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 10px;")
        row.addWidget(text, 1)

        button = QPushButton("标定内参")
        button.setProperty("variant", "small")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(self.intrinsicsCalibrationRequested.emit)
        row.addWidget(button, 0, Qt.AlignVCenter)

        banner.hide()
        return banner

    def _build_intrinsics_card(self) -> Card:
        card = Card(
            "相机内参",
            "像素单位。可在现场用标定板标定，或从 JSON 读取；纯针孔模型可把畸变系数全部填 0。",
        )
        calib_btn = QPushButton("标定内参")
        calib_btn.setProperty("variant", "ghost")
        calib_btn.setProperty("small", True)
        calib_btn.setIcon(QIcon(glyph_pixmap("camera", theme.ACCENT, 14)))
        calib_btn.setCursor(Qt.PointingHandCursor)
        calib_btn.clicked.connect(self.intrinsicsCalibrationRequested.emit)
        card.header_actions.addWidget(calib_btn)
        load_btn = QPushButton("从 JSON 读取")
        load_btn.setProperty("variant", "ghost")
        load_btn.setProperty("small", True)
        load_btn.setCursor(Qt.PointingHandCursor)
        load_btn.clicked.connect(self._load_intrinsics)
        card.header_actions.addWidget(load_btn)

        saved_row = QHBoxLayout()
        saved_row.setSpacing(7)
        saved_label = QLabel("已保存")
        saved_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 10px;")
        saved_row.addWidget(saved_label)
        self.saved_intrinsics_combo = QComboBox()
        self.saved_intrinsics_combo.setMinimumWidth(220)
        self.saved_intrinsics_combo.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.saved_intrinsics_combo.setMinimumContentsLength(24)
        self.saved_intrinsics_combo.currentIndexChanged.connect(
            self._saved_intrinsics_changed
        )
        saved_row.addWidget(self.saved_intrinsics_combo, 1)
        self.saved_intrinsics_button = QPushButton("载入")
        self.saved_intrinsics_button.setProperty("variant", "small")
        self.saved_intrinsics_button.setCursor(Qt.PointingHandCursor)
        self.saved_intrinsics_button.clicked.connect(
            self._load_selected_saved_intrinsics
        )
        saved_row.addWidget(self.saved_intrinsics_button)
        card.body.addLayout(saved_row)

        self.fx = _dspin(1, 100000, 600, decimals=2, width=80, step=10)
        self.fy = _dspin(1, 100000, 600, decimals=2, width=80, step=10)
        self.cx = _dspin(-10000, 100000, 320, decimals=2, width=80)
        self.cy = _dspin(-10000, 100000, 240, decimals=2, width=80)
        self.img_w = _spin(1, 20000, 640, width=80)
        self.img_h = _spin(1, 20000, 480, width=80)
        for box in (self.fx, self.fy, self.cx, self.cy):
            box.valueChanged.connect(self._intrinsics_field_edited)
        self.img_w.valueChanged.connect(self._intrinsics_field_edited)
        self.img_h.valueChanged.connect(self._intrinsics_field_edited)
        row1 = QHBoxLayout()
        row1.setSpacing(9)
        for label, widget in (
            ("fx", self.fx),
            ("fy", self.fy),
            ("cx", self.cx),
            ("cy", self.cy),
        ):
            row1.addWidget(_field(label, widget), 1)
        card.body.addLayout(row1)
        row2 = QHBoxLayout()
        row2.setSpacing(9)
        row2.addWidget(_field("图像宽度 px", self.img_w), 1)
        row2.addWidget(_field("图像高度 px", self.img_h), 1)
        self.intr_badge = badge("针孔 / 5 参数", "neutral")
        holder = QWidget()
        hb = QVBoxLayout(holder)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(3)
        lbl = QLabel("模型")
        lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 10px;")
        hb.addWidget(lbl)
        hb.addWidget(self.intr_badge, 0, Qt.AlignLeft)
        row2.addWidget(holder, 1)
        card.body.addLayout(row2)

        dist_label = QLabel("畸变系数  k1 · k2 · p1 · p2 · k3")
        dist_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 10px;")
        card.body.addWidget(dist_label)
        dist_row = QHBoxLayout()
        dist_row.setSpacing(7)
        self.dist_boxes = [
            _dspin(-20, 20, 0.0, decimals=6, width=66, step=0.001)
            for _ in range(5)
        ]
        for box in self.dist_boxes:
            box.valueChanged.connect(self._intrinsics_field_edited)
            dist_row.addWidget(box, 1)
        card.body.addLayout(dist_row)
        self.intrinsics_source_label = QLabel("")
        self.intrinsics_source_label.setWordWrap(True)
        card.body.addWidget(self.intrinsics_source_label)
        self._update_intrinsics_source_label()
        return card

    def _build_board_card(self) -> Card:
        card = Card(
            "标定板",
            "方格 / 标记尺寸请输入打印后的实测值。板卡参数错误会直接表现为残差偏大。",
        )
        load_btn = QPushButton("载入 JSON")
        load_btn.setProperty("variant", "ghost")
        load_btn.setProperty("small", True)
        load_btn.setCursor(Qt.PointingHandCursor)
        load_btn.clicked.connect(self._load_board)
        card.header_actions.addWidget(load_btn)
        export_btn = QPushButton("打印 PNG")
        export_btn.setProperty("variant", "ghost")
        export_btn.setProperty("small", True)
        export_btn.setToolTip("按 300 dpi 导出；打印时请选择 100% / 实际大小")
        export_btn.setCursor(Qt.PointingHandCursor)
        export_btn.clicked.connect(self._export_board)
        card.header_actions.addWidget(export_btn)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_label = QLabel("预设")
        preset_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 10px;")
        preset_row.addWidget(preset_label)
        self.preset_combo = QComboBox()
        for title, _spec in PRESETS:
            self.preset_combo.addItem(title)
        self.preset_combo.addItem("自定义 / 已载入")
        self.preset_combo.setCurrentIndex(0)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.preset_combo, 1)
        card.body.addLayout(preset_row)

        form_box = QVBoxLayout()
        form_box.setSpacing(8)
        type_row = QHBoxLayout()
        type_row.setSpacing(8)
        self.board_type = QComboBox()
        for key, label in BOARD_TYPES.items():
            self.board_type.addItem(label, key)
        self.board_type.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.board_type.setMinimumContentsLength(8)
        self.board_type.setMinimumWidth(88)
        self.board_type.currentIndexChanged.connect(self._board_type_changed)
        type_row.addWidget(_field("板卡类型", self.board_type), 1)
        self.dictionary = QComboBox()
        self.dictionary.addItems(DICTIONARIES)
        self.dictionary.setCurrentText("DICT_5X5_1000")
        self.dictionary.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.dictionary.setMinimumContentsLength(10)
        self.dictionary.setMinimumWidth(92)
        self.dictionary.currentTextChanged.connect(self._board_value_edited)
        type_row.addWidget(_field("ArUco 字典", self.dictionary), 1)
        form_box.addLayout(type_row)

        self.board_stack = QStackedWidget()
        self.board_stack.addWidget(self._build_charuco_form())
        self.board_stack.addWidget(self._build_aruco_form())
        self.board_stack.addWidget(self._build_custom_form())
        form_box.addWidget(self.board_stack)
        self.legacy = QCheckBox("旧版 ChArUco 布局")
        self.legacy.setToolTip("仅用于按旧版 OpenCV 规则生成的 ChArUco 板")
        self.legacy.stateChanged.connect(self._board_value_edited)
        form_box.addWidget(self.legacy)

        main_row = QHBoxLayout()
        main_row.setSpacing(12)
        preview_col = QVBoxLayout()
        preview_col.setSpacing(4)
        self.preview = QLabel()
        self.preview.setFixedSize(154, 103)
        self.preview.setAlignment(Qt.AlignCenter)
        self._preview_style = (
            f"background: #F4F6F7; border: 1px solid {theme.LINE_HI}; "
            "border-radius: 7px; padding: 4px;"
        )
        self.preview.setStyleSheet(self._preview_style)
        preview_col.addWidget(self.preview)
        self.preview_caption = QLabel("—")
        self.preview_caption.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 9px;"
        )
        self.preview_caption.setWordWrap(True)
        preview_col.addWidget(self.preview_caption)
        self.preview_error = QLabel("")
        self.preview_error.setWordWrap(True)
        self.preview_error.setStyleSheet(
            f"color: {theme.AMBER}; font-size: 9px;"
        )
        self.preview_error.hide()
        preview_col.addWidget(self.preview_error)
        preview_col.addStretch(1)
        main_row.addLayout(preview_col, 0)
        main_row.addLayout(form_box, 1)
        card.body.addLayout(main_row)
        return card

    def _build_charuco_form(self) -> QWidget:
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(7)
        grid.setVerticalSpacing(6)
        self.sq_x = _spin(3, 30, 7, width=62)
        self.sq_y = _spin(3, 30, 5, width=62)
        self.sq_len = _dspin(1, 1000, 30.0, decimals=2, suffix=" mm", width=82, step=1)
        self.mk_len = _dspin(1, 1000, 22.0, decimals=2, suffix=" mm", width=82, step=1)
        grid.addWidget(_field("方格 X", self.sq_x), 0, 0)
        grid.addWidget(_field("方格 Y", self.sq_y), 0, 1)
        grid.addWidget(_field("方格边长", self.sq_len), 1, 0)
        grid.addWidget(_field("标记边长", self.mk_len), 1, 1)
        for widget in (self.sq_x, self.sq_y, self.sq_len, self.mk_len):
            widget.valueChanged.connect(self._board_value_edited)
        return page

    def _build_aruco_form(self) -> QWidget:
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(7)
        grid.setVerticalSpacing(6)
        self.mk_x = _spin(1, 30, 3, width=62)
        self.mk_y = _spin(1, 30, 6, width=62)
        self.mk_grid_len = _dspin(
            1, 1000, 22.0, decimals=2, suffix=" mm", width=82, step=1
        )
        self.mk_gap = _dspin(
            0, 1000, 10.0, decimals=2, suffix=" mm", width=82, step=1
        )
        grid.addWidget(_field("标记 X", self.mk_x), 0, 0)
        grid.addWidget(_field("标记 Y", self.mk_y), 0, 1)
        grid.addWidget(_field("标记边长", self.mk_grid_len), 1, 0)
        grid.addWidget(_field("标记间距", self.mk_gap), 1, 1)
        for widget in (self.mk_x, self.mk_y, self.mk_grid_len, self.mk_gap):
            widget.valueChanged.connect(self._board_value_edited)
        return page

    def _build_custom_form(self) -> QWidget:
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(7)
        label = QLabel("自定义标记布局需从板卡 JSON 载入。用于 ID 排列不遵循 OpenCV 默认顺序的实体板。")
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {theme.MUTED}; font-size: 10px;")
        box.addWidget(label)
        self.custom_desc = QLabel("尚未载入自定义 layout")
        self.custom_desc.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 10px; font-family: 'DejaVu Sans Mono';"
        )
        box.addWidget(self.custom_desc)
        box.addStretch(1)
        return page

    # ------------------------------------------------------------- dataset
    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.diagram.set_mode(mode)
        if mode == MODE_EYE_IN_HAND:
            self.mode_badge.setText("EYE-IN-HAND")
            self.mode_badge.set_tone("accent")
            self.mode_description.setText(
                "<b>眼在手上</b>：相机固定在机械臂末端，标定板固定在工作台。"
                "移动机械臂，让相机从不同位置和角度观察同一块标定板。"
            )
            items = ["相机随末端运动", "标定板固定", "输出 T_flange_cam"]
        else:
            self.mode_badge.setText("EYE-TO-HAND")
            self.mode_badge.set_tone("blue")
            self.mode_description.setText(
                "<b>眼在手外</b>：相机固定在环境中，标定板固定在机械臂末端。"
                "移动机械臂，让固定相机从不同位置和角度观察标定板。"
            )
            items = ["相机固定", "标定板随末端运动", "输出 T_base_cam"]
        while self.mode_checks.count():
            item = self.mode_checks.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text in items:
            self.mode_checks.addWidget(badge(text, "neutral"))
        self.mode_checks.addStretch(1)

    def set_dataset(self, dataset: Dataset) -> None:
        self._dataset = dataset
        mode_text = MODE_LABELS.get(dataset.mode or self.mode, self.mode)
        self.dropzone.set_dataset(
            dataset.name,
            f"{len(dataset.samples)} 组图像与末端位姿 · {mode_text}",
        )
        self.dropzone.meta.setText(
            f"{dataset.manifest_path.name if dataset.manifest_path else 'manifest'} · "
            f"{dataset.width}×{dataset.height}"
        )
        if dataset.board is not None:
            self._set_board_fields(dataset.board)
        if dataset.has_intrinsics:
            self.set_intrinsics(
                dataset.K,
                dataset.dist,
                dataset.width,
                dataset.height,
                source="dataset",
            )
        warnings = list(dataset.warnings)
        if warnings:
            self.warning_label.setText(" · ".join(warnings[:3]))
            self.warning_label.show()
        else:
            self.warning_label.hide()

    def clear_dataset(self) -> None:
        self._dataset = None
        self.dropzone.clear()
        self.warning_label.hide()
        self.set_detection_status("等待数据", "neutral")

    def set_detection_status(self, text: str, tone: str = "neutral") -> None:
        self.status_badge.setText(text)
        self.status_badge.set_tone(tone)

    def set_busy(self, busy: bool) -> None:
        self.apply_button.setDisabled(busy)
        self.apply_button.setText("检测中…" if busy else "应用配置并检测")

    # ----------------------------------------------------------- intrinsics
    def set_intrinsics(
        self,
        K: np.ndarray,
        dist: np.ndarray,
        width: int = 0,
        height: int = 0,
        *,
        source: str = "dataset",
        meta: dict[str, Any] | None = None,
        rms: float | None = None,
    ) -> None:
        widgets = [
            self.fx,
            self.fy,
            self.cx,
            self.cy,
            self.img_w,
            self.img_h,
            *self.dist_boxes,
        ]
        for widget in widgets:
            widget.blockSignals(True)
        self.fx.setValue(float(K[0, 0]))
        self.fy.setValue(float(K[1, 1]))
        self.cx.setValue(float(K[0, 2]))
        self.cy.setValue(float(K[1, 2]))
        flat = np.asarray(dist, dtype=float).reshape(-1)
        for i, box in enumerate(self.dist_boxes):
            box.setValue(float(flat[i]) if i < flat.size else 0.0)
        if width:
            self.img_w.setValue(int(width))
        if height:
            self.img_h.setValue(int(height))
        for widget in widgets:
            widget.blockSignals(False)
        self._intrinsics_source = source
        self._intrinsics_meta = meta
        self._calibration_rms = rms
        self._update_intrinsics_source_label()

    def _intrinsics_field_edited(self, *_args) -> None:
        if self._intrinsics_source != "manual":
            self._intrinsics_source = "manual"
            self._intrinsics_meta = None
            self._calibration_rms = None
            self._update_intrinsics_source_label()
        self._mark_config_dirty()

    def _update_intrinsics_source_label(self) -> None:
        if not hasattr(self, "intrinsics_source_label"):
            return
        source = self._intrinsics_source
        if source == "calibrated":
            color = theme.GREEN
            meta = self._intrinsics_meta or {}
            name = meta.get("name") or meta.get("path") or "相机"
            size = f"{self.img_w.value()}×{self.img_h.value()}"
            rms = (
                f" · RMS {self._calibration_rms:.3f} px"
                if self._calibration_rms is not None
                else ""
            )
            text = f"已标定内参 · {name} · {size}{rms}"
        elif source == "saved":
            color = theme.ACCENT
            meta = self._intrinsics_meta or {}
            name = meta.get("name") or meta.get("path") or "相机"
            size = f"{self.img_w.value()}×{self.img_h.value()}"
            rms = (
                f" · RMS {self._calibration_rms:.3f} px"
                if self._calibration_rms is not None
                else ""
            )
            text = f"内参来源：已保存 · {name} · {size}{rms}"
        elif source == "json":
            color = theme.ACCENT
            meta = self._intrinsics_meta or {}
            name = meta.get("name") or meta.get("path")
            prefix = f" · {name}" if name else ""
            text = (
                f"内参来源：JSON{prefix} · "
                f"{self.img_w.value()}×{self.img_h.value()}"
            )
        elif source == "dataset":
            color = theme.MUTED
            text = f"内参来源：数据集 · {self.img_w.value()}×{self.img_h.value()}"
        elif source == "manual":
            color = theme.AMBER
            text = "内参来源：手动输入 · 建议用标定板复核"
        else:
            color = theme.AMBER
            text = "内参来源：默认值 · 请先“标定内参”或从 JSON 读取"
        self.intrinsics_source_label.setText(text)
        self.intrinsics_source_label.setStyleSheet(
            f"color: {color}; font-size: 9px;"
        )
        if hasattr(self, "intrinsics_reminder"):
            self.intrinsics_reminder.setVisible(source == "default")

    def intrinsics_payload(self) -> dict[str, Any]:
        try:
            _spec, K, dist = self.collect_config()
        except Exception:
            K = np.array(
                [
                    [self.fx.value(), 0.0, self.cx.value()],
                    [0.0, self.fy.value(), self.cy.value()],
                    [0.0, 0.0, 1.0],
                ],
                dtype=float,
            )
            dist = np.array([b.value() for b in self.dist_boxes], dtype=float)
        size = (self.img_w.value(), self.img_h.value())
        return {
            "K": K,
            "dist": dist,
            "width": size[0],
            "height": size[1],
            "source": self._intrinsics_source,
            "ready": self._intrinsics_source != "default",
            "meta": self._intrinsics_meta,
            "rms": self._calibration_rms,
        }

    def apply_intrinsics(
        self,
        K: np.ndarray,
        dist: np.ndarray,
        width: int,
        height: int,
        *,
        meta: dict[str, Any] | None = None,
        rms: float | None = None,
    ) -> None:
        self.set_intrinsics(
            K, dist, width, height, source="calibrated", meta=meta, rms=rms
        )
        self._mark_config_dirty()

    def refresh_saved_intrinsics(self, select_path: str | Path | None = None) -> None:
        """Reload the list of intrinsics saved under ``calibrations/intrinsics``."""
        if not hasattr(self, "saved_intrinsics_combo"):
            return
        folder = default_intrinsics_dir(self.project_root)
        records = list_saved_intrinsics(folder)
        self._saved_intrinsics = records
        combo = self.saved_intrinsics_combo
        combo.blockSignals(True)
        combo.clear()
        if records:
            target = (
                str(Path(select_path).expanduser().resolve())
                if select_path is not None
                else None
            )
            chosen = 0
            for index, record in enumerate(records):
                combo.addItem(record.label, str(record.path))
                combo.setItemData(index, str(record.path), Qt.ToolTipRole)
                if target is not None and str(record.path) == target:
                    chosen = index
            combo.setCurrentIndex(chosen)
        else:
            combo.addItem("暂无已保存的内参", None)
        combo.blockSignals(False)
        combo.setToolTip(f"已保存内参目录：{folder}")
        combo.setEnabled(bool(records))
        self.saved_intrinsics_button.setEnabled(bool(records))
        self._saved_intrinsics_changed(combo.currentIndex())

    def auto_load_saved_intrinsics(self) -> bool:
        """Load the newest saved calibration while the fields are still default."""
        if self._intrinsics_source != "default" or not self._saved_intrinsics:
            return False
        self._apply_saved_intrinsics(self._saved_intrinsics[0], announce=True)
        return True

    def _saved_intrinsics_changed(self, _index: int) -> None:
        if hasattr(self, "saved_intrinsics_button"):
            self.saved_intrinsics_button.setEnabled(
                self.saved_intrinsics_combo.currentData() is not None
            )

    def _load_selected_saved_intrinsics(self) -> None:
        path = self.saved_intrinsics_combo.currentData()
        if not path:
            return
        try:
            record = load_saved_intrinsics(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "内参读取失败", str(exc))
            self.refresh_saved_intrinsics()
            return
        self._apply_saved_intrinsics(record, announce=True)

    def _apply_saved_intrinsics(
        self, record: SavedIntrinsics, *, announce: bool = False
    ) -> None:
        self.set_intrinsics(
            record.K,
            record.dist,
            record.width,
            record.height,
            source="saved",
            meta=record.camera_meta(),
            rms=record.rms_px,
        )
        self._mark_config_dirty()
        if announce:
            self.message.emit(f"已载入已保存内参：{record.label}", "good")

    def _load_intrinsics(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "读取相机内参",
            str(Path.home()),
            "Calibration (*.json *.yaml *.yml);;All files (*)",
        )
        if not path:
            return
        try:
            doc = self._load_structured_file(path)
            K, dist, width, height = parse_intrinsics(doc)
            if K is None or dist is None:
                raise ValueError("文件中没有可识别的相机矩阵 / 畸变系数")
            meta = None
            if isinstance(doc, dict):
                camera = doc.get("camera")
                if isinstance(camera, dict):
                    meta = {
                        "backend": camera.get("backend"),
                        "name": camera.get("name"),
                        "path": camera.get("path") or camera.get("serial"),
                    }
            self.set_intrinsics(
                K, dist, width, height, source="json", meta=meta
            )
            self._mark_config_dirty()
            self.message.emit("相机内参已载入，点击应用后生效", "good")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "内参读取失败", str(exc))

    @staticmethod
    def _load_structured_file(path: str) -> Any:
        file = Path(path)
        text = file.read_text(encoding="utf-8")
        if file.suffix.lower() in {".yaml", ".yml"}:
            return yaml.safe_load(text)
        return json.loads(text)

    # ---------------------------------------------------------------- board
    def _set_board_fields(self, spec: BoardSpec) -> None:
        self._custom_spec = spec if spec.board_type == "custom_grid" else None
        widgets = [
            self.board_type,
            self.dictionary,
            self.sq_x,
            self.sq_y,
            self.sq_len,
            self.mk_len,
            self.mk_x,
            self.mk_y,
            self.mk_grid_len,
            self.mk_gap,
            self.legacy,
            self.preset_combo,
        ]
        for widget in widgets:
            widget.blockSignals(True)
        type_index = self.board_type.findData(spec.board_type)
        self.board_type.setCurrentIndex(max(type_index, 0))
        self.board_stack.setCurrentIndex(max(type_index, 0))
        if self.dictionary.findText(spec.dictionary) < 0:
            self.dictionary.addItem(spec.dictionary)
        self.dictionary.setCurrentText(spec.dictionary)
        self.sq_x.setValue(spec.squares_x)
        self.sq_y.setValue(spec.squares_y)
        self.sq_len.setValue(spec.square_length_m * 1000.0)
        self.mk_len.setValue(spec.marker_length_m * 1000.0)
        self.mk_x.setValue(spec.markers_x)
        self.mk_y.setValue(spec.markers_y)
        self.mk_grid_len.setValue(spec.marker_length_m * 1000.0)
        self.mk_gap.setValue(spec.marker_separation_m * 1000.0)
        self.legacy.setChecked(bool(spec.legacy_pattern))
        self.legacy.setVisible(spec.board_type == "charuco")
        if spec.board_type == "custom_grid" and spec.layout:
            count = sum(v is not None for row in spec.layout for v in row)
            self.custom_desc.setText(
                f"{len(spec.layout)} 行 × {len(spec.layout[0])} 列 · {count} 个标记"
            )
        else:
            self.custom_desc.setText("尚未载入自定义 layout")
        matched = self.preset_combo.count() - 1
        for index, (_title, raw) in enumerate(PRESETS):
            candidate = BoardSpec(**raw)
            if self._preset_matches(spec, candidate):
                matched = index
                break
        self.preset_combo.setCurrentIndex(matched)
        for widget in widgets:
            widget.blockSignals(False)
        self._refresh_preview()

    @staticmethod
    def _preset_matches(actual: BoardSpec, preset: BoardSpec) -> bool:
        if actual.board_type != preset.board_type:
            return False
        if actual.dictionary != preset.dictionary:
            return False
        if actual.board_type == "charuco":
            return (
                actual.squares_x == preset.squares_x
                and actual.squares_y == preset.squares_y
                and abs(actual.square_length_m - preset.square_length_m) < 1e-7
                and abs(actual.marker_length_m - preset.marker_length_m) < 1e-7
                and bool(actual.legacy_pattern) == bool(preset.legacy_pattern)
            )
        if actual.board_type == "aruco_grid":
            return (
                actual.markers_x == preset.markers_x
                and actual.markers_y == preset.markers_y
                and abs(actual.marker_length_m - preset.marker_length_m) < 1e-7
                and abs(
                    actual.marker_separation_m - preset.marker_separation_m
                )
                < 1e-7
            )
        return False

    def _board_type_changed(self, index: int) -> None:
        self.board_stack.setCurrentIndex(max(0, min(index, 2)))
        self.legacy.setVisible(index == 0)
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(self.preset_combo.count() - 1)
        self.preset_combo.blockSignals(False)
        self._mark_config_dirty()
        self._refresh_preview()

    def _apply_preset(self, index: int) -> None:
        if index < 0 or index >= len(PRESETS):
            return
        title, raw = PRESETS[index]
        spec = BoardSpec(**raw)
        self._set_board_fields(spec)
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(index)
        self.preset_combo.blockSignals(False)
        self._mark_config_dirty()
        self.message.emit(f"已载入预设：{title}，点击应用后生效", "good")

    def _mark_config_dirty(self, *_args) -> None:
        if self._dataset is not None:
            self.set_detection_status("配置已修改 · 待应用", "warn")

    def _board_value_edited(self, *_args) -> None:
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(self.preset_combo.count() - 1)
        self.preset_combo.blockSignals(False)
        self._mark_config_dirty()
        self._schedule_preview()

    def _schedule_preview(self, *_args) -> None:
        self._preview_timer.start(160)

    def _build_board_spec(self) -> BoardSpec:
        type_key = self.board_type.currentData() or "charuco"
        dictionary = self.dictionary.currentText()
        if type_key == "charuco":
            return BoardSpec(
                board_type="charuco",
                squares_x=self.sq_x.value(),
                squares_y=self.sq_y.value(),
                square_length_m=self.sq_len.value() / 1000.0,
                marker_length_m=self.mk_len.value() / 1000.0,
                dictionary=dictionary,
                legacy_pattern=self.legacy.isChecked(),
            )
        if type_key == "aruco_grid":
            return BoardSpec(
                board_type="aruco_grid",
                markers_x=self.mk_x.value(),
                markers_y=self.mk_y.value(),
                marker_length_m=self.mk_grid_len.value() / 1000.0,
                marker_separation_m=self.mk_gap.value() / 1000.0,
                dictionary=dictionary,
            )
        if self._custom_spec is None or self._custom_spec.layout is None:
            raise ValueError("请先载入自定义板卡 JSON")
        spec = BoardSpec.from_dict(self._custom_spec.to_dict())
        spec.dictionary = dictionary
        return spec

    def _refresh_preview(self) -> None:
        try:
            spec = self._build_board_spec()
            image = render_board_image(spec, dpi=220, margin_mm=10.0, max_size_px=520)
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            h, w, ch = rgb.shape
            from PyQt5.QtGui import QImage

            qimg = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()
            pix = QPixmap.fromImage(qimg).scaled(
                max(10, self.preview.width() - 10),
                max(10, self.preview.height() - 10),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
            self.preview.setStyleSheet(self._preview_style)
            self.preview.setPixmap(pix)
            width_mm, height_mm = spec.physical_size_m()
            self.preview_caption.setText(
                f"{width_mm * 1000:.0f} × {height_mm * 1000:.0f} mm\n{spec.describe()}"
            )
            self.preview_error.hide()
        except Exception as exc:  # noqa: BLE001
            self.preview.clear()
            self.preview.setText("板卡参数无效")
            self.preview.setStyleSheet(
                f"background: #131C25; color: {theme.MUTED}; border: 1px solid "
                f"{theme.LINE_HI}; border-radius: 7px; font-size: 10px;"
            )
            self.preview_error.setText(str(exc))
            self.preview_error.show()
            self.preview_caption.setText("—")

    def _load_board(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "载入标定板配置",
            str(Path.home()),
            "Board (*.json *.yaml *.yml);;All files (*)",
        )
        if not path:
            return
        try:
            doc = self._load_structured_file(path)
            if isinstance(doc, dict) and isinstance(doc.get("board"), dict):
                doc = doc["board"]
            if not isinstance(doc, dict):
                raise ValueError("板卡文件顶层必须是对象")
            spec = BoardSpec.from_dict(doc)
            spec.validate()
            self._set_board_fields(spec)
            self._mark_config_dirty()
            self.message.emit("标定板配置已载入，点击应用后生效", "good")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "板卡读取失败", str(exc))

    def _export_board(self) -> None:
        try:
            spec = self._build_board_spec()
            spec.validate()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "板卡参数无效", str(exc))
            return
        default = str(Path.home() / f"caliboard_{spec.board_type}.png")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出打印用标定板", default, "PNG image (*.png)"
        )
        if not path:
            return
        try:
            image = render_board_image(spec, dpi=300, margin_mm=12.0)
            if cv2.imwrite(path, image):
                self.message.emit(f"标定板已导出：{Path(path).name}", "good")
            else:
                raise RuntimeError("无法写入文件")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "导出失败", str(exc))

    # --------------------------------------------------------------- apply
    def collect_config(self) -> tuple[BoardSpec, np.ndarray, np.ndarray]:
        spec = self._build_board_spec()
        spec.validate()
        fx, fy = self.fx.value(), self.fy.value()
        cx, cy = self.cx.value(), self.cy.value()
        if fx <= 0 or fy <= 0:
            raise ValueError("fx 与 fy 必须大于 0")
        K = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]])
        dist = np.array([box.value() for box in self.dist_boxes], dtype=float)
        return spec, K, dist

    def _on_apply(self) -> None:
        try:
            spec, K, dist = self.collect_config()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "配置不完整", str(exc))
            return
        self.configRequested.emit({"board": spec, "K": K, "dist": dist})

    def set_sample_hint(self, text: str, tone: str = "neutral") -> None:
        self.set_detection_status(text, tone)
