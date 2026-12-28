@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
  python -I -B -X utf8 install.py %*
) else (
  py -3.11 -I -B -X utf8 install.py %*
)
if errorlevel 1 (
  echo Installation failed. See the message above.
  if "%~1"=="" pause
  exit /b 1
)
echo Atlas Render installed. Run Demo.cmd or atlas.cmd --help
exit /b 0
