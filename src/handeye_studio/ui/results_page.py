"""Step 3: compare methods, inspect residuals and export the calibration."""

from __future__ import annotations

import numpy as np
from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon
from PyQt5.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import HandEyeSolution, pose_diversity, primary_transforms
from ..core.geometry import R_to_rpy
from ..state import AppState
from . import theme
from .charts import ResidualChart, Scene3D
from .widgets import (
    Card,
    EmptyState,
    MatrixView,
    MetricCard,
    PageHeader,
    badge,
    glyph_pixmap,
)

QUALITY_TONES = {
    "优秀": "good",
    "良好": "accent",
    "可用": "warn",
    "偏低": "bad",
}


class ResultsPage(QWidget):
    methodChanged = pyqtSignal(str)
    resolveRequested = pyqtSignal()
    exportRequested = pyqtSignal()
    navigateRequested = pyqtSignal(int)
    message = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state: AppState | None = None
        self._solution: HandEyeSolution | None = None
        self._updating = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        self.header = PageHeader(
            "STEP 04 / SOLVE",
            "求解与导出",
            "使用同一批有效视角比较 5 种手眼标定方法。导出结果包含变换矩阵、内参、残差和逐姿态数据。",
        )
        self.quality_badge = badge("尚未求解", "neutral")
        self.header.add_action(self.quality_badge)
        self.resolve_button = QPushButton("重新求解")
        self.resolve_button.setIcon(QIcon(glyph_pixmap("refresh", theme.TEXT_SOFT, 16)))
        self.resolve_button.setProperty("variant", "ghost")
        self.resolve_button.setCursor(Qt.PointingHandCursor)
        self.resolve_button.clicked.connect(self.resolveRequested.emit)
        self.header.add_action(self.resolve_button)
        self.export_button = QPushButton("导出结果")
        self.export_button.setIcon(QIcon(glyph_pixmap("download", "#FFFFFF", 16)))
        self.export_button.setProperty("variant", "primary")
        self.export_button.setCursor(Qt.PointingHandCursor)
        self.export_button.clicked.connect(self.exportRequested.emit)
        self.header.add_action(self.export_button)
        outer.addWidget(self.header)

        self.stack = QStackedWidget()
        outer.addWidget(self.stack, 1)
        self.empty = EmptyState(
            "还没有标定结果",
            "先载入数据并完成图像检测，再求解手眼变换。",
            icon="grid",
            action_text="前往标定准备",
        )
        self.empty.action.clicked.connect(self._empty_action)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self._build_results_area())
        self.stack.setCurrentIndex(0)
        self._set_actions_enabled(False)

    # ------------------------------------------------------------------ UI
    def _build_results_area(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 2, 4)
        layout.setSpacing(12)

        metrics = QHBoxLayout()
        metrics.setSpacing(10)
        self.metric_mm = MetricCard(
            "平移中位误差", "mm", "逐姿态重投影一致性", accent=theme.ACCENT
        )
        self.metric_deg = MetricCard(
            "旋转中位误差", "°", "姿态误差中位数", accent=theme.ROTATION
        )
        self.metric_max = MetricCard(
            "最大平移误差", "mm", "用于发现异常视角", accent=theme.AMBER
        )
        self.metric_poses = MetricCard(
            "有效位姿", "组", "参与本次求解", accent=theme.GREEN
        )
        for card in (
            self.metric_mm,
            self.metric_deg,
            self.metric_max,
            self.metric_poses,
        ):
            metrics.addWidget(card, 1)
        layout.addLayout(metrics)

        main = QHBoxLayout()
        main.setSpacing(14)
        layout.addLayout(main, 1)
        left = QVBoxLayout()
        left.setSpacing(12)
        right = QVBoxLayout()
        right.setSpacing(12)
        main.addLayout(left, 39)
        main.addLayout(right, 61)

        left.addWidget(self._build_transform_card())
        left.addWidget(self._build_methods_card())
        left.addStretch(1)
        right.addWidget(self._build_chart_card())
        right.addWidget(self._build_diagnostics_card())
        right.addStretch(1)
        return scroll

    def _build_transform_card(self) -> Card:
        card = Card("变换结果", margins=(15, 10, 15, 9), spacing=7)
        self.copy_button = QPushButton("复制矩阵")
        self.copy_button.setProperty("variant", "ghost")
        self.copy_button.setProperty("small", True)
        self.copy_button.setIcon(QIcon(glyph_pixmap("copy", theme.MUTED, 15)))
        self.copy_button.setCursor(Qt.PointingHandCursor)
        self.copy_button.clicked.connect(self._copy_matrix)
        card.header_actions.addWidget(self.copy_button)

        self.tabs = QTabWidget()
        self.matrix_views: list[MatrixView] = []
        self.trans_labels: list[QLabel] = []
        self.rpy_labels: list[QLabel] = []
        for _ in range(2):
            page = QWidget()
            box = QVBoxLayout(page)
            box.setContentsMargins(5, 5, 5, 5)
            box.setSpacing(4)
            matrix = MatrixView()
            box.addWidget(matrix)
            summary = QHBoxLayout()
            summary.setSpacing(8)
            trans = QLabel("x — · y — · z —")
            trans.setStyleSheet(
                f"color: {theme.TEXT_SOFT}; font-size: 9px; font-family: 'DejaVu Sans Mono';"
            )
            rpy = QLabel("r — · p — · y —")
            rpy.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 9px; font-family: 'DejaVu Sans Mono';"
            )
            summary.addWidget(trans, 1)
            summary.addWidget(rpy, 1)
            box.addLayout(summary)
            self.tabs.addTab(page, "—")
            self.matrix_views.append(matrix)
            self.trans_labels.append(trans)
            self.rpy_labels.append(rpy)
        card.body.addWidget(self.tabs)
        return card

    def _build_methods_card(self) -> Card:
        card = Card("方法对比", margins=(15, 12, 15, 11), spacing=8)
        self.best_button = QPushButton("采用最佳")
        self.best_button.setProperty("variant", "ghost")
        self.best_button.setProperty("small", True)
        self.best_button.setCursor(Qt.PointingHandCursor)
        self.best_button.clicked.connect(self._choose_best)
        card.header_actions.addWidget(self.best_button)

        self.method_table = QTableWidget(0, 4)
        self.method_table.setHorizontalHeaderLabels(
            ["方法", "平移中位", "旋转中位", "质量"]
        )
        self.method_table.verticalHeader().setVisible(False)
        self.method_table.setShowGrid(False)
        self.method_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.method_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.method_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.method_table.setFocusPolicy(Qt.NoFocus)
        self.method_table.verticalHeader().setDefaultSectionSize(27)
        header = self.method_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Fixed)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.method_table.setColumnWidth(1, 90)
        self.method_table.setColumnWidth(2, 90)
        self.method_table.setColumnWidth(3, 56)
        self.method_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.method_table.cellClicked.connect(self._method_clicked)
        card.body.addWidget(self.method_table)
        hint = QLabel("点击方法切换结果；导出使用当前选中的方法。")
        hint.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        card.body.addWidget(hint)
        return card

    def _build_chart_card(self) -> Card:
        card = Card("误差与空间关系")
        self.chart_tabs = QTabWidget()
        self.residual_chart = ResidualChart()
        self.scene = Scene3D()
        self.chart_tabs.addTab(self.residual_chart, "残差分布")
        self.chart_tabs.addTab(self.scene, "3D 场景")
        self.chart_tabs.setMinimumHeight(310)
        self.chart_tabs.setMaximumHeight(340)
        card.body.addWidget(self.chart_tabs, 1)
        return card

    def _build_diagnostics_card(self) -> Card:
        card = Card("诊断建议")
        self.diagnostics = QLabel("—")
        self.diagnostics.setWordWrap(True)
        self.diagnostics.setTextFormat(Qt.RichText)
        self.diagnostics.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px; line-height: 1.5;"
        )
        card.body.addWidget(self.diagnostics)
        return card

    # --------------------------------------------------------------- state
    def _set_actions_enabled(self, enabled: bool) -> None:
        self.resolve_button.setEnabled(enabled)
        self.export_button.setEnabled(enabled)
        self.copy_button.setEnabled(enabled)
        self.best_button.setEnabled(enabled)

    def set_state(self, state: AppState | None) -> None:
        self.state = state
        run = state.run if state is not None else None
        if state is None or run is None:
            self._solution = None
            self.stack.setCurrentIndex(0)
            self._set_actions_enabled(False)
            self.quality_badge.setText("尚未求解")
            self.quality_badge.set_tone("neutral")
            if state is not None and state.can_solve():
                self.empty.set_content(
                    "数据已就绪",
                    "有效位姿已通过筛选。点击开始求解，比较 5 种手眼标定算法。",
                    "开始求解",
                )
            elif state is not None and state.dataset is not None:
                self.empty.set_content(
                    "有效视角不足",
                    "至少需要 3 组有效位姿。请返回图像检测页检查标定板检测与筛选阈值。",
                    "前往图像检测",
                )
            else:
                self.empty.set_content(
                    "还没有标定数据",
                    "先载入数据集并完成图像检测，再求解手眼变换。",
                    "前往标定准备",
                )
            self.residual_chart.clear_view()
            self.scene.clear_view()
            return

        method = state.selected_method or run.best_method
        if method not in run.solutions:
            method = run.best_method
        self.stack.setCurrentIndex(1)
        self._set_actions_enabled(True)
        self._populate_methods(run, method)
        self._show_solution(method)

    def _populate_methods(self, run, selected: str) -> None:
        self._updating = True
        self.method_table.setRowCount(0)
        ranked = run.methods_ranked
        self.method_table.setRowCount(len(ranked))
        selected_row = 0
        for row, solution in enumerate(ranked):
            is_best = solution.method == run.best_method
            name = solution.method + ("  ★" if is_best else "")
            item = QTableWidgetItem(name)
            item.setData(Qt.UserRole, solution.method)
            item.setToolTip("最佳方法" if is_best else "")
            if is_best:
                item.setForeground(QColor(theme.ACCENT))
            self.method_table.setItem(row, 0, item)

            mm_item = QTableWidgetItem(f"{solution.median_mm:.3f}")
            mm_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            mm_item.setFont(theme.mono_font(10))
            self.method_table.setItem(row, 1, mm_item)

            deg_item = QTableWidgetItem(f"{solution.median_deg:.3f}")
            deg_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            deg_item.setFont(theme.mono_font(10))
            self.method_table.setItem(row, 2, deg_item)

            quality_item = QTableWidgetItem(solution.quality)
            quality_item.setTextAlignment(Qt.AlignCenter)
            quality_colors = {
                "优秀": theme.GREEN,
                "良好": theme.ACCENT,
                "可用": theme.AMBER,
                "偏低": theme.RED,
            }
            quality_item.setForeground(
                QColor(quality_colors.get(solution.quality, theme.MUTED))
            )
            self.method_table.setItem(row, 3, quality_item)
            if solution.method == selected:
                selected_row = row
        self.method_table.selectRow(selected_row)
        header_height = self.method_table.horizontalHeader().height() or 38
        rows_height = sum(
            self.method_table.rowHeight(i)
            for i in range(self.method_table.rowCount())
        )
        self.method_table.setFixedHeight(header_height + rows_height + 4)
        self._updating = False

    def _show_solution(self, method: str) -> None:
        if self.state is None or self.state.run is None:
            return
        run = self.state.run
        solution = run.get(method)
        self._solution = solution
        if self.state.selected_method != method:
            self.state.selected_method = method

        tone = QUALITY_TONES.get(solution.quality, "neutral")
        self.quality_badge.setText(f"{solution.quality} · {solution.median_mm:.2f} mm")
        self.quality_badge.set_tone(tone)

        self.metric_mm.set_value(f"{solution.median_mm:.3f}", "中位误差")
        self.metric_deg.set_value(f"{solution.median_deg:.3f}", "中位误差")
        self.metric_max.set_value(f"{solution.max_mm:.3f}", "最大单视角误差")
        used = len(self.state.included_indices)
        total = len(self.state.dataset.samples) if self.state.dataset else 0
        self.metric_poses.set_value(f"{used}", f"共 {total} 组 · 已排除 {total - used}")

        transforms = primary_transforms(self.state.mode, solution)
        for i, (name, matrix, description) in enumerate(transforms):
            self.tabs.setTabText(i, name)
            self.tabs.setTabToolTip(i, description)
            self.matrix_views[i].set_matrix(matrix)
            trans = matrix[:3, 3] * 1000.0
            self.trans_labels[i].setText(
                f"x {trans[0]:.0f} · y {trans[1]:.0f} · z {trans[2]:.0f} mm"
            )
            rpy = np.rad2deg(R_to_rpy(matrix[:3, :3]))
            self.rpy_labels[i].setText(
                f"r {rpy[0]:.1f}° · p {rpy[1]:.1f}° · y {rpy[2]:.1f}°"
            )
        self._update_charts()
        self._update_diagnostics()
        self._updating = False

    def _update_charts(self) -> None:
        if self.state is None or self._solution is None or self.state.dataset is None:
            return
        poses, observations, indices = self.state.included_poses_and_observations()
        samples = self.state.dataset.samples
        labels = [samples[i].image_name for i in indices]
        self.residual_chart.set_residuals(
            self._solution.residual_mm,
            self._solution.residual_deg,
            labels,
            method=self._solution.method,
        )
        if poses and self.state.board is not None:
            ordered = np.argsort(self._solution.residual_mm)
            median_rank = len(ordered) // 2
            selected_local = int(ordered[median_rank])
            self.scene.plot_result(
                poses,
                observations,
                self._solution,
                self.state.mode,
                self.state.board,
                selected_index=selected_local,
            )

    def _update_diagnostics(self) -> None:
        if self.state is None or self._solution is None:
            return
        solution = self._solution
        poses, _obs, _idx = self.state.included_poses_and_observations()
        diversity = pose_diversity(poses)
        lines: list[tuple[str, str]] = []
        if solution.quality == "优秀":
            lines.append(
                (
                    theme.GREEN,
                    "结果自洽性优秀，残差已处于可直接使用的区间。",
                )
            )
        elif solution.quality == "良好":
            lines.append(
                (
                    theme.ACCENT,
                    "结果良好。用于高精度任务前，可再补充少量大角度视角。",
                )
            )
        elif solution.quality == "可用":
            lines.append(
                (
                    theme.AMBER,
                    "残差可接受但不算优秀，建议核对标定板尺寸、刚性与位姿同步。",
                )
            )
        else:
            lines.append(
                (
                    theme.RED,
                    "残差偏高。先补充旋转变化更大的视角，再核对内参和板卡尺寸。",
                )
            )

        residuals = np.asarray(solution.residual_mm)
        if residuals.size:
            worst = int(np.argmax(residuals))
            median = float(np.median(residuals))
            if residuals[worst] > max(median * 2.0, 2.0):
                name = "—"
                if self.state.dataset is not None:
                    indices = self.state.included_indices
                    if worst < len(indices):
                        name = self.state.dataset.samples[indices[worst]].image_name
                lines.append(
                    (
                        theme.AMBER,
                        f"视角 <b>{name}</b> 的平移残差为 {residuals[worst]:.2f} mm，"
                        "明显高于其他视角，可在图像检测页排除后重新求解。",
                    )
                )
        if diversity.max_deg < 30:
            lines.append(
                (
                    theme.AMBER,
                    "机器人姿态变化不足（最大相对旋转 "
                    f"{diversity.max_deg:.1f}°），标定对旋转噪声会更敏感。",
                )
            )
        else:
            lines.append(
                (
                    theme.MUTED,
                    f"姿态激励{diversity.level}，最大相对旋转 {diversity.max_deg:.1f}°，"
                    f"平移跨度 {diversity.span_mm:.0f} mm。",
                )
            )
        html = "".join(
            "<div style='margin-bottom:5px'>"
            f"<span style='color:{color}'>●</span>&nbsp;&nbsp;{text}</div>"
            for color, text in lines
        )
        self.diagnostics.setText(html)

    # ------------------------------------------------------------- actions
    def _method_clicked(self, row: int, _column: int) -> None:
        if self._updating:
            return
        item = self.method_table.item(row, 0)
        if item is None:
            return
        method = str(item.data(Qt.UserRole))
        if self._solution is not None and method == self._solution.method:
            return
        self._show_solution(method)
        self.method_table.selectRow(row)
        self.methodChanged.emit(method)

    def _choose_best(self) -> None:
        if self.state is None or self.state.run is None:
            return
        method = self.state.run.best_method
        self._show_solution(method)
        self._populate_methods(self.state.run, method)
        self.methodChanged.emit(method)

    def _copy_matrix(self) -> None:
        if self._solution is None or self.state is None:
            return
        index = self.tabs.currentIndex()
        transforms = primary_transforms(self.state.mode, self._solution)
        if index < 0 or index >= len(transforms):
            return
        name, matrix, _description = transforms[index]
        text = "\n".join(
            "\t".join(f"{float(v):.9f}" for v in row) for row in matrix
        )
        QApplication.clipboard().setText(text)
        self.message.emit(f"{name} 已复制到剪贴板", "good")

    def _empty_action(self) -> None:
        if self.state is not None and self.state.can_solve():
            self.resolveRequested.emit()
        elif self.state is not None and self.state.dataset is not None:
            self.navigateRequested.emit(1)
        else:
            self.navigateRequested.emit(0)

    def set_busy(self, busy: bool) -> None:
        if busy:
            self.resolve_button.setEnabled(False)
            self.export_button.setEnabled(False)
        else:
            self._set_actions_enabled(self.state is not None and self.state.run is not None)
