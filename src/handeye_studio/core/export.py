"""Result serialisation in JSON and YAML."""

from __future__ import annotations

import datetime as _dt
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from ..state import AppState
from .calibration import HandEyeSolution, pose_diversity, primary_transforms
from .dataset import MODE_LABELS
from .geometry import T_to_list, transform_summary

APP_VERSION = "1.0.0"


def build_result_payload(
    state: AppState, solution: HandEyeSolution
) -> dict[str, Any]:
    if state.dataset is None or state.board is None or state.K is None:
        raise ValueError("没有完整的数据集 / 板卡 / 内参")
    poses, observations, indices = state.included_poses_and_observations()
    diversity = pose_diversity(poses)

    per_pose = []
    for k, sample_index in enumerate(indices):
        sample = state.dataset.samples[sample_index]
        obs = state.observations[sample_index]
        per_pose.append(
            {
                "sample_index": sample_index,
                "source_index": sample.source_index,
                "image": sample.image_name,
                "board_reproj_px": None if obs is None else obs.reproj_px,
                "n_corners": None if obs is None else obs.n_corners,
                "residual_deg": solution.residual_deg[k],
                "residual_mm": solution.residual_mm[k],
                "T_base_flange": T_to_list(sample.T_base_flange),
            }
        )

    transforms: dict[str, Any] = {}
    transform_order: list[str] = []
    for name, matrix, description in primary_transforms(state.mode, solution):
        transforms[name] = {
            "matrix": T_to_list(matrix),
            "description": description,
            "summary": transform_summary(matrix),
        }
        transform_order.append(name)

    method_rows = []
    for sol in sorted(
        state.run.solutions.values() if state.run else [solution],
        key=lambda s: (s.median_mm, s.median_deg),
    ):
        method_rows.append(
            {
                "method": sol.method,
                "median_mm": sol.median_mm,
                "median_deg": sol.median_deg,
                "max_mm": sol.max_mm,
                "max_deg": sol.max_deg,
                "z_spread_mm": sol.z_spread_mm,
                "quality": sol.quality,
            }
        )

    dist = np.asarray(state.dist, dtype=float).reshape(-1)
    return {
        "schema": 1,
        "application": "HandEye Studio",
        "application_version": APP_VERSION,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": state.mode,
        "mode_label": MODE_LABELS.get(state.mode, state.mode),
        "source": {
            "dataset": str(state.dataset.root),
            "manifest": (
                str(state.dataset.manifest_path)
                if state.dataset.manifest_path
                else None
            ),
            "total_samples": len(state.dataset.samples),
            "used_samples": len(indices),
        },
        "camera": {
            "width": int(state.dataset.width),
            "height": int(state.dataset.height),
            "intrinsic_matrix": np.asarray(state.K, dtype=float).tolist(),
            "distortion_coefficients": [float(v) for v in dist],
            "camera_frame": "OpenCV optical: +x right, +y down, +z forward",
        },
        "board": state.board.to_dict(),
        "board_description": state.board.describe(),
        "selected_method": solution.method,
        "quality": solution.quality,
        "metrics": {
            "median_translation_mm": solution.median_mm,
            "median_rotation_deg": solution.median_deg,
            "max_translation_mm": solution.max_mm,
            "max_rotation_deg": solution.max_deg,
            "constant_frame_spread_mm": solution.z_spread_mm,
            "constant_frame_spread_deg": solution.z_spread_deg,
        },
        "pose_diversity": {
            "median_relative_rotation_deg": diversity.median_deg,
            "max_relative_rotation_deg": diversity.max_deg,
            "translation_span_mm": diversity.span_mm,
        },
        "transforms": transforms,
        "transform_order": transform_order,
        "methods": method_rows,
        "poses": per_pose,
        "conventions": {
            "transform_notation": "T_A_B maps points from frame B into frame A",
            "units": {"translation": "m (per-pose residuals in mm)", "rotation": "deg"},
            "robot_pose": "T_base_flange",
            "board_observation": "T_cam_board, OpenCV camera frame",
        },
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def write_result(path: str | Path, payload: dict[str, Any]) -> Path:
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _json_safe(payload)
    if path.suffix.lower() in {".yaml", ".yml"}:
        with open(path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(
                payload, fh, allow_unicode=True, sort_keys=False, default_flow_style=False
            )
    else:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    return path


def format_matrix(matrix: np.ndarray, precision: int = 6) -> str:
    rows = []
    for row in np.asarray(matrix):
        rows.append(
            "  ".join(f"{float(v): .{precision}f}" for v in np.asarray(row).reshape(-1))
        )
    return "\n".join(rows)


def format_number(value: float, digits: int = 2) -> str:
    if not math.isfinite(value):
        return "—"
    return f"{value:.{digits}f}"
