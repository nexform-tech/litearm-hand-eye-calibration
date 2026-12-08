"""Generate deterministic synthetic datasets for demos and tests.

The images contain a rendered ChArUco board with controlled perspective.  The
board pose is then *detected* from every rendered image, and robot poses are
constructed so that the chosen ground-truth hand-eye transform is satisfied
exactly.  This exercises the same detection and solving path as real data.
"""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path

import cv2
import numpy as np

from .boards import BoardSpec, detect_board, render_board_image
from .dataset import MODE_EYE_IN_HAND, MODE_EYE_TO_HAND, MODE_LABELS
from .geometry import (
    inv_T,
    look_at_T,
    make_T,
    rpy_to_R,
    T_to_list,
)

DEMO_BOARD = BoardSpec(
    board_type="charuco",
    squares_x=7,
    squares_y=5,
    square_length_m=0.030,
    marker_length_m=0.022,
    dictionary="DICT_5X5_1000",
)
DEMO_K = np.array(
    [[700.0, 0.0, 480.0], [0.0, 700.0, 360.0], [0.0, 0.0, 1.0]], dtype=float
)
DEMO_DIST = np.zeros(5, dtype=float)
DEMO_SIZE = (960, 720)


def _background(width: int, height: int, rng: np.random.Generator) -> np.ndarray:
    ramp = np.linspace(76, 96, height, dtype=np.float32)[:, None]
    base = np.repeat(ramp, width, axis=1)
    base += rng.normal(0.0, 1.2, (height, width)).astype(np.float32)
    base = np.clip(base, 0, 255).astype(np.uint8)
    return cv2.cvtColor(base, cv2.COLOR_GRAY2BGR)


