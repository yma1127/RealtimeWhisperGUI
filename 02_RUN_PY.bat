@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Run 01_SETUP.bat first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" "realtime_whisper_gui.py"
if errorlevel 1 (
 echo [ERROR] Python app exited with an error.
 pause
)
