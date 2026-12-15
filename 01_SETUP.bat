@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
where py >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python launcher 'py' not found. Install Python 3.10 or 3.11 for Windows and enable the launcher.
  pause
  exit /b 1
)
py -3.11 --version >nul 2>&1
if not errorlevel 1 (set "PY=py -3.11") else (
  py -3.10 --version >nul 2>&1
  if not errorlevel 1 (set "PY=py -3.10") else (
    echo [ERROR] Python 3.10 or 3.11 not found.
    pause
    exit /b 1
  )
)
echo Using %PY%
%PY% -m venv ".venv"
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
echo [OK] Setup completed.
pause
exit /b 0
:fail
echo [ERROR] Setup failed.
pause
exit /b 1
