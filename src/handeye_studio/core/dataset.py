"""Dataset loading for hand-eye calibration.

Supported inputs
----------------
* ``capture.json`` written by the companion LiteArm/D435i tools
  (``captures[]`` with ``T_base_flange`` and ``image``).
* A simple JSON manifest with ``poses[]`` or ``captures[]`` entries.
* A CSV/TSV manifest with ``image`` and either ``x, y, z, rx, ry, rz`` or
  quaternion columns.  Translations are metres unless the column ends in
  ``_mm``; rotations are radians unless the column ends in ``_deg``.

Images are resolved relative to the manifest directory.  Every pose is
``T_base_flange`` (flange pose in the robot base frame).
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .boards import BoardSpec, detect_board_points
from .geometry import (
    make_T,
    orthonormalize,
    pose6_to_T,
    quaternion_to_R,
)

MODE_EYE_IN_HAND = "eye_in_hand"
MODE_EYE_TO_HAND = "eye_to_hand"
MODE_LABELS = {
    MODE_EYE_IN_HAND: "眼在手上",
    MODE_EYE_TO_HAND: "眼在手外",
}
MODE_EN_LABELS = {
    MODE_EYE_IN_HAND: "EYE-IN-HAND",
    MODE_EYE_TO_HAND: "EYE-TO-HAND",
}
MODE_SHORT = {
    MODE_EYE_IN_HAND: "EIH",
    MODE_EYE_TO_HAND: "ETH",
}

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
MANIFEST_NAMES = [
    "capture.json",
    "dataset.json",
    "manifest.json",
    "poses.json",
    "robot_poses.json",
    "poses.csv",
    "robot_poses.csv",
    "poses.tsv",
]


class DatasetError(RuntimeError):
    pass


@dataclass
class PoseSample:
    index: int
    image_name: str
    image_path: Path
    T_base_flange: np.ndarray
    source_index: int = 0
    note: str = ""


@dataclass
class Dataset:
    root: Path
    name: str
    manifest_path: Path | None
    mode: str | None
    samples: list[PoseSample]
    board: BoardSpec | None = None
    K: np.ndarray | None = None
    dist: np.ndarray | None = None
    width: int = 0
    height: int = 0
    warnings: list[str] = field(default_factory=list)
    raw_meta: dict[str, Any] = field(default_factory=dict)
    camera_meta: dict[str, Any] = field(default_factory=dict)

    @property
    def has_intrinsics(self) -> bool:
        return self.K is not None and self.dist is not None


def normalize_mode(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    if text in {
        "eye_in_hand",
        "wrist",
        "eih",
        "hand_in_eye",
        "眼在手上",
        "手内",
    }:
        return MODE_EYE_IN_HAND
    if text in {
        "eye_to_hand",
        "fixed",
        "eth",
        "hand_to_eye",
        "眼在手外",
        "手外",
    }:
        return MODE_EYE_TO_HAND
    return None


def find_manifest(path: str | Path) -> tuple[Path, Path]:
    """Return ``(dataset_dir, manifest_path)`` for a folder or manifest file."""
    path = Path(path).expanduser().resolve()
    if path.is_file():
        return path.parent, path
    if not path.is_dir():
        raise DatasetError(f"路径不存在：{path}")
    for name in MANIFEST_NAMES:
        candidate = path / name
        if candidate.is_file():
            return path, candidate
    raise DatasetError(
        "未找到数据清单。请选择包含 capture.json / poses.csv / manifest.json 的文件夹。"
    )


def _read_json(path: Path) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except json.JSONDecodeError as exc:
        raise DatasetError(f"{path.name} 不是合法 JSON：{exc}") from exc
    except OSError as exc:
        raise DatasetError(f"无法读取 {path}：{exc}") from exc


def _as_matrix(value: Any) -> np.ndarray:
    arr = np.asarray(value, dtype=float)
    if arr.shape == (4, 4):
        return orthonormalize(arr)
    if arr.shape == (3, 4):
        out = np.eye(4)
        out[:3, :4] = arr
        return orthonormalize(out)
    if arr.size == 16:
        return orthonormalize(arr.reshape(4, 4))
    raise ValueError(f"变换矩阵应为 4×4，实际为 {arr.shape}")


def _rotation_from_fields(fields: dict[str, Any]) -> np.ndarray | None:
    lower = {str(k).lower(): v for k, v in fields.items()}

    def num(*names: str) -> float | None:
        for name in names:
            if name in lower and lower[name] not in (None, ""):
                try:
                    return float(lower[name])
                except (TypeError, ValueError):
                    return None
        return None

    qx, qy, qz, qw = (num("qx"), num("qy"), num("qz"), num("qw"))
    if None not in (qx, qy, qz, qw):
        return quaternion_to_R([qx, qy, qz, qw])
    qw2, qx2, qy2, qz2 = (num("qw"), num("qx"), num("qy"), num("qz"))
    # qx..qw was already attempted; scalar-first only differs if w was absent.
    if qx is None and None not in (qw2, qx2, qy2, qz2):
        return quaternion_to_R([qw2, qx2, qy2, qz2], scalar_first=True)

    roll = num("rx", "roll", "rx_rad", "roll_rad")
    pitch = num("ry", "pitch", "ry_rad", "pitch_rad")
    yaw = num("rz", "yaw", "rz_rad", "yaw_rad")
    if None in (roll, pitch, yaw):
        roll = num("rx_deg", "roll_deg")
        pitch = num("ry_deg", "pitch_deg")
        yaw = num("rz_deg", "yaw_deg")
        if None not in (roll, pitch, yaw):
            return pose6_to_T(
                [0, 0, 0, np.deg2rad(roll), np.deg2rad(pitch), np.deg2rad(yaw)]
            )[:3, :3]
        return None
    return pose6_to_T([0, 0, 0, roll, pitch, yaw])[:3, :3]


def _pose_from_mapping(entry: dict[str, Any]) -> np.ndarray | None:
    for key in (
        "T_base_flange",
        "T_base_gripper",
        "T_base_tcp",
        "flange_pose",
        "robot_pose",
        "transform",
        "T",
    ):
        if key in entry:
            try:
                return _as_matrix(entry[key])
            except (ValueError, TypeError):
                continue
    if "matrix" in entry:
        try:
            return _as_matrix(entry["matrix"])
        except (ValueError, TypeError):
            pass

    pose = entry.get("pose")
    if isinstance(pose, (list, tuple)):
        vec = np.asarray(pose, dtype=float).reshape(-1)
        if vec.size == 16:
            return _as_matrix(vec)
        if vec.size == 7:
            # x, y, z, qx, qy, qz, qw
            return make_T(quaternion_to_R(vec[3:]), vec[:3])
        if vec.size == 6:
            return pose6_to_T(vec)

    lower = {str(k).lower(): v for k, v in entry.items()}

    def num(*names: str, default: float | None = None) -> float | None:
        for name in names:
            if name in lower and lower[name] not in (None, ""):
                try:
                    return float(lower[name])
                except (TypeError, ValueError):
                    return None
        return default

    if any(k in lower for k in ("x_mm", "y_mm", "z_mm")):
        x, y, z = num("x_mm"), num("y_mm"), num("z_mm")
        scale = 1.0 / 1000.0
    else:
        x = num("x", "tx")
        y = num("y", "ty")
        z = num("z", "tz")
        scale = 1.0
    if None in (x, y, z):
        return None
    R = _rotation_from_fields(entry)
    if R is None:
        return None
    return make_T(R, np.array([x, y, z], dtype=float) * scale)


def _image_name(entry: dict[str, Any]) -> str | None:
    for key in ("image", "image_name", "filename", "file", "rgb", "path"):
        value = entry.get(key)
        if value:
            return str(value)
    return None


def _resolve_image(root: Path, name: str) -> Path | None:
    p = Path(name).expanduser()
    candidates: list[Path] = []
    if p.is_absolute():
        candidates.append(p)
    else:
        candidates.extend(
            [
                root / p,
                root / "images" / p,
                root / "rgb" / p,
                root / "color" / p,
                root.name and Path.cwd() / p,
            ]
        )
    for candidate in candidates:
        if candidate and candidate.is_file():
            return candidate.resolve()
    if not p.is_absolute():
        matches = list(root.rglob(p.name))
        matches = [m for m in matches if m.is_file()]
        if len(matches) == 1:
            return matches[0].resolve()
    return None


def _intrinsic_matrix(doc: dict[str, Any]) -> np.ndarray | None:
    for key in ("intrinsic_matrix", "camera_matrix", "K"):
        if key not in doc:
            continue
        try:
            arr = np.asarray(doc[key], dtype=float)
        except (TypeError, ValueError):
            continue
        if arr.shape == (3, 3):
            return arr
        if arr.size == 9:
            return arr.reshape(3, 3)
    fx = doc.get("fx")
    fy = doc.get("fy")
    cx = doc.get("cx", doc.get("ppx"))
    cy = doc.get("cy", doc.get("ppy"))
    if None in (fx, fy, cx, cy):
        return None
    try:
        return np.array(
            [[float(fx), 0.0, float(cx)], [0.0, float(fy), float(cy)], [0, 0, 1]],
            dtype=float,
        )
    except (TypeError, ValueError):
        return None


def _intrinsic_resolution(doc: dict[str, Any]) -> tuple[int, int]:
    try:
        width = int(doc.get("width", 0) or 0)
        height = int(doc.get("height", 0) or 0)
    except (TypeError, ValueError):
        width = height = 0
    if (not width or not height) and isinstance(doc.get("resolution"), (list, tuple)):
        try:
            res = [int(v) for v in doc["resolution"]]
        except (TypeError, ValueError):
            res = []
        if len(res) == 2:
            a, b = res
            width, height = (a, b) if a > b else (b, a)
    return width, height


def parse_intrinsics(
    value: Any,
) -> tuple[np.ndarray | None, np.ndarray | None, int, int]:
    """Parse common camera-intrinsics JSON shapes.

    The matrix may live at the top level (as written by this app's intrinsic
    calibration) or nested under ``camera`` / ``camera.intrinsics`` (as in
    ``capture.json``).  Try each location until a usable matrix is found.
    """
    if not isinstance(value, dict):
        return None, None, 0, 0

    camera = value.get("camera")
    candidates: list[dict[str, Any]] = [value]
    if isinstance(camera, dict):
        nested = camera.get("intrinsics")
        if isinstance(nested, dict):
            candidates.append(nested)
        candidates.append(camera)
    nested = value.get("intrinsics")
    if isinstance(nested, dict):
        candidates.append(nested)

    doc: dict[str, Any] | None = None
    K: np.ndarray | None = None
    seen: set[int] = set()
    for candidate in candidates:
        if id(candidate) in seen:
            continue
        seen.add(id(candidate))
        matrix = _intrinsic_matrix(candidate)
        if matrix is not None:
            doc, K = candidate, matrix
            break
    if doc is None or K is None:
        return None, None, 0, 0

    dist_value = None
    sources = [doc, value]
    if isinstance(camera, dict):
        sources.append(camera)
    for source in sources:
        for key in ("distortion_coefficients", "dist_coeffs", "distortion", "D"):
            if key in source:
                dist_value = source[key]
                break
        if dist_value is None:
            coeffs = [source.get(k) for k in ("k1", "k2", "p1", "p2", "k3")]
            if all(v is not None for v in coeffs):
                dist_value = coeffs
        if dist_value is not None:
            break
    if dist_value is None:
        return None, None, 0, 0
    try:
        dist = np.asarray(dist_value, dtype=float).reshape(-1)
    except (TypeError, ValueError):
        return None, None, 0, 0
    if dist.size == 0:
        return None, None, 0, 0

    width, height = 0, 0
    for source in sources:
        width, height = _intrinsic_resolution(source)
        if width and height:
            break
    return K, dist, width, height


def _expand_entries(doc: dict[str, Any]) -> list[Any]:
    for key in ("captures", "poses", "samples", "frames"):
        value = doc.get(key)
        if isinstance(value, list):
            return value
    return []


def load_dataset(path: str | Path, fallback_mode: str | None = None) -> Dataset:
    root, manifest = find_manifest(path)
    warnings: list[str] = []
    mode: str | None = None
    board: BoardSpec | None = None
    K: np.ndarray | None = None
    dist: np.ndarray | None = None
    width = 0
    height = 0
    entries: list[Any] = []
    raw_meta: dict[str, Any] = {}
    camera_meta = {}

    if manifest.suffix.lower() in {".csv", ".tsv"}:
        entries, header_warnings = _load_csv_entries(manifest)
        warnings.extend(header_warnings)
    else:
        doc = _read_json(manifest)
        if isinstance(doc, list):
            entries = doc
        elif isinstance(doc, dict):
            raw_meta = {
                k: v
                for k, v in doc.items()
                if k not in ("captures", "poses", "samples", "frames", "board", "camera")
            }
            mode = normalize_mode(doc.get("mode", doc.get("mount")))
            board_meta = doc.get("board")
            if board_meta is None and any(k in doc for k in (
                "squares_x", "squares_y", "markers_x", "layout", "board_type",
                "dictionary", "square_length_m", "square_size_mm", "marker_length_m",
                "marker_size_mm", "legacy_pattern",
            )):
                board_meta = doc
            if board_meta is not None:
                validated = BoardSpec.from_dict(board_meta)
                if "squares_x" in board_meta:
                    board = validated
            camera = doc.get("camera")
            if isinstance(camera, dict):
                camera_meta = {k: camera.get(k) for k in ("name", "serial", "backend", "path", "device")}
            K, dist, width, height = parse_intrinsics(doc)
            entries = _expand_entries(doc)
        else:
            raise DatasetError("JSON 清单顶层必须是对象或数组")

    if not entries:
        raise DatasetError("数据清单中没有位姿条目（captures / poses）")

    image_dir = root
    if isinstance(raw_meta.get("image_dir"), str):
        image_dir = (root / raw_meta["image_dir"]).resolve()

    samples: list[PoseSample] = []
    for source_index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            warnings.append(f"第 {source_index + 1} 条不是对象，已跳过")
            continue
        try:
            T = _pose_from_mapping(entry)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"第 {source_index + 1} 条位姿无效：{exc}")
            continue
        name = _image_name(entry)
        if T is None:
            warnings.append(f"第 {source_index + 1} 条缺少 T_base_flange，已跳过")
            continue
        if not name:
            warnings.append(f"第 {source_index + 1} 条缺少图像文件名，已跳过")
            continue
        image_path = _resolve_image(image_dir, name)
        if image_path is None:
            warnings.append(f"找不到图像 {name}，已跳过")
            continue
        try:
            idx = int(entry.get("index", source_index))
        except (TypeError, ValueError):
            idx = source_index
        samples.append(
            PoseSample(
                index=len(samples),
                image_name=Path(name).name,
                image_path=image_path,
                T_base_flange=T,
                source_index=idx,
            )
        )

    if not samples:
        raise DatasetError("没有可用的“图像 + 机器人位姿”条目。")
    if len(samples) < 3:
        raise DatasetError(f"至少需要 3 组数据，当前只有 {len(samples)} 组。")

    # Image size is a useful fallback for previews / intrinsics sanity checks.
    image = cv2.imread(str(samples[0].image_path))
    if image is not None:
        if board is None:
            corr = detect_board_points(image)
            if corr is not None:
                board = corr.board
        h, w = image.shape[:2]
        if width and height and (width, height) != (w, h):
            warnings.append(
                f"内参分辨率 {width}×{height} 与第一张图 {w}×{h} 不一致"
            )
            K = dist = None
        width, height = w, h
    elif image is None:
        warnings.append(f"无法读取图像 {samples[0].image_name}")

    if mode is None:
        mode = normalize_mode(fallback_mode)

    display_name = raw_meta.get("name")
    if not isinstance(display_name, str) or not display_name.strip():
        display_name = root.name
    return Dataset(
        root=root,
        name=display_name.strip(),
        manifest_path=manifest,
        mode=mode,
        samples=samples,
        board=board,
        K=K,
        dist=dist,
        width=width,
        height=height,
        warnings=warnings,
        raw_meta=raw_meta,
        camera_meta=camera_meta,
    )


def _normalize_header(name: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", name.strip().lower()).strip("_")


def _load_csv_entries(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    warnings: list[str] = []
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, delimiter=delimiter)
            if reader.fieldnames is None:
                raise DatasetError("CSV 没有表头")
            field_map = {name: _normalize_header(name) for name in reader.fieldnames}
            entries: list[dict[str, Any]] = []
            for row in reader:
                entries.append({field_map[k]: v for k, v in row.items() if k in field_map})
    except OSError as exc:
        raise DatasetError(f"无法读取 {path}：{exc}") from exc
    if entries:
        first = entries[0]
        if not any(k in first for k in ("x", "x_mm", "tx")):
            warnings.append("CSV 中未找到 x/y/z 位姿列")
    return entries, warnings


def default_output_dir(dataset: Dataset) -> Path:
    return dataset.root / "handeye_result"
