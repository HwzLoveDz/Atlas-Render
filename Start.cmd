@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  python -I -B -X utf8 studio.py
) else (
  py -3.11 -I -B -X utf8 studio.py
)
if errorlevel 1 (
  echo Atlas Render needs 64-bit Python 3.11 with Tcl/Tk. See README.md.
  pause
  exit /b 1
)
exit /b 0
