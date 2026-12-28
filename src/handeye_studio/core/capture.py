"""Live-capture session persistence.

Writes a manifest that is directly loadable by :mod:`dataset`, using the same
``capture.json`` shape as the existing LiteArm/D435i acquisition scripts.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from .boards import BoardObservation, BoardSpec
from .dataset import MODE_LABELS
from .geometry import T_to_list
from .hardware import CameraIntrinsics, format_pose


def _now() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(value, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


@dataclass
class CaptureRecord:
    index: int
    image_name: str
    image_path: Path
    tcp: list[float]
    T_base_flange: np.ndarray
    reproj_px: float
    n_corners: int
    captured_at: str


class CaptureSession:
    """Incremental capture folder with a crash-safe ``capture.json``."""

    def __init__(
        self,
        folder: str | Path,
        mode: str,
        board: BoardSpec,
        camera: CameraIntrinsics,
    ):
        self.folder = Path(folder).expanduser().resolve()
        self.folder.mkdir(parents=True, exist_ok=True)
        existing = self.folder / "capture.json"
        if existing.exists():
            raise FileExistsError(f"{self.folder} 已包含 capture.json，请选择新目录")
        self.mode = mode
        self.board = board
        self.camera = camera
        self.created_at = _now()
        self.captures: list[CaptureRecord] = []
        self.manifest_path = self.folder / "capture.json"
        self.write_manifest()


    def add(
        self,
        image: np.ndarray,
        tcp: list[float],
        T_base_flange: np.ndarray,
        obs: BoardObservation,
    ) -> CaptureRecord:
        if image is None or image.size == 0:
            raise ValueError("空图像，无法采集")
        index = len(self.captures)
        image_name = f"{index:04d}.png"
        image_path = self.folder / image_name
        if not cv2.imwrite(
            str(image_path), image, [int(cv2.IMWRITE_PNG_COMPRESSION), 3]
        ):
            raise RuntimeError(f"写入图像失败：{image_path}")
        record = CaptureRecord(
            index=index,
            image_name=image_name,
            image_path=image_path,
            tcp=[float(v) for v in tcp],
            T_base_flange=np.asarray(T_base_flange, dtype=float).copy(),
            reproj_px=float(obs.reproj_px),
            n_corners=int(obs.n_corners),
            captured_at=_now(),
        )
        self.captures.append(record)
        self.write_manifest()
        return record

    def undo_last(self) -> CaptureRecord | None:
        if not self.captures:
            return None
        record = self.captures.pop()
        record.image_path.unlink(missing_ok=True)
        self.write_manifest()
        return record

    def write_manifest(self) -> None:
        intr = self.camera.to_dict()
        manifest = {
            "schema": 1,
            "mode": self.mode,
            "mode_label": MODE_LABELS.get(self.mode, self.mode),
            "source": "handeye_studio_live_capture",
            "created_at": self.created_at,
            "updated_at": _now(),
            "arm": {
                "model": "LiteArm",
                "connection": "read_only",
            },
            "camera": {
                "serial": intr["serial"],
                "name": intr["name"],
                "width": intr["width"],
                "height": intr["height"],
                "fps": intr["fps"],
                "has_depth": False,
                "intrinsics": intr,
            },
            "board": self.board.to_dict(),
            "captures": [
                {
                    "index": record.index,
                    "image": record.image_name,
                    "depth": None,
                    "tcp": record.tcp,
                    "T_base_flange": T_to_list(record.T_base_flange),
                    "board_reproj_px": record.reproj_px,
                    "board_corners": record.n_corners,
                    "captured_at": record.captured_at,
                }
                for record in self.captures
            ],
        }
        _write_json(self.manifest_path, manifest)

    def finalize(self, *, min_required: int = 3) -> Path:
        if len(self.captures) < min_required:
            raise ValueError(f"至少需要 {min_required} 组采集数据")
        self.write_manifest()
        return self.manifest_path

    @property
    def count(self) -> int:
        return len(self.captures)

    def latest(self) -> CaptureRecord | None:
        return self.captures[-1] if self.captures else None

    def pose_summary(self) -> str:
        record = self.latest()
        if record is None:
            return "—"
        pos, _rpy = format_pose(record.tcp)
        return pos
