@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo .venv not found. Please run install.bat first.
  pause
  exit /b 1
)
echo Installing PyInstaller ...
".venv\Scripts\python.exe" -m pip install pyinstaller
echo Building ...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --name CheckinAssistant --add-data "checkin_assistant\resources;checkin_assistant\resources" main.py
echo.
echo Output: dist\CheckinAssistant\CheckinAssistant.exe
pause
