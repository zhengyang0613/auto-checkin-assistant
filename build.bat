@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo .venv not found. Please run install.bat first.
  pause
  exit /b 1
)
echo Installing PyInstaller ...
".venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pyinstaller
echo Building ...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --name CheckinAssistant --icon "assets\app.ico" --add-data "checkin_assistant\resources;checkin_assistant\resources" main.py
if errorlevel 1 (
  echo PyInstaller build failed.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" scripts\trim_dist.py
echo.
echo Output: dist\CheckinAssistant\CheckinAssistant.exe
echo For the installer exe, run build_installer.bat (requires Inno Setup 7).
pause
