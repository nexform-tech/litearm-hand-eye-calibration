[English](architecture.md) | 简体中文

本文档面向扩展界面、标定算法或硬件集成的维护人员，描述 HandEye Studio 浅色版的架构。

# 架构

## 背景

HandEye Studio 是基于 PyQt5 的桌面应用，用于标定相机与 LiteArm 机械臂法兰之间的刚体变换。它可离线处理已采集的数据集，也可通过串口读取 LiteArm 位姿并同步采集相机图像。除显式的零重力请求外，程序不发送机械臂运动指令，不写入相机设置，也不采集深度数据。

主要约束：变换统一用 `T_A_B` 把 B 坐标系映射到 A，平移单位为米；数据集优先使用自带内参；内参按数据集、本地保存记录、厂商参数的顺序解析；OpenCV contrib 4.10.0.84 是唯一的 OpenCV 安装。

## 组件

| 组件 | 职责 | 依赖 |
|---|---|---|
| `src/handeye_studio/app.py` | Qt 应用入口与主题启动 | `handeye_studio.ui.main_window` |
| `src/handeye_studio/state.py` | 工作流共享状态：模式、数据集、板卡、内参、观测、求解结果 | numpy、core 模块 |
| `core/geometry.py` | 刚体变换约定、RPY 与四元数工具 | numpy |
| `core/boards.py` | ChArUco 7×5 与旧版 5×5 板卡定义、生成和检测 | OpenCV |
| `core/dataset.py` | 加载 `capture.json`、JSON、CSV / TSV 清单 | numpy、OpenCV |
| `core/intrinsics.py` | 内参标定、厂商模型适配、本地记录匹配 | OpenCV、numpy |
| `core/camera_probe.py` | 在独立进程中枚举设备并读取能力 | core/hardware、core/intrinsics |
| `core/hardware.py` | 相机与 LiteArm 串口适配；延迟导入厂商 SDK | RealSense / Orbbec / LiteArm SDK、OpenCV、POSIX 文件 I/O |
| `core/capture.py` | 现场采集会话与清单持久化 | core/hardware |
| `core/calibration.py` | 两种模式的手眼求解、残差和质量标签 | OpenCV、numpy |
| `core/demo.py` | 合成示例数据 | OpenCV |
| `core/export.py` | JSON / YAML 结果负载与文件输出 | PyYAML |
| `ui/main_window.py` | 窗口框架、工作流步骤、页面导航 | 各页面 |
| `ui/data_page.py` | 准备页：模式、板卡 PDF、内参、数据集入口 | core/intrinsics、core/dataset |
| `ui/detect_page.py` | 检测复查与逐视角筛选 | core/boards |
| `ui/results_page.py` | 方法对比、残差图、3D 场景、导出 | core/calibration、core/export |
| `ui/capture_dialog.py`、`ui/intrinsics_dialog.py` | 现场采集与内参采集窗口 | core/hardware、core/capture |
| `ui/camera_monitor.py`、`ui/camera_worker.py` | 后台设备监控与取帧线程 | core/camera_probe |
| `ui/standard_board.py` | 可打印 ChArUco 板卡预览与 A4 PDF | core/boards、Qt PDF |
| `ui/theme.py`、`ui/widgets.py`、`ui/charts.py` | 浅色主题色、共用控件、残差图、QPainter 3D 场景 | PyQt5、matplotlib |
| `install.sh`、`runtime.sh`、`run.sh`、`start.sh`、`handeye.rules` | 环境安装、解释器选择、启动与设备权限 | bash、apt、udev |

## 打包

`pyproject.toml` 定义发行包 `litearm-hand-eye-calibration`，导入包为 `src/` 下的 `handeye_studio`。核心依赖为 `numpy`、`opencv-contrib-python-headless==4.10.0.84` 和 `PyYAML`。可选依赖有 `app`（PyQt5 与 Matplotlib）、`hardware`（RealSense 与 LiteArm SDK）和 `dev`（pytest）。`pyorbbecsdk2` 以 `--no-deps` 单独安装。内置示例数据作为包数据位于 `handeye_studio/data/datasets`，通过 `handeye_studio.data` 暴露。

## 数据流

1. 用户在准备页选择模式并载入数据集或内置示例。数据集解析器把图像、`T_base_flange` 位姿、板卡参数和内参读入 `state.py`。
2. 内参解析依次检查数据集、`calibrations/intrinsics/` 中的本地记录和厂商参数。界面显示内参来源，不用默认值冒充真实内参。
3. 板卡检测在每张图像中查找 ChArUco 角点并求解 `T_cam_board`；检测页显示角点数量和重投影误差用于筛选。
4. `core/calibration.py` 运行 5 种手眼求解方法，按中位平移残差排序，并把结果存入共享状态。
5. 结果页可视化残差和 3D 场景，`core/export.py` 把 JSON 或 YAML 写入 `handeye_result/`。
6. 现场采集时，采集窗口把相机图像与 LiteArm 串口位姿配对，并把图像和 `capture.json` 保存到 `captures/`。

## 边界

- 本仓库包含桌面应用、标定算法、硬件适配、安装脚本、内置示例和文档。
- 厂商 SDK（RealSense、Orbbec、LiteArm）由 `install.sh` 安装到用户环境，不随仓库提交。
- 用户数据集、采集、标定结果和 SDK 日志保留在本地，并由 `.gitignore` 排除。
- 固件行为、厂商内参精度和机械臂安全不在本代码库范围内。

## 决策

- 使用单一 OpenCV contrib headless 版本，避免与 PyQt5 的 Qt 插件冲突并保持标定数值稳定。
- 内部统一以米为平移单位，并在文档、导出和界面中一致地使用 `T_A_B` 语义。
- 内参优先使用数据集，其次按设备匹配本地记录，最后使用厂商内参；绝不把默认值当作真实标定。
- 相机探测放在独立进程，并在采集或标定窗口打开期间暂停探测，避免后台枚举占用设备。
- 打印和示例只提供 7×5 ChArUco 板卡，同时兼容旧版 5×5 数据集。
