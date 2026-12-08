# 手眼标定工作台 · HandEye Studio

一个独立、可视化的机械臂手眼标定工具。支持在 **眼在手上（eye-in-hand）** 与
**眼在手外（eye-to-hand）** 两种安装方式之间切换，可在界面内连接 **LiteArm 机械臂和
Intel RealSense / USB UVC 相机**现场采集“图像 + 机器人末端位姿”，也可以在
工具内完成**相机内参标定**，或导入已有数据集，完成板卡检测、质量筛选、多算法
求解、残差分析与结果导出。

<img src="docs/screenshots/01_data.jpg" alt="数据与板卡页面" width="100%">

## 功能

- **两种标定模式**：一套界面完成眼在手上 / 眼在手外标定。
- **现场硬件采集**：连接 Intel RealSense 或普通 USB/UVC 彩色相机和 LiteArm
  机械臂，实时预览、板卡检测、读取 `T_base_flange`、逐视角采集并生成可标定数据集。
- **相机内参标定**：现场采集 ChArUco / ArUco 板卡图像，求解 `fx/fy/cx/cy` 和
  畸变系数，应用后供 UVC 现场采集和手眼标定使用；结果保存到
  `calibrations/intrinsics/`，下次启动可直接载入，无需重复标定。
- **板卡检测**：ChArUco、ArUco 网格板，以及 ID 布局不规则的实体自定义 ArUco 板。
- **数据兼容**：可直接读取现有 D435i/LiteArm 采集脚本生成的 `capture.json`，也可导入自定义 JSON / CSV。
- **质量筛选**：逐视角显示角点数量与重投影误差，可调整阈值、手动排除异常视角。
- **5 种求解算法**：PARK、TSAI、HORAUD、DANIILIDIS、ANDREFF，自动按中位平移残差选择最佳。
- **结果可视化**：逐姿态残差小多图、可旋转缩放的 3D 标定场景、矩阵与 RPY 摘要。
- **规范导出**：JSON / YAML，包含变换矩阵、内参、板卡参数、逐姿态残差及方法对比。
- **内置示例**：无需硬件即可完整走通检测、求解、导出流程。

| 图像检测 | 求解结果 |
| --- | --- |
| <img src="docs/screenshots/02_detection.jpg" width="100%"> | <img src="docs/screenshots/03_results.jpg" width="100%"> |

| 3D 场景 | 眼在手外结果 |
| --- | --- |
| <img src="docs/screenshots/04_scene.jpg" width="100%"> | <img src="docs/screenshots/05_eth.jpg" width="100%"> |

## 快速开始

本项目已适配当前机器上的 `/usr/bin/python3`（含 PyQt5、OpenCV contrib、NumPy、
Matplotlib、PyYAML）。直接运行：

```bash
cd /home/yrs/auto_creation/handeye_calibration_tool
./run.sh
```

也可以自动载入某个数据集或指定初始模式：

```bash
./run.sh --dataset datasets/demo_eye_in_hand
./run.sh --dataset /path/to/capture.json --mode eye_to_hand
```

如果依赖安装在别的 Python 环境中：

```bash
PYTHON_BIN=/path/to/python ./run.sh
```

从零安装依赖：

```bash
/usr/bin/python3 -m pip install -r requirements.txt
```

硬件相关依赖：

- Intel RealSense：`pyrealsense2`（已列入 `requirements.txt`）；
- 普通 USB/UVC 相机：使用系统 V4L2 和 OpenCV，无需额外 Python 库；
- LiteArm：`litearm` SDK。当前用户环境已安装，若使用别的 Python 环境，
  请设置 `PYTHONPATH` 指向对应的 `litearm-python/src`。

如果没有 RealSense，采集窗口可切换到「USB 相机 / UVC」，识别 `/dev/video*`
中的彩色相机节点。

> `run.sh` 默认使用 `/usr/bin/python3`，因为当前 base conda 环境的 Python 3.14
> 未安装本工具所需的 GUI / 视觉库。

## 相机内参标定（普通相机首次使用必做）

<img src="docs/screenshots/07_intrinsics.jpg" alt="相机内参标定界面" width="100%">

*界面示意：截图使用模拟相机与合成板卡画面。*

入口：「数据与板卡」→「相机内参」卡片右侧的「标定内参」。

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
   - 回填到「数据与板卡」页，并加入内参卡片顶部的「已保存」列表；
   - 如果已有数据集，会自动重新检测。
