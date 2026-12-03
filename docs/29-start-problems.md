# The app window opens but says "can't reach this page"

Written from a real case on 2026-11-15 (Windows 11, app started from the desktop shortcut). Paths use `<user>` for the
Windows user name.

## What you see
The app's own window (an Edge "app" window, title bar with no tabs) opens, but instead of the app it shows Microsoft's
"can't reach this page" error for `127.0.0.1`. The window itself looks right; the part that answers it (the back end) is not
running, or has already stopped.

## Cause 1: the shortcut points at a folder that is gone
`Ronin Mod Manager.lnk` runs `pythonw.exe -m modmanager` with a **Start in** folder. `-m modmanager` only works when it is
started in the folder that holds the `modmanager` package. If that folder was moved, renamed or deleted, Python answers
"No module named modmanager", and because `pythonw` has no console nothing is shown and no error log is written.

Check (PowerShell):
```powershell
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:USERPROFILE\Desktop\Ronin Mod Manager.lnk")
$s.TargetPath; $s.Arguments; $s.WorkingDirectory; Test-Path $s.WorkingDirectory
```
`False` on the last line is this problem.

Fix: right-click the shortcut > Properties > **Start in**, set it to the folder that contains `modmanager`, OK. Or from
PowerShell, set `$s.WorkingDirectory` to that folder and run `$s.Save()`. Or, once the app is running another way (for
example `Start Ronin Mod Manager.bat` in the app folder), use the desktop icon card in Settings (**Make it again**), which
points the shortcut at that copy.

To see the real error, run the same command by hand from the folder (`python -m modmanager`, not `pythonw`).

## Cause 2: a stale app window stays open
The app window belongs to Edge, not to the app, so closing the app does not always close the window (and a window left from
before a crash or a move stays too). A new start then hands its page to that old window, which is still showing the old
error and never reloads. The app waits for a page to say it is open; with none after 240 seconds (`watch_window` in
`server.py`, `grace=240`) it ends itself, so the window now has nothing behind it either.

Fix: close **every** Ronin Mod Manager window (also from the taskbar), then start it again. To find leftovers:
```powershell
Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" |
  Where-Object { $_.CommandLine -like "*Ronin Mod Manager\window*" } | Select-Object ProcessId, CreationDate
```
Those are the app windows (they use their own browser profile folder, `%APPDATA%\Ronin Mod Manager\window`); ending them does
not touch your normal Edge.

## Other things to rule out
- **Port in use.** The app listens on `127.0.0.1:8765`. `netstat -ano | findstr :8765` shows who has it. Start with
  `--port 8766` to try another.
- **Wrong Python.** The shortcut names one Python (`...\Python312\pythonw.exe`); `py -3` may be a different one. Run
  `python -m modmanager --version` with the one the shortcut uses.
- **The start takes a while.** The app reads every game's mods and checks playsets before it opens the window (about 35 s
  with a large library). A window that is still empty after that is not this.
- **The error log.** `Documents\Ronin Mod Manager\RoninModManager-errors.log` records start-up failures (`[startup]`), but
  only once Python has started the app: Cause 1 never reaches it.

## Not the same thing
`[game sync] TypeError: cannot use 'dict' as a dict key` entries in that log (Victoria 3, `launchersync.py`) are the
launcher sync failing, not the start. The app still opens.
