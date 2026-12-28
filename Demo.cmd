@echo off
setlocal
cd /d "%~dp0"
if not exist ".atlas\ready.json" (
  call Install.cmd
  if errorlevel 1 exit /b 1
)
call atlas.cmd demo
if errorlevel 1 (
  echo Demo did not finish.
  pause
  exit /b 1
)
echo Open the index.html in the printed directory to inspect the board.
pause
