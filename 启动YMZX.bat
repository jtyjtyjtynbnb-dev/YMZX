@echo off
setlocal
title YMZX - One-click
cd /d "%~dp0backend"

echo ============================================================
echo   YMZX - one-click local demo (SQLite)
echo ============================================================

set "PY=python"
%PY% -c "import sys" >nul 2>&1
if not errorlevel 1 goto py_ok
set "PY=py -3"
%PY% -c "import sys" >nul 2>&1
if not errorlevel 1 goto py_ok

echo [ERROR] Python not found.
echo         Install Python 3.10+ and check "Add Python to PATH".
pause
exit /b 1

:py_ok

echo [1/2] Checking Python dependencies ...
%PY% -c "import flask, sqlalchemy, requests, prometheus_flask_exporter, dotenv" >nul 2>&1
if not errorlevel 1 goto deps_ok

echo        Installing requirements-minimal.txt ...
%PY% -m pip install -q --disable-pip-version-check -r requirements-minimal.txt
%PY% -c "import flask, sqlalchemy, requests, prometheus_flask_exporter, dotenv" >nul 2>&1
if not errorlevel 1 goto deps_ok

echo.
echo [ERROR] Dependency install failed.
echo         - Check the network / proxy, or
echo         - make sure pip's config file is readable in the console code page:
echo           %APPDATA%\pip\pip.ini  ^(re-save it as ANSI/GBK, no BOM^)
echo         - Install Python 3.10+ and check "Add Python to PATH".
pause
exit /b 1

:deps_ok
echo        Dependencies OK.

%PY% -c "import socket,sys; s=socket.socket(); s.settimeout(0.5); sys.exit(0 if s.connect_ex(('127.0.0.1',8003))==0 else 1)" >nul 2>&1
if not errorlevel 1 (
  echo [2/2] Port 8003 is already in use - the demo is probably already running.
  echo       Opening http://127.0.0.1:8003/ ...
  start "" "http://127.0.0.1:8003/"
  echo       Close that program first if you want a fresh start.
  pause
  exit /b 0
)

echo [2/2] Starting http://127.0.0.1:8003/ (close this window to stop)
start "" powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8003/'"

%PY% app.py
if errorlevel 1 (
  echo.
  echo [HINT] Server exited. If port 8003 is busy, close that program and retry.
  pause
)

