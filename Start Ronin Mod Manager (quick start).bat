@echo off
rem Same as "Start Ronin Mod Manager.bat", but the window opens at once: the mods are not read and the playsets are not
rem checked for conflicts before it opens. The game you open reads its mods when its page loads, and a playset's conflicts
rem are worked out when you open it (or in the background), so the first look at a playset can take a few seconds.
set MODMANAGER_ACTIVITY_LOG=0
set MODMANAGER_BOOT=0
cd /d "%~dp0"
py -3 -m modmanager 2>nul || python -m modmanager
if errorlevel 1 (echo.& echo Could not start. Install Python from https://www.python.org/downloads/ and try again.& pause)
