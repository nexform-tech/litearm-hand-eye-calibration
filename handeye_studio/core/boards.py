"""Calibration-board definitions, rendering and detection."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import cv2
import numpy as np

@dataclass(frozen=True, init=False)
class BoardSpec:
    """Standard ChArUco boards and the legacy 5×5 inner-corner board."""
    board_type: str = "charuco"
    squares_x: int = 7
    squares_y: int = 5
    square_length_m: float = 0.030
    marker_length_m: float = 0.022
    dictionary: str = "DICT_5X5_1000"
    legacy_pattern: bool = False

    def __init__(self, squares_x: int = 7, *, marker_length_m: float | None = None):
        if squares_x not in (5, 6, 7):
            raise ValueError("标定板不兼容")
        object.__setattr__(self, "squares_x", int(squares_x))
        if squares_x == 6:
            object.__setattr__(self, "squares_y", 6)
            object.__setattr__(self, "dictionary", "DICT_4X4_50")
            object.__setattr__(self, "legacy_pattern", True)
            object.__setattr__(self, "marker_length_m", 0.0225)
        if marker_length_m is not None:
            if marker_length_m != 0.022 and not (squares_x == 6 and marker_length_m == 0.0225):
                raise ValueError("标记尺寸不兼容")
            object.__setattr__(self, "marker_length_m", marker_length_m)

    @property
    def layout_name(self):
        return "旧版 5×5 内角点" if self.legacy_pattern else f"{self.squares_x}×{self.squares_y} 格"

    @property
    def corner_count(self):
        return (self.squares_x - 1) * (self.squares_y - 1)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> BoardSpec:
        error = "标定板不兼容。支持 ChArUco 7×5 格、5×5 格和旧版 5×5 内角点板（6×6 格）。"
        if not isinstance(value, dict) or value.get("layout") is not None:
            raise ValueError(error)
        # Older manifests include unused grid defaults alongside ChArUco fields.
        if "markers_x" in value and "squares_x" not in value and "board_type" not in value:
            raise ValueError(error)
        try:
            width = float(value.get("squares_x", 6 if value.get("dictionary") == "DICT_4X4_50" else 7))
            marker = value.get("marker_length_m")
            if marker is None and "marker_size_mm" in value:
                marker = float(value["marker_size_mm"]) / 1000
            spec = cls(width, marker_length_m=float(marker) if marker is not None else None)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(error) from exc
        expected = spec.to_dict()
        expected.update(type=spec.board_type, square_size_mm=30, marker_size_mm=spec.marker_length_m * 1000)
        for key, target in expected.items():
            if key not in value:
                continue
            actual = value[key]
            if isinstance(target, str):
                matches = actual == target
            else:
                try:
                    matches = abs(float(actual) - target) < 1e-8
                except (ValueError, TypeError):
                    matches = False
            if not matches:
                raise ValueError(f"{error}\n{key} = {actual!r}")
        return spec

    def to_dict(self):
        return asdict(self)

    def validate(self):
        if not hasattr(cv2.aruco, "CharucoDetector"):
            raise RuntimeError("当前 OpenCV 缺少 CharucoDetector，请安装项目依赖。")

    def make_board(self):
        self.validate()
        dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, self.dictionary))
        board = cv2.aruco.CharucoBoard((self.squares_x, self.squares_y),
                                        self.square_length_m, self.marker_length_m, dictionary)
        if self.legacy_pattern:
            board.setLegacyPattern(True)
        return board

    def physical_size_m(self):
        return self.squares_x * self.square_length_m, self.squares_y * self.square_length_m

    def describe(self):
        return f"ChArUco {self.layout_name} · 30/{self.marker_length_m * 1000:g} mm"


@dataclass
class BoardObservation:
    T_cam_board: np.ndarray
    reproj_px: float
    n_corners: int
    corners: np.ndarray
    ids: np.ndarray
    kind: str = "charuco"
    board: BoardSpec = BoardSpec()


def _pose_from_pnp(
    obj_pts: np.ndarray,
    img_pts: np.ndarray,
    K: np.ndarray,
    dist: np.ndarray,
    *,
    corners: np.ndarray,
    ids: np.ndarray,
    kind: str,
    board: BoardSpec,
) -> BoardObservation | None:
    flags = (
        cv2.SOLVEPNP_SQPNP
        if hasattr(cv2, "SOLVEPNP_SQPNP")
        else cv2.SOLVEPNP_ITERATIVE
    )
    try:
        ok, rvec, tvec = cv2.solvePnP(obj_pts, img_pts, K, dist, flags=flags)
    except cv2.error:
        return None
    if not ok:
        return None
    try:
        cv2.solvePnPRefineLM(obj_pts, img_pts, K, dist, rvec, tvec)
    except cv2.error:
        pass
    projected, _ = cv2.projectPoints(obj_pts, rvec, tvec, K, dist)
    diff = projected.reshape(-1, 2) - img_pts.reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum(diff * diff, axis=1))))
    T = np.eye(4)
    T[:3, :3] = cv2.Rodrigues(rvec)[0]
    T[:3, 3] = np.asarray(tvec, dtype=float).reshape(3)
    return BoardObservation(
        T_cam_board=T,
        reproj_px=rms,
        n_corners=int(len(obj_pts)),
        corners=corners,
        ids=ids,
        kind=kind,
        board=board,
    )


def detect_board(
    image: np.ndarray,
    spec: BoardSpec | None,
    K: np.ndarray,
    dist: np.ndarray,
    *,
    min_corners: int = 8,
) -> BoardObservation | None:
    """Detect ``spec`` in a BGR (or gray) image and return ``T_cam_board``."""
    corr = detect_board_points(image, spec, min_corners=min_corners)
    if corr is None:
        return None
    return _pose_from_pnp(corr.object_points, corr.image_points, K, dist,
                          corners=corr.corners, ids=corr.ids, kind=corr.kind, board=corr.board)


def draw_overlay(
    image: np.ndarray,
    obs: BoardObservation | None,
    K: np.ndarray,
    dist: np.ndarray,
    *,
    axis_length_m: float = 0.05,
) -> np.ndarray:
    vis = image.copy()
    if obs is None:
        cv2.putText(
            vis,
            "BOARD NOT DETECTED",
            (24, 42),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.82,
            (87, 107, 255),
            2,
            cv2.LINE_AA,
        )
        return vis
    cv2.aruco.drawDetectedCornersCharuco(
        vis,
        np.asarray(obs.corners),
        np.asarray(obs.ids),
        (92, 235, 185),
    )
    rvec, _ = cv2.Rodrigues(obs.T_cam_board[:3, :3])
    cv2.drawFrameAxes(
        vis,
        K,
        dist,
        rvec,
        obs.T_cam_board[:3, 3].reshape(3, 1),
        axis_length_m,
        3,
    )
    label = f"{obs.kind.upper()}  {obs.n_corners} pts  {obs.reproj_px:.2f} px"
    cv2.rectangle(vis, (16, 16), (16 + 14 * len(label), 52), (16, 22, 28), -1)
    cv2.putText(
        vis,
        label,
        (26, 42),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        (225, 240, 255),
        1,
        cv2.LINE_AA,
    )
    return vis


def render_board_image(
    spec: BoardSpec,
    *,
    dpi: int = 300,
    margin_mm: float = 12.0,
    max_size_px: int | None = None,
) -> np.ndarray:
    """Render a printable board as BGR; optional resizing for a UI preview."""
    spec.validate()
    margin_px = int(round(margin_mm / 25.4 * dpi))
    board = spec.make_board()
    width_m, height_m = spec.physical_size_m()
    board_w_px = max(32, int(round(width_m / 0.0254 * dpi)))
    board_h_px = max(32, int(round(height_m / 0.0254 * dpi)))
    img = board.generateImage(
        (board_w_px, board_h_px), marginSize=0, borderBits=1
    )
    img = cv2.copyMakeBorder(
        img, margin_px, margin_px, margin_px, margin_px, cv2.BORDER_CONSTANT, value=255
    )
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    if max_size_px and max(img.shape[:2]) > max_size_px:
        scale = max_size_px / max(img.shape[:2])
        img = cv2.resize(
            img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA
        )
    return img


@dataclass
class BoardCorrespondences:
    """2D/3D point pairs for camera-intrinsic calibration (no PnP needed)."""

    object_points: np.ndarray
    image_points: np.ndarray
    n_corners: int
    corners: np.ndarray
    ids: np.ndarray
    kind: str = "charuco"
    board: BoardSpec = BoardSpec()


def detect_board_points(
    image: np.ndarray,
    spec: BoardSpec | None = None,
    *,
    min_corners: int = 8,
) -> BoardCorrespondences | None:
    """Auto-detect the layout, requiring an exact match when spec is supplied."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    # Decode once per dictionary. Marker IDs alone cannot distinguish layouts.
    layouts = (spec,) if spec is not None else (BoardSpec(6), BoardSpec(), BoardSpec(5))
    decoded = {}
    candidates = []
    for candidate in layouts:
        board = candidate.make_board()
        if candidate.dictionary not in decoded:
            detector = cv2.aruco.ArucoDetector(board.getDictionary())
            decoded[candidate.dictionary] = detector.detectMarkers(gray)
        markers, marker_ids, _ = decoded[candidate.dictionary]
        if marker_ids is None:
            continue
        charuco_corners, charuco_ids, _, _ = cv2.aruco.CharucoDetector(board).detectBoard(
            gray, markerCorners=markers, markerIds=marker_ids
        )
        if charuco_ids is None or len(charuco_ids) < min_corners:
            continue
        ids = np.asarray(charuco_ids, dtype=np.int32).reshape(-1)
        if board.checkCharucoCornersCollinear(ids):
            continue
        candidates.append((candidate, board, charuco_corners, ids))
    if len(candidates) != 1:
        return None
    detected, board, charuco_corners, ids = candidates[0]
    board_points = np.asarray(board.getChessboardCorners(), dtype=np.float64)
    obj = np.ascontiguousarray(board_points[ids], dtype=np.float64)
    img = np.ascontiguousarray(
        np.asarray(charuco_corners, dtype=np.float64).reshape(-1, 2),
        dtype=np.float64,
    )
    return BoardCorrespondences(
        object_points=obj,
        image_points=img,
        n_corners=int(ids.size),
        corners=np.asarray(charuco_corners, dtype=np.float32).reshape(-1, 1, 2),
        ids=ids.reshape(-1, 1),
        kind="charuco",
        board=detected,
    )


def draw_correspondences(
    image: np.ndarray, corr: BoardCorrespondences | None
) -> np.ndarray:
    vis = image.copy()
    if corr is None:
        cv2.putText(
            vis,
            "BOARD NOT DETECTED",
            (24, 42),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.82,
            (87, 107, 255),
            2,
            cv2.LINE_AA,
        )
        return vis
    cv2.aruco.drawDetectedCornersCharuco(
        vis, np.asarray(corr.corners), np.asarray(corr.ids), (92, 235, 185)
    )
    label = f"{corr.kind.upper()}  {corr.n_corners} pts"
    cv2.rectangle(vis, (16, 16), (16 + 12 * len(label), 52), (16, 22, 28), -1)
    cv2.putText(
        vis,
        label,
        (26, 42),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.62,
        (225, 240, 255),
        1,
        cv2.LINE_AA,
    )
    return vis
