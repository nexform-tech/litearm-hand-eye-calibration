"""Packaged data files: the built-in example datasets."""

from __future__ import annotations

from pathlib import Path

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"


def demo_dataset_dir(mode: str) -> Path:
    """Return the packaged example dataset directory for ``mode``."""
    return DATASETS_DIR / f"demo_{mode}"