8. 下次使用同一相机：打开应用时会自动载入最近一次标定的内参；也可以从「已保存」
   下拉框选择对应相机 / 分辨率的记录，点击「载入」直接使用，无需重新标定。
   列表按时间倒序显示相机名、分辨率、RMS 和标定时间。

UVC 手眼采集前必须完成内参标定；RealSense 可以直接使用出厂内参，也可以在这里
重新标定后覆盖。相机内参绑定分辨率和相机设备，更换分辨率或换另一台 UVC 相机后
需要重新标定。载入已保存内参时，现场采集仍会核对相机设备与分辨率是否匹配。

「已保存」列表只接受本工具生成的内参文件，或带有设备标识
（`camera.path` / `camera.serial` / `camera.device`，可附带 `camera.backend`）的内参 JSON。
只有相机名称、没有设备标识的文件，以及手眼结果文件（虽然也可能带有
`intrinsic_matrix`），都会被自动跳过，避免启动时误覆盖其他相机的内参。
RealSense 只有在内参记录中的序列号与当前相机一致、且分辨率匹配时，才会用界面内参
覆盖出厂内参；未标注身份的内参不会覆盖。UVC 的「已保存 / 刚标定」内参同样要求
设备路径匹配；手动输入或数据集自带内参则按用户当前选择使用。

## 现场采集（机械臂 + 相机）

<img src="docs/screenshots/06_capture.jpg" alt="现场采集界面" width="100%">

*界面示意：截图使用模拟相机与机械臂数据，接入真实硬件后显示实拍画面。*

入口有两个：

- 页面右上角「现场采集」；
- 「数据与板卡」页底部的「现场采集 / 打开采集台」卡片。

采集流程：

1. **连接相机**：先选择「Intel RealSense」或「USB 相机 / UVC」，再选择设备和
   分辨率，点击「连接相机」。RealSense 使用出厂内参；UVC 使用已标定的界面内参。
   UVC 未标定或分辨率不匹配时，连接/采集会被禁用。
2. **连接机械臂**：串口留空会自动检测；也可以手动填写 `/dev/ttyACM*` 或
   `/dev/ttyUSB*`。确认后点击「连接机械臂」。连接为只读，不会使能或发送运动指令。
3. **移动机械臂**：使用示教器或手动移动。也可以勾选「拖拽示教（zero-g）」，
   开启前会弹出确认；开启后机械臂会失去位置保持力，**必须托住机械臂**。
4. **观察画面**：当标定板完整可见、角点数量和重投影误差满足页面阈值时，
   状态会变为「板卡可用」，底部提示「已就绪」。
5. **逐视角采集**：机械臂停稳约 1 秒，点击「采集当前视角」。工具会重新检测板卡，
   读取当前 `get_tcp()` 并保存原始图像和 `T_base_flange`。建议采 10–20 组。
6. **完成并载入**：点击「完成并载入标定」，自动生成兼容的 `capture.json`，
   载入后进入图像检测与求解流程。

采集文件实时写入：

```text
handeye_calibration_tool/captures/<mode>_<timestamp>/
├── capture.json
├── 0000.png
├── 0001.png
└── ...
```

关闭采集窗口不会丢失已写盘的数据；之后可以在「数据与板卡」页选择该文件夹。
如果采集时相机中断，已保存数据仍可继续使用。

安全约定：

- 工具对机械臂只调用 `get_tcp()` 读取位姿；唯一的非只读操作是用户显式确认后的
  zero-g 拖拽示教，且不会发送运动指令。
- 关闭采集窗口、断开机械臂或退出时都会自动调用 `zero_g_stop()`。
- zero-g 状态下必须有人托住机械臂；物理急停始终是第一手段。
- RealSense 默认使用工厂内参；如果已在工具中完成内参标定且分辨率匹配，会优先使用
  标定结果。UVC 相机必须使用工具内标定的界面内参，且相机设备 / 分辨率需要匹配。

## 使用流程

1. **选择标定方式**：右上角切换“眼在手上 / 眼在手外”。
2. **准备数据**：现场采集（见上一节）、拖入已有文件夹、点击“选择文件夹”，
   或使用内置示例。
