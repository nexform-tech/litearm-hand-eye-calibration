English | [简体中文](setup.zh-CN.md)

This guide installs HandEye Studio Light on an Ubuntu desktop and verifies the
environment before a calibration session.

# Setup

## Prerequisites

- Ubuntu 22.04 x86_64 desktop with network access for the first installation.
- System Python 3.10 (`/usr/bin/python3`) and `sudo` rights for apt and udev
  setup.
- A LiteArm arm and a RealSense, Orbbec, or UVC camera for live capture; the
  built-in examples need no hardware.

## 1. Install dependencies

From the project root:

```bash
bash start.sh
```

The first run calls `install.sh`, creates `~/.venvs/handeye_studio_light`,
installs the package from `pyproject.toml` with its extras, and downloads
vendor SDKs. To prepare a development environment and check it:

```bash
./install.sh --dev
./install.sh --check --dev
```

Use `./install.sh --no-system` when system libraries and device permissions
already exist, and `./install.sh --base-only` for offline data or ordinary UVC
cameras. Set `HAND_EYE_VENV` to an absolute path to choose another virtual
environment; set `PYTHON_BIN` to override the interpreter at launch.

**Do not** run the whole app with `sudo`. Run `install.sh` as a normal user; it
asks for `sudo` only for system packages and udev rules.

## 2. Build

The project is a pure-Python package defined by `pyproject.toml`; there is no
separate build step. To install it into the current environment for development:

```bash
pip install -e ".[app,dev]"
```

`pyproject.toml` pins `opencv-contrib-python-headless==4.10.0.84`; keep that
single OpenCV contrib installation. `install.sh` installs the same package with
the `app`, `hardware`, and `dev` extras.

## 3. Verify

Check libraries, board detection, and SDK interfaces without opening hardware:

```bash
./install.sh --check
```

Expected result: the check exits successfully and reports the runtime, OpenCV,
and SDK interfaces. SDK import success only proves the software interfaces load;
confirm the color stream and intrinsics source on real hardware.

Run the test suite:

```bash
./run_tests.sh
```

Expected result: all tests pass (`49 passed` with the full development
environment; optional RealSense and PDF checks skip when their tools are
absent).

## 4. Run the workbench

```bash
./run.sh
```

Use「标定准备」to load the eye-in-hand or eye-to-hand example, review detection,
solve, and export. See the [README](../README.md) for workflows and data formats.

## Troubleshooting

**The first installation fails while downloading packages**

Check network access and the Ubuntu package mirror, confirm `uname -m` reports
`x86_64`, and verify `/usr/bin/python3 --version` is 3.10.

**The camera shows a black frame**

Close other programs that use the device, replug the camera, check USB
permissions, and confirm the color resolution. For Orbbec, check for lingering
camera probe processes before reconnecting. See [AGENTS.md](../AGENTS.md).

**Tests fail with a QApplication error on a headless machine**

Run tests with `QT_QPA_PLATFORM=offscreen ./run_tests.sh`.
