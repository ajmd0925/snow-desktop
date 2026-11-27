# 开发与测试 / Development and tests

[简体中文](../README.md) | [English](../README.en.md)

## 环境 / Environment

使用 Python 3.11+，建议标准 CPython 3.12。在项目根目录创建 `.venv`，使用该环境的 Python 安装 `requirements.txt`。具体命令见 README。运行时需要 Windows 或 Linux X11 桌面；自动测试使用 Qt 的离屏插件。

Use Python 3.11+ (standard CPython 3.12 recommended). Create `.venv` at the project root and install `requirements.txt` with that environment's Python. See the README for installation commands. Interactive use requires Windows or a Linux X11 desktop; automated tests use Qt's offscreen plugin.

## 结构 / Structure

| 路径 / Path | 用途 / Purpose |
| --- | --- |
| `src/snowdesktop/app.py` | 应用控制、托盘和启动参数 / Controller, tray and arguments |
| `overlay.py`, `snow.py`, `decorations.py` | 覆盖层、积雪模拟和装饰 / Overlay, snow simulation and decorations |
| `ui_panel.py`, `theme.py` | 控制面板与样式 / Control panel and styling |
| `window_tracker.py`, `platform_*.py` | 窗口跟踪与系统集成 / Window tracking and platform integration |
| `persistence.py` | JSON 布置保存 / JSON layout persistence |
| `installer_ui.py`, `icons.py` | 快捷方式管理与图标 / Shortcut management and icons |
| `assets/`, `looks/` | 公共素材和预设 / Public assets and presets |
| `tests/` | 单元测试及可选视觉检查脚本 / Unit tests and optional visual check script |

## 自动测试 / Automated tests

Windows PowerShell:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_*.py' -v
```

Linux:

```sh
QT_QPA_PLATFORM=offscreen PYTHONPATH=src .venv/bin/python -B -m unittest discover -s tests -p 'test_*.py' -v
```

测试覆盖物理、布局和图标，以及模拟的 Windows 快捷方式接口。测试使用临时目录和模拟系统接口；不需要个人便签或已保存布置。平台专用测试可能跳过。CI 在 Windows 和 Ubuntu 上运行相同的测试。

Tests cover physics, layout, icons and mocked Windows shortcut interfaces. They use temporary directories and mocked system calls; personal notes and saved layouts are unnecessary. Platform-specific tests may be skipped. CI runs the same suite on Windows and Ubuntu.

离屏通过不代表实机视觉检查通过。发布前应在目标桌面手动确认透明、鼠标穿透、托盘、窗口移动、DPI 和快捷方式。可选的 `tests/verify_ui.py` 会在当前项目的 `data/verification/` 生成图片；它不是 CI 的替代品，也不验证真实桌面的窗口层级。

Offscreen success does not validate real desktop behavior. Manually check transparency, click-through, tray, window movement, DPI and shortcuts on each target desktop. The optional `tests/verify_ui.py` writes images under this project's `data/verification/`; it does not replace CI or validate native window stacking.

## 源码打包 / Source packaging

```sh
python scripts/prepare_release.py
```

仅使用标准库，无需安装 Qt。脚本按照固定文件清单生成 `release/snow-desktop-1.0.0-source.zip`，内含文件校验清单 `SHA256SUMS.txt`，并在 ZIP 旁生成 ZIP 的 SHA-256。它不会收集 `data/`、虚拟环境、日志、快捷方式或 Git 历史。新增公开文件时同步更新脚本清单。

This standard-library-only script creates `release/snow-desktop-1.0.0-source.zip`, including `SHA256SUMS.txt`, plus a SHA-256 checksum of the ZIP alongside it. Its fixed allowlist excludes user data, virtual environments, logs, shortcuts and Git history. Update the allowlist when adding public files.

不要把个人数据、凭据或本机环境提交到仓库。安装依赖后，可离线运行应用；无需后端、数据库或云服务器。

Keep personal data, credentials and machine-specific environments out of commits. After dependencies are installed, the app runs offline without a backend, database or cloud server.
