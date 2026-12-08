"""Calibration-board definitions, rendering and detection."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Any

import cv2
import numpy as np

BOARD_TYPES = {
    "charuco": "ChArUco 板",
    "aruco_grid": "ArUco 网格板",
    "custom_grid": "自定义 ArUco 布局",
}

DICTIONARIES = [
    "DICT_4X4_50",
    "DICT_4X4_100",
    "DICT_4X4_250",
    "DICT_4X4_1000",
    "DICT_5X5_50",
    "DICT_5X5_100",
    "DICT_5X5_250",
    "DICT_5X5_1000",
    "DICT_6X6_50",
    "DICT_6X6_100",
    "DICT_6X6_250",
    "DICT_6X6_1000",
    "DICT_7X7_50",
    "DICT_7X7_100",
    "DICT_7X7_250",
    "DICT_7X7_1000",
    "DICT_ARUCO_ORIGINAL",
]


@dataclass
class CustomGridBoard:
    """An ArUco board with an explicit marker-ID layout.

    ``layout[row][col]`` is read from the board's top-left with +x right and
    +y down.  A cell holds a marker ID or ``None``.
    """

    layout: list[list[int | None]]
    square_length_m: float
    marker_length_m: float
    dictionary_name: str
    dictionary: Any = field(repr=False)

    @property
    def rows(self) -> int:
        return len(self.layout)

    @property
    def cols(self) -> int:
        return len(self.layout[0])

    def getDictionary(self) -> Any:
        return self.dictionary

    def marker_center(self, marker_id: int) -> tuple[float, float] | None:
        for r, row in enumerate(self.layout):
            for c, value in enumerate(row):
                if value is not None and int(value) == int(marker_id):
                    return (
                        (c + 0.5) * float(self.square_length_m),
                        (r + 0.5) * float(self.square_length_m),
                    )
        return None


@dataclass
class BoardSpec:
    board_type: str = "charuco"
    squares_x: int = 7
    squares_y: int = 5
    square_length_m: float = 0.030
    marker_length_m: float = 0.022
    dictionary: str = "DICT_5X5_1000"
    legacy_pattern: bool = False
    markers_x: int = 3
    markers_y: int = 6
    marker_separation_m: float = 0.010
    layout: list[list[int | None]] | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> BoardSpec:
        if not isinstance(value, dict):
            raise ValueError("标定板配置必须是 JSON 对象")
        raw_layout = value.get("layout")
        layout = None
        if raw_layout is not None:
            layout = [
                [None if v is None else int(v) for v in row] for row in raw_layout
            ]
        board_type = str(
            value.get("board_type", value.get("type", "charuco"))
        ).lower()
        if layout is not None and "board_type" not in value:
            board_type = "custom_grid"
        if "square_size_mm" in value:
            value = {**value, "square_length_m": float(value["square_size_mm"]) / 1000}
        if "marker_size_mm" in value:
            value = {**value, "marker_length_m": float(value["marker_size_mm"]) / 1000}
        return cls(
            board_type=board_type,
            squares_x=int(value.get("squares_x", 7)),
            squares_y=int(value.get("squares_y", 5)),
            square_length_m=float(value.get("square_length_m", 0.030)),
            marker_length_m=float(value.get("marker_length_m", 0.022)),
            dictionary=str(value.get("dictionary", "DICT_5X5_1000")),
            legacy_pattern=bool(value.get("legacy_pattern", False)),
            markers_x=int(value.get("markers_x", 3)),
            markers_y=int(value.get("markers_y", 6)),
            marker_separation_m=float(value.get("marker_separation_m", 0.010)),
            layout=layout,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def validate(self) -> None:
        if self.board_type not in BOARD_TYPES:
            raise ValueError(f"未知板卡类型 {self.board_type!r}")
        if not hasattr(cv2.aruco, self.dictionary):
            raise ValueError(f"未知 ArUco 字典 {self.dictionary!r}")
        if self.marker_length_m <= 0:
            raise ValueError("标记边长必须大于 0")
        if self.board_type == "aruco_grid":
            if self.markers_x < 1 or self.markers_y < 1:
                raise ValueError("ArUco 网格板至少需要 1 个标记")
            if self.marker_separation_m < 0:
                raise ValueError("标记间距不能为负")
        else:
            if self.square_length_m <= 0:
                raise ValueError("方格边长必须大于 0")
            if self.marker_length_m >= self.square_length_m:
                raise ValueError("标记边长必须小于方格边长")
        if self.board_type == "charuco":
            if self.squares_x < 3 or self.squares_y < 3:
                raise ValueError("ChArUco 板每个方向至少需要 3 个方格")
        elif self.board_type == "custom_grid":
            if not self.layout:
                raise ValueError("自定义布局板缺少 layout")
            cols = len(self.layout[0])
            if cols < 1 or any(len(row) != cols for row in self.layout):
                raise ValueError("layout 必须是矩形")
            ids = [int(v) for row in self.layout for v in row if v is not None]
            if not ids:
                raise ValueError("layout 中没有标记 ID")
            if len(ids) != len(set(ids)):
                raise ValueError("layout 中存在重复标记 ID")

    def make_board(self) -> Any:
        self.validate()
        dictionary = cv2.aruco.getPredefinedDictionary(
            getattr(cv2.aruco, self.dictionary)
        )
        if self.board_type == "aruco_grid":
            return cv2.aruco.GridBoard(
                (self.markers_x, self.markers_y),
                float(self.marker_length_m),
                float(self.marker_separation_m),
                dictionary,
            )
        if self.board_type == "custom_grid":
            assert self.layout is not None
            return CustomGridBoard(
                layout=[
                    [None if v is None else int(v) for v in row]
                    for row in self.layout
                ],
                square_length_m=float(self.square_length_m),
                marker_length_m=float(self.marker_length_m),
                dictionary_name=self.dictionary,
                dictionary=dictionary,
            )
        board = cv2.aruco.CharucoBoard(
            (self.squares_x, self.squares_y),
            float(self.square_length_m),
            float(self.marker_length_m),
            dictionary,
        )
        if self.legacy_pattern and hasattr(board, "setLegacyPattern"):
            board.setLegacyPattern(True)
        return board

    def physical_size_m(self) -> tuple[float, float]:
        if self.board_type == "aruco_grid":
            width = self.markers_x * self.marker_length_m + max(
                0, self.markers_x - 1
            ) * self.marker_separation_m
            height = self.markers_y * self.marker_length_m + max(
                0, self.markers_y - 1
            ) * self.marker_separation_m
            return float(width), float(height)
        if self.board_type == "custom_grid" and self.layout:
            return (
                len(self.layout[0]) * self.square_length_m,
                len(self.layout) * self.square_length_m,
            )
        return self.squares_x * self.square_length_m, self.squares_y * self.square_length_m

    def describe(self) -> str:
        if self.board_type == "charuco":
            return (
                f"ChArUco {self.squares_x}×{self.squares_y} · "
                f"{self.square_length_m * 1000:.1f}/{self.marker_length_m * 1000:.1f} mm"
            )
        if self.board_type == "aruco_grid":
            return (
                f"ArUco {self.markers_x}×{self.markers_y} · "
                f"{self.marker_length_m * 1000:.1f} mm"
            )
        rows = len(self.layout or [])
        cols = len(self.layout[0]) if self.layout else 0
        count = sum(v is not None for row in (self.layout or []) for v in row)
        return f"自定义 {rows}×{cols} · {count} 个标记"


@dataclass
class BoardObservation:
    T_cam_board: np.ndarray
    reproj_px: float
    n_corners: int
    corners: np.ndarray | list[np.ndarray]
    ids: np.ndarray
    kind: str = "charuco"


def _pose_from_pnp(
    obj_pts: np.ndarray,
    img_pts: np.ndarray,
    K: np.ndarray,
    dist: np.ndarray,
    *,
    corners: np.ndarray | list[np.ndarray],
    ids: np.ndarray,
    kind: str,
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
    )


def _detect_charuco(
    gray: np.ndarray, board: Any, K: np.ndarray, dist: np.ndarray, min_corners: int
) -> BoardObservation | None:
    detector = cv2.aruco.CharucoDetector(board)
    charuco_corners, charuco_ids, _mc, _mi = detector.detectBoard(gray)
    if charuco_corners is None or charuco_ids is None:
        return None
    ids = np.asarray(charuco_ids, dtype=np.int32).reshape(-1)
    if ids.size < min_corners:
        return None
    board_points = np.asarray(board.getChessboardCorners(), dtype=np.float64)
    obj = np.ascontiguousarray(board_points[ids], dtype=np.float64)
    img = np.ascontiguousarray(
        np.asarray(charuco_corners, dtype=np.float64).reshape(-1, 2),
        dtype=np.float64,
    )
    return _pose_from_pnp(
        obj,
        img,
        K,
        dist,
        corners=np.asarray(charuco_corners, dtype=np.float32).reshape(-1, 1, 2),
        ids=ids.reshape(-1, 1),
        kind="charuco",
    )


def _detect_aruco_family(
    gray: np.ndarray,
    board: Any,
    K: np.ndarray,
    dist: np.ndarray,
    min_corners: int,
) -> BoardObservation | None:
    dictionary = board.getDictionary()
    detector = cv2.aruco.ArucoDetector(dictionary, cv2.aruco.DetectorParameters())
    corners, ids, _rejected = detector.detectMarkers(gray)
    if ids is None or len(ids) == 0:
        return None
    flat_ids = np.asarray(ids, dtype=np.int32).reshape(-1)

    if isinstance(board, CustomGridBoard):
        half = 0.5 * float(board.marker_length_m)
        offsets = ((-half, -half), (half, -half), (half, half), (-half, half))
        obj_pts: list[list[float]] = []
        img_pts: list[list[float]] = []
        used_corners: list[np.ndarray] = []
        used_ids: list[int] = []
        for marker_corners, marker_id in zip(corners, flat_ids):
            center = board.marker_center(int(marker_id))
            if center is None:
                continue
            cx, cy = center
            for dx, dy in offsets:
                obj_pts.append([cx + dx, cy + dy, 0.0])
            img_pts.extend(
                np.asarray(marker_corners, dtype=np.float64).reshape(4, 2).tolist()
            )
            used_corners.append(
                np.asarray(marker_corners, dtype=np.float32).reshape(1, 4, 2)
            )
            used_ids.append(int(marker_id))
        if len(obj_pts) < min_corners:
            return None
        return _pose_from_pnp(
            np.asarray(obj_pts, dtype=np.float64),
            np.asarray(img_pts, dtype=np.float64),
            K,
            dist,
            corners=np.asarray(used_corners, dtype=np.float32),
            ids=np.asarray(used_ids, dtype=np.int32).reshape(-1, 1),
            kind="aruco",
        )

    try:
        obj_pts, img_pts = board.matchImagePoints(corners, flat_ids.reshape(-1, 1))
    except cv2.error:
        return None
    if obj_pts is None or img_pts is None:
        return None
    obj = np.asarray(obj_pts, dtype=np.float64).reshape(-1, 3)
    img = np.asarray(img_pts, dtype=np.float64).reshape(-1, 2)
    if obj.shape[0] < min_corners:
        return None
    return _pose_from_pnp(
        obj,
        img,
        K,
        dist,
        corners=tuple(
            np.asarray(c, dtype=np.float32).reshape(1, 4, 2) for c in corners
        ),
        ids=flat_ids.reshape(-1, 1),
        kind="aruco",
    )


def detect_board(
    image: np.ndarray,
    spec: BoardSpec,
    K: np.ndarray,
    dist: np.ndarray,
    *,
    min_corners: int = 8,
) -> BoardObservation | None:
    """Detect ``spec`` in a BGR (or gray) image and return ``T_cam_board``."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    board = spec.make_board()
    if spec.board_type == "charuco":
        return _detect_charuco(gray, board, K, dist, min_corners)
    return _detect_aruco_family(gray, board, K, dist, min_corners)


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
    if obs.kind == "charuco":
        cv2.aruco.drawDetectedCornersCharuco(
            vis,
            np.asarray(obs.corners),
            np.asarray(obs.ids),
            (92, 235, 185),
        )
    else:
        cv2.aruco.drawDetectedMarkers(
            vis,
            [np.asarray(c) for c in obs.corners],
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
    if spec.board_type == "aruco_grid":
        board = spec.make_board()
        # GridBoard.generateImage needs marker and gap pixels to line up with
        # the physical ratio; arbitrary rounded canvas sizes can trigger an
        # OpenCV ROI assertion.  Choose exact integer cell dimensions.
        ratio = Fraction(
            spec.marker_separation_m / spec.marker_length_m
        ).limit_denominator(64)
        unit = max(1, ratio.denominator)
        target_marker = spec.marker_length_m / 0.0254 * dpi
        marker_px = max(3 * unit, int(round(target_marker / unit)) * unit)
        gap_px = max(0, int(round(marker_px * ratio)))
        board_w_px = spec.markers_x * marker_px + max(
            0, spec.markers_x - 1
        ) * gap_px
        board_h_px = spec.markers_y * marker_px + max(
            0, spec.markers_y - 1
        ) * gap_px
        img = board.generateImage(
            (board_w_px, board_h_px), marginSize=0, borderBits=1
        )
    elif spec.board_type == "charuco":
        board = spec.make_board()
        width_m, height_m = spec.physical_size_m()
        board_w_px = max(32, int(round(width_m / 0.0254 * dpi)))
        board_h_px = max(32, int(round(height_m / 0.0254 * dpi)))
        img = board.generateImage(
            (board_w_px, board_h_px), marginSize=0, borderBits=1
        )
    else:
        assert spec.layout is not None
        dictionary = cv2.aruco.getPredefinedDictionary(
            getattr(cv2.aruco, spec.dictionary)
        )
        ppm = dpi / 0.0254
        width_px = max(32, int(round(len(spec.layout[0]) * spec.square_length_m * ppm)))
        height_px = max(32, int(round(len(spec.layout) * spec.square_length_m * ppm)))
        img = np.full((height_px, width_px), 255, dtype=np.uint8)
        marker_px = max(8, int(round(spec.marker_length_m * ppm)))
        for r, row in enumerate(spec.layout):
            for c, marker_id in enumerate(row):
                if marker_id is None:
                    continue
                marker = cv2.aruco.generateImageMarker(
                    dictionary, int(marker_id), marker_px, borderBits=1
                )
                cx = int(round((c + 0.5) * spec.square_length_m * ppm))
                cy = int(round((r + 0.5) * spec.square_length_m * ppm))
                x0 = cx - marker_px // 2
                y0 = cy - marker_px // 2
                img[y0 : y0 + marker_px, x0 : x0 + marker_px] = marker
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
    corners: np.ndarray | list[np.ndarray]
    ids: np.ndarray
    kind: str = "charuco"


def detect_board_points(
    image: np.ndarray,
    spec: BoardSpec,
    *,
    min_corners: int = 8,
) -> BoardCorrespondences | None:
    """Detect board points and return correspondences for ``calibrateCamera``."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    board = spec.make_board()
    if spec.board_type == "charuco":
        detector = cv2.aruco.CharucoDetector(board)
        charuco_corners, charuco_ids, _mc, _mi = detector.detectBoard(gray)
        if charuco_corners is None or charuco_ids is None:
            return None
        ids = np.asarray(charuco_ids, dtype=np.int32).reshape(-1)
        if ids.size < min_corners:
            return None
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
        )

    dictionary = board.getDictionary()
    detector = cv2.aruco.ArucoDetector(dictionary, cv2.aruco.DetectorParameters())
    corners, ids, _rejected = detector.detectMarkers(gray)
    if ids is None or len(ids) == 0:
        return None
    flat_ids = np.asarray(ids, dtype=np.int32).reshape(-1)
    if isinstance(board, CustomGridBoard):
        half = 0.5 * float(board.marker_length_m)
        offsets = ((-half, -half), (half, -half), (half, half), (-half, half))
        obj_list: list[list[float]] = []
        img_list: list[list[float]] = []
        used_corners: list[np.ndarray] = []
        used_ids: list[int] = []
        for marker_corners, marker_id in zip(corners, flat_ids):
            center = board.marker_center(int(marker_id))
            if center is None:
                continue
            cx, cy = center
            for dx, dy in offsets:
                obj_list.append([cx + dx, cy + dy, 0.0])
            img_list.extend(
                np.asarray(marker_corners, dtype=np.float64).reshape(4, 2).tolist()
            )
            used_corners.append(
                np.asarray(marker_corners, dtype=np.float32).reshape(1, 4, 2)
            )
            used_ids.append(int(marker_id))
        if len(obj_list) < min_corners:
            return None
        return BoardCorrespondences(
            object_points=np.asarray(obj_list, dtype=np.float64),
            image_points=np.asarray(img_list, dtype=np.float64),
            n_corners=len(obj_list),
            corners=np.asarray(used_corners, dtype=np.float32),
            ids=np.asarray(used_ids, dtype=np.int32).reshape(-1, 1),
            kind="aruco",
        )

    try:
        obj_pts, img_pts = board.matchImagePoints(corners, flat_ids.reshape(-1, 1))
    except cv2.error:
        return None
    if obj_pts is None or img_pts is None:
        return None
    obj = np.asarray(obj_pts, dtype=np.float64).reshape(-1, 3)
    img = np.asarray(img_pts, dtype=np.float64).reshape(-1, 2)
    if obj.shape[0] < min_corners:
        return None
    return BoardCorrespondences(
        object_points=obj,
        image_points=img,
        n_corners=int(obj.shape[0]),
        corners=tuple(
            np.asarray(c, dtype=np.float32).reshape(1, 4, 2) for c in corners
        ),
        ids=flat_ids.reshape(-1, 1),
        kind="aruco",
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
    if corr.kind == "charuco":
        cv2.aruco.drawDetectedCornersCharuco(
            vis, np.asarray(corr.corners), np.asarray(corr.ids), (92, 235, 185)
        )
    else:
        cv2.aruco.drawDetectedMarkers(
            vis,
            [np.asarray(c) for c in corr.corners],
            np.asarray(corr.ids),
            (92, 235, 185),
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
