"""Reusable threaded camera acquisition for RealSense and generic UVC."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
from PyQt5.QtCore import QThread, pyqtSignal

from ..core.hardware import (
    CameraDevice,
    CameraIntrinsics,
    OrbbecCamera,
    RealSenseCamera,
    UvcCamera,
)


def _dummy_intrinsics(width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    f = max(width, height) * 1.2
    K = np.array(
        [[f, 0.0, (width - 1) / 2.0], [0.0, f, (height - 1) / 2.0], [0.0, 0.0, 1.0]],
        dtype=float,
    )
    return K, np.zeros(5, dtype=float)


class CameraWorker(QThread):
    """Own one camera pipeline off the GUI thread.

    For UVC cameras ``K``/``dist`` must be supplied by the caller; otherwise a
    synthetic guess is emitted so the stream can still be used for intrinsic
    calibration (where intrinsics are solved, not consumed).
    """

    cameraOpened = pyqtSignal(object)
    frameReady = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        backend: str,
        device: CameraDevice | str,
        width: int,
        height: int,
        fps: int,
        *,
        K: np.ndarray | None = None,
        dist: np.ndarray | None = None,
        intrinsics_size: tuple[int, int] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.backend = backend
        self.device = device
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.K = None if K is None else np.asarray(K, dtype=float).copy()
        self.dist = None if dist is None else np.asarray(dist, dtype=float).copy()
        self.intrinsics_size = intrinsics_size
        self._stop_requested = False
        self._camera: Any = None

    def stop(self) -> None:
        self._stop_requested = True
        if not self.wait(4500):
            # V4L2 read() can block indefinitely on a marginal USB link.  Do
            # not let the dialog be destroyed with a live QThread.
            self.terminate()
            self.wait(1500)

    def run(self) -> None:
        try:
            if self.backend in ("realsense", "orbbec"):
                camera = (
                    RealSenseCamera() if self.backend == "realsense" else OrbbecCamera()
                )
                serial = (
                    self.device.serial
                    if isinstance(self.device, CameraDevice)
                    else str(self.device)
                )
                info = camera.start(serial, self.width, self.height, self.fps)
                if (
                    self.K is not None
                    and self.dist is not None
                    and self.intrinsics_size == (info.width, info.height)
                ):
                    info.K = self.K
                    info.dist = self.dist
                    info.fx = float(self.K[0, 0])
                    info.fy = float(self.K[1, 1])
                    info.cx = float(self.K[0, 2])
                    info.cy = float(self.K[1, 2])
                    info.model = "user"
                    info.coeffs = self.dist.tolist()
                    info.warning = None
                self._camera = camera
            elif self.backend == "uvc":
                camera = UvcCamera()
                stream = camera.start(
                    self.device,
                    self.width,
                    self.height,
                    self.fps,
                )
                self._camera = camera
                if self.K is not None and self.dist is not None:
                    K = self.K
                    dist = self.dist
                    warning = None
                    if self.intrinsics_size not in (
                        None,
                        (stream.width, stream.height),
                    ):
                        warning = (
                            f"界面内参标定尺寸为 {self.intrinsics_size[0]}×"
                            f"{self.intrinsics_size[1]}，当前流为 "
                            f"{stream.width}×{stream.height}；请重新标定内参。"
                        )
                else:
                    K, dist = _dummy_intrinsics(stream.width, stream.height)
                    warning = (
                        "UVC 相机没有出厂内参，当前使用临时内参。"
                        "请先在数据页完成相机内参标定。"
                    )
                name = (
                    self.device.name
                    if isinstance(self.device, CameraDevice)
                    else stream.name
                )
                info = CameraIntrinsics(
                    serial=stream.path,
                    name=name,
                    width=stream.width,
                    height=stream.height,
                    fps=stream.fps,
                    fx=float(K[0, 0]),
                    fy=float(K[1, 1]),
                    cx=float(K[0, 2]),
                    cy=float(K[1, 2]),
                    model="uvc",
                    coeffs=[float(v) for v in np.asarray(dist).reshape(-1)],
                    K=K,
                    dist=dist,
                    warning=warning,
                )
            else:
                raise RuntimeError(f"未知相机后端 {self.backend!r}")

            if self._stop_requested:
                return
            self.cameraOpened.emit(info)
            consecutive_timeouts = 0
            next_emit = 0.0
            while not self._stop_requested:
                frame = self._camera.read(timeout_ms=800)
                now = time.monotonic()
                if frame is None:
                    consecutive_timeouts += 1
                    if consecutive_timeouts >= 6:
                        raise RuntimeError("连续多帧超时，相机可能已断开")
                    continue
                consecutive_timeouts = 0
                if now >= next_emit:
                    self.frameReady.emit(frame)
                    next_emit = now + 1.0 / 15.0
                self.msleep(1)
        except Exception as exc:  # noqa: BLE001
            if not self._stop_requested:
                self.failed.emit(str(exc))
        finally:
            camera = self._camera
            self._camera = None
            if camera is not None:
                try:
                    camera.stop()
                except Exception:
                    pass
