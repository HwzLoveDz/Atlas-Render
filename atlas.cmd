@echo off
setlocal
if not exist "%~dp0.atlas\geo\Scripts\python.exe" (
   echo Run Install.cmd first.
   exit /b 1
)
"%~dp0.atlas\geo\Scripts\python.exe" -I -B -X utf8 "%~dp0install.py" --check-ready
if errorlevel 1 exit /b 1
"%~dp0.atlas\geo\Scripts\python.exe" -I -B -X utf8 -m atlas_render %*
exit /b %errorlevel%
