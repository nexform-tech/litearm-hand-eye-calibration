# HandEye Studio 浅色版维护指南

本文件适用于当前目录及子目录。只修改浅色版，保留同级原版与用户已有改动。用户要求先看方案时，先给方案并等待确认。

## 首次配置

先读 [安装指南](requement.md)。在解压根目录执行 `bash start.sh`，首次会调用 install.sh，完成后通过 run.sh 打开界面。后续复用用户级虚拟环境。交付包中的 agent.md 与 AGENTS.md 内容应保持一致。

现场采集通过 LiteArm 串口读取末端位姿，连接默认只读。零重力须手动点击启动并确认。验证时使用内置 7×5 示例，不能用模拟位姿替代真实数据保存。

## 启动和验证

- 从项目根目录执行 `./install.sh --dev` 准备开发环境。该命令可能调用 sudo。已有系统依赖时可加 `--no-system`。
- 用 `./install.sh --check --dev` 验证当前解释器和 SDK。仅基础环境可用 `./install.sh --check --base-only`。
- 运行 `./run_tests.sh`。修改安装流程时，在临时目录设置绝对路径 HAND_EYE_VENV，验证首次和重复安装。不要直接更改用户现用环境。
- 启动 `./run.sh`，用内置的眼在手上和眼在手外示例检查检测、复查和结果。界面改动还需检查中文、缩放和禁用状态。
- 分开报告软件测试和实机测试。未经用户明确授权，不连接机械臂、不启用零重力、不发运动指令。保留 captures、calibrations、日志和用户数据，发布时排除现场数据。

## 代码位置

| 模块 | 责任 |
| --- | --- |
| src/handeye_studio/app.py、src/handeye_studio/state.py | Qt 入口和共享状态 |
| src/handeye_studio/core | 标定板、数据集、内参、坐标变换、手眼求解和硬件接口 |
| src/handeye_studio/ui | 主窗口、准备页、相机监控、采集、检测复查和结果页 |
| src/handeye_studio/data | 包内置示例数据（`demo_dataset_dir(mode)`） |
| pyproject.toml | 发行包 `litearm-hand-eye-calibration`、依赖与可选依赖（app、hardware、dev） |
| install.sh、runtime.sh、handeye.rules | 安装、解释器选择和 Linux 设备权限 |

## 维护约定

- 延续 LiteArm 浅色风格。准备页按选择标定方式、制作标定板、标定相机内参、准备手眼数据排列。保留已有数据集入口。
- 下载和内置示例仅用 7×5。识别和数据导入兼容 5×5（16 个内角点）。两种板均使用 ChArUco、DICT_5X5_1000、方格 30 mm、标记 22 mm。A4 横向按 100% 打印，图案为 210×150 mm。修改时同步检查生成器、检测器、预览和 docs/ChArUco_A4_7x5.pdf，7×5 完整图案应检测到 24 个内角点。
- 旧版 5×5 内角点板有 6×6 个方格，使用 DICT_4X4_50 和 legacy_pattern=true，方格 30 mm。自动识别默认标记边长 22.5 mm，导入数据时也支持清单记录的 22 mm。PDF 和示例仍仅提供 7×5 格版本。
- T_A_B 把 B 坐标转换到 A，内部平移单位为米。眼在手上输出 T_flange_cam，眼在手外输出 T_base_cam。
- 优先保留数据集内参。现场按设备和彩色流分辨率匹配本地记录，未匹配时检查可用的厂商内参。加载文件只在软件内生效。不要用默认参数冒充真实内参。
- 相机探测由 ui/camera_monitor.py 和 core/camera_probe.py 协作。避免后台探测与标定或采集窗口同时占用相机。Orbbec 黑屏时先排查探测进程、其他占用、USB 权限和彩色流配置，避免因视频节点变化反复重连。
- 保持单一 OpenCV contrib 安装。调整 SDK 后复查 Qt 启动、标定板识别和两类手眼求解。SDK 导入成功只能证明软件接口可用，实机还需确认彩色画面及内参来源。
