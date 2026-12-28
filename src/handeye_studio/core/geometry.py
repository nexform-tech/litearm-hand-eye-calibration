"""Rigid-transform helpers with one explicit convention.

``T_A_B`` maps a point expressed in frame *B* into frame *A*::

    p_A = T_A_B @ p_B

Robot poses are stored as ``T_base_flange``.  Camera observations are stored as
``T_cam_board`` in the OpenCV camera convention (+x right, +y down, +z forward).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


def make_T(R: np.ndarray, t: Sequence[float]) -> np.ndarray:
    out = np.eye(4, dtype=float)
    out[:3, :3] = np.asarray(R, dtype=float).reshape(3, 3)
    out[:3, 3] = np.asarray(t, dtype=float).reshape(3)
    return out


def inv_T(T: np.ndarray) -> np.ndarray:
    T = np.asarray(T, dtype=float)
    R = T[:3, :3]
    t = T[:3, 3]
    out = np.eye(4, dtype=float)
    out[:3, :3] = R.T
    out[:3, 3] = -R.T @ t
    return out


def orthonormalize(T: np.ndarray) -> np.ndarray:
    """Project the rotation block onto SO(3), preserving translation."""
    T = np.asarray(T, dtype=float).copy()
    if T.shape != (4, 4):
        raise ValueError(f"expected a 4x4 transform, got {T.shape}")
    if not np.isfinite(T).all():
        raise ValueError("transform contains non-finite values")
    U, _, Vt = np.linalg.svd(T[:3, :3])
    T[:3, :3] = U @ np.diag([1.0, 1.0, np.linalg.det(U @ Vt)]) @ Vt
    T[3, :] = [0.0, 0.0, 0.0, 1.0]
    return T


def average_transforms(transforms: Sequence[np.ndarray]) -> np.ndarray:
    """Average rotations on SO(3) and translations in R3."""
    if not transforms:
        raise ValueError("average_transforms needs at least one transform")
    Rs = np.stack([np.asarray(T, dtype=float)[:3, :3] for T in transforms])
    ts = np.stack([np.asarray(T, dtype=float)[:3, 3] for T in transforms])
    if not (np.isfinite(Rs).all() and np.isfinite(ts).all()):
        raise ValueError("average_transforms received non-finite values")
    M = Rs.mean(axis=0)
    U, _, Vt = np.linalg.svd(M)
    Rn = U @ np.diag([1.0, 1.0, np.linalg.det(U @ Vt)]) @ Vt
    return make_T(Rn, ts.mean(axis=0))


def rotation_angle_deg(R: np.ndarray) -> float:
    c = (float(np.trace(np.asarray(R, dtype=float))) - 1.0) / 2.0
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def transform_error(pred: np.ndarray, obs: np.ndarray) -> tuple[float, float]:
    """Return ``(rotation error deg, translation error mm)``."""
    pred = np.asarray(pred, dtype=float)
    obs = np.asarray(obs, dtype=float)
    deg = rotation_angle_deg(pred[:3, :3].T @ obs[:3, :3])
    mm = float(np.linalg.norm(pred[:3, 3] - obs[:3, 3]) * 1000.0)
    return deg, mm


def rpy_to_R(rpy: Sequence[float]) -> np.ndarray:
    """ZYX intrinsic roll/pitch/yaw (Rz @ Ry @ Rx), radians."""
    r, p, y = (float(v) for v in rpy)
    cr, sr = math.cos(r), math.sin(r)
    cp, sp = math.cos(p), math.sin(p)
    cy, sy = math.cos(y), math.sin(y)
    return np.array(
        [
            [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr],
        ],
        dtype=float,
    )


def R_to_rpy(R: np.ndarray) -> np.ndarray:
    """Inverse of :func:`rpy_to_R`, returned in radians."""
    R = np.asarray(R, dtype=float)
    p = math.asin(max(-1.0, min(1.0, -float(R[2, 0]))))
    if abs(math.cos(p)) > 1e-7:
        r = math.atan2(float(R[2, 1]), float(R[2, 2]))
        y = math.atan2(float(R[1, 0]), float(R[0, 0]))
    else:
        r = 0.0
        y = math.atan2(float(-R[0, 1]), float(R[1, 1]))
    return np.array([r, p, y], dtype=float)


def pose6_to_T(pose: Sequence[float]) -> np.ndarray:
    """``(x, y, z, roll, pitch, yaw)`` with radians -> 4x4."""
    v = np.asarray(pose, dtype=float).reshape(-1)
    if v.size != 6:
        raise ValueError(f"pose must contain 6 values, got {v.size}")
    return make_T(rpy_to_R(v[3:]), v[:3])


def quaternion_to_R(q: Sequence[float], *, scalar_first: bool = False) -> np.ndarray:
    """Quaternion ``(x, y, z, w)`` (or ``w, x, y, z``) to rotation matrix."""
    q = np.asarray(q, dtype=float).reshape(-1)
    if q.size != 4:
        raise ValueError(f"quaternion must contain 4 values, got {q.size}")
    if scalar_first:
        w, x, y, z = q
    else:
        x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-12:
        raise ValueError("zero-length quaternion")
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ],
        dtype=float,
    )


def T_to_list(T: np.ndarray) -> list[list[float]]:
    return [[float(v) for v in row] for row in np.asarray(T, dtype=float)]


def list_to_T(value: object) -> np.ndarray:
    arr = np.asarray(value, dtype=float)
    if arr.shape != (4, 4):
        raise ValueError(f"expected a 4x4 matrix, got shape {arr.shape}")
    return orthonormalize(arr)


def transform_summary(T: np.ndarray) -> dict[str, object]:
    """Human-readable translation / RPY / quaternion summary."""
    T = np.asarray(T, dtype=float)
    rpy = R_to_rpy(T[:3, :3])
    # Rotation vector + angle is easier to audit than a flat matrix.
    angle = rotation_angle_deg(T[:3, :3])
    return {
        "translation_m": [float(v) for v in T[:3, 3]],
        "translation_mm": [float(v) * 1000.0 for v in T[:3, 3]],
        "rpy_deg": [float(math.degrees(v)) for v in rpy],
        "rotation_angle_deg": float(angle),
    }


def look_at_T(eye: Sequence[float], target: Sequence[float]) -> np.ndarray:
    """A camera-style look-at transform (OpenCV camera: +z forward, +y down)."""
    eye = np.asarray(eye, dtype=float)
    target = np.asarray(target, dtype=float)
    forward = target - eye
    n = np.linalg.norm(forward)
    if n < 1e-9:
        raise ValueError("eye and target coincide")
    z = forward / n
    world_up = np.array([0.0, 0.0, 1.0])
    if abs(float(z @ world_up)) > 0.98:
        world_up = np.array([0.0, 1.0, 0.0])
    x = np.cross(world_up, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.column_stack((x, y, z))
    return make_T(R, eye)
