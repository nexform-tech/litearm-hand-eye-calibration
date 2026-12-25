English | [简体中文](README.zh-CN.md)

HandEye Studio is a desktop workbench for hand-eye calibration with LiteArm arms
and RealSense, Orbbec, or UVC cameras. It covers eye-in-hand and eye-to-hand
calibration, live capture, camera intrinsics calibration, detection review,
solving, and result export. Run `bash start.sh` in the extracted directory to
configure and launch the app on first use. See the [installation guide](requement.md)
(Chinese) and the [maintenance notes](AGENTS.md).

This edition supports both eye-in-hand and eye-to-hand modes. You can load an
existing dataset or use the built-in examples, and read end-effector poses over
the LiteArm serial port while capturing camera images.

# HandEye Studio

## Features

- **Two calibration modes**: complete eye-in-hand or eye-to-hand calibration in
  one interface.
- **Camera preview**: supports RealSense, Orbbec, and ordinary UVC cameras.
- **Camera intrinsics calibration**: capture images of the standard ChArUco
  board on site to solve `fx/fy/cx/cy` and distortion coefficients. The result
  is used for UVC field capture and hand-eye calibration and is saved to
  `calibrations/intrinsics/`, so it can be loaded on the next launch without
  recalibrating.
- **Board detection**: automatically recognizes ChArUco 7×5 and 5×5 boards with
  30 mm squares and 22 mm markers. Examples and the PDF are provided for 7×5 only.
- **Data compatibility**: reads `capture.json` produced by existing D435i/LiteArm
  capture scripts, and imports custom JSON / CSV manifests.
- **Quality filtering**: shows corner counts and reprojection error per view,
  lets you adjust thresholds, and excludes anomalous views manually.
- **Five solvers**: PARK, TSAI, HORAUD, DANIILIDIS, and ANDREFF, ranked
  automatically by median translation residual.
- **Result visualization**: per-pose residual small multiples, a rotatable and
  zoomable 3D calibration scene, and matrix and RPY summaries.
- **Structured export**: JSON / YAML containing transform matrices, intrinsics,
  board parameters, per-pose residuals, and method comparison.
- **Built-in examples**: run detection, solving, and export end to end without
  hardware.

## Quick start

Ubuntu 22.04 x86_64 desktop and system Python 3.10 are recommended. Open a
terminal in the light edition project directory and run the following command as
a normal user.

```bash
bash start.sh
```

The first installation needs network access. The script uses sudo as needed to
install system libraries and USB/serial udev rules for the desktop user. Replug
devices after installation. Existing rule files with the same name but different
content are preserved; check the prompt. The script never connects to the arm or
writes to the camera.

The default virtual environment is `~/.venvs/handeye_studio_light`. To move it,
set `export HAND_EYE_VENV=/absolute/path/venv` before both install and start. An
explicitly set `PYTHON_BIN` at launch has the highest priority; clear any old
override before using a new environment.

| Command | Purpose |
| --- | --- |
| `./install.sh --check` | Check runtime libraries, board detection, and SDK interfaces without opening hardware |
| `./install.sh --no-system` | Skip apt and udev when system libraries and device permissions are already present |
| `./install.sh --base-only` | Install base dependencies only, for offline data and ordinary UVC cameras. Add it to checks too |
| `./install.sh --dev` | Also install pytest and PDF test tooling |
| `./run_tests.sh` | Run the automated test suite |

