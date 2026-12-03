@echo off
rem Same as "Start Ronin Mod Manager.bat", but also writes the activity log with the time every slow step took:
rem Documents\Ronin Mod Manager\RoninModManager-activity.log (operation names, counts and timings only, never mod contents).
set MODMANAGER_ACTIVITY_LOG=1
cd /d "%~dp0"
py -3 -m modmanager 2>nul || python -m modmanager
if errorlevel 1 (echo.& echo Could not start. Install Python from https://www.python.org/downloads/ and try again.& pause)
