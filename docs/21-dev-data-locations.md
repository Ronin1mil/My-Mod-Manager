# Developer notes: where the data is (nightly builds)

For whoever is testing a nightly / nightly build. Not for end users. Everything below is on the Windows PC running the app; `%USERPROFILE%\Documents` may be redirected (OneDrive), so open it from File Explorer's "Documents" rather than typing the path.

## Send these when something goes wrong
| What | Where | Why |
|---|---|---|
| Error log | `Documents\Ronin Mod Manager\RoninModManager-errors.log` | every crash, failed request and page error |
| Activity log (nightly builds only) | `Documents\Ronin Mod Manager\RoninModManager-activity.log` (and `.log.1`, the older half) | timestamps and durations of every request, scan and update step; shows what was slow or stuck |
| "Check this game" report | Settings -> Game -> Check now -> Copy report | what was found and what was looked for (install, folders, mods, launcher) |
| Game log | `Documents\Ronin Mod Manager\RoninModManager-<game>.log` (one per game, e.g. `-eu5.log`) | what the app did with that game and what the game's files looked like after Play |
| Version | bottom left of the window, e.g. `v0.9.12 · test 5097204` | which build produced the logs |

The activity log is on automatically for nightly builds. For a normal release start the app with the environment variable `MODMANAGER_ACTIVITY_LOG=1`. Format: `date time.ms [thread] > label` when a step starts, `< label N ms` when it ends.