A full installation includes the Python interfaces for RealSense, Orbbec, and
LiteArm. To keep multiple packages from overwriting cv2, the script installs
[pyorbbecsdk2 2.1.2](https://pypi.org/project/pyorbbecsdk2/2.1.2/) separately
and skips its dependency resolution. `pip check` may report unmet dependencies.
Keep the OpenCV contrib version pinned in `pyproject.toml`.

After installation, verify the camera, color resolution, and intrinsics source
in「标定准备」. A new computer does not inherit local calibration records from an
old one. Load a matching intrinsics file or recalibrate with the board. See
[AGENTS.md](AGENTS.md) for maintenance notes.

## Python package

The repository ships as the installable package
`litearm-hand-eye-calibration` with the import name `handeye_studio`, so other
tools can reuse the calibration core without the desktop workbench:

```bash
pip install -e .             # core library: numpy, OpenCV contrib headless, PyYAML
pip install -e ".[app]"      # adds the PyQt5 workbench
pip install -e ".[hardware]" # adds RealSense and LiteArm SDKs (Orbbec is installed separately)
pip install -e ".[app,dev]"  # workbench plus pytest
```

The built-in example datasets ship inside the package as package data and are
reachable through `handeye_studio.data.DATASETS_DIR` or
`handeye_studio.data.demo_dataset_dir(mode)`. `handeye-studio` is the console
entry point for the workbench.

## Camera intrinsics calibration (required first for ordinary cameras)

Entry: 「标定准备」→「③ 获取相机内参」.

On Linux, when no dataset is loaded, the home page checks video devices, USB
devices, and local intrinsics files every second. After a change, it enumerates
devices and reads parameters in a separate process without starting a video
stream. Detection pauses while the capture or calibration window is open. You
can refresh manually and choose the camera and color resolution in the
drop-downs. Capture and calibration windows reuse the selected device and
available resolutions.

- Prefer the matching intrinsics specified for this session, then local matching
  records, then factory parameters.
- For devices such as RealSense D405, inverse Brown distortion is fitted from SDK
  pixel unprojection to an OpenCV five-parameter model. The fit is verified with
  interleaved samples across the full frame; if the maximum deviation exceeds
  0.1 px, calibrate manually or load a matching file. This threshold only
  measures numerical agreement with the SDK. Existing local calibrations take
  priority; automatic conversion never writes to the camera or overwrites files.
- RealSense queries 30 fps color streams. Standard Brown is used directly,
  Modified Brown is fitted by SDK forward projection, and Inverse Brown by SDK
  unprojection.
- Orbbec is handled according to the selected color stream model. Standard Brown
  and K6 support 5 and 8 parameters respectively, keeping denominator terms and
  checking projection round-trip error. Improved and inverse Brown are fitted by
  the model formulas, and maximum sample deviation must not exceed 0.1 px.
  Gemini 305 assumes an already-corrected color stream; other devices are
  classified by the SDK NONE flag or coefficients. The image alone cannot tell
  whether firmware has already undistorted the stream.
- Expand「内参详情」to view adaptation status and applicable error metrics.
  Numerical checks do not represent physical calibration accuracy. For
  unsupported fisheye streams, use pin-hole images rectified by the vendor with
  matching intrinsics.
- When no usable record exists, ordinary USB cameras show「待标定」. Click
  「标定相机内参」or「加载内参文件」.
- If a camera has no unique serial number, confirm the device identity and
  resolution after swapping devices.

Procedure:

1. Choose the camera type: RealSense or USB / UVC.
2. Choose the device. UVC devices are usually color nodes such as `/dev/video0`
   or `/dev/video8`.
3. Choose the resolution and click「连接相机」.
4. Move the camera or board so the board appears at different positions,
   distances, and tilt angles.
5. Click「采集当前视角」. Capture **10–15 views**.
6. Click「求解内参」and check RMS, worst per-view error, and distortion
   coefficients. 「固定 k3」is checked by default to reduce overfitting with few
   views; uncheck it for the full five-parameter model.
7. Click「应用内参」:
   - saves a JSON file to `calibrations/intrinsics/`;
   - fills the values back on the「标定准备」page;
   - re-detects the current dataset if one is loaded.
8. 「相机内参」shows the source, resolution, available camera name, and RMS.
   Expand the details to copy parameters.

Datasets use their embedded intrinsics first. When intrinsics are missing, the
app looks up the newest matching record in `calibrations/intrinsics/` by device
identity and resolution. You can also click「加载内参文件」; the file must
provide the camera matrix, image width and height, and distortion coefficients.
When the device identity is absent, confirm the camera yourself. New UVC records
prefer `/dev/v4l/by-id`; old records match by device path and available names.
Unmatched RealSense and Orbbec cameras use device intrinsics.

## Live capture

1. Enter「现场采集」from the preparation page, connect the camera, and check
   intrinsics and board detection status.
2. Make sure no other software holds the arm serial port. Leave auto-detection
   empty or enter the port manually, click「连接机械臂」, and confirm that
   `T_base_flange` updates live.
3. Connections are read-only by default. Set the board feedforward parameters
   before enabling the arm. Support the arm, then click「启动零重力（拖拽示教）」
   and confirm. Click「关闭零重力」to request exit.
4. After the arm settles, click「采集当前视角」. The app saves the image and
   end-effector pose together. Click「完成并载入标定」when done.

## Workflow

1. **Choose the calibration mode**: switch between eye-in-hand and eye-to-hand
   at the top left.
2. **Prepare data**: click the dataset area to choose a folder or drag a folder
   into it, or use a built-in example.
3. **Check configuration**: confirm camera intrinsics and board dimensions. If
   measured dimensions differ, turn off scaling and print again. When intrinsics
   are missing or the resolution differs, recalibrate or import a matching file;
   the app detects mismatches automatically.
4. **Detection review**: click「下一步 · 检测复查」and check each view.
5. **Filter views**: filter by reprojection error and corner count, and exclude
   anomalous views when needed.
6. **Solve and export**: open「求解与导出」, compare methods, inspect residuals
   and the 3D scene, and export results.

Shortcuts: `Ctrl+O` load data, `Ctrl+R` re-detect, `F5` solve, `Ctrl+E` export,
`Ctrl+1/2/3/4` open preparation, live capture, detection review, and results.

## Coordinate conventions

All transforms use homogeneous notation:

```
p_A = T_A_B @ p_B
```

That is, **`T_A_B` transforms points in frame B into frame A**, and is also the
pose of B in A.

### Eye-in-hand

The camera is fixed to the end-effector flange and the board is fixed in the
environment:

```
T_base_flange_i @ T_flange_cam @ T_cam_board_i = T_base_board
```

Outputs:

- `T_flange_cam`: pose of the camera in the flange frame;
- `T_base_board`: pose of the board in the robot base frame.

### Eye-to-hand

The camera is fixed in the environment and the board is fixed to the end-effector
flange:

```
T_base_flange_i @ T_flange_board = T_base_cam @ T_cam_board_i
```

Outputs:

- `T_base_cam`: pose of the camera in the robot base frame;
- `T_flange_board`: pose of the board in the flange frame.

### Camera frame

Board detection uses the OpenCV camera frame: **+x right, +y down, +z forward
along the optical axis**. If a downstream perception stack uses another camera
convention, multiply by a fixed axis rotation externally instead of adjusting
numbers in the calibration result. For example, to convert to the "+y up, -z
forward" camera frame used by the existing `VLA_ws` tool:

```python
F4 = np.diag([1.0, -1.0, -1.0, 1.0])
T_a_cam_project = T_a_cam_cv @ F4
```

### Robot pose

Input poses are always `T_base_flange`: the pose of the end-effector flange in
the robot base frame. `rx/ry/rz` in CSV files are interpreted as **intrinsic
ZYX RPY** by default:

```
R = Rz(yaw) @ Ry(pitch) @ Rx(roll)
```

## Data formats

### 1. `capture.json` compatible with existing capture scripts

Place images and the manifest in a directory:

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

`mode` may be `wrist` / `eye_in_hand` / `eye-in-hand` / `eih`, or `fixed` /
`eye_to_hand` / `eye-to-hand` / `eth`. `poses` is also accepted instead of
`captures`.

### 2. Simple JSON manifest

```json
{
  "mode": "eye_to_hand",
  "poses": [
    {"image": "view_00.png", "pose": [0.42, -0.10, 0.36, 0.1, -0.2, 0.3]},
    {"image": "view_01.png", "T_base_flange": [[...], [...], [...], [...]]}
  ]
}
```

`pose` is `[x, y, z, roll, pitch, yaw]` (meters / radians);
`[x, y, z, qx, qy, qz, qw]` is also supported.

### 3. CSV / TSV

File names may be `poses.csv` or `robot_poses.csv`; the delimiter may be comma or
tab:

```csv
image,x,y,z,rx,ry,rz
0000.png,0.421,-0.103,0.362,0.101,-0.201,0.302
```

- Default units are meters and radians.
- Columns ending in `_mm` (such as `x_mm`) are converted to meters; columns
  ending in `_deg` (such as `rx_deg`) are converted to radians.
- `roll/pitch/yaw` and quaternion columns `qx,qy,qz,qw` are supported.
- Image paths are relative to the manifest directory; `images/`, `rgb/`, and
  `color/` subdirectories are also supported.

### 4. Camera intrinsics JSON

Common forms are supported:

```json
{
  "intrinsic_matrix": [[700,0,480],[0,700,360],[0,0,1]],
  "distortion_coefficients": [0, 0, 0, 0, 0],
  "width": 960,
  "height": 720
}
```

`camera_matrix`, `K`, `fx/fy/cx/cy`, and nested `camera.intrinsics` are also
accepted. Files saved by「应用内参」store the matrix and distortion coefficients
at the top level, with camera name / device path / resolution under `camera`.
They are stored in `calibrations/intrinsics/` and can be loaded later with
「加载内参文件」.

### 5. Board JSON

The legacy 5×5 inner-corner board has 6×6 squares, uses DICT_4X4_50, and sets
`legacy_pattern=true` with 30 mm squares. Automatic detection defaults to a
22.5 mm marker length, while data import also accepts the 22 mm recorded in the
manifest. The PDF and examples are provided for the 7×5 board only.

The 7×5 example follows. For a 5×5 board, set `squares_x` to 5 and keep the
other parameters unchanged.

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

[Download the A4 landscape board](docs/ChArUco_A4_7x5.pdf). Print at 100% actual
size and verify the pattern is 210 mm wide and 150 mm high. The 7×5 board has 24
inner corners and needs at least 8 by default; the 5×5 board has 16. When the
board type is missing, it is recognized from the image, and each dataset uses
only one board type. Dimensions cannot be verified from a photo; check the
physical board first.

## Algorithms and metrics

Solving uses OpenCV `cv2.calibrateHandEye`:

| Method | Notes |
| --- | --- |
| PARK | Usually the most robust; default candidate |
| TSAI | Classic two-step method |
| HORAUD | Closed-form solution based on rotation |
| DANIILIDIS | Constrains rotation and translation together |
| ANDREFF | Sensitive to noise, but sometimes performs best |

Each method averages `A_i X B_i = Z` to obtain the constant transform `Z`, then
computes per-view board pose prediction error. Methods are ranked by **median
translation residual**, then rotation residual.

Quality labels:

| Label | Median translation error | Median rotation error |
| --- | --- | --- |
| 优秀 | ≤ 2 mm | ≤ 0.4° |
| 良好 | ≤ 5 mm | ≤ 1.0° |
| 可用 | ≤ 10 mm | ≤ 2.0° |
| 偏低 | Larger | Larger |

Residuals measure consistency between image observations, robot poses, and the
calibration result; they are **not** absolute error relative to ground truth.
For critical applications, validate with independent check poses.

## Export

Results are exported to the dataset's `handeye_result/` directory by default,
or saved as JSON / YAML elsewhere. Main fields:

- `transforms`: `T_flange_cam` / `T_base_board` or `T_base_cam` /
  `T_flange_board` depending on mode, with matrix, translation, and RPY;
- `metrics`: median / maximum residuals and constant-transform dispersion;
- `methods`: comparison of all successful methods;
- `poses`: each view used in solving and its residual;
- `camera`, `board`: complete parameters needed to reproduce the calibration;
- `conventions`: coordinate frames and units.

## Built-in examples

`src/handeye_studio/data/datasets/demo_eye_in_hand` and `demo_eye_to_hand` are
synthetic data:
images render a ChArUco board, robot poses are derived from a known hand-eye
transform with small noise, and each dataset contains one deliberate outlier
view for demonstrating diagnostics and exclusion. `ground_truth` in
`capture.json` is used only for self-checks.

## Project structure

```
litearm-hand-eye-calibration/
├── pyproject.toml             # Package metadata, dependencies, options
├── start.sh                   # One-click setup and launch
├── install.sh                 # Environment and system dependency installer
├── runtime.sh                 # Interpreter selection shared by scripts
├── run.sh                     # Launch script
├── run_tests.sh               # Test entry point
├── requement.md               # Installation guide (Chinese)
├── AGENTS.md                  # Maintenance notes (agent.md is a symlink)
├── handeye.rules              # udev rules for USB and serial devices
├── src/handeye_studio/
│   ├── app.py                 # Qt entry point (handeye-studio script)
│   ├── state.py               # Shared workflow state
│   ├── data/                  # Built-in example datasets (package data)
│   ├── core/
│   │   ├── geometry.py        # Rigid transform conventions and helpers
│   │   ├── boards.py          # Board generation, detection, print preview
│   │   ├── dataset.py         # JSON / CSV data loading
│   │   ├── calibration.py     # Solving, residuals, and quality for both modes
│   │   ├── hardware.py        # RealSense / UVC / LiteArm connection wrappers
│   │   ├── camera_probe.py    # Device enumeration and capability probing
│   │   ├── intrinsics.py      # Camera intrinsics solving and JSON export
│   │   ├── capture.py         # Live capture session and capture.json persistence
│   │   ├── demo.py            # Synthetic example data
│   │   └── export.py          # JSON / YAML export
│   ├── ui/                    # PyQt5 interface, charts, 3D scene, capture and
│   │                          # intrinsics dialogs, camera monitor, theme
│   └── _shims/                # Matplotlib namespace shim
├── docs/                      # Documentation, board PDF, screenshots
├── captures/                  # Live capture output (generated at runtime)
├── calibrations/intrinsics/   # Camera intrinsics results (generated at runtime)
├── tests/test_core.py         # Core algorithms and data format tests
└── tests/test_intrinsics_ui.py # Offline intrinsics workflow tests
```

## Tests

```bash
./run_tests.sh
```

The current ROS environment's `launch_testing` pytest plugin is incompatible
with pytest 9, so `run_tests.sh` sets `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` to keep
unrelated plugins from interfering with this tool's tests.

## Known limitations

- Only one program should own a serial port. `capture.json` produced by
  existing capture scripts can still be imported.
- The camera currently uses the color stream only and does not capture depth.
  Orbbec color streams are read through the vendor SDK.
- Ordinary UVC interfaces usually cannot read factory intrinsics; load a
  matching file or calibrate on site. Intrinsics are bound to the camera device
  and resolution, so recalibrate after changing either.
- For high-resolution UVC streams (such as 1280×720 / 1280×800), connect USB3;
  USB2 may time out or drop out at startup.
- Three poses are only the mathematical minimum; 10–20 poses covering a wide
  range of positions and rotations are recommended.
- The board must be rigidly fixed. In eye-in-hand the board stays fixed and the
  camera moves; in eye-to-hand the camera stays fixed and the board moves with
  the end effector.
- Board dimensions, camera intrinsics, and time synchronization between images
  and poses are the most common causes of large residuals.
- When system and user Matplotlib installations coexist, the namespace shim in
  `handeye_studio/_shims/` prevents `mpl_toolkits` version mismatches. Do not
  delete it.
