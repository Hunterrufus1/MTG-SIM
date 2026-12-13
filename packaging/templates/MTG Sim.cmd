@echo off
rem Starts mtg-sim in its own window. Keep this file in the mtg-sim folder.
start "" "%~dp0python\pythonw.exe" -m app.bundle %*
