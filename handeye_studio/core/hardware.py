"""Optional live hardware adapters for RealSense, generic UVC cameras and LiteArm.

Neither dependency is imported at application start.  Missing packages are
reported as :class:`HardwareUnavailable` so the dataset workflow keeps working.
The robot adapter is read-only: it can read ``get_tcp`` and optionally enable
the SDK's compliant zero-g mode, but never sends a motion command.
"""

from __future__ import annotations

import fcntl
import math
import os
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .geometry import make_T, rpy_to_R


class HardwareUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# RealSense
# ---------------------------------------------------------------------------

_rs: Any = None
_rs_error: str | None = None


def _import_rs():
    global _rs, _rs_error
    if _rs is not None:
        return _rs
    try:
        import pyrealsense2 as rs  # type: ignore

        _rs = rs
        return rs
    except Exception as exc:  # noqa: BLE001
        _rs_error = str(exc)
        raise HardwareUnavailable(
            "未安装 pyrealsense2。请执行：\n"
            "  /usr/bin/python3 -m pip install pyrealsense2\n"
            "并确认 RealSense USB3 连接与 udev 规则。"
        ) from exc


def realsense_available() -> bool:
    try:
        _import_rs()
        return True
    except HardwareUnavailable:
        return False


@dataclass
class CameraDevice:
    serial: str
    name: str
    firmware: str = ""
    usb: str = ""
    backend: str = "realsense"
    path: str = ""
    formats: list[str] = field(default_factory=list)
    resolutions: list[tuple[int, int]] = field(default_factory=list)
    preferred_format: str = ""

    def identifier(self) -> str:
        return self.path if self.backend == "uvc" else self.serial

    def label(self) -> str:
        if self.backend == "uvc":
            return f"{self.name} · {self.path}"
        extras = " · ".join(v for v in (self.name, self.usb) if v)
        return f"{extras}  [{self.serial}]" if extras else self.serial


def _device_info(dev: Any, rs: Any, key: Any) -> str:
    try:
        return str(dev.get_info(key))
    except Exception:  # noqa: BLE001
        return ""


