[English](README.md) | 简体中文

HandEye Studio 是面向 LiteArm 机械臂与 RealSense、Orbbec 或 UVC 相机的手眼标定桌面工作台，覆盖眼在手上与眼在手外标定、现场采集、相机内参标定、检测复查、求解和结果导出。在解压目录运行 `bash start.sh`，首次使用会自动配置并启动。详见 [安装指南](requement.md) 和 [维护说明](AGENTS.md)。

本版支持眼在手上与眼在手外两种模式。可直接载入已有数据集或使用内置示例，并可通过 LiteArm 串口读取末端位姿，同时采集相机图像。

# 手眼标定工作台 · HandEye Studio

## 功能

- **两种标定模式**：一套界面完成眼在手上 / 眼在手外标定。
- **相机预览**：支持 RealSense、Orbbec 和普通 UVC 相机。
- **相机内参标定**：现场采集标准 ChArUco 板卡图像，求解 `fx/fy/cx/cy` 和
  畸变系数，应用后供 UVC 现场采集和手眼标定使用；结果保存到
  `calibrations/intrinsics/`，下次启动可直接载入，无需重复标定。
- **板卡检测**：自动识别 ChArUco 7×5 和 5×5，方格 30 mm、标记 22 mm。仅提供 7×5 示例和 PDF。
- **数据兼容**：可直接读取现有 D435i/LiteArm 采集脚本生成的 `capture.json`，也可导入自定义 JSON / CSV。
- **质量筛选**：逐视角显示角点数量与重投影误差，可调整阈值、手动排除异常视角。
- **5 种求解算法**：PARK、TSAI、HORAUD、DANIILIDIS、ANDREFF，自动按中位平移残差选择最佳。
- **结果可视化**：逐姿态残差小多图、可旋转缩放的 3D 标定场景、矩阵与 RPY 摘要。
- **规范导出**：JSON / YAML，包含变换矩阵、内参、板卡参数、逐姿态残差及方法对比。
- **内置示例**：无需硬件即可完整走通检测、求解、导出流程。

## 快速开始

建议使用 Ubuntu 22.04 x86_64 桌面版和系统 Python 3.10。在浅色版项目目录打开终端，以普通用户执行以下命令。

```bash
bash start.sh
```

首次安装需要联网。脚本按需调用 sudo 补齐系统库，并安装本机桌面用户的 USB 和串口规则。安装后重新插拔设备。已有同名不同内容的规则会保留，请检查提示。脚本不会连接机械臂或写入相机。

默认虚拟环境为 `~/.venvs/handeye_studio_light`。如需改位置，请在安装和启动前都设置 `export HAND_EYE_VENV=/绝对路径/venv`。启动时显式设置的 `PYTHON_BIN` 优先级最高，使用新环境前请取消旧的覆盖设置。

| 命令 | 用途 |
| --- | --- |
| `./install.sh --check` | 检查运行库、标定板识别和 SDK 接口，不打开硬件 |
| `./install.sh --no-system` | 已具备系统库及设备权限时跳过 apt 和 udev |
| `./install.sh --base-only` | 仅安装基础依赖，适合离线数据和普通 UVC 相机。检查时也加此选项 |
| `./install.sh --dev` | 额外安装 pytest 和 PDF 测试工具 |
| `./run_tests.sh` | 运行自动化测试 |

