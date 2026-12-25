"""Offline tests for the read-only intrinsics workflow."""
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox, QAbstractSpinBox
from handeye_studio.core.hardware import CameraDevice
from handeye_studio.core.intrinsics import default_intrinsics_dir
from handeye_studio.ui.capture_dialog import CaptureDialog
from handeye_studio.ui.main_window import MainWindow


@pytest.fixture(scope="module")
def qt():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qt, tmp_path):
    w = MainWindow()
    w.data_page.project_root = tmp_path
    yield w
    w.close()
    w.deleteLater()


def write_model(root, width=960):
    directory = default_intrinsics_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / "camera.json"
    file.write_text(json.dumps({
        "camera": {"name": "Test Camera", "path": "/dev/video42", "backend": "uvc"},
        "width": width, "height": 720, "fx": 700.1234567, "fy": 700,
        "cx": 480, "cy": 360, "distortion_coefficients": [0] * 5,
        "reprojection_rms_px": 0.25,
    }))
    return file


def make_dataset(root, camera):
    demo = ROOT / "datasets/demo_eye_in_hand"
    doc = json.loads((demo / "capture.json").read_text())
    doc["camera"] = camera
    doc["image_dir"] = str(demo)
    path = root / "capture.json"
    path.write_text(json.dumps(doc))
    return path


def test_missing_then_import(window, tmp_path):
    page = window.data_page
    assert not page.findChildren(QAbstractSpinBox)
    window.load_dataset_path(ROOT / "datasets/demo_eye_in_hand")
    assert page.intrinsics_payload()["source"] == "dataset"
    window.load_dataset_path(make_dataset(tmp_path, {}))
    assert window.state.K is None and not window.state.detections_done
    assert not window.solve_calibration(False)
    model = write_model(tmp_path)
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(model), "")):
        page.import_btn.click()
    assert window.state.detections_done and window.state.K[0, 0] == 700.1234567
    assert page.intr_details.isHidden()
    page.details_toggle.click()
    assert not page.intr_details.isHidden()
    assert "0.250 px" in page.intr_summary.text()
    write_model(tmp_path, width=1280)
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(model), "")), \
            patch.object(QMessageBox, "warning") as warn:
        page.import_btn.click()
        warn.assert_called_once()
    assert page.intrinsics_payload()["width"] == 960
    assert window.solve_calibration(False)


def test_dataset_match(window, tmp_path):
    write_model(tmp_path)
    window.load_dataset_path(make_dataset(tmp_path, {"serial": "/dev/video42"}))
    assert window.data_page.intrinsics_payload()["source"] == "saved"
    window.load_dataset_path(make_dataset(tmp_path, {"serial": "/dev/video43"}))
    assert not window.data_page.intrinsics_payload()["ready"]
    window.load_dataset_path(make_dataset(tmp_path, {
        "width": 640, "height": 480, "fx": 600, "fy": 600, "cx": 320, "cy": 240,
        "distortion_coefficients": [0] * 5
    }))
    assert any("分辨率" in warning for warning in window.state.dataset.warnings)
    assert not window.state.can_solve()
    assert window.state.K is None


def test_capture_auto_match(window, tmp_path):
    from handeye_studio.core.boards import BoardSpec

    write_model(tmp_path)
    device = CameraDevice("test", "Test Camera", backend="uvc", path="/dev/video42",
                          resolutions=[(960, 720), (640, 480)])
    with patch("handeye_studio.ui.capture_dialog.list_cameras_for_backend",
               side_effect=lambda backend: [device] if backend == "uvc" else []):
        dialog = CaptureDialog(window, mode=window.state.mode, board=BoardSpec(),
                               project_root=tmp_path)
        assert dialog.intrinsics_source == "saved"
        assert dialog.camera_button.isEnabled()
        dialog.camera_resolution.setCurrentIndex(1)
        assert not dialog.camera_button.isEnabled()
        dialog.camera_resolution.setCurrentIndex(0)
        assert dialog.camera_button.isEnabled()
        dialog.close()


