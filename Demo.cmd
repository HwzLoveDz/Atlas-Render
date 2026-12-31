@echo off
setlocal
cd /d "%~dp0"
if not exist "docs\gallery.html" (
  echo Extract the full Atlas Render archive before opening the gallery.
  pause
  exit /b 1
)
start "" "docs\gallery.html"
exit /b %errorlevel%