3. **核对配置**：确认相机内参和标定板尺寸。尺寸务必使用打印后的实测值。
   若仍在使用默认内参，页面会出现橙色提醒；点击「应用配置并检测」或「重新检测」时
   会先提示确定内参，求解时若仍为默认值则不会继续。内参只影响检测出的板卡位姿，
   不影响原始图像：修正内参后重新检测即可，无需重拍。
4. **应用并检测**：点击“应用配置并检测”，在图像检测页检查每个视角。
5. **筛选视角**：按重投影误差和角点数量筛选，必要时排除异常视角。
6. **求解与导出**：进入“求解与导出”，比较方法、查看残差与 3D 场景，导出结果。

快捷键：`Ctrl+O` 载入数据，`Ctrl+R` 重新检测，`F5` 求解，`Ctrl+E` 导出，
`Ctrl+1/2/3` 切换步骤。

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
放在 `camera` 中；「已保存」列表直接读取 `calibrations/intrinsics/*.json`，损坏或
无法解析的文件会被自动跳过。

### 5. 标定板 JSON

支持三种类型：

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

- `charuco`：方格数 + 方格 / 标记边长。
- `aruco_grid`：`markers_x`、`markers_y`、`marker_length_m`、`marker_separation_m`。
- `custom_grid`：提供 `layout` 二维数组，`null` 表示空位；用于 ArUco ID
  排列不符合 OpenCV 默认顺序的实体板。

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

`datasets/demo_eye_in_hand` 与 `datasets/demo_eye_to_hand` 为合成数据：
图像中渲染了 ChArUco 板，机器人位姿由已知手眼变换反推并加入小幅噪声，其中
有一个刻意的异常视角用于演示诊断与排除。`capture.json` 中的
`ground_truth` 仅用于自检。

## 项目结构

```
handeye_calibration_tool/
├── app.py                     # 启动入口
├── run.sh                     # 推荐启动脚本（/usr/bin/python3）
├── run_tests.sh               # 测试入口
├── handeye_studio/
│   ├── state.py               # 工作流共享状态
│   ├── core/
│   │   ├── geometry.py        # 刚体变换约定与工具
│   │   ├── boards.py          # 板卡生成、检测、打印预览
│   │   ├── dataset.py         # JSON / CSV 数据加载
│   │   ├── calibration.py     # 两种模式的求解、残差与质量
│   │   ├── hardware.py        # RealSense / UVC / LiteArm 连接封装
│   │   ├── intrinsics.py      # 相机内参求解与 JSON 导出
│   │   ├── capture.py         # 现场采集会话与 capture.json 持久化
│   │   ├── demo.py            # 合成示例数据
│   │   └── export.py          # JSON / YAML 导出
│   └── ui/                    # PyQt5 界面、图表、3D 场景、采集与内参窗口
├── datasets/                  # 内置示例数据
├── captures/                  # 现场采集输出（运行时生成）
├── calibrations/intrinsics/   # 相机内参标定结果（运行时生成）
├── docs/screenshots/          # 界面截图
└── tests/test_core.py         # 核心算法与数据格式测试
```

## 测试

```bash
./run_tests.sh
```

当前 ROS 环境的 `launch_testing` pytest 插件与 pytest 9 不兼容，因此
`run_tests.sh` 会设置 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`，避免无关插件
干扰本工具测试。

## 已知边界

- 现场采集采用**手动逐视角拍摄**：工具不发送自动运动轨迹，移动机械臂请使用
  示教器、手动拖动或显式开启 zero-g。现有自动采集脚本生成的 `capture.json`
  仍可直接导入。
- 相机目前只使用彩色流，不采集深度图。Orbbec 等深度相机目前按普通 UVC 彩色流使用。
- UVC 相机没有出厂内参；进入手眼采集前，必须先在工具内完成内参标定。内参绑定
  相机设备和分辨率，换设备 / 换分辨率后需重新标定。
- UVC 高分辨率（如 1280×720 / 1280×800）建议连接 USB3；USB2 下可能启动超时或掉线。
- 3 组位姿只是数学下限；建议至少 10–20 组，且覆盖较大范围的位置与旋转变化。
- 标定板必须刚性固定。眼在手上时板固定、相机运动；眼在手外时相机固定、板随末端运动。
- 板卡尺寸、相机内参与图像 / 位姿时间同步是导致残差偏大的最常见原因。
- 本机若同时安装了系统 Matplotlib 与用户态 Matplotlib，`_shims/` 中的
  namespace shim 用于避免 `mpl_toolkits` 版本错配；不要删除该目录。
