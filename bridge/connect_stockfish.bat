@echo off
setlocal
chcp 65001 >nul 2>nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONUNBUFFERED=1
where python >nul 2>nul
if %errorlevel%==0 (
  python -u bridge2.py %*
) else (
  py -3 -u bridge2.py %*
)
if errorlevel 1 (
  echo.
  echo Bridge stopped. Check the bore URL in bridge2.py or bridge_url.txt, then run again.
  pause
)
