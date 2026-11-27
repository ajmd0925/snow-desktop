# Snow Desktop · 下雪桌面

[简体中文](README.md) | **English**

Bring winter to your real desktop: falling snow, snow-covered window ledges, snowmen you can build, festive lights and a little snowplow that moves snow and snowballs.

**Python 3.11+ · PySide6 / Qt · Local desktop app · MIT**

This is a native transparent desktop overlay, not a website or wallpaper. After installation, it needs no network connection, registration, API key or server. Downloading Python dependencies initially requires internet access. **The application UI is currently in Simplified Chinese.**

## Features

- Adjustable snowfall, wind and foreground snow; adaptive animation by default, with an optional steady-snow mode.
- Snow accumulates on real window ledges. Move a window to carry its snow; shake, shrink or close it to drop snow.
- Enter decoration mode to collect snow with a left-button drag, roll snowballs and stack snowmen with hats, scarves and other accessories.
- Place trees, ornaments and lights with configurable bulbs, colors and animations. Bind decorations and light strings to windows.
- Let the snowplow patrol automatically or drag it to push snow and snowballs.
- Save and restore layouts, including the two bundled winter presets.
- Open two editable sticky notes whose text is saved locally.
- Mouse input passes through by default. Enable decoration mode from the panel or tray; press Esc to restore click-through behavior.

See the [user guide](docs/USAGE.en.md) and [development guide](docs/DEVELOPMENT.md).

## Platforms and limitations

| Platform | Current implementation |
| --- | --- |
| Windows | Win32 / DWM tracking, transparent overlay and shortcuts are implemented; actual desktop, taskbar icon and DPI behavior still require hands-on validation |
| Linux X11 | EWMH window tracking; requires an active X11 desktop, transparency compositor and system tray |
| Linux Wayland | Global window tracking is not supported |
| macOS | No platform window-tracking implementation; currently unsupported |

The app covers the primary display only. Multi-monitor and mixed-DPI setups are not fully supported. Clipping simulates application content covering decorations; it is **not actual operating-system stacking order**. Rounded corners and unusual windows may be approximated. Exclusive fullscreen games, secure desktops and some topmost windows can cover the overlay.

Offscreen tests do not establish real-desktop visual, tray or window-interaction correctness. Performance depends on resolution, decoration count and hardware; steady-snow mode can increase CPU usage.

## Install on Windows

1. Choose **Code → Download ZIP** in the repository and extract it, or clone the source. Do not run inside the ZIP.
2. Install standard 64-bit CPython. Python 3.12 is the suggested setup; the source needs Python 3.11+ and compatible dependency wheels.
3. Open PowerShell in the extracted project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Replace `-3.12` if using another supported version. You do not need to activate the environment or change PowerShell's execution policy.

4. Double-click `run-preview.bat`. It attempts to create or refresh the project's shortcut, desktop shortcut and Start menu shortcut named **冬日桌面**, then opens the app.
5. Use a shortcut next time. Keep the project folder and `.venv` in place; shortcuts depend on them.

**This is a source release, not a standalone installer or Python-free executable.** Each user installs and runs a local copy. There is no shared service or account system.

Run `安装到桌面.bat` to manage shortcut installation separately, or `卸载快捷方式.bat` to remove shortcuts. These manage links only; they do not copy the app or remove your layouts and notes.

### Troubleshooting startup

Run from the project folder to see errors:

```powershell
$env:PYTHONPATH = "$PWD\src"
.\.venv\Scripts\python.exe -m snowdesktop --demo-windows
```

For missing dependencies, repeat the install command with the same environment's Python. Do not copy another computer's `.venv`. After moving the source or replacing/removing its Python installation, recreate the environment and refresh the shortcuts.

## Install on Linux X11

Use a terminal within your normal X11 desktop session. Install Python 3.11+ with venv support, then run:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
bash run-preview.sh
```

A system tray and transparency compositor are needed, such as your desktop's compositor or picom. Avoid conflicting simultaneous compositors. Qt's xcb plugin also requires your distribution's X11/xcb system libraries; package names vary.

The launcher uses your desktop session's `DISPLAY`. Do not copy a fixed display number from a development environment. If X11 cannot be reached, the app prints an error and exits; do not run it as root to work around that.

To open the two editable notes:

```sh
bash run-preview.sh --demo-windows
```

## Exit and shutdown behavior

- Click the tray snowflake to open the panel. The panel's `—` button hides the panel rather than exiting.
- Choose **退出** (Exit) in the panel or tray to stop the app. **Esc only leaves decoration mode.** Ctrl+C is also available when running in a terminal.
- Logging out, shutting down or exiting stops the snow. Start the app again after booting; it does not install an automatic startup task.
- A normal exit saves the layout. Sudden power loss can lose changes since the latest autosave. Saves contain decorations and settings, not the entire snow simulation.

## Where data is saved

All app data is in the project's `data/` folder. It is not uploaded to the cloud, and the app does not change your wallpaper.

| Content | Location |
| --- | --- |
| Automatic layout save | `data/autosave.json`, approximately every 45 seconds and on normal exit |
| Named layouts | `data/<layout-name>.json` |
| The two notes | `data/notes/note-1.txt` and `data/notes/note-2.txt` |
| Public bundled presets | `looks/`, separate from personal saves |
| Windows shortcuts | Project root, current user's desktop and Start menu, named `冬日桌面.lnk` |

To back up, exit normally and copy `data/` elsewhere. Keep it when upgrading source files. A new download does not automatically include your old layouts. Window IDs may become invalid across platforms or after windows close; decorations keep their positions and detach from missing windows.

The repository and source bundle exclude personal notes, autosaves, generated test images, virtual environments and machine-specific shortcuts. Never publish your own `data/` folder.

## Uninstall

1. Exit from the tray or panel.
2. On Windows, run `卸载快捷方式.bat` and confirm shortcut removal in its management window.
3. Back up `data/` first if you want to retain layouts or notes.
4. Delete the project folder to remove its source, environment and data.

The app provides source and shortcut management; it does not register itself in Windows' Installed apps list.

## License and artwork

Source code is distributed under the [MIT License](LICENSE), copyright `ajmd0925`. Dependencies and system components retain their respective licenses.

Icons and decorations use vector paths, geometry and gradients; see [artwork notes](assets/ORIGINAL-ART.md). Fonts come from the operating system and are not redistributed. This project is not affiliated with, authorized by, partnered with or endorsed by Christmas: Deck the Desktop, GoToIX or Mike Fifield.
