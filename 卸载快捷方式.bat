@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" goto failed
start "" ".venv\Scripts\pythonw.exe" "%~dp0launch-snow-desktop.py" --uninstall
if errorlevel 1 goto failed
exit /b 0
:failed
echo 快捷方式窗口启动失败，请检查项目虚拟环境和文件是否完整。
pause
exit /b 1
