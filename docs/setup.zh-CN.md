[English](setup.md) | 简体中文

本指南面向 Ubuntu 桌面用户，说明如何安装 HandEye Studio 浅色版并在标定前验证环境。

# 安装

## 前置条件

- Ubuntu 22.04 x86_64 桌面系统，首次安装需要联网。
- 系统 Python 3.10（`/usr/bin/python3`），并具备配置 apt 和 udev 所需的 `sudo` 权限。
- 现场采集需要 LiteArm 机械臂和 RealSense、Orbbec 或 UVC 相机；内置示例无需硬件。

## 1. 安装依赖

在项目根目录执行：

```bash
bash start.sh
```

首次运行会调用 `install.sh`，创建 `~/.venvs/handeye_studio_light`，按 `pyproject.toml` 安装本包及其可选依赖，并下载厂商 SDK。准备开发环境并检查：

```bash
./install.sh --dev
./install.sh --check --dev
```

已有系统库及设备权限时可使用 `./install.sh --no-system`；只需离线数据或普通 UVC 相机时使用 `./install.sh --base-only`。设置绝对路径的 `HAND_EYE_VENV` 可改用其他虚拟环境；启动时设置 `PYTHON_BIN` 可覆盖解释器。

**不要**用 `sudo` 启动整个程序。以普通用户运行 `install.sh`，脚本仅在安装系统包和 udev 规则时请求 `sudo`。

## 2. 构建

项目是由 `pyproject.toml` 定义的纯 Python 包，没有单独的构建步骤。在当前环境安装开发版本：

```bash
pip install -e ".[app,dev]"
```

`pyproject.toml` 固定 `opencv-contrib-python-headless==4.10.0.84`，请保持单一 OpenCV contrib 安装。`install.sh` 安装同一个包，并启用 `app`、`hardware` 和 `dev` 可选依赖。

## 3. 验证

不打开硬件，检查运行库、标定板识别和 SDK 接口：

```bash
./install.sh --check
```

预期结果：检查成功退出，并报告运行库、OpenCV 和 SDK 接口。SDK 导入成功只能证明软件接口可加载，实机还需确认彩色画面及内参来源。

运行测试套件：

```bash
./run_tests.sh
```

预期结果：全部测试通过（完整开发环境中为 `49 passed`；缺少可选工具时跳过 RealSense 和 PDF 检查）。

## 4. 运行工作台

```bash
./run.sh
```

在「标定准备」载入眼在手上或眼在手外示例，检查检测、求解并导出结果。流程和数据格式见 [README](../README.zh-CN.md)。

## 故障排查

**首次安装下载软件包失败**

检查网络和 Ubuntu 软件源，确认 `uname -m` 为 `x86_64`，并核对 `/usr/bin/python3 --version` 为 3.10。

**相机画面黑屏**

关闭其他占用设备的程序，重新插拔相机，检查 USB 权限和彩色分辨率。Orbbec 重新连接前先排查残留的相机探测进程。详见 [AGENTS.md](../AGENTS.md)。

**无显示环境下测试报 QApplication 错误**

使用 `QT_QPA_PLATFORM=offscreen ./run_tests.sh` 运行测试。
