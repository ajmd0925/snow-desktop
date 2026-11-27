@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto missing
rem Wait for shortcut refresh before asking Explorer to launch it.
start "" /wait ".venv\Scripts\pythonw.exe" "%~dp0launch-snow-desktop.py" --ensure-shortcut
if errorlevel 1 goto fallback
if not exist "%~dp0冬日桌面.lnk" goto fallback
start "" "%~dp0冬日桌面.lnk"
if not errorlevel 1 exit /b 0
:fallback
set "PYTHONPATH=%~dp0src"
start "" ".venv\Scripts\pythonw.exe" -m snowdesktop --demo-windows
exit /b 0
:missing
echo 请先按 README 安装 Python、创建 .venv 并安装 requirements.txt。
pause
exit /b 1
