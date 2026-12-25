"""Step 2: inspect per-image detection quality and choose usable poses."""

from __future__ import annotations

from pathlib import Path

import cv2
from PyQt5.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QProgressBar,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.boards import draw_overlay
from ..core.calibration import pose_diversity
from ..state import AppState
from . import theme
from .widgets import (
    Card,
    ImageCanvas,
    PageHeader,
    badge,
    glyph_pixmap,
)

STATUS_STYLES = {
    "通过": (theme.GREEN, theme.GREEN_WASH, "#C6E9D3"),
    "误差超限": (theme.AMBER, theme.AMBER_WASH, "#F2C86B"),
    "角点不足": (theme.AMBER, theme.AMBER_WASH, "#F2C86B"),
    "已排除": (theme.MUTED, "#F1F4F9", "#CBD5E1"),
    "未检测": (theme.RED, theme.RED_WASH, "#F3C9CA"),
}


class StatusPillDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option, index) -> None:
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor("#EAF2FF"))
        else:
            painter.fillRect(option.rect, QColor("#FFFFFF"))
        text = str(index.data(Qt.DisplayRole) or "")
        fg, bg, border = STATUS_STYLES.get(text, STATUS_STYLES["未检测"])
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(8, 7, -8, -7)
        painter.setBrush(QColor(bg))
        painter.setPen(QPen(QColor(border), 1))
        painter.drawRoundedRect(rect, 7, 7)
        font = QFont(theme.FONT_UI)
        font.setPixelSize(9)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(fg))
        painter.drawText(rect, Qt.AlignCenter, text)
        painter.restore()


