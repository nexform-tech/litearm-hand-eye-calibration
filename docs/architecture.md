English | [简体中文](architecture.zh-CN.md)

This document describes the structure of HandEye Studio Light for maintainers who
extend the UI, calibration code, or hardware integration.

# Architecture

## Context

HandEye Studio is a PyQt5 desktop application that calibrates the rigid transform
between a camera and a LiteArm arm flange. It runs offline on captured datasets
and can capture new datasets by reading LiteArm poses over a serial port while
grabbing camera frames. It does not send arm motion commands, except for an
explicit zero-gravity request; it does not write camera settings and does not
collect depth data.

Core constraints: transforms use `T_A_B` to map frame B into frame A with
translations in meters; datasets keep their own intrinsics; intrinsics resolve
from dataset, saved local records, then vendor parameters; OpenCV contrib
4.10.0.84 is the single OpenCV installation.

## Components

| Component | Responsibility | Depends on |
|---|---|---|
| `src/handeye_studio/app.py` | Qt application entry and theme startup | `handeye_studio.ui.main_window` |
| `src/handeye_studio/state.py` | Shared workflow state: mode, dataset, board, intrinsics, observations, solution | numpy, core modules |
| `core/geometry.py` | Rigid-transform conventions, RPY and quaternion helpers | numpy |
| `core/boards.py` | ChArUco 7×5 and legacy 5×5 board specs, generation, detection | OpenCV |
| `core/dataset.py` | Load `capture.json`, JSON, CSV / TSV manifests | numpy, OpenCV |
| `core/intrinsics.py` | Intrinsics calibration, vendor-model adaptation, local record matching | OpenCV, numpy |
| `core/camera_probe.py` | Enumerate devices and read capabilities in a separate process | core/hardware, core/intrinsics |
| `core/hardware.py` | Camera and LiteArm serial adapters; lazy vendor SDK import | RealSense / Orbbec / LiteArm SDKs, OpenCV, POSIX file I/O |
| `core/capture.py` | Live capture session and manifest persistence | core/hardware |
| `core/calibration.py` | Hand-eye solving for both modes, residuals, quality labels | OpenCV, numpy |
| `core/demo.py` | Synthetic example datasets | OpenCV |
| `core/export.py` | JSON / YAML result payload and file output | PyYAML |
| `ui/main_window.py` | Window shell, workflow steps, page navigation | all pages |
| `ui/data_page.py` | Preparation page: mode, board PDF, intrinsics, dataset entry | core/intrinsics, core/dataset |
| `ui/detect_page.py` | Detection review and per-view filtering | core/boards |
| `ui/results_page.py` | Method comparison, residual plots, 3D scene, export | core/calibration, core/export |
| `ui/capture_dialog.py`, `ui/intrinsics_dialog.py` | Live capture and intrinsics capture dialogs | core/hardware, core/capture |
| `ui/camera_monitor.py`, `ui/camera_worker.py` | Background device monitoring and frame capture workers | core/camera_probe |
| `ui/standard_board.py` | Print-ready ChArUco board preview and A4 PDF | core/boards, Qt PDF |
| `ui/theme.py`, `ui/widgets.py`, `ui/charts.py` | Light theme tokens, shared widgets, residual charts, QPainter 3D scene | PyQt5, matplotlib |
| `install.sh`, `runtime.sh`, `run.sh`, `start.sh`, `handeye.rules` | Environment setup, interpreter selection, launch, and device permissions | bash, apt, udev |

## Packaging

`pyproject.toml` defines the distribution `litearm-hand-eye-calibration`; the
import package is `handeye_studio` under `src/`. Core dependencies are `numpy`,
`opencv-contrib-python-headless==4.10.0.84`, and `PyYAML`. Optional extras are
`app` (PyQt5 and Matplotlib), `hardware` (RealSense and LiteArm SDKs), and
`dev` (pytest). `pyorbbecsdk2` is installed separately with `--no-deps`.
Built-in example datasets ship as package data under
`handeye_studio/data/datasets` and are exposed through `handeye_studio.data`.

## Data flow

1. The user chooses a mode and loads a dataset or a built-in example on the
   preparation page. The dataset parser reads images, `T_base_flange` poses,
   board spec, and intrinsics into `state.py`.
2. Intrinsics resolution checks the dataset, local records under
   `calibrations/intrinsics/`, and vendor parameters. The UI displays the source
   and never substitutes default intrinsics for real ones.
3. Board detection finds ChArUco corners in each image and solves
   `T_cam_board`; the detection page shows corner counts and reprojection errors
   for filtering.
4. `core/calibration.py` runs the five hand-eye methods, ranks them by median
   translation residual, and stores the solution in shared state.
5. The results page visualizes residuals and the 3D scene, and `core/export.py`
   writes JSON or YAML to `handeye_result/`.
6. For live capture, the capture dialog combines camera frames with LiteArm
   serial poses and persists images plus `capture.json` under `captures/`.

## Boundaries

- This repository contains the desktop app, calibration algorithms, hardware
  adapters, installer scripts, built-in examples, and documentation.
- Vendor SDKs (RealSense, Orbbec, LiteArm) are installed into the user
  environment by `install.sh`; they are not vendored here.
- User datasets, captures, calibrations, and SDK logs stay local and are
  excluded by `.gitignore`.
- Firmware behavior, vendor intrinsics accuracy, and mechanical arm safety
  remain outside this codebase.

## Decisions

- Use one OpenCV contrib headless build to avoid Qt plugin clashes with PyQt5
  and to keep calibration numerics stable.
- Keep transforms in meters internally and expose `T_A_B` semantics consistently
  across docs, exports, and UI.
- Prefer dataset intrinsics, then device-matched local records, then vendor
  intrinsics; never present default values as real calibration.
- Probe cameras out of process and pause probing while capture or calibration
  windows are open, because background enumeration can hold the device.
- Ship only the 7×5 ChArUco board for printing and examples while remaining
  compatible with legacy 5×5 datasets.
