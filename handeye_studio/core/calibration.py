"""Hand-eye solving for both camera mounting modes.

Coordinate chains
-----------------
Eye-in-hand (camera on flange, board fixed)::

    T_base_flange_i @ T_flange_cam @ T_cam_board_i = T_base_board

Eye-to-hand (camera fixed, board on flange)::

    T_base_flange_i @ T_flange_board = T_base_cam @ T_cam_board_i

Both become ``A_i X B_i = Z`` and are solved with OpenCV's
``calibrateHandEye`` implementations.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import cv2
import numpy as np

from .dataset import MODE_EYE_IN_HAND, MODE_EYE_TO_HAND
from .geometry import (
    average_transforms,
    inv_T,
    orthonormalize,
    rotation_angle_deg,
    transform_error,
)

METHODS = {
    "TSAI": cv2.CALIB_HAND_EYE_TSAI,
    "PARK": cv2.CALIB_HAND_EYE_PARK,
    "HORAUD": cv2.CALIB_HAND_EYE_HORAUD,
    "ANDREFF": cv2.CALIB_HAND_EYE_ANDREFF,
    "DANIILIDIS": cv2.CALIB_HAND_EYE_DANIILIDIS,
}
METHOD_ORDER = ["PARK", "TSAI", "HORAUD", "DANIILIDIS", "ANDREFF"]

METHOD_NOTES = {
    "PARK": "通常最稳健，推荐默认",
    "TSAI": "经典两步法",
    "HORAUD": "对旋转估计敏感",
    "DANIILIDIS": "同时约束旋转与平移",
    "ANDREFF": "对噪声较敏感",
}


@dataclass
class HandEyeSolution:
    method: str
    X: np.ndarray
    Z: np.ndarray
    residual_deg: list[float]
    residual_mm: list[float]
    z_spread_deg: float
    z_spread_mm: float

    @property
    def median_deg(self) -> float:
        return float(np.median(self.residual_deg))

    @property
    def median_mm(self) -> float:
        return float(np.median(self.residual_mm))

    @property
    def max_deg(self) -> float:
        return float(np.max(self.residual_deg))

    @property
    def max_mm(self) -> float:
        return float(np.max(self.residual_mm))

    @property
    def quality(self) -> str:
        if self.median_mm <= 2.0 and self.median_deg <= 0.4:
            return "优秀"
        if self.median_mm <= 5.0 and self.median_deg <= 1.0:
            return "良好"
        if self.median_mm <= 10.0 and self.median_deg <= 2.0:
            return "可用"
        return "偏低"


@dataclass
class CalibrationRun:
    mode: str
    solutions: dict[str, HandEyeSolution]
    best_method: str

    @property
    def best(self) -> HandEyeSolution:
        return self.solutions[self.best_method]

    @property
    def methods_ranked(self) -> list[HandEyeSolution]:
        return sorted(
            self.solutions.values(),
            key=lambda s: (s.median_mm, s.median_deg, s.max_mm),
        )

    def get(self, method: str | None = None) -> HandEyeSolution:
        return self.solutions.get(method or self.best_method, self.best)


@dataclass
class PoseDiversity:
    median_deg: float
    max_deg: float
    span_mm: float
    min_deg: float

    @property
    def level(self) -> str:
        if self.max_deg >= 60:
            return "充分"
        if self.max_deg >= 30:
            return "一般"
        return "偏低"

    @property
    def advice(self) -> str:
        if self.max_deg >= 60:
            return "旋转激励充分"
        if self.max_deg >= 30:
            return "建议增加更大的姿态变化"
        return "旋转变化不足，标定结果可能不稳定"


def pose_diversity(poses: Sequence[np.ndarray]) -> PoseDiversity:
    if len(poses) < 2:
        return PoseDiversity(0.0, 0.0, 0.0, 0.0)
    angles: list[float] = []
    translations: list[float] = []
    for i in range(len(poses)):
        for j in range(i + 1, len(poses)):
            angles.append(
                rotation_angle_deg(poses[i][:3, :3].T @ poses[j][:3, :3])
            )
            translations.append(
                float(
                    np.linalg.norm(poses[i][:3, 3] - poses[j][:3, 3]) * 1000.0
                )
            )
    return PoseDiversity(
        median_deg=float(np.median(angles)),
        max_deg=float(np.max(angles)),
        span_mm=float(np.max(translations)),
        min_deg=float(np.min(angles)),
    )


def solve_handeye(
    poses_base_flange: Sequence[np.ndarray],
    board_poses_cam: Sequence[np.ndarray],
    mode: str,
    *,
    method: str = "PARK",
) -> HandEyeSolution:
    if mode not in (MODE_EYE_IN_HAND, MODE_EYE_TO_HAND):
        raise ValueError(f"unknown calibration mode {mode!r}")
    if len(poses_base_flange) != len(board_poses_cam):
        raise ValueError("robot pose count and board observation count differ")
    if len(poses_base_flange) < 3:
        raise ValueError("need at least 3 pose pairs")
    if method not in METHODS:
        raise ValueError(f"unknown hand-eye method {method!r}")

    A = [np.asarray(T, dtype=float) for T in poses_base_flange]
    observed = [np.asarray(T, dtype=float) for T in board_poses_cam]
    B = (
        [obs for obs in observed]
        if mode == MODE_EYE_IN_HAND
        else [inv_T(obs) for obs in observed]
    )

    try:
        R_x, t_x = cv2.calibrateHandEye(
            [T[:3, :3].copy() for T in A],
            [T[:3, 3].reshape(3, 1).copy() for T in A],
            [T[:3, :3].copy() for T in B],
            [T[:3, 3].reshape(3, 1).copy() for T in B],
            method=METHODS[method],
        )
    except cv2.error as exc:
        raise ValueError(f"{method} 求解失败：{exc}") from exc

    R_x = np.asarray(R_x, dtype=float)
    t_x = np.asarray(t_x, dtype=float).reshape(3)
    if not (np.isfinite(R_x).all() and np.isfinite(t_x).all()):
        raise ValueError(f"{method} 返回非有限解，位姿可能退化")
    X = orthonormalize(np.block([[R_x, t_x[:, None]], [0, 0, 0, 1]]))
    Z_samples = [A[i] @ X @ B[i] for i in range(len(A))]
    Z = average_transforms(Z_samples)

    res_deg: list[float] = []
    res_mm: list[float] = []
    for i in range(len(A)):
        if mode == MODE_EYE_IN_HAND:
            predicted = inv_T(A[i] @ X) @ Z
        else:
            predicted = inv_T(Z) @ A[i] @ X
        deg, mm = transform_error(predicted, observed[i])
        res_deg.append(deg)
        res_mm.append(mm)

    spread_deg = max(
        rotation_angle_deg(inv_T(Z_samples[0])[:3, :3] @ sample[:3, :3])
        for sample in Z_samples
    )
    spread_mm = max(
        float(np.linalg.norm(Z_samples[0][:3, 3] - sample[:3, 3]) * 1000.0)
        for sample in Z_samples
    )
    return HandEyeSolution(
        method=method,
        X=X,
        Z=Z,
        residual_deg=res_deg,
        residual_mm=res_mm,
        z_spread_deg=float(spread_deg),
        z_spread_mm=float(spread_mm),
    )


def solve_all(
    poses_base_flange: Sequence[np.ndarray],
    board_poses_cam: Sequence[np.ndarray],
    mode: str,
) -> CalibrationRun:
    solutions: dict[str, HandEyeSolution] = {}
    errors: list[str] = []
    for method in METHOD_ORDER:
        try:
            solutions[method] = solve_handeye(
                poses_base_flange, board_poses_cam, mode, method=method
            )
        except (ValueError, cv2.error, np.linalg.LinAlgError) as exc:
            errors.append(f"{method}: {exc}")
    if not solutions:
        detail = "；".join(errors[:3])
        raise RuntimeError(f"所有标定方法都失败。{detail}")
    best = min(
        solutions.values(), key=lambda s: (s.median_mm, s.median_deg, s.max_mm)
    )
    return CalibrationRun(mode=mode, solutions=solutions, best_method=best.method)


def primary_transforms(
    mode: str, solution: HandEyeSolution
) -> list[tuple[str, np.ndarray, str]]:
    """Return ``(name, matrix, description)`` in user-facing order."""
    if mode == MODE_EYE_IN_HAND:
        return [
            ("T_flange_cam", solution.X, "相机在法兰坐标系中的位姿"),
            ("T_base_board", solution.Z, "标定板在机器人基座坐标系中的位姿"),
        ]
    return [
        ("T_base_cam", solution.Z, "相机在机器人基座坐标系中的位姿"),
        ("T_flange_board", solution.X, "标定板在法兰坐标系中的位姿"),
    ]


def camera_pose(
    mode: str, sample_pose_base_flange: np.ndarray, X: np.ndarray, Z: np.ndarray
) -> np.ndarray:
    if mode == MODE_EYE_IN_HAND:
        return sample_pose_base_flange @ X
    return Z


def board_pose(
    mode: str, sample_pose_base_flange: np.ndarray, X: np.ndarray, Z: np.ndarray
) -> np.ndarray:
    if mode == MODE_EYE_IN_HAND:
        return Z
    return sample_pose_base_flange @ X
