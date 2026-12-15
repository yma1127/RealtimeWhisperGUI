@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Run 01_SETUP.bat first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --console --name RealtimeWhisperGUI_Debug --collect-all pyaudiowpatch --collect-all faster_whisper --collect-all ctranslate2 "realtime_whisper_gui.py"
if errorlevel 1 (
 echo [ERROR] Debug EXE build failed.
 pause
 exit /b 1
)
echo [OK] Built: "%~dp0dist\RealtimeWhisperGUI_Debug.exe"
pause