def _render_board_pose(
    board_img: np.ndarray,
    width_m: float,
    height_m: float,
    *,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Return a camera image and the plane-to-camera transform used to draw it."""
    ih, iw = board_img.shape[:2]
    scale = width_m / iw
    # Board plane is z=0, origin at the printed top-left, +y down.
    center = np.array([width_m / 2.0, height_m / 2.0, 0.0])
    distance = float(rng.uniform(0.36, 0.47))
    tilt_x = float(rng.uniform(-0.26, 0.26))
    tilt_y = float(rng.uniform(-0.26, 0.26))
    roll = float(rng.uniform(-0.22, 0.22))
    R = rpy_to_R([tilt_x, tilt_y, roll])
    shift = np.array(
        [rng.uniform(-0.028, 0.028), rng.uniform(-0.022, 0.022), 0.0]
    )
    t = np.array([0.0, 0.0, distance]) + shift
    T_cam_plane = make_T(R, t - R @ center)
    H = DEMO_K @ np.column_stack(
        (R[:, 0] * scale, R[:, 1] * scale, T_cam_plane[:3, 3])
    )
    warped = cv2.warpPerspective(
        board_img,
        H,
        DEMO_SIZE,
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0),
    )
    mask = cv2.warpPerspective(
        np.full((ih, iw), 255, dtype=np.uint8),
        H,
        DEMO_SIZE,
        flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    bg = _background(DEMO_SIZE[0], DEMO_SIZE[1], rng)
    alpha = (mask.astype(np.float32) / 255.0)[..., None]
    image = (warped.astype(np.float32) * alpha + bg.astype(np.float32) * (1 - alpha))
    image = np.clip(image, 0, 255).astype(np.uint8)
    image = cv2.GaussianBlur(image, (3, 3), 0.55)
    noise = rng.normal(0.0, 1.6, image.shape).astype(np.float32)
    image = np.clip(image.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    return image, T_cam_plane


def _true_transforms(mode: str) -> tuple[np.ndarray, np.ndarray]:
    if mode == MODE_EYE_IN_HAND:
        X = make_T(rpy_to_R([0.18, -0.12, 0.38]), [0.036, -0.022, 0.108])
        Z = make_T(rpy_to_R([0.08, 0.03, -0.22]), [0.36, 0.06, 0.10])
        return X, Z
    Z = look_at_T([0.52, -0.23, 0.56], [0.30, 0.03, 0.06])
    X = make_T(rpy_to_R([0.05, -0.04, 0.30]), [0.018, 0.006, 0.11])
    return X, Z


def _perturb_pose(
    T: np.ndarray, rng: np.random.Generator, *, outlier: bool = False
) -> np.ndarray:
    """Add small, realistic robot-pose noise (plus one deliberate outlier)."""
    rv = rng.normal(0.0, 0.00055, 3)
    dt = rng.normal(0.0, 0.00065, 3)
    if outlier:
        dt += np.array([0.0026, -0.0017, 0.0011])
        rv += np.array([0.0012, -0.0008, 0.0006])
    R_noise = cv2.Rodrigues(rv)[0]
    return make_T(R_noise, dt) @ T


def generate_demo_dataset(
    output_dir: str | Path,
    mode: str,
    *,
    poses: int = 14,
    seed: int = 17,
    overwrite: bool = False,
) -> Path:
    if mode not in (MODE_EYE_IN_HAND, MODE_EYE_TO_HAND):
        raise ValueError(f"unknown mode {mode!r}")
    root = Path(output_dir).expanduser().resolve()
    if root.exists() and any(root.iterdir()) and not overwrite:
        if (root / "capture.json").is_file():
            return root
        raise FileExistsError(f"{root} is not empty")
    root.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    board_img = render_board_image(
        DEMO_BOARD, dpi=260, margin_mm=10.0
    )
    width_m = board_img.shape[1] / 260.0 * 0.0254
    height_m = board_img.shape[0] / 260.0 * 0.0254

    X_true, Z_true = _true_transforms(mode)
    board_poses: list[np.ndarray] = []
    reproj_values: list[float] = []
    images: list[np.ndarray] = []
    attempts = 0
    while len(board_poses) < poses and attempts < poses * 12:
        attempts += 1
        image, _plane = _render_board_pose(
            board_img, width_m, height_m, rng=rng
        )
        obs = detect_board(image, DEMO_BOARD, DEMO_K, DEMO_DIST, min_corners=10)
        if obs is None or obs.reproj_px > 1.25:
            continue
        # Reject nearly duplicate views: they add no useful constraint.
        if any(
            np.linalg.norm(obs.T_cam_board[:3, 3] - b[:3, 3]) < 0.015
            and np.linalg.norm(obs.T_cam_board[:3, :3] - b[:3, :3]) < 0.08
            for b in board_poses
        ):
            continue
        board_poses.append(obs.T_cam_board)
        reproj_values.append(float(obs.reproj_px))
        images.append(image)

    minimum_views = min(poses, 8)
    if len(board_poses) < minimum_views:
        raise RuntimeError(
            f"only generated {len(board_poses)} usable demo views after {attempts} attempts"
        )

    captures = []
    for i, (image, B, reproj) in enumerate(
        zip(images, board_poses, reproj_values)
    ):
        if mode == MODE_EYE_IN_HAND:
            P = Z_true @ inv_T(B) @ inv_T(X_true)
        else:
            P = Z_true @ B @ inv_T(X_true)
        P = _perturb_pose(P, rng, outlier=(i == 7))
        image_name = f"{i:04d}.jpg"
        cv2.imwrite(
            str(root / image_name), image, [int(cv2.IMWRITE_JPEG_QUALITY), 92]
        )
        captures.append(
            {
                "index": i,
                "image": image_name,
                "T_base_flange": T_to_list(P),
                "board_reproj_px": reproj,
            }
        )

    payload = {
        "schema": 1,
        "demo": True,
        "name": f"示例 · {MODE_LABELS[mode]}",
        "mode": mode,
        "created_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "camera": {
            "width": DEMO_SIZE[0],
            "height": DEMO_SIZE[1],
            "intrinsics": {
                "width": DEMO_SIZE[0],
                "height": DEMO_SIZE[1],
                "fx": float(DEMO_K[0, 0]),
                "fy": float(DEMO_K[1, 1]),
                "cx": float(DEMO_K[0, 2]),
                "cy": float(DEMO_K[1, 2]),
                "distortion_coefficients": DEMO_DIST.tolist(),
            },
        },
        "board": DEMO_BOARD.to_dict(),
        "ground_truth": {
            "T_flange_cam": T_to_list(X_true) if mode == MODE_EYE_IN_HAND else None,
            "T_base_board": T_to_list(Z_true) if mode == MODE_EYE_IN_HAND else None,
            "T_flange_board": T_to_list(X_true) if mode == MODE_EYE_TO_HAND else None,
            "T_base_cam": T_to_list(Z_true) if mode == MODE_EYE_TO_HAND else None,
        },
        "captures": captures,
    }
    with open(root / "capture.json", "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(root / "说明.txt", "w", encoding="utf-8") as fh:
        fh.write(
            f"合成示例数据 · {MODE_LABELS[mode]}\n"
            f"{len(captures)} 个视角，图像 {DEMO_SIZE[0]}×{DEMO_SIZE[1]}。\n"
            "capture.json 中的 ground_truth 仅用于自检，不参与求解。\n"
        )
    return root
