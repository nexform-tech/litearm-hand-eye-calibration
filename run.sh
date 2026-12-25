#!/usr/bin/env bash
# Launch HandEye Studio.  Override the interpreter with PYTHON_BIN=... if needed.
set -euo pipefail
cd "$(dirname "$0")"

source ./runtime.sh

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "找不到 Python：$PYTHON_BIN" >&2
    exit 1
fi

if ! "$PYTHON_BIN" - <<'PY' >/dev/null 2>&1
import cv2, numpy, matplotlib, yaml
from PyQt5.QtWidgets import QApplication
assert hasattr(cv2, "aruco")
assert hasattr(cv2.aruco, "CharucoDetector")
assert hasattr(cv2, "calibrateHandEye")
PY
then
    echo "缺少运行依赖（PyQt5 / OpenCV contrib / NumPy / Matplotlib / PyYAML）。" >&2
    echo "可执行：./install.sh" >&2
    echo "也可用 PYTHON_BIN=/path/to/python ./run.sh 指定解释器。" >&2
    exit 1
fi

if ! "$PYTHON_BIN" -c "import pyrealsense2" >/dev/null 2>&1; then
    echo "提示：未安装 pyrealsense2，RealSense 采集不可用；USB/UVC 相机仍可使用。" >&2
fi
if ! "$PYTHON_BIN" -c "import pyorbbecsdk" >/dev/null 2>&1; then
    echo "提示：未安装 pyorbbecsdk2，Orbbec 专用采集不可用。" >&2
fi
if ! "$PYTHON_BIN" -c "import litearm" >/dev/null 2>&1; then
    echo "提示：当前 Python 找不到 litearm SDK，现场机械臂连接不可用。" >&2
fi

exec env PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" -m handeye_studio.app "$@"
