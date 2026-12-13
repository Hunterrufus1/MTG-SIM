@echo off
rem Starts mtg-sim with this console window open, to see what it's doing. Close the app window to stop it.
"%~dp0python\python.exe" -m app.bundle %*
pause
