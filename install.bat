@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found. Please install Python 3.10+ 64-bit first.
  pause
  exit /b 1
)
echo Creating virtual environment .venv ...
python -m venv .venv
if errorlevel 1 (
  echo [ERROR] Failed to create virtual environment.
  pause
  exit /b 1
)
echo Installing dependencies: PySide6, requests ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
if errorlevel 1 (
  echo [ERROR] Failed to install dependencies. Check your network and retry.
  pause
  exit /b 1
)
echo.
echo Done. Double-click run.bat to start.
pause
