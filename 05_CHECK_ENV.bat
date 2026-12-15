@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Run 01_SETUP.bat first.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -c "import sys, sounddevice as sd, faster_whisper, ctranslate2; print('Python:', sys.version); print('sounddevice:', sd.__version__); print('faster-whisper:', faster_whisper.__version__); print('ctranslate2:', ctranslate2.__version__); print('WASAPI signature:'); import inspect; print(inspect.signature(sd.WasapiSettings)); print('Host APIs:', [x['name'] for x in sd.query_hostapis()])"
for %%M in (small medium large-v3) do (
 if exist "C:\whisper\models\%%M\config.json" (echo [OK] C:\whisper\models\%%M\config.json) else (echo [MISSING] C:\whisper\models\%%M\config.json)
)
pause
