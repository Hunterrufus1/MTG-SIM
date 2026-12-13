@echo off
rem Starts mtg-sim with this console window open, to see what it's doing. Close the app window to stop it.
if not exist "%~dp0python\python.exe" (
  echo MTG Sim can't find its files next to this launcher:
  echo   %~dp0python\python.exe
  echo.
  echo This usually means it was opened from inside the zip file. Right-click the zip file,
  echo choose "Extract All...", then open the extracted mtg-sim folder and run this file there.
  echo.
  pause
  exit /b 1
)
"%~dp0python\python.exe" -m app.bundle %*
pause
