@echo off
rem Starts mtg-sim in its own window. Keep this file in the mtg-sim folder.
if not exist "%~dp0python\pythonw.exe" (
  echo MTG Sim can't find its files next to this launcher:
  echo   %~dp0python\pythonw.exe
  echo.
  echo This usually means it was opened from inside the zip file. Right-click the zip file,
  echo choose "Extract All...", then open the extracted mtg-sim folder and double-click MTG Sim there.
  echo.
  pause
  exit /b 1
)
start "" "%~dp0python\pythonw.exe" -m app.bundle %*