class DetectionPage(QWidget):
    redetectRequested = pyqtSignal()
    solveRequested = pyqtSignal()
    thresholdsChanged = pyqtSignal(int, float)
    exclusionChanged = pyqtSignal(object)
    message = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state: AppState | None = None
        self._current_index = -1
        self._updating = False
        self._raw_image = None
        self._last_threshold_emit = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        self.header = PageHeader(
            "STEP 03 / DETECT",
            "图像检测",
            "检查每张图像的板卡位姿。低误差、角点充足的视角会参与求解；可手动排除异常视角，或调整筛选阈值。",
        )
        self.header_badge = badge("等待数据", "neutral")
        self.header.add_action(self.header_badge)
        self.redetect_button = QPushButton("重新检测")
        self.redetect_button.setIcon(QIcon(glyph_pixmap("refresh", theme.TEXT_SOFT, 16)))
        self.redetect_button.setProperty("variant", "ghost")
        self.redetect_button.setCursor(Qt.PointingHandCursor)
        self.redetect_button.clicked.connect(self.redetectRequested.emit)
        self.header.add_action(self.redetect_button)
        self.solve_button = QPushButton("开始求解")
        self.solve_button.setIcon(QIcon(glyph_pixmap("play", "#FFFFFF", 16)))
        self.solve_button.setProperty("variant", "primary")
        self.solve_button.setCursor(Qt.PointingHandCursor)
        self.solve_button.clicked.connect(self.solveRequested.emit)
        self.header.add_action(self.solve_button)
        outer.addWidget(self.header)

        outer.addWidget(self._build_summary())
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.hide()
        outer.addWidget(self.progress)

        content = QHBoxLayout()
        content.setSpacing(14)
        outer.addLayout(content, 1)
        content.addWidget(self._build_list_card(), 38)
        content.addWidget(self._build_preview_card(), 62)

        self.set_state(None)

    # ------------------------------------------------------------------ UI
    def _build_summary(self) -> QFrame:
        panel = QFrame()
        panel.setProperty("panel", True)
        panel.setMinimumHeight(56)
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(14, 9, 14, 9)
        layout.setSpacing(8)
        title = QLabel("检测概览")
        title.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 600;")
        layout.addWidget(title)
        self.chip_valid = badge("通过 0", "good")
        self.chip_warn = badge("待处理 0", "warn")
        self.chip_excluded = badge("已排除 0", "neutral")
        self.chip_missing = badge("未检测 0", "bad")
        for chip in (
            self.chip_valid,
            self.chip_warn,
            self.chip_excluded,
            self.chip_missing,
        ):
            layout.addWidget(chip)
        layout.addSpacing(8)
        layout.addStretch(1)

        self.diversity_label = QLabel("姿态激励 —")
        self.diversity_label.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px;"
        )
        layout.addWidget(self.diversity_label)
        layout.addWidget(self._vline())
        layout.addWidget(self._threshold_label("最小角点"))
        self.min_corners = QSpinBox()
        self.min_corners.setRange(4, 24)
        self.min_corners.setValue(8)
        self.min_corners.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.min_corners.setFixedWidth(57)
        self.min_corners.setAlignment(Qt.AlignRight)
        self.min_corners.valueChanged.connect(self._on_threshold_change)
        layout.addWidget(self.min_corners)

        layout.addWidget(self._threshold_label("重投影上限"))
        self.max_reproj = QDoubleSpinBox()
        self.max_reproj.setRange(0.1, 30.0)
        self.max_reproj.setDecimals(2)
        self.max_reproj.setSingleStep(0.1)
        self.max_reproj.setValue(2.0)
        self.max_reproj.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.max_reproj.setFixedWidth(62)
        self.max_reproj.setAlignment(Qt.AlignRight)
        self.max_reproj.setSuffix(" px")
        self.max_reproj.valueChanged.connect(self._on_threshold_change)
        layout.addWidget(self.max_reproj)
        return panel

    def _threshold_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        return label

    def _vline(self) -> QFrame:
        line = QFrame()
        line.setFixedWidth(1)
        line.setMinimumHeight(20)
        line.setStyleSheet(f"background: {theme.LINE_HI};")
        return line

    def _build_list_card(self) -> Card:
        card = Card("视角列表")
        card.setMinimumWidth(360)
        self.count_label = badge("0 个视角", "neutral")
        card.header_actions.addWidget(self.count_label)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(7)
        self.filter_combo = QComboBox()
        self.filter_combo.addItem("全部视角", "all")
        self.filter_combo.addItem("仅通过", "valid")
        self.filter_combo.addItem("待处理", "warn")
        self.filter_combo.addItem("已排除", "excluded")
        self.filter_combo.currentIndexChanged.connect(self._apply_filter)
        toolbar.addWidget(self.filter_combo, 1)
        self.enable_all = QPushButton("全部启用")
        self.enable_all.setProperty("variant", "small")
        self.enable_all.setProperty("ghost", True)
        self.enable_all.setCursor(Qt.PointingHandCursor)
        self.enable_all.clicked.connect(self._enable_all)
        toolbar.addWidget(self.enable_all)
        card.body.addLayout(toolbar)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["", "#", "图像", "误差", "状态"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setItemDelegateForColumn(4, StatusPillDelegate(self.table))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        header.setSectionResizeMode(4, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 35)
        self.table.setColumnWidth(1, 31)
        self.table.setColumnWidth(3, 58)
        self.table.setColumnWidth(4, 78)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        card.body.addWidget(self.table, 1)
        return card

    def _build_preview_card(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(8)
        self.preview_name = QLabel("选择一个视角")
        self.preview_name.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 12px; font-weight: 600;"
        )
        top.addWidget(self.preview_name)
        self.preview_badge = badge("—", "neutral")
        top.addWidget(self.preview_badge)
        top.addStretch(1)
        self.overlay_check = QCheckBox("显示检测叠加")
        self.overlay_check.setChecked(True)
        self.overlay_check.stateChanged.connect(self._refresh_image)
        top.addWidget(self.overlay_check)
        card.body.addLayout(top)

        self.canvas = ImageCanvas()
        self.canvas.set_placeholder("载入数据集后，点击左侧视角查看检测结果")
        card.body.addWidget(self.canvas, 1)

        info_panel = QFrame()
        info_panel.setProperty("panel", True)
        info_layout = QHBoxLayout(info_panel)
        info_layout.setContentsMargins(13, 9, 13, 9)
        info_layout.setSpacing(10)
        self.info_corners = self._info_cell(info_layout, "角点", "—")
        info_layout.addWidget(self._vline())
        self.info_reproj = self._info_cell(info_layout, "重投影", "—")
        info_layout.addWidget(self._vline())
        self.info_pose = self._info_cell(info_layout, "T_base_flange", "—", stretch=True)
        info_layout.addStretch(1)
        self.prev_button = QPushButton("上一张")
        self.prev_button.setProperty("variant", "ghost")
        self.prev_button.setProperty("small", True)
        self.prev_button.clicked.connect(lambda: self._step(-1))
        info_layout.addWidget(self.prev_button)
        self.next_button = QPushButton("下一张")
        self.next_button.setProperty("variant", "ghost")
        self.next_button.setProperty("small", True)
        self.next_button.clicked.connect(lambda: self._step(1))
        info_layout.addWidget(self.next_button)
        card.body.addWidget(info_panel)
        return card

    def _info_cell(self, layout: QHBoxLayout, title: str, value: str, *, stretch=False):
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(1)
        label = QLabel(title)
        label.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        box.addWidget(label)
        value_label = QLabel(value)
        value_label.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px; font-family: 'DejaVu Sans Mono';"
        )
        box.addWidget(value_label)
        layout.addWidget(holder, 1 if stretch else 0)
        return value_label

    # --------------------------------------------------------------- state
    def set_state(self, state: AppState | None) -> None:
        self.state = state
        self._updating = True
        try:
            if state is not None:
                self.min_corners.setMaximum(state.board.corner_count if state.board else 24)
                if self.min_corners.value() != state.min_corners:
                    self.min_corners.blockSignals(True)
                    self.min_corners.setValue(state.min_corners)
                    self.min_corners.blockSignals(False)
                if abs(self.max_reproj.value() - state.max_reproj_px) > 1e-9:
                    self.max_reproj.blockSignals(True)
                    self.max_reproj.setValue(state.max_reproj_px)
                    self.max_reproj.blockSignals(False)
            self._populate_table(state)
            self._refresh_summary(state)
            self._update_actions(state)
        finally:
            self._updating = False
        if state is not None and state.dataset is not None:
            if self._current_index < 0 or self._current_index >= len(state.dataset.samples):
                self._current_index = 0
            self._select_row(self._current_index)
        else:
            self._current_index = -1
            self._show_empty_preview()

    def _populate_table(self, state: AppState | None) -> None:
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        if state is None or state.dataset is None:
            self.table.blockSignals(False)
            return
        self.table.setRowCount(len(state.dataset.samples))
        for i, sample in enumerate(state.dataset.samples):
            obs = state.observations[i] if i < len(state.observations) else None
            check_holder = QWidget()
            check_layout = QHBoxLayout(check_holder)
            check_layout.setContentsMargins(0, 0, 0, 0)
            check_layout.setAlignment(Qt.AlignCenter)
            check = QCheckBox()
            check.setChecked(
                obs is not None
                and state.status(i) not in ("误差超限", "角点不足", "未检测")
                and i not in state.manual_excluded
            )
            check.setEnabled(
                obs is not None
                and obs.n_corners >= state.min_corners
                and obs.reproj_px <= state.max_reproj_px
            )
            check.setProperty("sample_index", i)
            check.toggled.connect(self._on_check_toggled)
            check_layout.addWidget(check)
            self.table.setCellWidget(i, 0, check_holder)

            index_item = QTableWidgetItem(str(sample.source_index))
            index_item.setForeground(QColor(theme.MUTED))
            index_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 1, index_item)

            name_item = QTableWidgetItem(sample.image_name)
            name_item.setForeground(QColor(theme.TEXT_SOFT))
            name_item.setToolTip(str(sample.image_path))
            self.table.setItem(i, 2, name_item)

            px_item = QTableWidgetItem(
                "—" if obs is None else f"{obs.reproj_px:.2f}"
            )
            px_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            px_item.setForeground(
                QColor(theme.TEXT_SOFT if obs is not None else theme.MUTED_DIM)
            )
            px_item.setFont(theme.mono_font(10))
            self.table.setItem(i, 3, px_item)

            status = state.status(i)
            status_item = QTableWidgetItem(status)
            status_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(i, 4, status_item)
        self.table.blockSignals(False)
        self._apply_filter()
        self.count_label.setText(f"{len(state.dataset.samples)} 个视角")
        self.count_label.set_tone("neutral")

    def _refresh_summary(self, state: AppState | None) -> None:
        if state is None or state.dataset is None:
            self.chip_valid.setText("通过 0")
            self.chip_warn.setText("待处理 0")
            self.chip_excluded.setText("已排除 0")
            self.chip_missing.setText("未检测 0")
            for chip in (
                self.chip_valid,
                self.chip_warn,
                self.chip_excluded,
                self.chip_missing,
            ):
                chip.set_tone("neutral")
            self.diversity_label.setText("姿态激励 —")
            self.diversity_label.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 11px;"
            )
            return
        counts = state.counts()
        valid_count = counts.get("通过", 0)
        warn_count = counts.get("误差超限", 0) + counts.get("角点不足", 0)
        excluded_count = counts.get("已排除", 0)
        missing_count = counts.get("未检测", 0)
        self.chip_valid.setText(f"通过 {valid_count}")
        self.chip_warn.setText(f"待处理 {warn_count}")
        self.chip_excluded.setText(f"已排除 {excluded_count}")
        self.chip_missing.setText(f"未检测 {missing_count}")
        self.chip_valid.set_tone("good" if valid_count else "neutral")
        self.chip_warn.set_tone("warn" if warn_count else "neutral")
        self.chip_excluded.set_tone("neutral")
        self.chip_missing.set_tone("bad" if missing_count else "neutral")
        poses, _obs, _idx = state.included_poses_and_observations()
        if len(poses) >= 2:
            diversity = pose_diversity(poses)
            color = (
                theme.GREEN
                if diversity.level == "充分"
                else theme.AMBER
                if diversity.level == "一般"
                else theme.RED
            )
            self.diversity_label.setText(
                f"姿态激励 {diversity.level} · 最大相对旋转 {diversity.max_deg:.1f}°"
            )
            self.diversity_label.setStyleSheet(
                f"color: {color}; font-size: 11px; font-weight: 600;"
            )
        else:
            self.diversity_label.setText("姿态激励 —")
            self.diversity_label.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 11px;"
            )

    def _update_actions(self, state: AppState | None) -> None:
        has_data = state is not None and state.dataset is not None
        self.redetect_button.setEnabled(bool(has_data))
        can_solve = bool(state is not None and state.can_solve())
        self.solve_button.setEnabled(can_solve)
        n = len(state.included_indices) if state is not None else 0
        self.solve_button.setText(f"开始求解  ·  {n}" if n else "开始求解")
        if has_data and state.detections_done:
            total = len(state.dataset.samples)
            valid = len(state.included_indices)
            tone = "good" if valid >= 6 else "warn"
            self.header_badge.setText(f"检测完成 {valid}/{total}")
            self.header_badge.set_tone(tone)
        elif has_data:
            self.header_badge.setText("等待检测")
            self.header_badge.set_tone("neutral")
        else:
            self.header_badge.setText("等待数据")
            self.header_badge.set_tone("neutral")

    def _apply_filter(self, *_args) -> None:
        mode = self.filter_combo.currentData()
        if self.state is None or self.state.dataset is None:
            return
        for row in range(self.table.rowCount()):
            status = self.state.status(row)
            if mode == "all":
                show = True
            elif mode == "valid":
                show = status == "通过"
            elif mode == "warn":
                show = status in ("误差超限", "角点不足")
            elif mode == "excluded":
                show = status == "已排除"
            else:
                show = True
            self.table.setRowHidden(row, not show)

    def _select_row(self, row: int) -> None:
        if row < 0 or row >= self.table.rowCount():
            return
        if self.table.isRowHidden(row):
            self.filter_combo.blockSignals(True)
            self.filter_combo.setCurrentIndex(0)
            self.filter_combo.blockSignals(False)
            self._apply_filter()
        self.table.selectRow(row)
        self._current_index = row
        self._show_preview(row)

    def _selection_changed(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        self._current_index = row
        self._show_preview(row)

    def _on_check_toggled(self, checked: bool) -> None:
        if self._updating or self.state is None:
            return
        check = self.sender()
        index = int(check.property("sample_index"))
        excluded = set(self.state.manual_excluded)
        if checked:
            excluded.discard(index)
        else:
            excluded.add(index)
        self.exclusionChanged.emit(excluded)

    def _enable_all(self) -> None:
        if self.state is not None:
            self.exclusionChanged.emit(set())

    def _on_threshold_change(self, *_args) -> None:
        if self._updating:
            return
        self._last_threshold_emit = (self.min_corners.value(), self.max_reproj.value())
        QTimer.singleShot(0, self._emit_thresholds)

    def _emit_thresholds(self) -> None:
        if self._last_threshold_emit is None:
            return
        min_corners, max_reproj = self._last_threshold_emit
        self._last_threshold_emit = None
        self.thresholdsChanged.emit(int(min_corners), float(max_reproj))

    def _show_preview(self, index: int) -> None:
        if self.state is None or self.state.dataset is None:
            self._show_empty_preview()
            return
        if index < 0 or index >= len(self.state.dataset.samples):
            return
        sample = self.state.dataset.samples[index]
        obs = self.state.observations[index] if index < len(self.state.observations) else None
        status = self.state.status(index)
        self.preview_name.setText(
            f"{Path(sample.image_name).name}  ·  视角 {sample.source_index}"
        )
        self.preview_badge.setText(status)
        tone = {
            "通过": "good",
            "误差超限": "warn",
            "角点不足": "warn",
            "已排除": "neutral",
            "未检测": "bad",
        }.get(status, "neutral")
        self.preview_badge.set_tone(tone)
        if obs is None:
            self.info_corners.setText("—")
            self.info_reproj.setText("—")
        else:
            self.info_corners.setText(str(obs.n_corners))
            self.info_reproj.setText(f"{obs.reproj_px:.3f} px")
        pos = sample.T_base_flange[:3, 3] * 1000.0
        self.info_pose.setText(
            f"[{pos[0]: .1f}, {pos[1]: .1f}, {pos[2]: .1f}] mm"
        )
        self._raw_image = cv2.imread(str(sample.image_path))
        if self._raw_image is None:
            self.canvas.set_placeholder("图像读取失败")
            return
        self._refresh_image()

    def _refresh_image(self, *_args) -> None:
        if self._raw_image is None or self.state is None:
            return
        image = self._raw_image
        idx = self._current_index
        obs = (
            self.state.observations[idx]
            if 0 <= idx < len(self.state.observations)
            else None
        )
        if self.overlay_check.isChecked() and obs is not None and self.state.K is not None:
            image = draw_overlay(
                image,
                obs,
                self.state.K,
                self.state.dist,
            )
        self.canvas.set_bgr(image)

    def _show_empty_preview(self) -> None:
        self.preview_name.setText("选择一个视角")
        self.preview_badge.setText("—")
        self.preview_badge.set_tone("neutral")
        self.info_corners.setText("—")
        self.info_reproj.setText("—")
        self.info_pose.setText("—")
        self.canvas.set_placeholder("载入数据集后，点击左侧视角查看检测结果")
        self._raw_image = None

    def _step(self, delta: int) -> None:
        if self.state is None or self.state.dataset is None:
            return
        count = self.table.rowCount()
        if count == 0:
            return
        row = self._current_index
        for _ in range(count):
            row = (row + delta) % count
            if not self.table.isRowHidden(row):
                break
        self._select_row(row)

    # --------------------------------------------------------------- busy
    def begin_detection(self, total: int) -> None:
        self.redetect_button.setEnabled(False)
        self.solve_button.setEnabled(False)
        self.header_badge.setText(f"检测中 0/{total}")
        self.header_badge.set_tone("neutral")
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(0)
        self.progress.show()

    def update_detection_progress(self, done: int, total: int) -> None:
        self.header_badge.setText(f"检测中 {done}/{total}")
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)

    def end_detection(self) -> None:
        self.progress.hide()

    def reset_selection(self) -> None:
        self._current_index = -1
        self._raw_image = None

    def set_busy(self, busy: bool) -> None:
        if busy:
            self.redetect_button.setEnabled(False)
            self.solve_button.setEnabled(False)
        elif self.state is not None:
            self._update_actions(self.state)
