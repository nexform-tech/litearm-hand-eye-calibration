# HandEye Studio Light 安装指南

## 一键配置并启动

在 Ubuntu 桌面解压整个压缩包，进入含有 start.sh 的目录，右键选择「在终端中打开」，执行这一行。

```bash
bash start.sh
```

首次运行请保持联网。脚本会创建独立 Python 环境，下载依赖和厂商 SDK，检查 Qt、OpenCV 及标定板识别，再打开工作台。补齐系统库和配置 USB 权限时可能要求输入 sudo 密码，输入时终端不会显示字符。用普通账号运行，勿用 sudo 启动整个程序。安装完成后，如设备已连接，请重新插拔。

以后仍执行同一行命令，已配置的环境会直接启动。无需手动激活环境。默认目录是 `~/.venvs/handeye_studio_light`，请勿从其他电脑复制虚拟环境。

## 运行条件

- 验证环境为 Ubuntu 22.04 桌面、x86_64、系统 Python 3.10。其他系统和处理器未验证。首次配置需要访问 Ubuntu 软件源和 PyPI。
- 基础依赖见 pyproject.toml（核心依赖与 app、hardware、dev 可选依赖）。完整安装额外下载 pyrealsense2、pyorbbecsdk2 和 litearm-python。安装程序使用单一 OpenCV contrib 版本，请勿另装 opencv-python。
- 无硬件也能使用两套内置示例。打开「标定准备」，选择「眼在手上示例」或「眼在手外示例」，进入检测复查，再求解验证。
- 实物标定请用 docs/ChArUco_A4_7x5.pdf，A4 横向、实际大小 100% 打印。核对图案为 210 × 150 mm。
- 支持相机预览、内参标定及已有手眼数据集求解。现场手眼采集需安装 LiteArm SDK 并连接机械臂。请确保串口未被其他软件占用。连接后默认只读，零重力须单独确认。

## 常用命令

| 目的 | 在项目目录执行 |
| --- | --- |
| 只安装或修复完整环境 | `bash install.sh` |
| 只检查运行库和 SDK，不打开相机 | `bash install.sh --check` |
| 已有系统库及设备权限，跳过系统修改 | `bash install.sh --no-system` |
| 只需内置示例、已有数据或普通 UVC | `bash install.sh --base-only` |
| 检查基础环境 | `bash install.sh --check --base-only` |
| 开发测试 | `bash install.sh --dev && bash run_tests.sh` |

基础版或跳过系统配置后，start.sh 会复用已有环境。需要补齐组件时执行完整安装。系统规则文件为 `/etc/udev/rules.d/70-handeye-studio.rules`，安装程序会保留已有的同名不同内容文件。

## 常见问题

- 下载失败时先检查网络和软件源。找不到匹配的安装包时，运行 `uname -m` 和 `/usr/bin/python3 --version` 核对平台与 Python 版本，再执行完整安装。
- 相机无画面时，关闭其他占用设备的程序，重新插拔，检查 USB 权限及彩色流分辨率。SDK 检查通过只代表运行库可加载。
- 新电脑没有历史内参时，核对相机和分辨率，再读取设备支持的出厂内参、导入匹配文件或重新标定。请妥善备份 calibrations 和 captures 目录。
