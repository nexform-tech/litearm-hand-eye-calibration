"""Camera-intrinsic calibration from planar board correspondences."""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import cv2
import numpy as np

from .boards import BoardCorrespondences, BoardSpec
from .dataset import parse_intrinsics


@dataclass
class IntrinsicResult:
    K: np.ndarray
    dist: np.ndarray
    rms_px: float
    per_view_errors: list[float]
    width: int
    height: int
    n_views: int
    rvecs: list[np.ndarray]
    tvecs: list[np.ndarray]

    @property
    def quality(self) -> str:
        if self.rms_px <= 0.35:
            return "优秀"
        if self.rms_px <= 0.7:
            return "良好"
        if self.rms_px <= 1.2:
            return "可用"
        return "偏低"


def calibrate_camera_intrinsics(
    views: Sequence[BoardCorrespondences],
    image_size: tuple[int, int],
    *,
    min_views: int = 3,
    fix_k3: bool = False,
) -> IntrinsicResult:
    """Solve a 5-parameter pinhole model from planar board views."""
    if len(views) < min_views:
        raise ValueError(f"至少需要 {min_views} 个视角，当前只有 {len(views)} 个")
    width, height = int(image_size[0]), int(image_size[1])
    if width <= 0 or height <= 0:
        raise ValueError("图像尺寸无效")
    object_points = [
        np.asarray(v.object_points, dtype=np.float32).reshape(-1, 1, 3)
        for v in views
    ]
    image_points = [
        np.asarray(v.image_points, dtype=np.float32).reshape(-1, 1, 2)
        for v in views
    ]
    criteria = (
        cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT,
        120,
        1e-7,
    )
    flags = cv2.CALIB_FIX_K3 if fix_k3 else 0
    try:
        (
            rms,
            K,
            dist,
            rvecs,
            tvecs,
            _std_int,
            _std_ext,
            per_view,
        ) = cv2.calibrateCameraExtended(
            object_points,
            image_points,
            (width, height),
            None,
            None,
            flags=flags,
            criteria=criteria,
        )
    except cv2.error as exc:
        raise RuntimeError(f"内参求解失败：{exc}") from exc
    K = np.asarray(K, dtype=float)
    dist = np.asarray(dist, dtype=float).reshape(-1)
    if not (np.isfinite(K).all() and np.isfinite(dist).all()):
        raise RuntimeError("内参求解返回非有限值")
    if abs(K[0, 0]) < 1e-6 or abs(K[1, 1]) < 1e-6:
        raise RuntimeError("内参求解异常：fx/fy 为 0")
    per_view_errors = [
        float(np.asarray(err).reshape(-1)[0]) for err in np.asarray(per_view)
    ]
    return IntrinsicResult(
        K=K,
        dist=dist,
        rms_px=float(rms),
        per_view_errors=per_view_errors,
        width=width,
        height=height,
        n_views=len(views),
        rvecs=[np.asarray(r).reshape(3) for r in rvecs],
        tvecs=[np.asarray(t).reshape(3) for t in tvecs],
    )


INTRINSICS_SOURCE = "handeye_studio_intrinsic_calibration"


def build_intrinsics_payload(
    result: IntrinsicResult,
    *,
    camera_name: str = "",
    camera_path: str = "",
    board: BoardSpec | None = None,
) -> dict[str, Any]:
    return {
        "schema": 1,
        "source": INTRINSICS_SOURCE,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "camera": {
            "name": camera_name,
            "path": camera_path,
            "width": int(result.width),
            "height": int(result.height),
        },
        "width": int(result.width),
        "height": int(result.height),
        "intrinsic_matrix": result.K.tolist(),
        "distortion_coefficients": [float(v) for v in result.dist],
        "reprojection_rms_px": float(result.rms_px),
        "per_view_errors_px": [float(v) for v in result.per_view_errors],
        "views": int(result.n_views),
        "quality": result.quality,
        "board": board.to_dict() if board is not None else None,
    }


