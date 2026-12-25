#!/usr/bin/env bash
# Install the light edition without touching the system Python's packages.
set -euo pipefail
cd "$(dirname "$0")"
system=1
hardware=1
check=0
dev=0
for arg in "$@"; do
    case "$arg" in
        --no-system) system=0 ;;
        --base-only) hardware=0 ;;
        --check) check=1 ;;
        --dev) dev=1 ;;
        -h|--help)
            cat <<'HELP'
用法  ./install.sh [--no-system] [--base-only] [--dev] [--check]
默认安装桌面依赖、RealSense、Orbbec 和 LiteArm，并配置本机 USB 权限。
  --no-system   跳过 apt 和 udev，无需 sudo
  --base-only   仅安装离线标定和 USB/UVC 基础环境，不写厂商规则
  --dev         包含 pytest 和 PDF 测试工具
  --check       只检查当前启动环境，不安装、不打开设备
HAND_EYE_VENV 指定独立虚拟环境目录，PYTHON_BIN 指定创建环境用的 Python。
HELP
            exit 0 ;;
        *) echo "未知参数 $arg，请运行 ./install.sh --help" >&2; exit 2 ;;
    esac
done
venv="${HAND_EYE_VENV:-$HOME/.venvs/handeye_studio_light}"
python_bin="${PYTHON_BIN:-/usr/bin/python3}"
if (( check )); then
    source ./runtime.sh
    py="$PYTHON_BIN"
else
    if (( EUID == 0 )); then
        echo "请使用普通用户运行，脚本只在配置系统依赖和权限时调用 sudo。" >&2
        exit 1
    fi
    [[ "$venv" == /* ]] || { echo 'HAND_EYE_VENV 必须是绝对路径' >&2; exit 2; }
    if (( system )); then
        command -v apt-get >/dev/null || { echo '非 Debian/Ubuntu 请先准备系统依赖，再使用 --no-system'; exit 1; }
        packages=(python3 python3-venv libusb-1.0-0 libgl1 libegl1 libfontconfig1
            libxkbcommon-x11-0 libxcb-xinerama0 libxcb-icccm4 libxcb-image0
            libxcb-keysyms1 libxcb-render-util0 libxcb-xfixes0 libxcb-shape0
            libxcb-randr0 libxcb-xkb1 libxcb-sync1 libxcb-cursor0 libdbus-1-3
            libx11-xcb1 fonts-noto-cjk udev)
        if (( dev )); then packages+=(poppler-utils); fi
        missing=()
        for package in "${packages[@]}"; do
            if ! dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q 'install ok installed'; then
                missing+=("$package")
            fi
        done
        if (( ${#missing[@]} )); then
            echo "将补齐系统依赖：${missing[*]}"
            sudo apt-get update
            sudo apt-get install -y --no-install-recommends "${missing[@]}"
        fi
    fi
    if [[ ! -e "$venv/pyvenv.cfg" ]]; then
        [[ ! -e "$venv" ]] || { echo "目录已存在且不是虚拟环境：$venv" >&2; exit 1; }
        "$python_bin" -m venv "$venv" || { echo '创建环境失败，请检查对应的 python3-venv 包。' >&2; exit 1; }
    fi
    py="$venv/bin/python"
    export PIP_DISABLE_PIP_VERSION_CHECK=1
    unset PYTHONPATH PYTHONHOME
    echo "安装环境 $venv"
    extras="app"
    if (( hardware )); then extras="$extras,hardware"; fi
    if (( dev )); then extras="$extras,dev"; fi
    "$py" -m pip install --only-binary=:all: -e ".[$extras]"
    if (( hardware )); then
        # The SDK's examples pull a conflicting cv2 wheel. Only the native binding is used.
        "$py" -m pip install --only-binary=:all: --no-deps 'pyorbbecsdk2==2.1.2'
    fi
fi

echo "检查环境 $py"
QT_QPA_PLATFORM=offscreen "$py" - "$hardware" "$dev" <<'PY'
import sys
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
import subprocess
import shutil
import cv2, numpy, matplotlib, yaml
from PyQt5.QtCore import QLibraryInfo
from PyQt5.QtWidgets import QApplication
from handeye_studio.ui.main_window import MainWindow
from handeye_studio.core.boards import BoardSpec, detect_board_points, render_board_image

app = QApplication([])
plugin = Path(QLibraryInfo.location(QLibraryInfo.PluginsPath)) / "platforms/libqxcb.so"
if shutil.which("ldd") and plugin.exists():
    libs = subprocess.check_output(["ldd", str(plugin)], text=True)
    missing = [line.strip() for line in libs.splitlines() if "not found" in line]
    if missing:
        sys.exit("Qt 桌面依赖缺失：" + ", ".join(missing))
spec = BoardSpec()
points = detect_board_points(render_board_image(spec, max_size_px=600), spec)
if points is None or points.n_corners != 24 or not hasattr(cv2, "calibrateHandEye"):
    sys.exit("OpenCV 标定接口或角点检测异常")
print("通过：Qt、OpenCV", cv2.__version__, "ChArUco 24/24")
console = Path(sys.executable).parent / "handeye-studio"
if not console.exists():
    console = Path(shutil.which("handeye-studio") or "")
if not console.is_file() or subprocess.run(
    [str(console), "--help"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
).returncode:
    sys.exit("handeye-studio 入口不可用")
print("通过：handeye-studio 入口")
checks = []
if int(sys.argv[1]):
    checks += [("pyrealsense2", "pyrealsense2", ("context", "pipeline")),
               ("pyorbbecsdk", "pyorbbecsdk2", ("Context", "Pipeline", "OBSensorType")),
               ("litearm", "litearm-python", ("Arm", "find_cdc_port"))]
if int(sys.argv[2]):
    checks.append(("pytest", "pytest", ("main",)))
    if not shutil.which("pdftoppm"):
        sys.exit("PDF 测试需要 poppler-utils")
errors = []
for name, package, symbols in checks:
    try:
        module = import_module(name)
        for symbol in symbols:
            getattr(module, symbol)
        if name == "litearm":
            for method in ("connect", "get_tcp", "zero_g_start", "zero_g_stop", "close"):
                getattr(module.Arm, method)
        print("通过：", name, getattr(module, "__version__", None) or version(package))
    except Exception as exc:
        errors.append(f"{name}: {exc}")
if errors:
    sys.exit("组件检查失败：" + "；".join(errors))
PY
if (( check )); then exit 0; fi

if (( system && hardware )); then
    rules=/etc/udev/rules.d/70-handeye-studio.rules
    if ! cmp -s handeye.rules "$rules"; then
        if [[ -e "$rules" || -L "$rules" ]]; then
            echo "已存在不同的权限规则，保留原文件，请对照 handeye.rules 检查 $rules" >&2
            exit 1
        fi
        sudo install -o root -g root -m 0644 handeye.rules "$rules"
    fi
    sudo udevadm control --reload-rules
    echo "USB 权限已配置。请拔插一次相机和机械臂后再连接。"
fi
touch "$venv/.handeye-ready"
echo '安装及环境检查完成，运行 ./run.sh 启动。'