def test_four_step_navigation(window):
    page = window.data_page
    assert page.intr_status.text() == "待获取"
    window.load_dataset_path(ROOT / "datasets/demo_eye_in_hand")
    assert page.intr_status.text() == "已加载"
    window.step_detect.clicked.emit(3)
    assert window.pages.currentWidget() is window.detect_page
    with patch("handeye_studio.ui.main_window.CaptureDialog") as capture:
        capture.return_value.exec_.return_value = 0
        capture.return_value.session = None
        window.step_capture.clicked.emit(2)
        capture.return_value.exec_.assert_called_once()
    assert window.step_detect.property("active")
    assert not window.step_capture.property("active")
    window.step_results.clicked.emit(4)
    assert window.state.run is not None
    assert window.pages.currentWidget() is window.results_page
    window.step_data.clicked.emit(1)
    assert window.pages.currentWidget() is page


def test_hotplug_and_dataset_isolation(window, tmp_path):
    import numpy as np
    from handeye_studio.core.camera_probe import describe
    from handeye_studio.core.intrinsics import load_saved_intrinsics

    page = window.data_page
    profiles = {(1280, 720): (910, 910, 647, 370, np.zeros(5)),
                (640, 480): (606, 606, 325, 246, np.zeros(5))}
    rs = describe(CameraDevice("RS-1", "RGB", resolutions=list(profiles)), profiles, [])
    device = CameraDevice("test", "Test Camera", backend="uvc", path="/dev/video42",
                          resolutions=[(960, 720), (640, 480)])
    uvc = describe(device, {}, [load_saved_intrinsics(write_model(tmp_path))])
    page.update_cameras([rs, uvc], [])
    assert page.intrinsics_payload()["source"] == "factory"
    assert page.camera_selection()["size"] == (1280, 720)
    page.size_choice.setCurrentIndex(1)
    assert page.intrinsics_payload()["K"][0, 0] == 606
    page.camera_choice.setCurrentIndex(1)
    assert page.intrinsics_payload()["source"] == "saved"
    assert page.camera_selection()["size"] == (960, 720)
    page.size_choice.setCurrentIndex(1)
    assert not page.intrinsics_payload()["ready"]
    page.update_cameras([], [])
    assert page.camera_selection() is None
    page.update_cameras([rs], [])
    assert page.intrinsics_payload()["ready"]
    page.update_cameras([], [])
    assert not page.intrinsics_payload()["ready"]
    page.update_cameras([rs], [])
    window.load_dataset_path(ROOT / "datasets/demo_eye_in_hand")
    page.update_cameras([], [])
    assert page.intrinsics_payload()["source"] == "dataset"
    assert window.state.can_solve()


def test_persistent_uvc_match(tmp_path):
    from handeye_studio.core.intrinsics import match_saved, load_saved_intrinsics
    record = load_saved_intrinsics(write_model(tmp_path))
    record.payload["camera"]["uvc_id"] = "stable"
    with patch("handeye_studio.core.intrinsics.uvc_identity", return_value="stable"):
        assert match_saved([record], "uvc", "/dev/video12", (960, 720), live_name="Test Camera")
    with patch("handeye_studio.core.intrinsics.uvc_identity", return_value="other"):
        assert not match_saved([record], "uvc", "/dev/video42", (960, 720), live_name="Test Camera")


def test_live_local_priority_and_manual_override(window, tmp_path):
    import numpy as np
    from handeye_studio.core.camera_probe import describe
    from handeye_studio.core.intrinsics import load_saved_intrinsics

    page = window.data_page
    device = CameraDevice("test", "Test Camera", backend="uvc", path="/dev/video42",
                          resolutions=[(960, 720)])
    model = load_saved_intrinsics(write_model(tmp_path))
    profile = describe(device, {(960, 720): (910, 910, 480, 360, np.zeros(5))}, [model])
    page.update_cameras([profile], [])
    assert page.intrinsics_payload()["source"] == "saved"
    K = model.K.copy()
    K[0, 0] = 705
    page.set_intrinsics(K, model.dist, 960, 720, source="json", meta=model.camera_meta())
    page.update_cameras([profile], [])
    assert page.intrinsics_payload()["K"][0, 0] == 705
    page.update_cameras([], [])
    assert not page.intrinsics_payload()["ready"]


def test_camera_dialog_waits_for_probe(window, qt):
    monitor = window.camera_monitor
    window.show()
    monitor.running = True
    events = []
    def open_dialog():
        events.append((monitor.running, monitor.dialog_active, monitor.paused()))
        monitor.poll()
        assert not monitor.running
    monitor.open_dialog(open_dialog)
    monitor.open_dialog(open_dialog)
    assert events == []
    monitor.finished(0)
    qt.processEvents()
    assert events == [(False, True, True)]
    assert not monitor.dialog_active


