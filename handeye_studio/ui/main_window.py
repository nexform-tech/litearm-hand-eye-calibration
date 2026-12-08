"""Main application window and workflow orchestration."""

from __future__ import annotations

import datetime as _dt
from pathlib import Path

import cv2
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QIcon, QKeySequence
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QShortcut,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.calibration import solve_all
from ..core.dataset import (
    MODE_EYE_IN_HAND,
    MODE_EYE_TO_HAND,
    MODE_LABELS,
    load_dataset,
    normalize_mode,
)
from ..core.demo import generate_demo_dataset
from ..core.export import build_result_payload, write_result
from ..state import AppState
from . import theme
from .capture_dialog import CaptureDialog
from .data_page import DataPage
from .intrinsics_dialog import IntrinsicsDialog
from .detect_page import DetectionPage
from .results_page import ResultsPage
from .widgets import (
    Badge,
    LogoMark,
    ModeSwitch,
    StepItem,
    Toast,
    glyph_pixmap,
)

MODE_TIPS = {
    MODE_EYE_IN_HAND: {
        "title": "眼在手上 · 检查清单",
        "items": [
            "标定板刚性固定，全程不要移动",
            "相机与法兰必须刚性连接",
            "覆盖平移与至少两个轴的旋转",
            "建议 10–20 个有效视角",
        ],
    },
    MODE_EYE_TO_HAND: {
        "title": "眼在手外 · 检查清单",
        "items": [
            "相机固定在环境中，避免振动",
            "标定板刚性固定在机械臂末端",
            "大范围改变末端位置与姿态",
            "建议 10–20 个有效视角",
        ],
    },
}


