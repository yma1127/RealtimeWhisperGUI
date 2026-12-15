@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Run 01_SETUP.bat first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -c "import sys, pyaudiowpatch as pa, scipy, faster_whisper; print(sys.version); a=pa.PyAudio(); print(a.get_host_api_info_by_type(pa.paWASAPI)); print(*[a.get_device_info_by_index(i) for i in range(a.get_device_count())], sep=chr(10)); a.terminate()"
if errorlevel 1 (
 echo [ERROR] Audio environment check failed.
 pause
 exit /b 1
)
for %%M in (small medium large-v3 large-v3-turbo kotoba-whisper) do (
 if exist "C:\whisper\models\%%M\config.json" (echo [OK] C:\whisper\models\%%M\config.json) else (echo [MISSING] C:\whisper\models\%%M\config.json)
)
pause
