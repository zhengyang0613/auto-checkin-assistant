@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo .venv not found. Please run install.bat first.
  pause
  exit /b 1
)
echo === Step 1/3: PyInstaller build ===
".venv\Scripts\python.exe" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pyinstaller
".venv\Scripts\pyinstaller.exe" --noconfirm --clean --windowed --name CheckinAssistant --icon "assets\app.ico" --add-data "checkin_assistant\resources;checkin_assistant\resources" main.py
if errorlevel 1 (
  echo PyInstaller build failed.
  pause
  exit /b 1
)
echo === Step 2/3: Trim unused resources ===
".venv\Scripts\python.exe" scripts\trim_dist.py
echo === Step 3/3: Inno Setup installer ===
set "ISCC=%ISCC%"
if "%ISCC%"=="" if exist "D://toolcache//InnoSetup//ISCC.exe" set "ISCC=D://toolcache//InnoSetup//ISCC.exe"
if "%ISCC%"=="" if exist "%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 7\ISCC.exe"
if "%ISCC%"=="" if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if "%ISCC%"=="" set "ISCC=ISCC.exe"
echo Using ISCC: %ISCC%
"%ISCC%" installer.iss
if errorlevel 1 (
  echo Inno Setup build failed. Install Inno Setup 7 and set ISCC to its ISCC.exe path.
  pause
  exit /b 1
)
echo.
echo Output: release\CheckinAssistant-V1.2-Windows-x64-Setup.exe
pause
