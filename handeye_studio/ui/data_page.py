"""Step 1: dataset, camera intrinsics and calibration-board configuration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtWidgets import (
    QFileDialog,
    QComboBox,
    QSizePolicy,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..core.boards import (
    BoardSpec,
    render_board_image,
)
from ..core.dataset import MODE_EYE_IN_HAND, MODE_LABELS, Dataset, parse_intrinsics
from ..core.hardware import preferred_resolution
from ..core.intrinsics import (
    camera_identity_matches, default_intrinsics_dir, list_saved_intrinsics,
    load_saved_intrinsics, match_saved, validate_model,
)
from . import theme
from .standard_board import export_pdf
from .widgets import (
    Card,
    DatasetDropZone,
    PageHeader,
    SetupDiagram,
    badge,
    glyph_pixmap,
)

class DataPage(QWidget):
    browseRequested = pyqtSignal()
    pathDropped = pyqtSignal(str)
    demoRequested = pyqtSignal(str)
    configRequested = pyqtSignal(object)
    captureRequested = pyqtSignal()
    intrinsicsCalibrationRequested = pyqtSignal()
    intrinsicsChanged = pyqtSignal()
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
        self._dataset: Dataset | None = None
        self._intr = None
        self._picked = None
        self._scan_hint = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        self.header = PageHeader(
            "STEP 01 / INPUT",
            "标定准备",
            "确认安装方式和标定板尺寸。已有数据集可直接加载，软件会检查相机内参。",
        )
        self.status_badge = badge("等待数据", "neutral")
        self.header.add_action(self.status_badge)
        self.header_capture = QPushButton("现场采集")
        self.header_capture.setIcon(
            QIcon(glyph_pixmap("camera", "#FFFFFF", 16))
        )
        self.header_capture.setCursor(Qt.PointingHandCursor)
        self.header_capture.setToolTip("连接 LiteArm 机械臂和 RealSense / UVC 相机进行现场采集")
        self.header_capture.clicked.connect(self.captureRequested.emit)
        self.header_capture.setProperty("variant", "primary")
        self.apply_button = QPushButton("下一步 · 检测复查")
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setIcon(QIcon(glyph_pixmap("check", "#FFFFFF", 15)))
        self.apply_button.setCursor(Qt.PointingHandCursor)
        self.apply_button.clicked.connect(self._on_apply)
        self.header.add_action(self.apply_button)
        self.apply_button.hide()
        outer.addWidget(self.header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 10, 10)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        grid.addWidget(self._build_mode_card(), 0, 0)
        grid.addWidget(self._build_board_card(), 0, 1)

        grid.addWidget(self._build_intrinsics_card(), 1, 0)
        grid.addWidget(self._build_dataset_card(), 1, 1)
        grid.setRowStretch(2, 1)

        self.set_mode(self.mode)

    # ------------------------------------------------------------------ UI
    def _show_import_hint(self):
        self.dataset_hint.setText("新建数据请点击「现场采集」。已有图像和对应的末端位姿，可直接载入文件夹。")

    def _build_dataset_card(self) -> Card:
        card = Card("④ 准备标定数据", icon="folder")
        self.dataset_hint = QLabel()
        self.dataset_hint.setWordWrap(True)
        self.dataset_hint.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 13px;")
        card.body.addWidget(self.dataset_hint)
        self._show_import_hint()
        card.header_actions.addWidget(self.header_capture)
        self.dropzone = DatasetDropZone()
        self.dropzone.browseRequested.connect(self.browseRequested.emit)
        self.dropzone.pathDropped.connect(self.pathDropped.emit)
        card.body.addWidget(self.dropzone, 1)

        demo_row = QHBoxLayout()
        demo_row.setSpacing(7)
        hint = QLabel("内置示例")
        hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 11px;")
        demo_row.addWidget(hint)
        demo_row.addStretch(1)
        self.demo_eih = QPushButton("眼在手上示例")
        self.demo_eih.setProperty("variant", "small")
        self.demo_eih.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: "
            f"{theme.MUTED}; padding: 3px 5px; font-size: 11px; }}"
            "QPushButton:hover { color: #2563EB; }"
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
            f"{theme.MUTED}; padding: 3px 5px; font-size: 11px; }}"
            "QPushButton:hover { color: #2563EB; }"
        )
        self.demo_eth.setCursor(Qt.PointingHandCursor)
        self.demo_eth.clicked.connect(lambda: self.demoRequested.emit("eye_to_hand"))
        demo_row.addWidget(self.demo_eth)
        card.body.addLayout(demo_row)

        self.warning_label = QLabel("")
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet(
            f"color: {theme.AMBER}; background: {theme.AMBER_WASH}; "
            "border: 1px solid #F2C86B; border-radius: 7px; padding: 7px 9px; "
            "font-size: 11px;"
        )
        self.warning_label.hide()
        card.body.addWidget(self.warning_label)
        return card

    def _build_mode_card(self) -> Card:
        card = Card("① 选择标定方式", icon="sliders")
        card.setObjectName("ModeCard")
        card.setStyleSheet("QFrame#ModeCard { border: 2px solid #82AAFA; border-radius: 12px; background: #F8FBFF; }"
                           "QFrame#ModeCard QLabel[section=true] { color: #174DBB; }")
        self.mode_actions = card.header_actions
        self.diagram = SetupDiagram()
        card.body.addWidget(self.diagram)
        self.mode_description = QLabel("")
        self.mode_description.setWordWrap(True)
        self.mode_description.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 14px;"
        )
        card.body.addWidget(self.mode_description)
        self.mode_checks = QHBoxLayout()
        self.mode_checks.setSpacing(6)
        card.body.addLayout(self.mode_checks)
        card.body.addStretch(1)
        return card

    def _build_intrinsics_card(self) -> Card:
        card = Card("③ 获取相机内参", icon="camera")
        self.intr_status = badge("待获取", "neutral")
        card.header_actions.addWidget(self.intr_status)
        self.intr_summary = QLabel()
        self.intr_summary.setTextFormat(Qt.PlainText)
        self.intr_summary.setWordWrap(True)
        self.intr_summary.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 14px;")
        card.body.addWidget(self.intr_summary)
        self.details_toggle = QPushButton("▸ 查看内参详情")
        self.details_toggle.setCheckable(True)
        self.details_toggle.setProperty("variant", "ghost")
        self.details_toggle.setCursor(Qt.PointingHandCursor)
        card.body.addWidget(self.details_toggle, 0, Qt.AlignLeft)
        self.intr_details = QLabel()
        self.intr_details.setWordWrap(True)
        self.intr_details.setTextFormat(Qt.PlainText)
        self.intr_details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.intr_details.setStyleSheet(f"background: {theme.BG}; padding: 10px; border-radius: 8px;")
        self.intr_details.hide()
        self.details_toggle.toggled.connect(self.intr_details.setVisible)
        self.details_toggle.toggled.connect(lambda on: self.details_toggle.setText(
            "▾ 收起内参详情" if on else "▸ 查看内参详情"))
        card.body.addWidget(self.intr_details)
        actions = QHBoxLayout()
        self.calibrate_btn = QPushButton()
        self.import_btn = QPushButton()
        self.calibrate_btn.setProperty("variant", "primary")
        self.calibrate_btn.clicked.connect(self.intrinsicsCalibrationRequested.emit)
        self.import_btn.clicked.connect(self._load_intrinsics)
        for button in (self.calibrate_btn, self.import_btn):
            button.setCursor(Qt.PointingHandCursor)
            actions.addWidget(button, 1)
        self.camera_row = QWidget()
        selectors = QHBoxLayout(self.camera_row)
        selectors.setContentsMargins(0, 0, 0, 0)
        self.camera_choice = QComboBox()
        self.camera_choice.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.camera_choice.setAccessibleName("相机设备")
        self.camera_choice.addItem("正在查找相机…")
        self.camera_choice.currentIndexChanged.connect(self._choose_camera)
        selectors.addWidget(self.camera_choice, 1)
        self.size_choice = QComboBox()
        self.size_choice.setAccessibleName("彩色图像分辨率")
        self.size_choice.setMinimumWidth(132)
        self.size_choice.currentIndexChanged.connect(self._choose_size)
        selectors.addWidget(self.size_choice)
        self.refresh_camera = QPushButton("刷新")
        self.refresh_camera.setCursor(Qt.PointingHandCursor)
        selectors.addWidget(self.refresh_camera)
        card.body.insertWidget(0, self.camera_row)
        card.body.insertLayout(1, actions)
        self.intr_note = QLabel("内参用于计算标定板的位置和姿态。加载文件只在本软件内生效，不会写入相机。")
        self.intr_note.setWordWrap(True)
        self.intr_note.setStyleSheet(f"color: {theme.MUTED}; background: {theme.BG}; padding: 12px; border-radius: 8px;")
        card.body.addStretch(1)
        self.details_toggle.toggled.connect(self.intr_note.setHidden)
        card.body.addWidget(self.intr_note)
        self._show_intrinsics()
        return card

    def camera_selection(self):
        camera = self.camera_choice.currentData()
        profile = self.size_choice.currentData()
        if self._dataset or not camera or not profile:
            return None
        return dict(backend=camera["backend"], path=camera["path"],
                    size=(profile["width"], profile["height"]))

    def update_cameras(self, cameras, errors):
        if self._dataset:
            return
        before = self.camera_selection()
        combo = self.camera_choice
        combo.blockSignals(True)
        selected = 0
        old = {(combo.itemData(i)["backend"], combo.itemData(i)["path"])
               for i in range(combo.count()) if combo.itemData(i)}
        combo.clear()
        keys = [(c["backend"], c["path"]) for c in cameras]
        new = [k for k in keys if k not in old]
        preferred = self._picked
        if preferred not in keys:
            preferred = new[0] if new else ((before["backend"], before["path"]) if before else None)
        for i, camera in enumerate(cameras):
            key = (camera["backend"], camera["path"])
            combo.addItem(f'{camera["name"]} · {camera["path"]}', camera)
            if key == preferred:
                selected = i
        if not cameras:
            combo.addItem("未发现可用相机")
        combo.setCurrentIndex(selected)
        combo.blockSignals(False)
        combo.setEnabled(bool(cameras))
        self._scan_hint = "扫描异常，请检查驱动并刷新。" if errors else "请连接相机，或直接加载已有标定数据。"
        self.refresh_camera.setToolTip("\n".join(errors) or "重新查找设备和本地内参")
        self._update_sizes(before)
        if before and not self.camera_selection():
            self._picked = (before["backend"], before["path"])

    def _choose_camera(self, _index):
        camera = self.camera_choice.currentData()
        if camera:
            self._picked = (camera["backend"], camera["path"])
            self._update_sizes(None, explicit=True)

    def _update_sizes(self, before, explicit=False):
        camera = self.camera_choice.currentData()
        combo = self.size_choice
        combo.blockSignals(True)
        combo.clear()
        if camera:
            sizes = [(p["width"], p["height"]) for p in camera["sizes"]]
            saved = [size for size, p in zip(sizes, camera["sizes"]) if p["source"] == "saved"]
            chosen = preferred_resolution(saved or sizes)
            if (before and before["path"] == camera["path"] and before["backend"] == camera["backend"]
                    and before["size"] in sizes):
                chosen = before["size"]
            if not explicit and self._intr and self._intr["source"] in ("json", "calibrated"):
                size = (self._intr["width"], self._intr["height"])
                if size in sizes and camera_identity_matches(self._intr["meta"], camera["backend"], camera["path"]):
                    chosen = size
            for (w, h), profile in zip(sizes, camera["sizes"]):
                combo.addItem(f"{w} × {h}", profile)
            combo.setCurrentIndex(sizes.index(chosen))
        combo.blockSignals(False)
        combo.setEnabled(bool(camera))
        self._match_camera(explicit, before)

    def _choose_size(self, _index):
        self._match_camera(True)

    def _match_camera(self, explicit, before=None):
        if self._dataset:
            return
        if not explicit and self._intr and self._intr["source"] in ("json", "calibrated"):
            selection = self.camera_selection()
            meta = self._intr.get("meta") or {}
            if selection and camera_identity_matches(meta, selection["backend"], selection["path"]):
                if selection["size"] == (self._intr["width"], self._intr["height"]):
                    return
            elif not meta.get("path") and selection == before:
                return
        camera = self.camera_choice.currentData()
        profile = self.size_choice.currentData()
        if camera and profile and profile["source"]:
            meta = {k: camera[k] for k in ("backend", "name", "path")}
            meta["file"] = profile.get("file")
            meta["adaptation"] = profile.get("adaptation")
            self.set_intrinsics(profile["K"], profile["dist"], profile["width"],
                                profile["height"], source=profile["source"],
                                meta=meta, rms=profile.get("rms"))
        else:
            self._intr = None
            self._show_intrinsics()
            self.intrinsicsChanged.emit()

    def _show_intrinsics(self):
        d = self._intr
        self.camera_row.setVisible(self._dataset is None)
        self.details_toggle.setChecked(False)
        self.details_toggle.setVisible(bool(d))
        self.intr_note.setVisible(not self.details_toggle.isChecked())
        mismatch = not d and self._dataset and any("分辨率" in w for w in self._dataset.warnings)
        status = "分辨率不匹配" if mismatch else "待获取"
        if self.camera_selection() and not d:
            status = "待标定"
        if d:
            status = "已标定" if d["source"] == "calibrated" else "已加载"
            if d["source"] == "factory":
                status = "出厂内参"
            elif d["source"] == "saved":
                status = "本地匹配"
        self.intr_status.setText(status)
        self.intr_status.set_tone("good" if d else "warn" if mismatch else "neutral")
        self.calibrate_btn.setText("重新标定" if d else "标定相机内参")
        self.import_btn.setText("更换内参文件" if d else "加载内参文件")
        if not d:
            if self._dataset:
                self.intr_summary.setText(
                    f"当前数据集需要 {self._dataset.width} × {self._dataset.height} px 的相机内参。\n"
                    "请加载同一台相机的内参文件，或使用相同分辨率重新标定。"
                )
            elif self.camera_selection():
                profile = self.size_choice.currentData() or {}
                self.intr_summary.setText(profile.get("warning") or
                                          "当前相机和分辨率没有可用内参，请先标定或加载匹配的内参文件。")
            elif self._scan_hint:
                self.intr_summary.setText(self._scan_hint)
            else:
                self.intr_summary.setText(
                    "RealSense / Orbbec　连接后可读取相机内参。\n"
                    "普通 USB 相机　使用本地标定记录，或先标定、加载文件。\n"
                    "已有数据集　自动读取随数据保存的内参。"
                )
            self.intr_details.clear()
            return
        source = {"factory": "相机出厂内参", "json": "导入文件", "dataset": "数据集", "calibrated": "现场标定", "saved": "本地自动匹配"}[d["source"]]
        meta = d["meta"] or {}
        name = meta.get("name") or meta.get("path") or meta.get("serial") or "未提供设备名称"
        rows = [f"相机　{name}", f"分辨率　{d['width']} × {d['height']} px", f"来源　{source}"]
        if d["rms"] is not None:
            rows.append(f"重投影误差 RMS　{d['rms']:.3f} px")
        if not any(meta.get(key) for key in ("path", "serial", "device")) and d["source"] == "json":
            rows.append("文件未注明设备，请确认来自同一相机。")
        self.intr_summary.setText("\n".join(rows))
        K = d["K"]
        keys = "k1 k2 p1 p2 k3 k4 k5 k6 s1 s2 s3 s4 τx τy".split()
        coeffs = "    ".join(f"{k} = {v:.8g}" for k, v in zip(keys, d["dist"]))
        conversion = meta.get("adaptation") or {}
        lines = []
        if conversion:
            model = conversion.get("original") or "未提供"
            lines.append(f"原始模型　{model}　·　OpenCV {len(d['dist'])} 参数")
            lines.append("适配状态　" + conversion["status"])
            if conversion.get("max_px") is not None:
                lines.append(f"最大转换偏差　{conversion['max_px']:.4f} px")
            if conversion.get("roundtrip_px") is not None:
                lines.append(f"最大往返偏差　{conversion['roundtrip_px']:.4g} px")
        self.intr_details.setText(
            "".join(line + "\n" for line in lines) +
            f"fx = {K[0,0]:.8g}    fy = {K[1,1]:.8g} px\n"
            f"cx = {K[0,2]:.8g}    cy = {K[1,2]:.8g} px\n{coeffs}"
            + (f"\n{meta['file']}" if meta.get("file") else ""))

    def _build_board_card(self) -> Card:
        from PyQt5.QtGui import QImage

        card = Card("② 制作标定板", icon="grid")
        download = QPushButton("下载 A4 标定板 PDF")
        download.setProperty("variant", "primary")
        download.setIcon(QIcon(glyph_pixmap("download", "#FFFFFF", 16)))
        download.setCursor(Qt.PointingHandCursor)
        download.clicked.connect(self._export_board)
        card.header_actions.addWidget(download)
        row = QHBoxLayout()
        image = render_board_image(BoardSpec(), dpi=220, margin_mm=8, max_size_px=520)
        h, w = image.shape[:2]
        preview = QLabel()
        pix = QImage(image.data, w, h, image.strides[0], QImage.Format_RGB888)
        preview.setPixmap(QPixmap.fromImage(pix).scaledToWidth(188, Qt.SmoothTransformation))
        row.addWidget(preview)
        details = QLabel("<b>ChArUco　7 × 5 格</b><br><br>图案尺寸　210 × 150 mm"
                         "<br>方格边长　30 mm<br>标记边长　22 mm")
        row.addWidget(details, 1)
        card.body.addLayout(row)
        note = QLabel("<b>A4 横向 · 实际大小 100%</b><br>请勿缩放打印。打印后核对图案尺寸为 "
                      "210 × 150 mm，再贴至平整硬板上。")
        note.setWordWrap(True)
        note.setStyleSheet(f"background: {theme.ACCENT_WASH}; color: {theme.TEXT_SOFT}; padding: 12px; border-radius: 8px;")
        card.body.addWidget(note)
        card.body.addStretch(1)
        return card

    def _export_board(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "保存 A4 标定板", str(Path.home() / "ChArUco_A4_7x5.pdf"), "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
            if Path(path).exists() and QMessageBox.question(
                    self, "覆盖文件", f"{path} 已存在，是否覆盖？") != QMessageBox.Yes:
                return
        try:
            export_pdf(path)
            self.message.emit("已保存 PDF，请按实际大小 100% 打印", "good")
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.diagram.set_mode(mode)
        if mode == MODE_EYE_IN_HAND:
            self.mode_description.setText(
                "<b>眼在手上</b>：相机固定在机械臂末端，标定板固定在工作台。"
                "移动机械臂，让相机从不同位置和角度观察同一块标定板。"
            )
            items = ["相机随末端运动", "标定板固定", "输出 T_flange_cam"]
        else:
            self.mode_description.setText(
                "<b>眼在手外</b>：相机固定在环境中，标定板固定在机械臂末端。"
                "移动机械臂，让固定相机从不同位置和角度观察标定板。"
            )
            items = ["相机固定", "标定板随末端运动", "输出 T_base_cam"]
        while self.mode_checks.count():
            item = self.mode_checks.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        for text in items:
            self.mode_checks.addWidget(badge(text, "neutral"))
        self.mode_checks.addStretch(1)

    def set_dataset(self, dataset: Dataset) -> None:
        previous = self._intr if self._dataset is None else None
        self._dataset = dataset
        self.apply_button.hide()
        mode_text = MODE_LABELS.get(dataset.mode or self.mode, self.mode)
        layout = f"{dataset.board.layout_name}" if dataset.board else "自动识别"
        self.dropzone.set_dataset(
            dataset.name,
            f"{len(dataset.samples)} 组图像与末端位姿 · {mode_text} · {layout}",
        )
        self.dropzone.meta.setText(
            f"{dataset.manifest_path.name if dataset.manifest_path else 'manifest'} · "
            f"{dataset.width}×{dataset.height}  ·  点击或拖入可更换数据集"
        )
        self._intr = None
        warnings = list(dataset.warnings)
        meta = dataset.camera_meta
        identity = meta.get("path") or meta.get("serial") or meta.get("device")
        try:
            if dataset.has_intrinsics:
                self.set_intrinsics(dataset.K, dataset.dist, dataset.width, dataset.height, meta=meta)
            else:
                record = match_saved(list_saved_intrinsics(default_intrinsics_dir(self.project_root)),
                                     meta.get("backend"), identity, (dataset.width, dataset.height))
                if record:
                    self.set_intrinsics(record.K, record.dist, record.width, record.height,
                                        source="saved", meta=record.camera_meta(), rms=record.rms_px)
                elif previous and previous["source"] in ("json", "calibrated"):
                    self.set_intrinsics(previous["K"], previous["dist"], previous["width"],
                                        previous["height"], source=previous["source"],
                                        meta=previous["meta"], rms=previous["rms"])
        except ValueError as exc:
            warnings.append(str(exc))
        self._show_intrinsics()
        if not self._intr:
            self.apply_button.hide()
            self.dataset_hint.setText("数据已载入，请在左侧「相机内参」中标定或导入文件。")
        if warnings:
            self.warning_label.setText(" · ".join(warnings[:3]))
            self.warning_label.show()
        else:
            self.warning_label.hide()

    def clear_dataset(self) -> None:
        had_dataset = self._dataset is not None
        self._dataset = None
        self._scan_hint = ""
        if had_dataset:
            self._intr = None
        self._show_intrinsics()
        self.apply_button.hide()
        self.dropzone.clear()
        self._show_import_hint()
        self.warning_label.hide()
        self.set_detection_status("等待数据", "neutral")

    def set_detection_status(self, text: str, tone: str = "neutral") -> None:
        self.status_badge.setText(text)
        self.status_badge.set_tone(tone)

    def set_busy(self, busy: bool) -> None:
        self.header_capture.setDisabled(busy)
        self.apply_button.setDisabled(busy)
        self.dropzone.setDisabled(busy)
        self.calibrate_btn.setDisabled(busy)
        self.import_btn.setDisabled(busy)

    def set_review_ready(self):
        self.apply_button.show()
        self.dataset_hint.setText("已完成自动检测，点击「下一步 · 检测复查」查看每组图像。")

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
        K = np.array(K, dtype=float, copy=True)
        dist = np.array(dist, dtype=float, copy=True).reshape(-1)
        validate_model(K, dist, width, height)
        if self.camera_selection() and source in ("json", "calibrated"):
            selected = self.camera_selection()
            if source == "calibrated" and meta:
                self._picked = (meta.get("backend"), meta.get("path"))
            if source == "json" and selected["size"] != (width, height):
                raise ValueError(f"内参为 {width}×{height}，请先选择相同的相机分辨率。")
            if source == "json" and meta and (meta.get("path") or meta.get("serial")):
                if not camera_identity_matches(meta, selected["backend"], selected["path"]):
                    raise ValueError("文件属于其他相机，请先切换相机或选择对应文件。")
        if self._dataset is not None:
            ds = self._dataset
            if (width, height) != (ds.width, ds.height):
                raise ValueError(f"内参为 {width}×{height}，数据集图像为 {ds.width}×{ds.height}，请使用相同分辨率。")
            cam = ds.camera_meta
            identifier = cam.get("path") or cam.get("serial") or cam.get("device")
            if identifier and meta and (meta.get("path") or meta.get("serial") or meta.get("device")):
                if not camera_identity_matches(meta, cam.get("backend"), identifier):
                    raise ValueError("内参记录的相机与数据集不一致，请核对设备。")
        if source == "json" and self.camera_selection():
            self._picked = (selected["backend"], selected["path"])
        self._intr = dict(K=K, dist=dist, width=width, height=height,
                          source=source, meta=meta, rms=rms, ready=True)
        self._show_intrinsics()
        self.intrinsicsChanged.emit()

    def intrinsics_payload(self):
        return self._intr or dict(K=None, dist=None, width=0, height=0, source="",
                                  ready=False, meta=None, rms=None)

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

    def _load_intrinsics(self) -> None:
        """Load camera intrinsics from a JSON file chosen on every use."""
        folder = default_intrinsics_dir(self.project_root)
        start_dir = folder if folder.is_dir() else Path.home()
        path, _ = QFileDialog.getOpenFileName(
            self,
            "加载相机内参文件",
            str(start_dir),
            "Calibration (*.json *.yaml *.yml);;All files (*)",
        )
        if not path:
            return
        try:
            # Files written by this app (or carrying a camera identity) go
            # through the saved-intrinsics reader so RMS and device metadata
            # survive; anything else falls back to a plain matrix/dist parse.
            try:
                record = load_saved_intrinsics(path)
            except (OSError, ValueError, TypeError):
                record = None
            if record is not None:
                K, dist, width, height = (
                    record.K,
                    record.dist,
                    record.width,
                    record.height,
                )
                meta = record.camera_meta()
                rms = record.rms_px
            else:
                doc = self._load_structured_file(path)
                if isinstance(doc, dict) and any(key in doc for key in ("transforms", "methods", "poses")):
                    raise ValueError("请导入相机内参文件，不要使用手眼标定结果。")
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
                rms = None
            self.set_intrinsics(
                K, dist, width, height, source="json", meta={**(meta or {}), "file": path}, rms=rms
            )
            if self._dataset is not None:
                self._on_apply()
            self.message.emit(f"已加载内参：{Path(path).name}", "good")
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
    def collect_config(self):
        if not self._intr:
            raise ValueError("请先标定相机内参或导入内参 JSON。")
        spec = self._dataset.board if self._dataset else BoardSpec()
        return spec, self._intr["K"], self._intr["dist"]

    def _on_apply(self) -> None:
        try:
            spec, K, dist = self.collect_config()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "配置不完整", str(exc))
            return
        self.configRequested.emit({"board": spec, "K": K, "dist": dist})

    def set_sample_hint(self, text: str, tone: str = "neutral") -> None:
        self.set_detection_status(text, tone)
