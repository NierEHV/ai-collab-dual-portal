@echo off
setlocal
cd /d "%~dp0.."

echo [1/3] Checking Python...
where py >nul 2>nul
if %errorlevel%==0 (
  set PY_CMD=py -3
) else (
  where python >nul 2>nul
  if %errorlevel%==0 (
    set PY_CMD=python
  ) else (
    echo Python not found. Please install Python 3.11+ and enable Add Python to PATH.
    pause
    exit /b 1
  )
)

echo [2/3] Installing dependencies...
%PY_CMD% -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Failed to install dependencies.
  pause
  exit /b 1
)

echo [3/3] Starting local server...
echo Open http://127.0.0.1:8091/control in your browser
echo Human portal: http://127.0.0.1:8091/human
%PY_CMD% -m uvicorn backend.app:app --host 127.0.0.1 --port 8091
if errorlevel 1 (
  echo.
  echo Failed to start server.
  pause
  exit /b 1
)

pause