def list_cameras() -> list[CameraDevice]:
    rs = _import_rs()
    out: list[CameraDevice] = []
    for dev in rs.context().query_devices():
        serial = _device_info(dev, rs, rs.camera_info.serial_number)
        if not serial:
            continue
        out.append(
            CameraDevice(
                serial=serial,
                name=_device_info(dev, rs, rs.camera_info.name) or "RealSense",
                firmware=_device_info(dev, rs, rs.camera_info.firmware_version),
                usb=_device_info(dev, rs, rs.camera_info.usb_type_descriptor),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Generic USB / UVC cameras (V4L2)
# ---------------------------------------------------------------------------

VIDIOC_QUERYCAP = 0x80685600
VIDIOC_ENUM_FMT = 0xC0405602
VIDIOC_ENUM_FRAMESIZES = 0xC02C564A
V4L2_CAP_VIDEO_CAPTURE = 0x00000001
V4L2_FMT_DESC = "III32sII12s"
V4L2_CAP_DESC = "16s32s32sIII12s"
V4L2_FRMSIZE_DESC = "III24s8s"

COLOR_FOURCCS = {
    "MJPG": 30,
    "YUYV": 20,
    "UYVY": 18,
    "RGB3": 15,
    "BGR3": 15,
    "RGB4": 15,
    "BGR4": 15,
    "NV12": 10,
    "YU12": 10,
}


def _fourcc_int(value: str) -> int:
    raw = value.encode("ascii", errors="replace")[:4].ljust(4, b"\0")
    return raw[0] | (raw[1] << 8) | (raw[2] << 16) | (raw[3] << 24)


def _fourcc_str(value: int) -> str:
    return bytes(
        [(value >> (8 * i)) & 0xFF for i in range(4)]
    ).decode("ascii", errors="replace").strip("\x00")


def _v4l2_formats(fd: int) -> list[str]:
    out: list[str] = []
    for index in range(32):
        buf = bytearray(
            struct.pack(V4L2_FMT_DESC, index, 1, 0, b"", 0, 0, b"\0" * 12)
        )
        try:
            fcntl.ioctl(fd, VIDIOC_ENUM_FMT, buf)
        except OSError:
            break
        values = struct.unpack(V4L2_FMT_DESC, buf)
        name = _fourcc_str(values[4])
        if name:
            out.append(name)
    return out


def _v4l2_sizes(fd: int, pixel_format: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    code = _fourcc_int(pixel_format)
    for index in range(32):
        buf = bytearray(
            struct.pack(
                V4L2_FRMSIZE_DESC, index, code, 0, b"\0" * 24, b"\0" * 8
            )
        )
        try:
            fcntl.ioctl(fd, VIDIOC_ENUM_FRAMESIZES, buf)
        except OSError:
            break
        values = struct.unpack(V4L2_FRMSIZE_DESC, buf)
        kind = values[2]
        if kind == 1:  # discrete
            w, h = struct.unpack_from("<II", values[3])
            if w and h:
                out.append((int(w), int(h)))
        elif kind == 2:  # stepwise
            min_w, max_w, step_w, min_h, max_h, step_h = struct.unpack_from(
                "<IIIIII", values[3]
            )
            if min_w and min_h and max_w and max_h:
                candidates = {
                    (int(min_w), int(min_h)),
                    (int(max_w), int(max_h)),
                    (int((min_w + max_w) // 2), int((min_h + max_h) // 2)),
                    (640, 480),
                    (1280, 720),
                }
                for w, h in sorted(candidates):
                    if (
                        min_w <= w <= max_w
                        and min_h <= h <= max_h
                        and (w - min_w) % max(1, step_w) == 0
                        and (h - min_h) % max(1, step_h) == 0
                    ):
                        out.append((int(w), int(h)))
    return sorted(set(out), key=lambda wh: (wh[0] * wh[1], wh))


def _v4l2_probe(path: str) -> dict[str, Any] | None:
    try:
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    except OSError:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            return None
    try:
        cap_buf = bytearray(struct.pack(V4L2_CAP_DESC, b"", b"", b"", 0, 0, 0, b"\0" * 12))
        try:
            fcntl.ioctl(fd, VIDIOC_QUERYCAP, cap_buf)
        except OSError:
            return None
        caps = struct.unpack(V4L2_CAP_DESC, cap_buf)
        capabilities = caps[4] | caps[5]
        if not (capabilities & V4L2_CAP_VIDEO_CAPTURE):
            return None
        card = caps[1].split(b"\0", 1)[0].decode(errors="replace").strip()
        bus_info = caps[2].split(b"\0", 1)[0].decode(errors="replace").strip()
        formats = [f for f in _v4l2_formats(fd) if f in COLOR_FOURCCS]
        if not formats:
            return None
        preferred = "MJPG" if "MJPG" in formats else next(
            (f for f in ("YUYV", "UYVY", "RGB3", "BGR3", "NV12") if f in formats),
            formats[0],
        )
        resolutions = _v4l2_sizes(fd, preferred)
        return {
            "path": path,
            "name": card or Path(path).name,
            "bus_info": bus_info,
            "capabilities": capabilities,
            "formats": formats,
            "preferred_format": preferred,
            "resolutions": resolutions,
        }
    finally:
        os.close(fd)


def list_uvc_cameras() -> list[CameraDevice]:
    """Enumerate color-capable V4L2 nodes, one entry per physical camera."""
    nodes: list[dict[str, Any]] = []
    for path in sorted(
        Path("/dev").glob("video*"),
        key=lambda p: int(p.name[5:]) if p.name[5:].isdigit() else 9999,
    ):
        info = _v4l2_probe(str(path))
        if info is not None:
            nodes.append(info)
    groups: dict[str, list[dict[str, Any]]] = {}
    for info in nodes:
        key = info["bus_info"] or info["name"]
        groups.setdefault(key, []).append(info)
    devices: list[CameraDevice] = []
    for group in groups.values():
        chosen = max(
            group,
            key=lambda info: (
                100 if info["preferred_format"] == "MJPG" else 0,
                len(info["resolutions"]),
                -int(Path(info["path"]).name[5:] or 0),
            ),
        )
        name = chosen["name"].split(":")[0].strip() or chosen["name"]
        devices.append(
            CameraDevice(
                serial="",
                name=name,
                usb=chosen["bus_info"],
                backend="uvc",
                path=chosen["path"],
                formats=chosen["formats"],
                resolutions=chosen["resolutions"],
                preferred_format=chosen["preferred_format"],
            )
        )
    return sorted(devices, key=lambda d: d.path)


def preferred_resolution(
    sizes: list[tuple[int, int]],
) -> tuple[int, int] | None:
    """Pick a conventional preview/calibration resolution when available."""
    if not sizes:
        return None
    for candidate in ((1280, 720), (848, 480), (640, 480), (1280, 800)):
        if candidate in sizes:
            return candidate
    return sorted(sizes, key=lambda wh: (wh[0] * wh[1], wh))[0]


def list_cameras_for_backend(backend: str) -> list[CameraDevice]:
    if backend == "realsense":
        return list_cameras()
    if backend == "uvc":
        return list_uvc_cameras()
    if backend == "orbbec":
        return list_orbbec_cameras()
    return []


@dataclass
class UvcStreamInfo:
    path: str
    name: str
    width: int
    height: int
    fps: int
    pixel_format: str


class UvcCamera:
    """OpenCV V4L2 capture wrapper for a normal USB/UVC camera."""

    def __init__(self) -> None:
        self._cap: cv2.VideoCapture | None = None
        self.info: UvcStreamInfo | None = None

    def start(
        self,
        device: CameraDevice | str,
        width: int,
        height: int,
        fps: int,
        pixel_format: str | None = None,
    ) -> UvcStreamInfo:
        self.stop()
        if isinstance(device, CameraDevice):
            path = device.path
            name = device.name
            fourcc = pixel_format or device.preferred_format
        else:
            path = str(device)
            name = Path(path).stem
            fourcc = pixel_format or ""
        cap = cv2.VideoCapture(path, cv2.CAP_V4L2)
        if not cap.isOpened():
            raise RuntimeError(f"无法打开 UVC 相机 {path}")
        try:
            if fourcc:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(width))
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(height))
            cap.set(cv2.CAP_PROP_FPS, int(fps))
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            actual_w = int(round(cap.get(cv2.CAP_PROP_FRAME_WIDTH)))
            actual_h = int(round(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
            actual_fps = int(round(cap.get(cv2.CAP_PROP_FPS))) or int(fps)
            if actual_w and actual_h and (actual_w != width or actual_h != height):
                raise RuntimeError(
                    f"UVC 相机不支持 {width}×{height}，实际为 {actual_w}×{actual_h}"
                )
            frame = None
            for _ in range(12):
                ok, candidate = cap.read()
                if ok and candidate is not None:
                    frame = candidate
                    break
            if frame is None:
                raise RuntimeError(f"UVC 相机 {path} 没有返回图像帧")
            info = UvcStreamInfo(
                path=path,
                name=name,
                width=int(actual_w or frame.shape[1]),
                height=int(actual_h or frame.shape[0]),
                fps=int(actual_fps),
                pixel_format=fourcc,
            )
            self._cap = cap
            self.info = info
            return info
        except Exception:
            cap.release()
            raise

    def read(self, timeout_ms: int = 1000) -> np.ndarray | None:
        if self._cap is None:
            raise RuntimeError("UVC 相机尚未连接")
        ok, frame = self._cap.read()
        if not ok or frame is None:
            raise RuntimeError("UVC 相机读帧失败")
        return frame

    def stop(self) -> None:
        cap = self._cap
        self._cap = None
        self.info = None
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass


def _distortion_name(rs: Any, model: Any) -> str:
    for name in (
        "none",
        "brown_conrady",
        "modified_brown_conrady",
        "inverse_brown_conrady",
        "kannala_brandt",
        "ftheta",
    ):
        value = getattr(rs.distortion, name, None)
        if value is not None and model == value:
            return name
    return str(model)


# Numerical agreement with SDK rays, not a physical accuracy guarantee.
_MAX_FIT_ERROR_PX = 0.1
_BROWN = {"brown_conrady", "brown_conrady_k6", "modified_brown_conrady", "inverse_brown_conrady"}
_MODEL_ERRORS = (ValueError, RuntimeError, TypeError, AttributeError, cv2.error, np.linalg.LinAlgError)


def _grid(intr, cx, cy):
    if (intr.width < 2 or intr.height < 2 or intr.fx <= 0 or intr.fy <= 0
            or not np.isfinite([intr.fx, intr.fy, cx, cy]).all()):
        raise ValueError("相机分辨率或焦距无效")
    K = np.array([[intr.fx, 0., cx], [0., intr.fy, cy], [0., 0., 1.]])
    pixels = np.mgrid[0:intr.width-1:101j, 0:intr.height-1:77j].reshape(2, -1).T.copy()
    return K, pixels


def _fit_brown(K, rays, pixels, details):
    """Fit on alternate samples, then check the entire grid including held-out points."""
    if (rays.shape != (len(pixels), 3) or not np.isfinite(rays).all()
            or np.any(rays[:, 2] <= 0) or not np.isfinite(pixels).all()):
        raise ValueError("无效的投影坐标")

    def project(dist):
        return cv2.projectPoints(rays, np.zeros(3), np.zeros(3), K, dist)[0].reshape(-1, 2)

    # With fixed rays and K, the five Brown terms are linear in k1,k2,p1,p2,k3.
    base = project(np.zeros(5))
    terms = np.stack([project(unit) - base for unit in np.eye(5)], axis=-1)
    if not np.isfinite(terms).all():
        raise ValueError("投影无效")
    dist, _, rank, _ = np.linalg.lstsq(
        terms[::2].reshape(-1, 5), (pixels - base)[::2].ravel(), rcond=None
    )
    # Include the fitting pixels as well, so the four corners are checked.
    error = np.linalg.norm(project(dist) - pixels, axis=1)
    if rank != 5 or not np.isfinite(error).all() or error.max() > _MAX_FIT_ERROR_PX:
        raise ValueError("转换未通过全画面像素误差检查")
    details.update(status="已验证", max_px=float(error.max()))
    return dist


def _rays(K, pixels):
    return np.column_stack(((pixels - K[:2, 2]) / K.diagonal()[:2], np.ones(len(pixels))))


def _rs_distortion(rs: Any, intr: Any, details=None) -> tuple[np.ndarray, str | None]:
    """Return OpenCV coefficients or a warning allowing calibration preview only."""
    model = _distortion_name(rs, intr.model)
    details = {} if details is None else details
    details.update(original=model, status="直接使用")
    try:
        coeffs = np.asarray(intr.coeffs, dtype=float)
        if coeffs.shape != (5,) or not np.isfinite(coeffs).all():
            raise ValueError("畸变系数无效")
        if model == "none":
            details.update(status="无需校正")
            return np.zeros(5), None
        if model not in _BROWN:
            raise ValueError("不支持此畸变模型")
        if model == "brown_conrady" or not coeffs.any():
            return coeffs, None
        K, pixels = _grid(intr, intr.ppx, intr.ppy)
        if model == "inverse_brown_conrady":
            rays = np.asarray([rs.rs2_deproject_pixel_to_point(intr, uv, 1.)
                               for uv in pixels.tolist()], dtype=float)
        elif model == "modified_brown_conrady":
            # RealSense only supports forward projection for this model.
            rays = _rays(K, pixels)
            pixels = np.asarray([rs.rs2_project_point_to_pixel(intr, pt)
                                 for pt in rays.tolist()], dtype=float)
        else:
            raise ValueError("不支持此畸变模型")
        return _fit_brown(K, rays, pixels, details), None
    except _MODEL_ERRORS as exc:
        details["status"] = "未通过"
        return np.zeros(5), f"RealSense {model} 出厂内参不可用（{exc}）。请标定或加载匹配的内参。"


def _ob_distortion(profile, intr, name, details):
    """Use the selected color profile. A device-wide IR rectify flag is insufficient."""
    try:
        if (intr.width, intr.height) != (profile.get_width(), profile.get_height()):
            raise ValueError("内参与彩色流分辨率不符")
        K, pixels = _grid(intr, intr.cx, intr.cy)
        if "gemini 305" in name.lower():
            # Preserve the previously supported on-device rectified RGB stream.
            details.update(original="Gemini 305", status="按已校正彩色流处理")
            return np.zeros(5), None
        d = profile.get_distortion()
        model = str(getattr(d.model, "name", d.model)).split(".")[-1].lower()
        details.update(original=model, status="直接使用")
        if model == "none":
            details.update(status="无需校正")
            return np.zeros(5), None
        if model not in _BROWN:
            raise ValueError(f"不支持畸变模型 {model}")
        coeffs = np.array([d.k1, d.k2, d.p1, d.p2, d.k3, d.k4, d.k5, d.k6], dtype=float)
        if not np.isfinite(coeffs).all():
            raise ValueError("畸变系数无效")
        if model in ("brown_conrady", "brown_conrady_k6"):
            dist = coeffs if model.endswith("_k6") or coeffs[5:].any() else coeffs[:5]
            # Reject singular or non-invertible projections over the image.
            uv = cv2.undistortPointsIter(pixels[:, None], K, dist, None, None,
                                         (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 30, 1e-8))
            rays = np.column_stack((uv.reshape(-1, 2), np.ones(len(uv))))
            projected = cv2.projectPoints(rays, np.zeros(3), np.zeros(3), K, dist)[0]
            err = np.linalg.norm(projected.reshape(-1, 2) - pixels, axis=1)
            if not np.isfinite(err).all() or err.max() > _MAX_FIT_ERROR_PX:
                raise ValueError("投影往返检查失败")
            details.update(status="直接使用，往返检查通过", roundtrip_px=float(err.max()))
            return dist, None
        if coeffs[5:].any():
            raise ValueError("非标准高阶系数组合")
        rays = _rays(K, pixels)
        if model == "inverse_brown_conrady":
            # Inverse Brown maps distorted normalized image points to ideal rays.
            undist = cv2.projectPoints(rays, np.zeros(3), np.zeros(3), np.eye(3), coeffs[:5])[0]
            rays[:, :2] = undist.reshape(-1, 2)
        else:
            # Modified Brown applies tangential offsets after radial distortion.
            x, y = rays[:, :2].T
            r2 = x*x + y*y
            f = 1 + r2*(d.k1 + r2*(d.k2 + r2*d.k3))
            u, v = x*f, y*f
            xy = np.column_stack((u + 2*d.p1*u*v + d.p2*(r2 + 2*u*u),
                                  v + 2*d.p2*u*v + d.p1*(r2 + 2*v*v)))
            pixels = xy * K.diagonal()[:2] + K[:2, 2]
        return _fit_brown(K, rays, pixels, details), None
    except _MODEL_ERRORS as exc:
        details["status"] = "未通过"
        return np.zeros(5), f"Orbbec 出厂内参不可用（{exc}）。请标定或加载匹配的内参。"


@dataclass
class CameraIntrinsics:
    serial: str
    name: str
    width: int
    height: int
    fps: int
    fx: float
    fy: float
    cx: float
    cy: float
    model: str
    coeffs: list[float]
    K: np.ndarray
    dist: np.ndarray
    warning: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "serial": self.serial,
            "name": self.name,
            "width": int(self.width),
            "height": int(self.height),
            "fps": int(self.fps),
            "fx": float(self.fx),
            "fy": float(self.fy),
            "cx": float(self.cx),
            "cy": float(self.cy),
            "model": self.model,
            "coeffs": [float(v) for v in self.coeffs],
            "intrinsic_matrix": self.K.tolist(),
            "distortion_coefficients": [float(v) for v in self.dist],
        }

    def describe(self) -> str:
        return (
            f"{self.width}×{self.height} @ {self.fps}fps · "
            f"fx {self.fx:.1f}  fy {self.fy:.1f}"
        )


class RealSenseCamera:
    """Small wrapper around a RealSense color stream."""

    def __init__(self) -> None:
        self._pipeline: Any = None
        self._profile: Any = None
        self.intrinsics: CameraIntrinsics | None = None

    def start(self, serial: str, width: int, height: int, fps: int) -> CameraIntrinsics:
        rs = _import_rs()
        self.stop()
        pipeline = rs.pipeline()
        config = rs.config()
        if serial:
            config.enable_device(serial)
        config.enable_stream(rs.stream.color, width, height, rs.format.bgr8, fps)
        try:
            profile = pipeline.start(config)
            color_profile = profile.get_stream(rs.stream.color).as_video_stream_profile()
            intr = color_profile.get_intrinsics()
            coeffs = [float(v) for v in intr.coeffs]
            model = _distortion_name(rs, intr.model)
            K = np.array(
                [
                    [float(intr.fx), 0.0, float(intr.ppx)],
                    [0.0, float(intr.fy), float(intr.ppy)],
                    [0.0, 0.0, 1.0],
                ],
                dtype=float,
            )
            dist, warning = _rs_distortion(rs, intr)
            name = ""
            try:
                dev = profile.get_device()
                name = str(dev.get_info(rs.camera_info.name))
            except Exception:  # noqa: BLE001
                pass
            info = CameraIntrinsics(
                serial=serial,
                name=name or "RealSense",
                width=int(intr.width),
                height=int(intr.height),
                fps=int(color_profile.fps()),
                fx=float(intr.fx),
                fy=float(intr.fy),
                cx=float(intr.ppx),
                cy=float(intr.ppy),
                model=model,
                coeffs=coeffs,
                K=K,
                dist=dist,
                warning=warning,
            )
            self._pipeline = pipeline
            self._profile = profile
            self.intrinsics = info
            # Prove that the stream actually delivers a color frame.
            frames = pipeline.wait_for_frames(timeout_ms=5000)
            if not frames.get_color_frame():
                raise RuntimeError("相机已启动但未收到彩色帧")
            return info
        except Exception:
            try:
                pipeline.stop()
            except Exception:
                pass
            self._pipeline = None
            self._profile = None
            self.intrinsics = None
            raise

    def read(self, timeout_ms: int = 1000) -> np.ndarray | None:
        if self._pipeline is None:
            raise RuntimeError("相机尚未连接")
        frames = self._pipeline.wait_for_frames(timeout_ms=timeout_ms)
        color = frames.get_color_frame()
        if not color:
            return None
        return np.asanyarray(color.get_data()).copy()

    def stop(self) -> None:
        pipeline = self._pipeline
        self._pipeline = None
        self._profile = None
        self.intrinsics = None
        if pipeline is not None:
            try:
                pipeline.stop()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Orbbec cameras (Orbbec Python SDK, e.g. Gemini 305)
# ---------------------------------------------------------------------------

_ob: Any = None
_ob_error: str | None = None
_ob_keepalive: list[Any] = []


def _import_orbbec():
    global _ob, _ob_error
    if _ob is not None:
        return _ob
    try:
        import pyorbbecsdk as ob  # type: ignore

        _ob = ob
        return ob
    except Exception as exc:  # noqa: BLE001
        _ob_error = str(exc)
        raise HardwareUnavailable(
            "未安装 pyorbbecsdk。请将 Orbbec Python SDK 安装到当前 Python 环境，"
            "并确认已安装 udev 规则（99-obsensor-libusb.rules）。"
        ) from exc


def orbbec_available() -> bool:
    try:
        _import_orbbec()
        return True
    except HardwareUnavailable:
        return False


def _orbbec_color_resolutions(ob: Any, device: Any) -> list[tuple[int, int]]:
    sizes: set[tuple[int, int]] = set()
    try:
        pipeline = ob.Pipeline(device)
        profiles = pipeline.get_stream_profile_list(ob.OBSensorType.COLOR_SENSOR)
        for index in range(profiles.get_count()):
            profile = profiles.get_stream_profile_by_index(index)
            width = int(profile.get_width())
            height = int(profile.get_height())
            if width and height:
                sizes.add((width, height))
    except Exception:  # noqa: BLE001
        pass
    return sorted(sizes, key=lambda wh: (wh[0] * wh[1], wh))


def list_orbbec_cameras() -> list[CameraDevice]:
    ob = _import_orbbec()
    context = ob.Context()
    devices = context.query_devices()
    # pyorbbecsdk returns thin wrappers around SDK objects; keep the owner
    # objects alive while they are in use or accessors fail with NULL ptr.
    _ob_keepalive[:] = [context, devices]
    out: list[CameraDevice] = []
    for index in range(devices.get_count()):
        try:
            device = devices.get_device_by_index(index)
            info = device.get_device_info()
            serial = str(info.get_serial_number() or info.get_uid() or "").strip()
            if not serial:
                continue
            resolutions = _orbbec_color_resolutions(ob, device)
            out.append(
                CameraDevice(
                    serial=serial,
                    name=str(info.get_name() or "Orbbec"),
                    firmware=str(info.get_firmware_version() or ""),
                    usb=str(info.get_connection_type() or ""),
                    backend="orbbec",
                    formats=["RGB"],
                    resolutions=resolutions or [(640, 480), (848, 530), (1280, 720)],
                    preferred_format="RGB",
                )
            )
        except Exception:  # noqa: BLE001
            continue
    return out


class OrbbecCamera:
    """Color stream wrapper around an Orbbec camera (pyorbbecsdk).

    The Gemini 305 colour stream is already undistorted on-device, so the
    OpenCV distortion coefficients are zero; the SDK-reported RGB distortion
    must not be applied on top of it.
    """

    def __init__(self) -> None:
        self._pipeline: Any = None
        self._profile: Any = None
        self._ob_refs: tuple[Any, ...] = ()
        self.intrinsics: CameraIntrinsics | None = None

    @staticmethod
    def _pick_profile(
        ob: Any, profiles: Any, width: int, height: int, fps: int
    ) -> Any:
        best: tuple[Any, Any] | None = None
        for index in range(profiles.get_count()):
            profile = profiles.get_stream_profile_by_index(index)
            pw = int(profile.get_width())
            ph = int(profile.get_height())
            if pw > width or ph > height:
                continue
            fmt_rank = 0 if profile.get_format() == ob.OBFormat.RGB else 1
            pfps = int(profile.get_fps())
            fps_rank = pfps if pfps <= fps else -pfps
            key = (pw * ph, -fmt_rank, fps_rank)
            if best is None or key > best[0]:
                best = (key, profile)
        if best is None:
            return profiles.get_default_video_stream_profile()
        return best[1]

    def start(
        self, serial: str, width: int, height: int, fps: int
    ) -> CameraIntrinsics:
        ob = _import_orbbec()
        self.stop()
        context = ob.Context()
        devices = context.query_devices()
        if not devices.get_count():
            raise RuntimeError("未发现 Orbbec 相机")
        device = None
        for index in range(devices.get_count()):
            candidate = devices.get_device_by_index(index)
            try:
                info = candidate.get_device_info()
                keys = {
                    str(info.get_serial_number() or ""),
                    str(info.get_uid() or ""),
                }
            except Exception:  # noqa: BLE001
                keys = set()
            if not serial or serial in keys:
                device = candidate
                break
        if device is None:
            raise RuntimeError("所选 Orbbec 相机不可用，请关闭其他相机程序后刷新设备。")
        self._ob_refs = (context, devices, device)
        pipeline = ob.Pipeline(device)
        try:
            profiles = pipeline.get_stream_profile_list(ob.OBSensorType.COLOR_SENSOR)
            profile = self._pick_profile(
                ob, profiles, int(width), int(height), int(fps)
            )
            config = ob.Config()
            config.enable_stream(profile)
            pipeline.start(config)
            intr = profile.get_intrinsic()
            K = np.array(
                [
                    [float(intr.fx), 0.0, float(intr.cx)],
                    [0.0, float(intr.fy), float(intr.cy)],
                    [0.0, 0.0, 1.0],
                ],
                dtype=float,
            )
            frames = pipeline.wait_for_frames(5000)
            color = None if frames is None else frames.get_color_frame()
            if color is None:
                raise RuntimeError("相机已启动但未收到彩色帧")
            name = "Orbbec"
            device_serial = str(serial or "")
            try:
                info = device.get_device_info()
                name = str(info.get_name() or "Orbbec")
                device_serial = device_serial or str(
                    info.get_serial_number() or info.get_uid() or ""
                )
            except Exception:  # noqa: BLE001
                pass
            details = {}
            dist, warning = _ob_distortion(profile, intr, name, details)
            info = CameraIntrinsics(
                serial=device_serial,
                name=name,
                width=int(profile.get_width()),
                height=int(profile.get_height()),
                fps=int(profile.get_fps()),
                fx=float(intr.fx),
                fy=float(intr.fy),
                cx=float(intr.cx),
                cy=float(intr.cy),
                model=details.get("original", "orbbec"),
                coeffs=dist.tolist(),
                K=K,
                dist=dist,
                warning=warning,
            )
            self._pipeline = pipeline
            self._profile = profile
            self.intrinsics = info
            return info
        except Exception:
            try:
                pipeline.stop()
            except Exception:  # noqa: BLE001
                pass
            self._pipeline = None
            self._profile = None
            self._ob_refs = ()
            self.intrinsics = None
            raise

    def read(self, timeout_ms: int = 1000) -> np.ndarray | None:
        if self._pipeline is None:
            raise RuntimeError("相机尚未连接")
        ob = _import_orbbec()
        frames = self._pipeline.wait_for_frames(int(timeout_ms))
        if frames is None:
            return None
        color = frames.get_color_frame()
        if color is None:
            return None
        width = int(color.get_width())
        height = int(color.get_height())
        data = np.frombuffer(color.get_data(), dtype=np.uint8)
        fmt = color.get_format()
        if fmt == ob.OBFormat.RGB:
            if data.size < width * height * 3:
                return None
            rgb = data[: width * height * 3].reshape(height, width, 3)
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        if fmt == ob.OBFormat.BGR:
            if data.size < width * height * 3:
                return None
            return data[: width * height * 3].reshape(height, width, 3).copy()
        if fmt == ob.OBFormat.MJPG:
            return cv2.imdecode(data, cv2.IMREAD_COLOR)
        return None

    def stop(self) -> None:
        pipeline = self._pipeline
        self._pipeline = None
        self._profile = None
        self._ob_refs = ()
        self.intrinsics = None
        if pipeline is not None:
            try:
                pipeline.stop()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
# LiteArm
# ---------------------------------------------------------------------------

_litearm: Any = None
_litearm_error: str | None = None


def _import_litearm():
    global _litearm, _litearm_error
    if _litearm is not None:
        return _litearm
    try:
        import litearm  # type: ignore

        _litearm = litearm
        return litearm
    except Exception as exc:  # noqa: BLE001
        _litearm_error = str(exc)
        raise HardwareUnavailable(
            "未找到 litearm SDK。请确认它安装在当前 Python 环境中，"
            "或设置 PYTHONPATH 指向 litearm-python/src。"
        ) from exc


def litearm_available() -> bool:
    try:
        _import_litearm()
        return True
    except HardwareUnavailable:
        return False


def find_litearm_port() -> str | None:
    try:
        litearm = _import_litearm()
        return litearm.find_cdc_port()
    except Exception:  # noqa: BLE001
        return None


class LiteArmRobot:
    """Read-only LiteArm handle with optional zero-gravity drag teaching."""

    def __init__(self) -> None:
        self._arm: Any = None
        self.port = ""

    @property
    def connected(self) -> bool:
        return self._arm is not None

    @property
    def zero_g_active(self) -> bool:
        if self._arm is None:
            return False
        try:
            return bool(self._arm.zero_g_active)
        except Exception:
            return False

    def connect(self, port: str | None = None) -> None:
        litearm = _import_litearm()
        self.disconnect()
        selected = (port or "").strip() or None
        try:
            arm = litearm.Arm(port=selected).connect()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"连接 LiteArm 失败：{exc}") from exc
        self._arm = arm
        self.port = str(getattr(arm, "port", "") or selected or "auto")

    def read_tcp(self, timeout: float = 0.35) -> list[float] | None:
        if self._arm is None:
            raise RuntimeError("机械臂尚未连接")
        msg = self._arm.get_tcp(timeout=timeout)
        value = getattr(msg, "value", None)
        if value is None:
            return None
        return [float(v) for v in value]

    def pose_T(self, timeout: float = 0.35) -> np.ndarray | None:
        tcp = self.read_tcp(timeout=timeout)
        if tcp is None or len(tcp) < 6:
            return None
        R = rpy_to_R(tcp[3:6])
        return make_T(R, tcp[:3])

    def zero_g_start(self) -> None:
        if self._arm is None:
            raise RuntimeError("机械臂尚未连接")
        self._arm.zero_g_start()

    def zero_g_stop(self) -> None:
        if self._arm is not None:
            try:
                self._arm.zero_g_stop(raise_on_lost=False)
            except Exception:
                pass

    def disconnect(self) -> None:
        arm = self._arm
        self._arm = None
        if arm is not None:
            try:
                arm.zero_g_stop(raise_on_lost=False)
            except Exception:
                pass
            try:
                arm.close()
            except Exception:
                pass


def format_pose(tcp: list[float] | None) -> tuple[str, str]:
    if not tcp or len(tcp) < 6:
        return "—", "—"
    pos = tcp[:3]
    rpy = [math.degrees(v) for v in tcp[3:6]]
    return (
        f"x {pos[0]: .4f}  y {pos[1]: .4f}  z {pos[2]: .4f} m",
        f"r {rpy[0]: .2f}  p {rpy[1]: .2f}  y {rpy[2]: .2f} °",
    )