## The app's own data
Folder: `%APPDATA%\Ronin Mod Manager\` (that is `C:\Users\<you>\AppData\Roaming\Ronin Mod Manager\`)

| Path | Contents |
|---|---|
| `settings.json` | app-wide settings |
| `custom_games.json` | games added with "Add a game (beta)" |
| `parse-cache/` | what was read from mod files (definition names), one small file per mod folder, so a restart does not read them all again and a scan loads only the mods it compares; safe to delete. Format 3 keeps a localization file's keys as one string (a `lang:key` per line); a folder of format-2 files is converted once at start-up, and the file `format` in the folder says it was done. The folder also holds `answers-<game>.json.gz` (each playset's conflict answer from the last start, filed under a hash of everything it depends on) and `fingerprint-folders.json` (the mod folders that hash covered). An older single `parse-cache.json.gz` is split into this folder once and removed. `boot-times.json` next to it holds how long each playset took last start (slowest are worked out first) |
| `<game>\playsets.json` | playsets and per-game settings (folders, colour scheme, text size, favourites), each playset's notes on its mods, the Undo/Redo steps of each playset (`history`, 30 each) and the last 10 deleted playsets (`trash`) |
| `<game>\library.json` | the mod library: tags, sources, what is new or updated |
| `<game>\backups\` | mods moved aside when uninstalled or upgraded |
| `<game>\presets\`, `<game>\logo.*` | your own presets, downloaded logo |
| `window\` | the app window's own browser profile |
| `app-backups\before-restore-<time>.zip` | what the app had saved just before a backup was restored (the newest 10); restore one of these to undo a restore |

`<game>` is `ck3`, `eu5`, `vic3`, `bannerlord`, `eu4`, `hoi4`, `stellaris`, `imperator`, or `cg-<name>` for an added game. **Settings -> App -> Save a backup** puts `settings.json`, `custom_games.json` and every game's `playsets.json`, `library.json` and `presets\*.json` in one `.zip` (backup.py). "Settings -> Erase all data" empties this whole folder (except `window`) after typing ERASE.

## The games' own files (read by the app; only the load file is written)
| Game | Documents folder | Load file written by Play | Launcher data read for Import |
|---|---|---|---|
| Crusader Kings III | `Documents\Paradox Interactive\Crusader Kings III\` | `dlc_load.json`, and after every change the launcher's playset in `launcher-v2.sqlite` (docs/16) | `launcher-v2.sqlite` |
| Victoria 3 | `Documents\Paradox Interactive\Victoria 3\` | `content_load.json` (`enabledMods`, absolute paths) | `launcher-v2.sqlite` |
| Europa Universalis V | `Documents\Paradox Interactive\Europa Universalis V\` | `dlc_load.json` (and the active playset in `playsets.json`, which is what EU5 really uses) | `playsets.json` |
| Mount & Blade II: Bannerlord | `Documents\Mount and Blade II Bannerlord\` | none (modules go on the command line) | `Configs\LauncherData.xml` |
| Europa Universalis IV, Hearts of Iron IV, Stellaris, Imperator: Rome (unverified) | `Documents\Paradox Interactive\<Europa Universalis IV, Hearts of Iron IV, Stellaris, Imperator>\` | `dlc_load.json` (`enabled_mods: ["mod/<name>.mod"]`) | `launcher-v2.sqlite` |

Local mods: `<Documents folder>\mod\<mod>\` with a `mod\<mod>.mod` stub (Paradox games); Bannerlord modules: `<install>\Modules\<ModuleId>\`.

## Shortcuts (Windows)
| What | Where |
|---|---|
| Desktop icon | `Ronin Mod Manager.lnk` on the Desktop (asked once at first start; Settings > App & updates) |
| A playset's shortcut | `<Game> - <playset>.lnk` on the Desktop (Playset settings > Desktop shortcut); it runs the app with `--game <id> --play <playset id>`, which starts the game with that playset without opening the app |
| Add to Steam | `<Steam>\userdata\<account>\config\shortcuts.vdf`, backed up next to it as `shortcuts.vdf.ronin-backup-<time>` |

## Steam
| What | Where |
|---|---|
| Installs | `<Steam library>\steamapps\common\<game>\` |
| Workshop mods | `<Steam library>\steamapps\workshop\content\<app id>\<workshop id>\` |
| App ids | CK3 `1158310`, EU5 `3450310`, VIC3 `529340`, Bannerlord `261550` |

## Nightly build download
Release page of the rolling nightly build: https://github.com/Ronin1mil/My-Mod-Manager/releases/tag/test-build

Direct files (always the newest nightly build):
- https://github.com/Ronin1mil/My-Mod-Manager/releases/download/test-build/Mod-Manager-python.pyzw (the one to use)
- https://github.com/Ronin1mil/My-Mod-Manager/releases/download/test-build/Mod-Manager-windows.exe and `Mod-Manager-Setup.exe` (unsigned; Smart App Control may block them)

Inside the app: Settings -> App & updates -> Nightly builds -> "Check for a nightly build".

## Start-up pass
Before the window opens, `serve()` runs `boot()` (server.py): for each game that was used (the last one, the one asked for with `--game`, and any with a folder in the app data folder) it reads the mod folders, loads `parse-cache.json.gz`, and works out the conflicts of every playset, printing each step to the terminal when there is one. The worker processes are started first, so Python is loaded in them while the mod folders are read. The comparing runs in one worker per real core, at most 8 (`MODMANAGER_BOOT_WORKERS=<n>` sets the number; `modmanager/bootworker.py`: started as `python -I -c ...` with the package folder or the .pyzw on `sys.path`, a pickled job on stdin, the pickled answer on stdout, progress on stderr); they only read, and the app keeps their answers as if it had worked them out itself. `MODMANAGER_BOOT_PROCS=0` checks everything in the app's own process instead. On Windows the folder listing also gives each `.txt`/`.yml` file's size and time (`scan._listed`), so the check for changed files needs no `os.stat` per file; like the checked files, they hold until the mods are read again. Before comparing, the workers list every mod folder the playsets use and hash it (`bootworker.fingerprints`: every file name, and the size and time of every `.txt`/`.yml`); they start on the folders of the last start (`fingerprint-folders.json`) at once, while the mods are still being read. A playset's hash (`bootworker.playset_fingerprint`) covers the checking code (`scan.code_stamp`: scan.py itself, the version and the cache format), the script folders, the base game and, in load order, each mod's id, folder, settings and files. A playset whose hash is in `answers-<game>.json.gz` takes that answer and is not compared; the others go to the workers, and the answers file is written again in the background. A file changed while start-up runs can only make a playset be checked again later, never keep an old answer. `MODMANAGER_BOOT=0` skips it (the window opens at once; `Start Ronin Mod Manager (quick start).bat` sets it), `MODMANAGER_PREWARM=0` also stops the background work after it. The same lines go to the activity log (prefix `boot:`) on nightly builds.

`Documents\Ronin Mod Manager\RoninModManager-<game id>.log` (one per game, always on, ~1 MB, one `.1` copy): what the app found when the game opened, every Play (playset, mods in order, the game's files before/after writing, and again after 15 s and 90 s), failures. The Windows user name is replaced by `<user>`. `MODMANAGER_FOLLOW_UP=0` turns the 15/90 s look-again off (tests).

## Start file (`launcher.py`, Windows)
Settings > App & updates > **Install on this PC** copies the running `Mod-Manager-python.pyzw` to `%LOCALAPPDATA%\Ronin Mod Manager\app\` (`MODMANAGER_APP_DIR` overrides it, tests) and writes `Ronin Mod Manager.bat` beside it (pyw, then pythonw, then py). The .bat starts the file next to it with `--update-first`. With the global setting `update_first` on (the install turns it on), `__main__` then runs the same self-updater as the Update button before the server starts (stable channel, checksum verified, test-started, rolled back on failure); if it installed a newer file the new copy is started and this one leaves. Offline or any error: the installed version just opens. Nothing outside that folder is written.