class MainWindow(QMainWindow):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = AppState()
        self._busy = False
        self.project_root = Path(__file__).resolve().parents[2]
        self.setWindowTitle("手眼标定工作台  ·  HandEye Studio")
        screen = QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(1420, max(1160, available.width() - 80))
            height = min(900, max(720, available.height() - 80))
            self.resize(width, height)
            frame = self.frameGeometry()
            frame.moveCenter(available.center())
            self.move(frame.topLeft())
        else:
            self.resize(1420, 900)
        self.setMinimumSize(1160, 720)
        self._build_ui()
        self._wire_signals()
        self._install_shortcuts()
        self.data_page.auto_load_saved_intrinsics()
        self._refresh_all()
        self.navigate(0, initial=True)
        QTimer.singleShot(250, self._offer_demo_hint)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_header())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)
        body.addWidget(self._build_sidebar())

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(22, 17, 22, 14)
        content_layout.setSpacing(0)
        body.addWidget(content, 1)
        self.pages = QStackedWidget()
        self.data_page = DataPage(self.project_root)
        self.detect_page = DetectionPage()
        self.results_page = ResultsPage()
        self.pages.addWidget(self.data_page)
        self.pages.addWidget(self.detect_page)
        self.pages.addWidget(self.results_page)
        content_layout.addWidget(self.pages, 1)

        outer.addWidget(self._build_footer())
        self.toast = Toast(root)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("Header")
        header.setFixedHeight(78)
        layout = QHBoxLayout(header)
        layout.setContentsMargins(22, 0, 22, 0)
        layout.setSpacing(12)

        logo = LogoMark(42)
        layout.addWidget(logo)
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("手眼标定工作台")
        title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 17px; font-weight: 700;"
        )
        subtitle = QLabel("HAND–EYE CALIBRATION STUDIO")
        subtitle_font = QFont(theme.FONT_UI)
        subtitle_font.setPixelSize(8)
        subtitle_font.setWeight(QFont.DemiBold)
        subtitle_font.setLetterSpacing(QFont.AbsoluteSpacing, 1.7)
        subtitle.setFont(subtitle_font)
        subtitle.setStyleSheet(f"color: {theme.MUTED_DIM};")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        layout.addLayout(title_box)
        layout.addStretch(1)

        self.mode_switch = ModeSwitch()
        layout.addWidget(self.mode_switch)
        layout.addSpacing(6)
        divider = QFrame()
        divider.setObjectName("Divider")
        divider.setFixedSize(1, 28)
        layout.addWidget(divider)

        self.dataset_chip = Badge("未载入数据", "neutral")
        self.dataset_chip.setMaximumWidth(220)
        layout.addWidget(self.dataset_chip)
        self.load_button = QPushButton("载入数据")
        self.load_button.setProperty("variant", "primary")
        self.load_button.setIcon(QIcon(glyph_pixmap("folder", "#06201C", 16)))
        self.load_button.setCursor(Qt.PointingHandCursor)
        layout.addWidget(self.load_button)
        return header

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 18, 14, 13)
        layout.setSpacing(6)

        kicker = QLabel("WORKFLOW")
        kicker.setProperty("kicker", True)
        layout.addWidget(kicker)
        layout.addSpacing(4)
        self.step_data = StepItem(1, "数据与板卡", "数据 · 内参 · 标定板")
        self.step_detect = StepItem(2, "图像检测", "检测 · 筛选 · 质量")
        self.step_results = StepItem(3, "求解与导出", "求解 · 对比 · 导出")
        layout.addWidget(self.step_data)
        layout.addWidget(self.step_detect)
        layout.addWidget(self.step_results)
        layout.addSpacing(10)

        tip = QFrame()
        tip.setProperty("panel", True)
        tip_layout = QVBoxLayout(tip)
        tip_layout.setContentsMargins(12, 11, 12, 12)
        tip_layout.setSpacing(7)
        self.tip_badge = Badge("EYE-IN-HAND", "accent")
        tip_layout.addWidget(self.tip_badge, 0, Qt.AlignLeft)
        self.tip_title = QLabel("眼在手上 · 检查清单")
        self.tip_title.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 11px; font-weight: 600;"
        )
        tip_layout.addWidget(self.tip_title)
        self.tip_labels: list[QLabel] = []
        for _ in range(4):
            label = QLabel("")
            label.setWordWrap(True)
            label.setTextFormat(Qt.RichText)
            label.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 10px; line-height: 1.35;"
            )
            tip_layout.addWidget(label)
            self.tip_labels.append(label)
        layout.addWidget(tip)
        layout.addStretch(1)

        version = QLabel("v1.0.0  ·  OpenCV " + cv2.__version__)
        version.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        layout.addWidget(version)
        convention = QLabel("T_A_B  ·  B → A")
        convention.setStyleSheet(
            f"color: {theme.MUTED_DIM}; font-size: 9px; font-family: 'DejaVu Sans Mono';"
        )
        layout.addWidget(convention)
        return sidebar

    def _build_footer(self) -> QFrame:
        footer = QFrame()
        footer.setObjectName("Footer")
        footer.setFixedHeight(31)
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(22, 0, 22, 0)
        layout.setSpacing(8)
        self.footer_status = QLabel("就绪")
        self.footer_status.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 10px;"
        )
        layout.addWidget(self.footer_status)
        layout.addStretch(1)
        right = QLabel("5 种手眼算法  ·  OpenCV 相机坐标系 (+x 右, +y 下, +z 前)")
        right.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 9px;")
        layout.addWidget(right)
        return footer

    def _wire_signals(self) -> None:
        self.load_button.clicked.connect(self.choose_dataset)
        self.mode_switch.modeChanged.connect(self._mode_switch_requested)
        self.step_data.clicked.connect(lambda _n: self.navigate(0))
        self.step_detect.clicked.connect(lambda _n: self.navigate(1))
        self.step_results.clicked.connect(lambda _n: self.navigate(2))

        self.data_page.browseRequested.connect(self.choose_dataset)
        self.data_page.pathDropped.connect(self.load_dataset_path)
        self.data_page.demoRequested.connect(self.load_demo)
        self.data_page.configRequested.connect(self.apply_config)
        self.data_page.captureRequested.connect(self.open_capture_dialog)
        self.data_page.intrinsicsCalibrationRequested.connect(
            self.open_intrinsics_dialog
        )
        self.data_page.message.connect(self.show_toast)

        self.detect_page.redetectRequested.connect(self._request_redetect)
        self.detect_page.solveRequested.connect(lambda: self.solve_calibration(True))
        self.detect_page.thresholdsChanged.connect(self._thresholds_changed)
        self.detect_page.exclusionChanged.connect(self._exclusion_changed)
        self.detect_page.message.connect(self.show_toast)

        self.results_page.resolveRequested.connect(lambda: self.solve_calibration(True))
        self.results_page.exportRequested.connect(self.export_result)
        self.results_page.methodChanged.connect(self._method_changed)
        self.results_page.navigateRequested.connect(self.navigate)
        self.results_page.message.connect(self.show_toast)

    def _install_shortcuts(self) -> None:
        bindings = [
            ("Ctrl+O", self.choose_dataset),
            ("Ctrl+R", lambda: self._request_redetect(navigate_after=True)),
            ("Ctrl+E", self.export_result),
            ("F5", lambda: self.solve_calibration(True)),
            ("Ctrl+1", lambda: self.navigate(0)),
            ("Ctrl+2", lambda: self.navigate(1)),
            ("Ctrl+3", lambda: self.navigate(2)),
        ]
        for key, callback in bindings:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)

    # ------------------------------------------------------------- workflow
    def initial_mode(self, mode: str) -> None:
        mode = normalize_mode(mode) or MODE_EYE_IN_HAND
        if mode == self.state.mode:
            return
        self._set_mode(mode, clear=True)
        self._refresh_all()
        self.navigate(0, initial=True)

    def navigate(self, index: int, *, initial: bool = False) -> None:
        if self._busy and not initial:
            return
        index = max(0, min(2, int(index)))
        if index == 2 and not initial:
            if self.state.can_solve() and self.state.run is None:
                if not self.solve_calibration(False):
                    return
        self.pages.setCurrentIndex(index)
        for i, step in enumerate(
            (self.step_data, self.step_detect, self.step_results)
        ):
            step.set_active(i == index)
        self._update_steps()

    def choose_dataset(self) -> None:
        if self._busy:
            return
        start = str(self.project_root / "datasets")
        if self.state.dataset is not None:
            start = str(self.state.dataset.root)
        path = QFileDialog.getExistingDirectory(
            self, "选择数据集文件夹", start, QFileDialog.ShowDirsOnly
        )
        if path:
            self.load_dataset_path(path)

    def load_dataset_path(self, path: str) -> None:
        if self._busy:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.set_footer("读取数据集…")
        try:
            dataset = load_dataset(path, fallback_mode=self.state.mode)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self.set_footer("数据集读取失败", "bad")
            QMessageBox.critical(self, "无法载入数据", str(exc))
            return
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

        target_mode = dataset.mode or self.state.mode
        if target_mode != self.state.mode and self.state.dataset is not None:
            answer = QMessageBox.question(
                self,
                "切换标定方式",
                f"该数据集属于「{MODE_LABELS.get(target_mode, target_mode)}」。"
                "切换会清空当前标定数据与结果（不会删除文件）。是否继续？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.mode_switch.set_mode(self.state.mode, animate=True)
                return
        if target_mode != self.state.mode:
            self._set_mode(target_mode, clear=True)

        self.state.attach_dataset(dataset)
        self.detect_page.reset_selection()
        self.data_page.set_dataset(dataset)
        try:
            spec, K, dist = self.data_page.collect_config()
            self.state.board = spec
            self.state.K = K
            self.state.dist = dist
            if not dataset.has_intrinsics:
                self.show_toast("数据集未包含相机内参，已使用界面中的参数", "warn")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "配置不完整", str(exc))
        self._refresh_header_dataset()
        self._refresh_all()
        self.set_footer(f"已载入 {len(dataset.samples)} 组数据")
        self.redetect(navigate_after=False, announce=False)
        self.show_toast(
            f"已载入 {dataset.name} · {len(dataset.samples)} 组数据", "good"
        )

    def load_demo(self, mode: str) -> None:
        if self._busy:
            return
        folder = self.project_root / "datasets" / f"demo_{mode}"
        if not (folder / "capture.json").is_file():
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.set_footer("生成内置示例数据…")
            try:
                generate_demo_dataset(folder, mode)
            except Exception as exc:  # noqa: BLE001
                QApplication.restoreOverrideCursor()
                QMessageBox.critical(self, "示例数据生成失败", str(exc))
                return
            QApplication.restoreOverrideCursor()
        self.load_dataset_path(str(folder))

    def open_intrinsics_dialog(self) -> None:
        if self._busy:
            return
        try:
            board, _K, _dist = self.data_page.collect_config()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "配置不完整", f"请先检查标定板配置：\n{exc}")
            return
        dialog = IntrinsicsDialog(
            self,
            board=board,
            project_root=self.project_root,
        )
        result = dialog.exec_()
        result_data = getattr(dialog, "result_data", None)
        dialog.deleteLater()
        if result == QDialog.Accepted and result_data:
            self.data_page.apply_intrinsics(
                result_data["K"],
                result_data["dist"],
                result_data["width"],
                result_data["height"],
                meta=result_data.get("meta"),
                rms=result_data.get("rms"),
            )
            path = result_data.get("path")
            self.data_page.refresh_saved_intrinsics(path)
            self.show_toast(
                f"相机内参已应用 · RMS {result_data['rms']:.3f} px",
                "good",
                3600,
            )
            if path:
                self.set_footer(f"内参已保存 · {path}")
            if self.state.dataset is not None:
                try:
                    spec, K, dist = self.data_page.collect_config()
                    self.apply_config(
                        {"board": spec, "K": K, "dist": dist},
                        _skip_intrinsics_check=True,
                    )
                except Exception as exc:  # noqa: BLE001
                    QMessageBox.warning(self, "内参应用失败", str(exc))

    def open_capture_dialog(self) -> None:
        if self._busy:
            return
        try:
            board, _K, _dist = self.data_page.collect_config()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "配置不完整", f"请先检查标定板配置：\n{exc}")
            return
        intr = self.data_page.intrinsics_payload()
        dialog = CaptureDialog(
            self,
            mode=self.state.mode,
            board=board,
            project_root=self.project_root,
            min_corners=self.state.min_corners,
            max_reproj_px=self.state.max_reproj_px,
            K=intr["K"],
            dist=intr["dist"],
            intrinsics_size=(intr["width"], intr["height"]),
            intrinsics_ready=bool(intr["ready"]),
            intrinsics_source=str(intr["source"]),
            intrinsics_meta=intr.get("meta"),
        )
        result = dialog.exec_()
        captured_folder = getattr(dialog, "result_folder", None)
        session = getattr(dialog, "session", None)
        dialog.deleteLater()
        if result == QDialog.Accepted and captured_folder is not None:
            self.set_footer("现场采集完成，正在载入数据…", "good")
            self.load_dataset_path(str(captured_folder))
            if self.state.dataset is not None:
                self.navigate(1)
            self.show_toast(
                f"已载入现场采集数据 · {len(self.state.dataset.samples) if self.state.dataset else 0} 组",
                "good",
            )
        elif session is not None and session.count > 0:
            self.show_toast(
                f"采集数据已保留在 {session.folder}", "warn", 3600
            )

    def apply_config(
        self, config: dict, *, _skip_intrinsics_check: bool = False
    ) -> None:
        if self._busy:
            return
        if not _skip_intrinsics_check and self.state.dataset is not None:
            choice = self._ask_intrinsics("图像检测", allow_proceed=True)
            if choice == "cancel":
                return
            if choice == "calibrate":
                # The calibration dialog re-applies the config and re-detects.
                self.open_intrinsics_dialog()
                return
        self.state.board = config["board"]
        self.state.K = config["K"]
        self.state.dist = config["dist"]
        self.state.manual_excluded = set()
        self.state.invalidate_run()
        self.results_page.set_state(self.state)
        if self.state.dataset is None:
            self.data_page.set_detection_status("配置已保存", "accent")
            self.set_footer("配置已保存，等待数据集")
            self.show_toast("配置已保存，载入数据后自动应用", "good")
            self._update_steps()
            return
        self.redetect(navigate_after=True, announce=True)

    def redetect(self, *, navigate_after: bool = False, announce: bool = True) -> None:
        if self._busy:
            return
        if self.state.dataset is None:
            self.show_toast("请先载入数据集", "warn")
            return
        if self.state.board is None or self.state.K is None or self.state.dist is None:
            self.show_toast("请先确认标定板与相机内参", "warn")
            return

        dataset = self.state.dataset
        total = len(dataset.samples)
        self._set_busy(True)
        observations = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.detect_page.begin_detection(total)
            for i, sample in enumerate(dataset.samples):
                image = cv2.imread(str(sample.image_path))
                obs = None
                if image is not None:
                    from ..core.boards import detect_board

                    try:
                        obs = detect_board(
                            image,
                            self.state.board,
                            self.state.K,
                            self.state.dist,
                            min_corners=4,
                        )
                    except Exception:
                        obs = None
                observations.append(obs)
                if i % 2 == 0 or i == total - 1:
                    self.detect_page.update_detection_progress(i + 1, total)
                    self.set_footer(f"检测图像 {i + 1}/{total}…")
                    QApplication.processEvents()
        finally:
            self.detect_page.end_detection()
            QApplication.restoreOverrideCursor()
            self._set_busy(False)

        self.state.observations = observations
        self.state.detections_done = True
        self.state.invalidate_run()
        self.detect_page.set_state(self.state)
        self.results_page.set_state(self.state)
        self._refresh_data_status()
        self._update_steps()
        self._refresh_header_dataset()
        valid = len(self.state.included_indices)
        detected = sum(o is not None for o in observations)
        if detected == 0:
            self.set_footer("检测失败：没有找到标定板", "bad")
            if announce:
                QMessageBox.warning(
                    self,
                    "未检测到标定板",
                    "没有任何图像检测到标定板。请核对板卡类型、字典、方格 / 标记尺寸，"
                    "以及相机内参。",
                )
        else:
            self.set_footer(f"检测完成 · {detected}/{total} 张检测成功 · {valid} 张通过")
            if announce:
                self.show_toast(
                    f"检测完成：{detected}/{total} 张成功，{valid} 张通过筛选",
                    "good" if valid >= 3 else "warn",
                )
        if navigate_after:
            self.navigate(1)

    def _ask_intrinsics(self, purpose: str, *, allow_proceed: bool) -> str:
        """Ask the operator to determine camera intrinsics before using them.

        Raw images are unaffected by intrinsics, but the board poses solved
        from them (and therefore the hand-eye result) are not: a wrong K/dist
        silently corrupts every detection.  This is why detection asks before
        running, and why solving refuses to continue on built-in defaults.

        Returns "ready" (nothing to ask), "proceed" (operator explicitly kept
        the defaults, only offered while detecting), "calibrate" (open the
        calibration dialog) or "cancel".
        """
        payload = self.data_page.intrinsics_payload()
        if payload.get("ready"):
            return "ready"
        K = payload["K"]
        size = f"{payload['width']}×{payload['height']}"
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("尚未确定相机内参")
        if allow_proceed:
            box.setText(f"{purpose}前需要先确定相机内参。")
            box.setInformativeText(
                f"当前使用的是内置默认内参（{size}，"
                f"fx={K[0, 0]:.1f} px，fy={K[1, 1]:.1f} px）。"
                "内参不参与成像，原始图片仍然可用；但它决定每张图的板卡位姿，"
                "用默认值检测会让后续手眼结果明显偏差，之后必须用正确内参重新检测。\n\n"
                "建议先「标定内参」，或载入已保存 / 数据集自带的内参。"
            )
        else:
            box.setText(f"{purpose}前需要先确定相机内参。")
            box.setInformativeText(
                f"当前使用的是内置默认内参（{size}，"
                f"fx={K[0, 0]:.1f} px，fy={K[1, 1]:.1f} px）。"
                "用默认内参检测出的板卡位姿不正确，无法得到可信的手眼结果。\n\n"
                "请先「标定内参」，或载入已保存 / 数据集自带的内参。"
            )
        calibrate = box.addButton("先去标定内参", QMessageBox.AcceptRole)
        proceed = None
        if allow_proceed:
            proceed = box.addButton("仍用默认内参检测", QMessageBox.DestructiveRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(calibrate)
        box.setEscapeButton(cancel)
        box.exec_()
        clicked = box.clickedButton()
        if clicked is calibrate:
            return "calibrate"
        if proceed is not None and clicked is proceed:
            return "proceed"
        return "cancel"

    def _request_redetect(self, *, navigate_after: bool = False) -> None:
        """User-initiated detection: confirm intrinsics before using them."""
        if self._busy:
            return
        choice = self._ask_intrinsics("图像检测", allow_proceed=True)
        if choice == "cancel":
            return
        if choice == "calibrate":
            # The calibration dialog re-applies the config and re-detects.
            self.open_intrinsics_dialog()
            return
        self.redetect(navigate_after=navigate_after)

    def solve_calibration(self, go_to_results: bool) -> bool:
        if self._busy:
            return False
        choice = self._ask_intrinsics("手眼标定", allow_proceed=False)
        if choice == "cancel":
            return False
        if choice == "calibrate":
            self.open_intrinsics_dialog()
            if not self.data_page.intrinsics_payload().get("ready"):
                return False
        if not self.state.can_solve():
            self.show_toast("至少需要 3 组有效位姿才能求解", "warn")
            if not go_to_results:
                self.navigate(1)
            return False
        poses, observations, _indices = self.state.included_poses_and_observations()
        self._set_busy(True)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.set_footer("求解手眼变换…")
        QApplication.processEvents()
        try:
            run = solve_all(poses, observations, self.state.mode)
        except Exception as exc:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            self._set_busy(False)
            self.set_footer("求解失败", "bad")
            QMessageBox.critical(
                self,
                "求解失败",
                f"{exc}\n\n建议增加位置和旋转变化更大的视角，并检查板卡尺寸与内参。",
            )
            return False
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()
            self._set_busy(False)

        self.state.run = run
        self.state.selected_method = run.best_method
        self.results_page.set_state(self.state)
        self.detect_page.set_state(self.state)
        self._refresh_data_status()
        self._update_steps()
        if go_to_results:
            self.navigate(2)
        solution = run.best
        self.set_footer(
            f"求解完成 · {solution.method} · 中位误差 {solution.median_mm:.2f} mm / "
            f"{solution.median_deg:.3f}°"
        )
        self.show_toast(
            f"求解完成：{solution.method}，中位误差 {solution.median_mm:.2f} mm",
            "good" if solution.quality in ("优秀", "良好") else "warn",
        )
        return True

    def export_result(self) -> None:
        if self._busy:
            return
        if self.state.run is None:
            self.show_toast("还没有可导出的标定结果", "warn")
            return
        method = self.state.selected_method or self.state.run.best_method
        solution = self.state.run.get(method)
        try:
            payload = build_result_payload(self.state, solution)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "无法生成结果", str(exc))
            return
        dataset = self.state.dataset
        base_dir = dataset.root / "handeye_result" if dataset else Path.home()
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        default = str(base_dir / f"handeye_{self.state.mode}_{method}_{stamp}.json")
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "导出标定结果",
            default,
            "JSON (*.json);;YAML (*.yaml *.yml)",
        )
        if not path:
            return
        if Path(path).suffix.lower() not in {".json", ".yaml", ".yml"}:
            path += ".yaml" if "YAML" in selected_filter else ".json"
        try:
            written = write_result(path, payload)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "导出失败", str(exc))
            return
        self.show_toast(f"已导出 {written.name}", "good")
        self.set_footer(f"结果已导出 · {written}")

    # --------------------------------------------------------------- updates
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.load_button.setDisabled(busy)
        self.mode_switch.setDisabled(busy)
        self.data_page.set_busy(busy)
        self.detect_page.set_busy(busy)
        self.results_page.set_busy(busy)

    def _set_mode(self, mode: str, *, clear: bool) -> None:
        mode = normalize_mode(mode) or MODE_EYE_IN_HAND
        self.mode_switch.set_mode(mode, animate=True)
        self.state.mode = mode
        self.data_page.set_mode(mode)
        if clear:
            if self.state.dataset is not None:
                self.state.clear_dataset()
            else:
                self.state.dataset = None
                self.state.observations = []
                self.state.manual_excluded = set()
                self.state.run = None
                self.state.selected_method = None
                self.state.detections_done = False
            self.data_page.clear_dataset()
            self.detect_page.set_state(self.state)
            self.results_page.set_state(self.state)
            self._refresh_header_dataset()
        self._update_mode_tips()

    def _mode_switch_requested(self, mode: str) -> None:
        if self._busy:
            return
        if mode == self.state.mode:
            return
        if self.state.dataset is not None:
            answer = QMessageBox.question(
                self,
                "切换标定方式",
                "切换标定方式会清空当前数据与求解结果（不会删除文件）。是否继续？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self.mode_switch.set_mode(self.state.mode, animate=True)
                return
        self._set_mode(mode, clear=True)
        self.navigate(0)
        self.set_footer(f"已切换为{MODE_LABELS[mode]}")

    def _thresholds_changed(self, min_corners: int, max_reproj: float) -> None:
        if self.state.min_corners == min_corners and abs(
            self.state.max_reproj_px - max_reproj
        ) < 1e-9:
            return
        self.state.min_corners = int(min_corners)
        self.state.max_reproj_px = float(max_reproj)
        self.state.invalidate_run()
        self.detect_page.set_state(self.state)
        self.results_page.set_state(self.state)
        self._refresh_data_status()
        self._update_steps()

    def _exclusion_changed(self, excluded: set) -> None:
        self.state.manual_excluded = set(int(v) for v in excluded)
        self.state.invalidate_run()
        self.detect_page.set_state(self.state)
        self.results_page.set_state(self.state)
        self._refresh_data_status()
        self._update_steps()

    def _method_changed(self, method: str) -> None:
        self.state.selected_method = method
        self._update_steps()

    def _refresh_all(self) -> None:
        self.mode_switch.set_mode(self.state.mode, animate=False)
        self.data_page.set_mode(self.state.mode)
        self.detect_page.set_state(self.state)
        self.results_page.set_state(self.state)
        self._update_mode_tips()
        self._refresh_header_dataset()
        self._refresh_data_status()
        self._update_steps()

    def _refresh_header_dataset(self) -> None:
        if self.state.dataset is None:
            self.dataset_chip.setText("未载入数据")
            self.dataset_chip.set_tone("neutral")
            self.dataset_chip.setToolTip("")
            return
        name = self.state.dataset.name
        text = name if len(name) <= 24 else name[:21] + "…"
        self.dataset_chip.setText(text)
        self.dataset_chip.set_tone("good")
        self.dataset_chip.setToolTip(str(self.state.dataset.root))

    def _refresh_data_status(self) -> None:
        if self.state.dataset is None:
            self.data_page.set_detection_status("等待数据", "neutral")
            return
        total = len(self.state.dataset.samples)
        valid = len(self.state.included_indices)
        if not self.state.detections_done:
            self.data_page.set_detection_status("待检测", "neutral")
            return
        tone = "good" if valid >= 6 else "warn" if valid >= 3 else "bad"
        self.data_page.set_detection_status(f"通过 {valid}/{total}", tone)

    def _update_steps(self) -> None:
        dataset = self.state.dataset
        total = len(dataset.samples) if dataset else 0
        valid = len(self.state.included_indices)
        intrinsics_ready = bool(self.data_page.intrinsics_payload().get("ready"))
        if dataset is None:
            self.step_data.set_status("ready" if self.pages.currentIndex() == 0 else "none", "待载入")
        elif not intrinsics_ready:
            self.step_data.set_status("warn", "待定内参")
        else:
            self.step_data.set_status("done", "已载入")
        if dataset is None:
            self.step_detect.set_status("none", "")
        elif self.state.detections_done:
            self.step_detect.set_status("done", f"{valid}/{total}")
        else:
            self.step_detect.set_status("ready", "待检测")
        if self.state.run is not None:
            method = self.state.selected_method or self.state.run.best_method
            self.step_results.set_status("done", method)
        elif self.state.can_solve():
            self.step_results.set_status("ready", "待求解")
        else:
            self.step_results.set_status("none", "")

    def _update_mode_tips(self) -> None:
        info = MODE_TIPS[self.state.mode]
        if self.state.mode == MODE_EYE_IN_HAND:
            self.tip_badge.setText("EYE-IN-HAND")
            self.tip_badge.set_tone("accent")
        else:
            self.tip_badge.setText("EYE-TO-HAND")
            self.tip_badge.set_tone("blue")
        self.tip_title.setText(info["title"])
        for label, text in zip(self.tip_labels, info["items"]):
            label.setText(
                f"<span style='color:{theme.ACCENT}'>•</span>&nbsp; {text}"
            )

    def _offer_demo_hint(self) -> None:
        if self.state.dataset is None:
            self.show_toast("没有数据？可在数据集卡片中载入内置示例", "warn", 3200)

    def set_footer(self, text: str, tone: str = "neutral") -> None:
        color = {
            "neutral": theme.MUTED,
            "good": theme.GREEN,
            "warn": theme.AMBER,
            "bad": theme.RED,
            "accent": theme.ACCENT,
        }.get(tone, theme.MUTED)
        self.footer_status.setText(text)
        self.footer_status.setStyleSheet(f"color: {color}; font-size: 10px;")

    def show_toast(self, text: str, tone: str = "good", duration: int = 2600) -> None:
        self.toast.show_message(text, tone, duration)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toast") and self.toast.isVisible():
            parent = self.toast.parentWidget()
            if parent:
                self.toast.move(
                    (parent.width() - self.toast.width()) // 2,
                    parent.height() - self.toast.height() - 46,
                )