def write_intrinsics_json(path: str | Path, payload: dict[str, Any]) -> Path:
    out = Path(path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return out


# ---------------------------------------------------------------------------
# Saved-intrinsics library
# ---------------------------------------------------------------------------

INTRINSICS_SUBDIR = Path("calibrations") / "intrinsics"


def _camera_identity(payload: dict[str, Any]) -> str:
    """Device identity stored next to a calibration payload.

    A display name alone is not enough: the saved library is auto-loaded at
    startup and must be able to tell two cameras apart.
    """
    camera = payload.get("camera")
    if not isinstance(camera, dict):
        return ""
    for key in ("path", "serial", "device"):
        value = camera.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def _looks_like_handeye_result(payload: dict[str, Any]) -> bool:
    """Reject exported hand-eye results that merely embed a camera matrix."""
    return bool(
        payload.get("application") == "HandEye Studio"
        or "transforms" in payload
        or "methods" in payload
        or "poses" in payload
    )


def camera_identity_matches(
    meta: dict[str, Any] | None,
    backend: str,
    identifier: str,
) -> bool:
    """Whether intrinsics metadata belongs to the given camera/device.

    ``identifier`` is the RealSense / Orbbec serial or the UVC ``/dev/video*`` path.
    An empty identity never matches: callers must not treat an unlabelled
    calibration as belonging to whatever device happens to be selected.
    """
    meta = meta or {}
    expected = str(
        meta.get("path") or meta.get("serial") or meta.get("device") or ""
    ).strip()
    if not expected or not identifier:
        return False
    expected_backend = str(meta.get("backend") or "").strip()
    if expected_backend and backend and expected_backend != backend:
        return False
    return expected == str(identifier)


def default_intrinsics_dir(project_root: str | Path) -> Path:
    """Folder where calibrated intrinsics are stored for later reuse."""
    return Path(project_root).expanduser().resolve() / INTRINSICS_SUBDIR


def save_intrinsics_payload(
    project_root: str | Path,
    payload: dict[str, Any],
    *,
    camera_name: str = "",
    width: int = 0,
    height: int = 0,
) -> Path:
    """Write a calibration payload into the project's intrinsics folder."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", camera_name or "camera").strip("._")
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    w = int(width or payload.get("width") or 0)
    h = int(height or payload.get("height") or 0)
    filename = f"{safe or 'camera'}_{w}x{h}_{stamp}.json"
    return write_intrinsics_json(default_intrinsics_dir(project_root) / filename, payload)


@dataclass
class SavedIntrinsics:
    """One JSON file in the intrinsics library."""

    path: Path
    K: np.ndarray
    dist: np.ndarray
    width: int
    height: int
    camera_name: str = ""
    camera_path: str = ""
    backend: str = ""
    rms_px: float | None = None
    created_at: str = ""
    views: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def camera_label(self) -> str:
        name = self.camera_name or self.camera_path
        return name or self.path.stem

    @property
    def label(self) -> str:
        size = (
            f"{self.width}×{self.height}"
            if self.width and self.height
            else "尺寸未知"
        )
        parts = [self.camera_label, size]
        if self.rms_px is not None:
            parts.append(f"RMS {self.rms_px:.3f} px")
        if self.created_at:
            parts.append(self.created_at.replace("T", " ")[:16])
        return " · ".join(parts)

    def camera_meta(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "name": self.camera_name,
            "path": self.camera_path,
            "file": str(self.path),
        }


def load_saved_intrinsics(path: str | Path) -> SavedIntrinsics:
    """Read one saved calibration JSON and normalize its fields."""
    file = Path(path).expanduser().resolve()
    with open(file, encoding="utf-8") as fh:
        payload = json.load(fh)
    if not isinstance(payload, dict):
        raise ValueError("内参文件格式无效")
    # The saved-intrinsics library is applied automatically at startup, so a
    # hand-eye result (which embeds a camera matrix) or an unlabelled matrix
    # must never be accepted here: both would silently override the real
    # camera's intrinsics.  Files written by this app carry INTRINSICS_SOURCE;
    # legacy/foreign files are accepted only when they identify their device.
    if payload.get("source") != INTRINSICS_SOURCE and (
        _looks_like_handeye_result(payload) or not _camera_identity(payload)
    ):
        raise ValueError(
            "不是相机内参标定文件（缺少相机身份或包含手眼结果字段）"
        )
    K, dist, width, height = parse_intrinsics(payload)
    if K is None or dist is None:
        raise ValueError("文件中没有可识别的相机矩阵 / 畸变系数")

    camera = payload.get("camera")
    camera = camera if isinstance(camera, dict) else {}
    if not width or not height:
        try:
            width = int(camera.get("width", 0) or 0)
            height = int(camera.get("height", 0) or 0)
        except (TypeError, ValueError):
            width = height = 0

    rms: float | None = None
    try:
        raw_rms = payload.get("reprojection_rms_px")
        rms = float(raw_rms) if raw_rms is not None else None
    except (TypeError, ValueError):
        rms = None
    views: int | None = None
    try:
        raw_views = payload.get("views")
        views = int(raw_views) if raw_views is not None else None
    except (TypeError, ValueError):
        views = None

    return SavedIntrinsics(
        path=file,
        K=np.asarray(K, dtype=float),
        dist=np.asarray(dist, dtype=float).reshape(-1),
        width=int(width),
        height=int(height),
        camera_name=str(camera.get("name") or ""),
        camera_path=str(
            camera.get("path") or camera.get("serial") or camera.get("device") or ""
        ),
        backend=str(camera.get("backend") or ""),
        rms_px=rms,
        created_at=str(payload.get("created_at") or ""),
        views=views,
        payload=payload,
    )


def list_saved_intrinsics(directory: str | Path) -> list[SavedIntrinsics]:
    """List readable calibration files, newest first; skip corrupt files."""
    folder = Path(directory).expanduser()
    if not folder.is_dir():
        return []
    records: list[SavedIntrinsics] = []
    for file in folder.glob("*.json"):
        try:
            records.append(load_saved_intrinsics(file))
        except (OSError, ValueError, TypeError):
            continue
    records.sort(key=lambda record: (record.created_at, record.path.name), reverse=True)
    return records


def validate_model(K, dist, width, height):
    if width <= 0 or height <= 0:
        raise ValueError("内参文件缺少图像分辨率，请提供 width 和 height。")
    if (K.shape != (3, 3) or not np.isfinite(K).all()
            or K[0, 0] <= 0 or K[1, 1] <= 0
            or not np.allclose(K[2], [0, 0, 1])
            or not np.allclose([K[0, 1], K[1, 0]], 0)):
        raise ValueError("相机矩阵无效，请检查焦距和矩阵格式。")
    if dist.size not in (4, 5, 8, 12, 14) or not np.isfinite(dist).all():
        raise ValueError("畸变系数无效，请检查文件。")


def uvc_identity(path):
    """Use a persistent V4L2 link when udev provides one."""
    if not path:
        return ""
    node = Path(path)
    for link in Path("/dev/v4l/by-id").glob("*"):
        if link.resolve() == node:
            return link.name
    return ""


def match_saved(records, backend, identifier, size, *, live_name=None):
    """Newest valid calibration for this exact camera and image size."""
    live_uvc = backend == "uvc" and live_name is not None
    persistent = uvc_identity(identifier) if live_uvc else ""
    for record in records:
        if (record.width, record.height) != size:
            continue
        matches = camera_identity_matches(record.camera_meta(), backend, identifier)
        if live_uvc:
            camera = record.payload.get("camera") or {}
            if camera.get("uvc_id"):
                matches = record.backend == backend and persistent == camera["uvc_id"]
            elif record.camera_name and record.camera_name != live_name:
                matches = False
        if matches:
            try:
                validate_model(record.K, record.dist, *size)
            except ValueError:
                continue
            return record
    return None