def test_sdk_rebinding_does_not_trigger_scans(tmp_path, monkeypatch):
    from handeye_studio.ui.camera_monitor import fingerprint
    devnum = tmp_path / "devnum"
    video = tmp_path / "video2"
    devnum.write_text("4")
    def nodes(path, pattern):
        if "devnum" in pattern:
            return [devnum]
        return [] if pattern.endswith("json") else [video]
    monkeypatch.setattr(Path, "glob", nodes)
    before = fingerprint(tmp_path)
    video.touch()
    assert fingerprint(tmp_path) == before
    devnum.write_text("5")
    assert fingerprint(tmp_path) != before


def test_robot_capture_and_zero_g(window, tmp_path, monkeypatch):
    import cv2
    from unittest.mock import Mock
    from handeye_studio.ui import capture_dialog as ui
    from handeye_studio.core.dataset import load_dataset
    from handeye_studio.core.hardware import CameraIntrinsics

    robot = Mock(port="test-port")
    robot.read_tcp.return_value = [0.1, 0.2, 0.3, 0., 0., 0.]
    monkeypatch.setattr(ui, "LiteArmRobot", lambda: robot)
    monkeypatch.setattr(ui, "litearm_available", lambda: True)
    monkeypatch.setattr(ui, "find_litearm_port", lambda: "test-port")
    monkeypatch.setattr(ui, "list_cameras_for_backend", lambda backend: [])
    d = CaptureDialog(window, mode=window.state.mode, board=ui.BoardSpec(), project_root=tmp_path)
    assert not d.zero_g_check.isEnabled()
    d.robot_button.click()
    robot.connect.assert_called_once_with(None)
    assert d.pose_pos.text() != "—" and d.zero_g_check.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.No)
    d.zero_g_check.click()
    robot.zero_g_start.assert_not_called()
    assert not d.zero_g_check.isChecked()
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    d.zero_g_check.click()
    robot.zero_g_start.assert_called_once()
    assert d.zero_g_check.text() == "关闭零重力" and d.zero_g_check.isChecked()
    d.zero_g_check.click()
    robot.zero_g_stop.assert_called_once()
    assert d.zero_g_check.text().startswith("启动零重力") and not d.zero_g_check.isChecked()
    dataset = load_dataset(ROOT / "datasets/demo_eye_in_hand")
    K = dataset.K
    d._camera_info = CameraIntrinsics("demo", "demo", dataset.width, dataset.height,
        30, K[0,0], K[1,1], K[0,2], K[1,2], "user", dataset.dist.tolist(), K, dataset.dist)
    d._camera_connected = True
    d._camera_worker = Mock()
    monkeypatch.setattr(d, "_current_backend", lambda: "realsense")
    d._latest_frame = cv2.imread(str(dataset.samples[0].image_path))
    d._latest_obs = ui.detect_board(d._latest_frame, dataset.board, K, dataset.dist)
    d._update_actions()
    assert d.capture_button.isEnabled()
    d.capture_button.click()
    assert d.session.count == 1
    assert (d._session_folder / "capture.json").exists()
    d._camera_worker = None
    d._camera_connected = False
    d.zero_g_check.click()
    d.robot_button.click()
    robot.disconnect.assert_called_once()
    assert not d.zero_g_check.isChecked() and not d.capture_button.isEnabled()
    d.close()


def test_factory_details(window):
    import numpy as np
    from handeye_studio.core.camera_probe import describe
    dev = CameraDevice("test-ob", "Orbbec", backend="orbbec", resolutions=[(640, 480)])
    metadata = dict(original="brown_conrady_k6", status="直接使用", roundtrip_px=.00003)
    profiles = {(640, 480): (480, 480, 320, 240, np.arange(8)*.001, metadata)}
    page = window.data_page
    page.update_cameras([describe(dev, profiles, [])], [])
    assert page.intrinsics_payload()["dist"].size == 8
    assert "brown_conrady_k6" in page.intr_details.text()
    assert "往返偏差" in page.intr_details.text()


def test_factory_warning_blocks_ready_state(window):
    from handeye_studio.core.camera_probe import describe
    dev = CameraDevice("test-ob", "Orbbec", backend="orbbec", resolutions=[(640, 480)])
    page = window.data_page
    page.update_cameras([describe(dev, {(640, 480): "畸变转换未通过"}, [])], [])
    assert page.intr_summary.text() == "畸变转换未通过"
    assert not page.intrinsics_payload()["ready"]
