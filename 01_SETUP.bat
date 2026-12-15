@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto :fail
if exist ".venv\Scripts\python.exe" goto :install
where py >nul 2>&1
if errorlevel 1 goto :missing
for %%V in (3.11 3.10 3.12) do (
  py -%%V -c "import struct, venv, ensurepip; assert struct.calcsize('P') == 8" >nul 2>&1
  if not errorlevel 1 (
    set "PY=py -%%V"
    goto :create
  )
)
:missing
echo [ERROR] Compatible 64-bit Python 3.10, 3.11 or 3.12 not found.
goto :fail
:create
echo Using %PY%
%PY% -m venv ".venv"
if errorlevel 1 goto :fail
:install
".venv\Scripts\python.exe" -c "import sys, struct; assert sys.version_info[:2] in ((3,10),(3,11),(3,12)); assert struct.calcsize('P') == 8; print(sys.version)"
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -c "import tkinter, numpy, pyaudiowpatch, scipy, faster_whisper, ctranslate2, PyInstaller; print('[OK] Imports')"
if errorlevel 1 goto :fail
echo [OK] Setup completed.
pause
exit /b 0
:fail
echo [ERROR] Setup failed. Review the output above.
pause
exit /b 1
