"""Watch Linux video nodes and run the optional SDKs outside the Qt event loop."""
import json
import sys
from pathlib import Path

from PyQt5.QtCore import QObject, QProcess, QTimer
from PyQt5.QtWidgets import QApplication

from ..core.intrinsics import default_intrinsics_dir


def fingerprint(root):
    # Orbbec libuvc detaches and reattaches the kernel video driver even
    # during enumeration. Watch physical USB addresses, not transient V4L nodes.
    keys = []
    for path in Path("/sys/bus/usb/devices").glob("*/devnum"):
        try:
            keys.append((str(path), path.read_text().strip()))
        except OSError:
            continue
    for path in default_intrinsics_dir(root).glob("*.json"):
        try:
            st = path.stat()
            keys.append((str(path), st.st_ino, st.st_ctime_ns))
        except OSError:
            continue
    return sorted(keys)


class CameraMonitor(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.page = window.data_page
        self.root = window.project_root
        self.last = None
        self.retried = None
        self.running = False
        self.pending = None
        self.dialog_active = False
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.root))
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.process.kill)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)
        self.page.refresh_camera.clicked.connect(self.refresh)
        QApplication.instance().aboutToQuit.connect(self.stop)
        QTimer.singleShot(100, self.poll)

    def stop(self):
        self.pending = None
        self.timer.stop()
        self.timeout.stop()
        if self.running:
            self.process.kill()
            self.process.waitForFinished(1000)

    def open_dialog(self, callback):
        # An Orbbec SDK probe temporarily claims the USB interface. Wait for
        # process exit before constructing a dialog (its constructor enumerates).
        if self.dialog_active or self.pending is not None:
            return
        if self.running:
            self.pending = callback
            self.window.set_footer("正在识别相机，完成后自动打开…")
            return
        self.dialog_active = True
        try:
            callback()
        finally:
            self.dialog_active = False

    def _resume_dialog(self):
        callback, self.pending = self.pending, None
        if callback and self.timer.isActive() and self.window.isVisible():
            self.window.set_footer("相机扫描完成")
            self.open_dialog(callback)

    def refresh(self):
        self.last = None
        self.poll()

    def paused(self):
        return (self.dialog_active or not self.timer.isActive() or not self.window.isVisible() or self.window._busy
                or self.window.state.dataset is not None or QApplication.activeModalWidget() is not None)

    def poll(self):
        if self.running or self.pending is not None or self.paused():
            return
        key = fingerprint(self.root)
        if key == self.last:
            return
        self.last = key
        self.running = True
        self.page.refresh_camera.setEnabled(False)
        self.timeout.start(8000)
        self.process.start(sys.executable, ["-m", "handeye_studio.core.camera_probe", str(self.root)])

    def failed(self, code):
        if code == QProcess.FailedToStart:
            self.finished(-1)

    def finished(self, code, *_):
        self.running = False
        self.timeout.stop()
        if self.pending is not None:
            QTimer.singleShot(0, self._resume_dialog)
        self.page.refresh_camera.setEnabled(True)
        output = bytes(self.process.readAllStandardOutput()).decode(errors="replace")
        self.process.readAllStandardError()
        if self.paused() or fingerprint(self.root) != self.last:
            self.last = None
            return
        try:
            line = next(x for x in output.splitlines() if x.startswith("HAND_EYE_PROBE="))
            result = json.loads(line.split("=", 1)[1])
        except (StopIteration, ValueError):
            result = {"cameras": [], "errors": ["相机扫描失败，请检查驱动后刷新。"]}
        self.page.update_cameras(result["cameras"], result["errors"])
        # Some USB devices publish the node before SDK enumeration is ready.
        if (result["errors"] or not result["cameras"]) and self.retried != self.last:
            self.retried = self.last
            QTimer.singleShot(1800, self.retry)

    def retry(self):
        if self.timer.isActive() and self.retried == self.last:
            self.refresh()


def select_camera(dialog, selection, device_combo):
    """Carry the explicit device and resolution to a freshly constructed dialog."""
    if not selection:
        return
    index = dialog.camera_backend.findData(selection["backend"])
    if index < 0:
        return
    dialog.camera_backend.setCurrentIndex(index)
    for i in range(device_combo.count()):
        device = device_combo.itemData(i)
        if device and device.identifier() == selection["path"]:
            device_combo.setCurrentIndex(i)
            size = selection["size"]
            combo = dialog.camera_resolution
            for j in range(combo.count()):
                if combo.itemData(j) == size:
                    combo.setCurrentIndex(j)
                    return
            if selection["backend"] == "realsense":
                combo.addItem(f"{size[0]} × {size[1]}", size)
                combo.setCurrentIndex(combo.count() - 1)
            return
