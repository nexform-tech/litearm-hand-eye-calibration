"""Shared application state for the calibration workflow."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .core.boards import BoardObservation, BoardSpec
from .core.calibration import CalibrationRun
from .core.dataset import MODE_EYE_IN_HAND, Dataset


@dataclass
class AppState:
    mode: str = MODE_EYE_IN_HAND
    dataset: Dataset | None = None
    board: BoardSpec | None = None
    K: np.ndarray | None = None
    dist: np.ndarray | None = None
    observations: list[BoardObservation | None] = field(default_factory=list)
    manual_excluded: set[int] = field(default_factory=set)
    min_corners: int = 8
    max_reproj_px: float = 2.0
    run: CalibrationRun | None = None
    selected_method: str | None = None
    selected_sample: int = 0
    detections_done: bool = False

    def clear_dataset(self) -> None:
        self.dataset = None
        self.observations = []
        self.manual_excluded = set()
        self.run = None
        self.selected_method = None
        self.selected_sample = 0
        self.detections_done = False

    def reset_for_mode(self, mode: str) -> None:
        self.clear_dataset()
        self.mode = mode

    def attach_dataset(self, dataset: Dataset) -> None:
        self.dataset = dataset
        self.observations = [None] * len(dataset.samples)
        self.manual_excluded = set()
        self.run = None
        self.selected_method = None
        self.selected_sample = 0
        self.detections_done = False
        self.board = dataset.board
        if self.board is not None:
            self.min_corners = min(self.min_corners, self.board.corner_count)
        if dataset.has_intrinsics:
            self.K = dataset.K
            self.dist = dataset.dist

    def invalidate_run(self) -> None:
        self.run = None
        self.selected_method = None

    def status(self, index: int) -> str:
        if index < 0 or index >= len(self.observations):
            return "未检测"
        obs = self.observations[index]
        if obs is None:
            return "未检测"
        if index in self.manual_excluded:
            return "已排除"
        if obs.n_corners < self.min_corners:
            return "角点不足"
        if obs.reproj_px > self.max_reproj_px:
            return "误差超限"
        return "通过"

    @property
    def included_indices(self) -> list[int]:
        return [
            i for i in range(len(self.observations)) if self.status(i) == "通过"
        ]

    def counts(self) -> dict[str, int]:
        counts = {
            "通过": 0,
            "未检测": 0,
            "已排除": 0,
            "角点不足": 0,
            "误差超限": 0,
        }
        for i in range(len(self.observations)):
            counts[self.status(i)] = counts.get(self.status(i), 0) + 1
        return counts

    def included_poses_and_observations(
        self,
    ) -> tuple[list[np.ndarray], list[np.ndarray], list[int]]:
        if self.dataset is None:
            return [], [], []
        indices = self.included_indices
        poses = [self.dataset.samples[i].T_base_flange for i in indices]
        observations = []
        for i in indices:
            obs = self.observations[i]
            assert obs is not None
            observations.append(obs.T_cam_board)
        return poses, observations, indices

    def can_solve(self) -> bool:
        return (
            self.dataset is not None
            and self.board is not None
            and self.K is not None
            and self.dist is not None
            and len(self.included_indices) >= 3
        )