完整安装包含 RealSense、Orbbec、LiteArm 的 Python 接口。为避免多个包覆盖 cv2，脚本单独安装 [pyorbbecsdk2 2.1.2](https://pypi.org/project/pyorbbecsdk2/2.1.2/) 并跳过其依赖解析。pip check 可能报告未满足的依赖。请保留 `pyproject.toml` 指定的 OpenCV contrib 版本。

安装成功后，在「标定准备」核对相机、彩色分辨率和内参来源。新电脑不会自动继承旧电脑的本地标定记录。可加载匹配的内参文件，或使用标定板重新标定。维护说明见 [AGENTS.md](AGENTS.md)。

## 作为 Python 包使用

本仓库同时提供可安装的包 `litearm-hand-eye-calibration`（导入名 `handeye_studio`），其他工具无需桌面工作台即可复用标定核心：

```bash
pip install -e .             # 核心库：numpy、OpenCV contrib headless、PyYAML
pip install -e ".[app]"      # 增加 PyQt5 工作台
pip install -e ".[hardware]" # 增加 RealSense 与 LiteArm SDK（Orbbec 单独安装）
pip install -e ".[app,dev]"  # 工作台加 pytest
```

内置示例数据作为包数据随包分发，可通过 `handeye_studio.data.DATASETS_DIR` 或
`handeye_studio.data.demo_dataset_dir(mode)` 获取。`handeye-studio` 是工作台的命令行入口。

## 相机内参标定（普通相机首次使用必做）

入口：「标定准备」→「③ 获取相机内参」。

在 Linux 上，未载入数据集时，首页每秒检查视频设备、USB 设备和本地内参文件的变化。
变化后在独立进程中枚举设备和读取参数，不启动视频流。打开采集或标定窗口期间暂停首页探测。
可手动刷新，在下拉框选择相机和彩色分辨率。采集和标定窗口会沿用所选设备及可用的分辨率。

- 优先使用本次指定的匹配内参，其次使用本地匹配记录，最后尝试读取出厂参数。
- RealSense D405 等设备的反向 Brown 畸变由 SDK 像素反投影拟合为 OpenCV 五参数模型。使用全画面交错采样点验证，最大偏差超过 0.1 px 时需手动标定或载入匹配文件。此阈值仅衡量与 SDK 的数值一致性。已有本地标定优先，自动转换不会写入相机或覆盖文件。
- RealSense 查询 30 fps 彩色流。标准 Brown 直接使用，Modified Brown 按 SDK 正向投影拟合，Inverse Brown 按 SDK 反投影拟合。
- Orbbec 根据所选彩色流的模型处理。标准 Brown 和 K6 分别支持 5 和 8 参数，保留分母项，并检查投影往返误差。改进和反向 Brown 按模型公式拟合，最大采样偏差不得超过 0.1 px。Gemini 305 沿用已校正彩色流假设，其他设备按 SDK 的 NONE 标识或系数判断。无法仅凭画面判断固件是否已去畸变。
- 展开「内参详情」可查看适配状态及适用的误差指标。数值检查不代表实物标定精度。未支持的鱼眼流请先使用厂商校正后、带对应内参的针孔图像。
- 无可用记录时，普通 USB 相机显示「待标定」。点击「标定相机内参」或「加载内参文件」。
- 如相机没有唯一序列号，请在更换设备后确认设备身份和分辨率。

流程：

1. 选择相机类型：RealSense 或 USB 相机 / UVC。
2. 选择设备；UVC 设备通常为 `/dev/video0`、`/dev/video8` 等彩色节点。
3. 选择分辨率并点击「连接相机」。
4. 移动相机或标定板，让板卡以不同位置、距离、倾斜角度出现。
5. 点击「采集当前视角」，建议采集 **10–15 张**。
6. 点击「求解内参」，检查 RMS、逐视角最差误差和畸变系数。
   默认勾选「固定 k3」以减少视角不足时的过拟合；需要完整 5 参数模型时可取消。
7. 点击「应用内参」：
   - 自动保存 JSON 到 `calibrations/intrinsics/`；
   - 回填到「标定准备」页；
   - 如果已有数据集，会自动重新检测。
8. 「相机内参」显示来源、分辨率及可用的相机名称和 RMS。展开详情可复制参数。

数据集优先使用自带内参。缺少内参时，软件按设备标识和分辨率查找
`calibrations/intrinsics/` 中最新的匹配记录。也可点击「加载内参文件」，
文件需要提供相机矩阵、图像宽高和对应的畸变系数。没有设备标识时需自行确认相机身份。
UVC 新记录优先使用 `/dev/v4l/by-id`，旧记录按设备路径和可用的名称匹配。RealSense 和 Orbbec 未匹配时使用设备内参。

## 现场采集

1. 从标定准备页进入「现场采集」，连接相机，检查内参与标定板识别状态。
2. 确保其他软件未占用机械臂串口。留空自动检测或手动填写端口，点击「连接机械臂」，确认 T_base_flange 实时更新。
3. 连接后默认只读。请先设定标定板的前馈参数，再使能机械臂。托住机械臂后，点击「启动零重力（拖拽示教）」并确认。点击「关闭零重力」可请求退出。
4. 待机械臂停稳，点击「采集当前视角」。程序同步保存图像和末端位姿。完成采集后点击「完成并载入标定」。

## 使用流程

1. **选择标定方式**：在左上角切换“眼在手上 / 眼在手外”。
2. **准备数据**：点击数据集区域选择文件夹或将文件夹拖入该区域，
   或使用内置示例。
3. **核对配置**：确认相机内参和标定板尺寸。若实测尺寸不符，请关闭缩放后重新打印。
   内参缺失或分辨率不匹配时，请重新标定或导入匹配文件，软件会自动检测。
4. **检测复查**：点击「下一步 · 检测复查」，检查每个视角。
5. **筛选视角**：按重投影误差和角点数量筛选，必要时排除异常视角。
6. **求解与导出**：进入“求解与导出”，比较方法、查看残差与 3D 场景，导出结果。

快捷键：`Ctrl+O` 载入数据，`Ctrl+R` 重新检测，`F5` 求解，`Ctrl+E` 导出，
`Ctrl+1/2/3/4` 分别打开标定准备、现场采集、检测复查、标定结果。

## 坐标系约定

统一使用齐次变换记号：

```
p_A = T_A_B @ p_B
```

即 **`T_A_B` 把 B 坐标系中的点变换到 A 坐标系**，同时也是“B 在 A 中的位姿”。

### 眼在手上

相机固定在末端法兰，标定板固定在环境中：

```
T_base_flange_i @ T_flange_cam @ T_cam_board_i = T_base_board
```

输出：

- `T_flange_cam`：相机在法兰坐标系中的位姿；
- `T_base_board`：标定板在机器人基座坐标系中的位姿。

### 眼在手外

相机固定在环境中，标定板固定在末端法兰：

```
T_base_flange_i @ T_flange_board = T_base_cam @ T_cam_board_i
```

输出：

- `T_base_cam`：相机在机器人基座坐标系中的位姿；
- `T_flange_board`：标定板在法兰坐标系中的位姿。

### 相机坐标系

板卡检测使用 OpenCV 相机坐标系：**+x 向右、+y 向下、+z 沿光轴向前**。
如果下游感知栈使用别的相机坐标约定，需要在外部额外乘一个固定的坐标轴旋转
矩阵，不要靠修改标定结果里的数值来“凑”。例如现有 `VLA_ws` 工具使用的
“+y 向上、-z 向前”相机系，换算为：

```python
F4 = np.diag([1.0, -1.0, -1.0, 1.0])
T_a_cam_project = T_a_cam_cv @ F4
```

### 机器人位姿

输入位姿统一为 `T_base_flange`：末端法兰在机器人基座中的位姿。
CSV 中的 `rx/ry/rz` 默认按 **ZYX 内旋 RPY** 解释：

```
R = Rz(yaw) @ Ry(pitch) @ Rx(roll)
```

## 数据格式

### 1. 兼容现有采集脚本的 `capture.json`

目录中放图像以及：

```json
{
  "schema": 1,
  "mode": "wrist",
  "camera": {
    "intrinsics": {
      "fx": 607.0, "fy": 606.4, "cx": 323.4, "cy": 255.8,
      "width": 640, "height": 480,
      "distortion_coefficients": [0, 0, 0, 0, 0]
    }
  },
  "board": {
    "board_type": "charuco",
    "squares_x": 7, "squares_y": 5,
    "square_length_m": 0.03, "marker_length_m": 0.022,
    "dictionary": "DICT_5X5_1000"
  },
  "captures": [
    {
      "index": 0,
      "image": "0000.png",
      "T_base_flange": [[1,0,0,0.3],[0,1,0,0.1],[0,0,1,0.4],[0,0,0,1]]
    }
  ]
}
```

`mode` 可为 `wrist` / `eye_in_hand` / `eye-in-hand` / `eih`，或
`fixed` / `eye_to_hand` / `eye-to-hand` / `eth`。也接受 `poses` 而不是
`captures`。

### 2. 简单 JSON 清单

```json
{
  "mode": "eye_to_hand",
  "poses": [
    {"image": "view_00.png", "pose": [0.42, -0.10, 0.36, 0.1, -0.2, 0.3]},
    {"image": "view_01.png", "T_base_flange": [[...], [...], [...], [...]]}
  ]
}
```

`pose` 为 `[x, y, z, roll, pitch, yaw]`（米 / 弧度），也支持
`[x, y, z, qx, qy, qz, qw]`。

### 3. CSV / TSV

文件名可为 `poses.csv`、`robot_poses.csv`，分隔符可以是逗号或制表符：

```csv
image,x,y,z,rx,ry,rz
0000.png,0.421,-0.103,0.362,0.101,-0.201,0.302
```

- 默认单位：米、弧度。
- 列名带 `_mm`（如 `x_mm`）时自动转为米；带 `_deg`（如 `rx_deg`）时自动转为弧度。
- 支持 `roll/pitch/yaw` 以及 `qx,qy,qz,qw` 四元数列。
- 图像路径相对于清单所在目录，也支持 `images/`、`rgb/`、`color/` 子目录。

### 4. 相机内参 JSON

支持常见写法：

```json
{
  "intrinsic_matrix": [[700,0,480],[0,700,360],[0,0,1]],
  "distortion_coefficients": [0, 0, 0, 0, 0],
  "width": 960,
  "height": 720
}
```

也兼容 `camera_matrix`、`K`、`fx/fy/cx/cy`、`camera.intrinsics` 嵌套写法。
工具「应用内参」保存的文件把矩阵和畸变系数放在顶层，相机名称 / 设备路径 / 分辨率
放在 `camera` 中；这些文件存放在 `calibrations/intrinsics/`，之后可通过「加载内参文件」
手动载入。

### 5. 标定板 JSON

旧版 5×5 内角点板有 6×6 个方格，使用 DICT_4X4_50 和 legacy_pattern=true，方格 30 mm。自动识别默认标记边长 22.5 mm，导入数据时也支持清单记录的 22 mm。PDF 和示例仍仅提供 7×5 格版本。

下方为 7×5 示例。导入 5×5 时将 squares_x 设为 5，其余参数保持一致。

```json
{
  "board_type": "charuco",
  "squares_x": 7,
  "squares_y": 5,
  "square_length_m": 0.03,
  "marker_length_m": 0.022,
  "dictionary": "DICT_5X5_1000",
  "legacy_pattern": false
}
```

[下载 A4 横向标定板](docs/ChArUco_A4_7x5.pdf)。按实际大小 100% 打印，核对图案宽 210 mm、高 150 mm。共 24 个内角点，默认至少 8 个。5×5 对应 16 个内角点。缺少板型时从图像识别，每个数据集只用一种板型。尺寸无法从照片中验证，请先核对实物。

## 算法与指标

求解使用 OpenCV `cv2.calibrateHandEye`：

| 方法 | 说明 |
| --- | --- |
| PARK | 通常最稳健，默认候选 |
| TSAI | 经典两步法 |
| HORAUD | 基于旋转的闭式解 |
| DANIILIDIS | 同时约束旋转与平移 |
| ANDREFF | 对噪声较敏感，但有时表现最好 |

每种方法都会用 `A_i X B_i = Z` 的平均得到常量变换 `Z`，然后计算逐视角的
板卡位姿预测误差。方法排序按 **中位平移残差**，再按旋转残差。

质量标签：

| 标签 | 中位平移误差 | 中位旋转误差 |
| --- | --- | --- |
| 优秀 | ≤ 2 mm | ≤ 0.4° |
| 良好 | ≤ 5 mm | ≤ 1.0° |
| 可用 | ≤ 10 mm | ≤ 2.0° |
| 偏低 | 更大 | 更大 |

残差衡量的是“图像观测 + 机器人位姿 + 标定结果”三者的一致性，**不等同于**
标定参数相对真实的绝对误差。关键应用建议再用独立验证点检查。

## 导出

默认导出到数据集的 `handeye_result/` 目录，也可另存为 JSON 或 YAML。
主要字段：

- `transforms`：按模式给出 `T_flange_cam` / `T_base_board` 或
  `T_base_cam` / `T_flange_board`，含矩阵、平移、RPY；
- `metrics`：中位 / 最大残差、常量变换离散度；
- `methods`：所有成功方法的对比；
- `poses`：参与求解的每个视角及残差；
- `camera`、`board`：复现标定所需的完整参数；
- `conventions`：坐标系与单位说明。

## 内置示例

`src/handeye_studio/data/datasets/demo_eye_in_hand` 与 `demo_eye_to_hand` 为合成数据：
图像中渲染了 ChArUco 板，机器人位姿由已知手眼变换反推并加入小幅噪声，其中
有一个刻意的异常视角用于演示诊断与排除。`capture.json` 中的
`ground_truth` 仅用于自检。

## 项目结构

```
litearm-hand-eye-calibration/
├── pyproject.toml             # 包元数据、依赖与可选依赖
├── start.sh                   # 一键配置并启动
├── install.sh                 # 环境与系统依赖安装
├── runtime.sh                 # 脚本共用的解释器选择
├── run.sh                     # 启动脚本
├── run_tests.sh               # 测试入口
├── requement.md               # 安装指南
├── AGENTS.md                  # 维护说明（agent.md 为符号链接）
├── handeye.rules              # USB 与串口 udev 规则
├── src/handeye_studio/
│   ├── app.py                 # Qt 启动入口（handeye-studio 命令）
│   ├── state.py               # 工作流共享状态
│   ├── data/                  # 内置示例数据（包数据）
│   ├── core/
│   │   ├── geometry.py        # 刚体变换约定与工具
│   │   ├── boards.py          # 板卡生成、检测、打印预览
│   │   ├── dataset.py         # JSON / CSV 数据加载
│   │   ├── calibration.py     # 两种模式的求解、残差与质量
│   │   ├── hardware.py        # RealSense / UVC / LiteArm 连接封装
│   │   ├── camera_probe.py    # 设备枚举与能力探测
│   │   ├── intrinsics.py      # 相机内参求解与 JSON 导出
│   │   ├── capture.py         # 现场采集会话与 capture.json 持久化
│   │   ├── demo.py            # 合成示例数据
│   │   └── export.py          # JSON / YAML 导出
│   ├── ui/                    # PyQt5 界面、图表、3D 场景、采集与
│   │                          # 内参窗口、相机监控、主题
│   └── _shims/                # Matplotlib namespace shim
├── docs/                      # 文档、标定板 PDF、截图
├── captures/                  # 现场采集输出（运行时生成）
├── calibrations/intrinsics/   # 相机内参标定结果（运行时生成）
├── tests/test_core.py         # 核心算法与数据格式测试
└── tests/test_intrinsics_ui.py # 离线内参流程测试
```

## 测试

```bash
./run_tests.sh
```

当前 ROS 环境的 `launch_testing` pytest 插件与 pytest 9 不兼容，因此
`run_tests.sh` 会设置 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`，避免无关插件
干扰本工具测试。

## 已知边界

- 同一串口请仅由一个程序管理。已有采集脚本生成的 `capture.json` 仍可导入。
- 相机目前只使用彩色流，不采集深度图。Orbbec 支持通过厂商 SDK 读取彩色流。
- 普通 UVC 接口通常无法读取出厂内参，可加载匹配文件或现场标定。内参绑定
  相机设备和分辨率，换设备 / 换分辨率后需重新标定。
- UVC 高分辨率（如 1280×720 / 1280×800）建议连接 USB3；USB2 下可能启动超时或掉线。
- 3 组位姿只是数学下限；建议至少 10–20 组，且覆盖较大范围的位置与旋转变化。
- 标定板必须刚性固定。眼在手上时板固定、相机运动；眼在手外时相机固定、板随末端运动。
- 板卡尺寸、相机内参与图像 / 位姿时间同步是导致残差偏大的最常见原因。
- 本机若同时安装了系统 Matplotlib 与用户态 Matplotlib，`handeye_studio/_shims/` 中的
  namespace shim 用于避免 `mpl_toolkits` 版本错配；不要删除该目录。
