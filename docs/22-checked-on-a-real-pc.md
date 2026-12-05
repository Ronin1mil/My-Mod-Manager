# Checked on a real PC

What the four built-in games actually look like on a Windows 11 PC with all of them installed from Steam (library on `G:\SteamLibrary`, Documents not redirected), read in October 2026, and what was changed because of it. Paths use `<user>` for the Windows user name. Nothing on that PC was changed by the checks: the launcher databases were read from copies.

## Summary
| Game | Version | Play | What changed |
|---|---|---|---|
| Crusader Kings III | 1.20.1.2 | **confirmed** (`verified=True`) | Play starts `binaries/ck3.exe` directly instead of going through Steam |
| Europa Universalis V | 1.4.5 | **confirmed** (`verified=True`) | Version read from the game's `debug.log` |
| Victoria 3 | 1.14.5 | **not yet confirmed** | Load file format fixed; Play starts `binaries/victoria3.exe` directly |
| Bannerlord | 1.5.6 | **not yet confirmed** | New playsets also start with `BirthAndDeath` and `NavalDLC` |

## Where things are
| | CK3 | EU5 | VIC3 | Bannerlord |
|---|---|---|---|---|
| User folder | `Documents\Paradox Interactive\Crusader Kings III` | `Documents\Paradox Interactive\Europa Universalis V` | `Documents\Paradox Interactive\Victoria 3` | `Documents\Mount and Blade II Bannerlord` (only `Game Saves`) |
| Load file | `dlc_load.json` | `dlc_load.json` + `playsets.json` | `content_load.json` | none (command line) |
| Workshop | `steamapps\workshop\content\1158310` | `...\3450310` | `...\529340` | `...\261550` |
| Launcher database | `launcher-v2.sqlite` | none (`playsets.json` is the list) | `launcher-v2.sqlite` | `Configs\LauncherData.xml` **not present** |
| `launcher\launcher-settings.json` | yes (`exePath ../binaries/ck3.exe`, `exeArgs -gdpr-compliant`) | **no `launcher` folder** | yes (`exePath ../binaries/victoria3.exe`) | n/a |

## After this page was written
0.9.14 (CK3): the Paradox launcher overwrote `dlc_load.json` when CK3 was started from Steam, so a mod added only in the app (Divine Intervention Cheat Menu) was missing; the app now also writes the launcher's playset (docs/16). Confirmed on a real PC.

## Victoria 3: the load file was written in the wrong format
The app wrote `{"enabled_mods": ["mod/ugc_<id>.mod", ...]}` like CK3. The file the Paradox launcher writes is different:

```json
{"enabledMods": [{"path": "G:\\SteamLibrary\\steamapps\\workshop\\content\\529340\\3385002128"},
                 {"path": "C:\\Users\\<user>\\Documents\\Paradox Interactive\\Victoria 3\\mod\\cheat_menu_quiet"}],
 "disabledDLC": [], "enabledUGC": []}
```

Local mods are bare folders in `mod/` with a `.metadata/metadata.json`; there are no `.mod` files at all, and the launcher database leaves `gameRegistryId` empty for every mod. The app's own game log showed this as `content_load.json: ... ? mods enabled`. So the old format was never read by the game: Play in the app had no effect on Victoria 3.

Fix: a new `load_style="enabled_paths"`. The app writes `enabledMods` with each mod's absolute folder in Windows form, keeps `enabledUGC`, `disabledDLC` and any other key, writes no stubs and saves the old file as `content_load.json.bak`.

## CK3 and Victoria 3: the Paradox launcher replaced the load file
Play used to open `steam://run/<app id>`. For these two games Steam opens the Paradox launcher, and when you press Play there the launcher writes the load file from **its own** active playset. On the PC, `dlc_load.json` and `launcher-v2.sqlite` were rewritten in the same second (12:24:42 / 12:24:44), as were `content_load.json` and the launcher cache for Victoria 3, so whatever the app had written was replaced.

Fix: when the install has `launcher/launcher-settings.json` with an `exePath` (resolved inside the install only), Play starts that exe directly with its `exeArgs` (`-gdpr-compliant`) followed by the playset's launch arguments, the way the launcher itself starts the game. A `--game-exe` set by you still wins; a game without that file still goes through Steam. Settings > Problems and the game log say which way Play goes.

**CK3 confirmed:** Play on a 20-mod playset started `ck3.exe -gdpr-compliant` directly; the game mounted exactly those 20 mods, and `launcher-v2.sqlite` was not touched. **Victoria 3, to confirm:** press Play on a playset in the app. The game should start without the Paradox launcher window, and its main menu's mod list (or `logs/debug.log`) should show the playset's mods. Steam must be running.

### Victoria 3 handed itself back to the launcher
The first direct start of `victoria3.exe` loaded for about 8 seconds, then Steam's `console_log.txt` shows `ExecCommandLine: "steam.exe" -- steam://run/529340`, Steam ran `launcher\dowser.exe`, and the Paradox launcher opened and wrote its own 50-mod playset into `content_load.json`. The app had started the game only once, directly. The difference from CK3: CK3's `binaries` folder has a `steam_appid.txt` (`1158310`), Victoria 3's has none, so the Steam library in the game decided it had not been started by Steam and asked Steam to start it again. Steam's way of starting a game sets the `SteamAppId` environment variable, which the Steam library accepts in place of that file, so Play now sets `SteamAppId` and `SteamGameId` to the game's app id when it starts an exe. Nothing is written into the game folder.

### Found: the test suite started Victoria 3 through Steam
The launcher kept reappearing even when nobody pressed Play. Steam's `console_log.txt` showed `steam://run/529340` requests from 23:26 on, nearly always in pairs about 14 seconds apart. A process watcher caught the sender: `python -m unittest discover`. A few tests press Play on a fake Victoria 3 (the default game of the test helpers) without replacing `webbrowser.open`, so on a PC with Steam every test run sent the real link and Steam opened the real launcher, which then wrote its playset into `content_load.json`. On CI (Linux, no Steam) the link went nowhere, which is why nobody noticed. `tests/__init__.py` now replaces `webbrowser.open` for the whole suite, `test_server` no longer replaces it for good, and a test checks that the guard is in place.

This also means the two requests at 23:39:26 and 23:39:40, read above as Victoria 3 handing itself back to Steam, most likely came from a test run as well. Setting `SteamAppId` is kept (Steam sets the same variable when it starts a game, so it is harmless), but it is not proven to be needed. **Victoria 3 Play still needs one clean test** with no test suite running.

## Saves per playset
The point of the app for the person whose PC this is: Prince of Darkness (CK3) showed every save of every other playset, because every playset shared the game's `save games` folder (159 files for CK3, 18 for VIC3, 30 for EU5, all real folders, none synced by Steam Cloud). Now every playset has its own save folder except one per game that keeps the existing saves: `default` (CK3), `Default` (VIC3) and `Historic World Empires 500 BC` (EU5), set with the new *Keep the game's saves with this playset only* action. Two bugs were found on the way: the first switch renamed the real folder to `save games (original backup)` and the next shared start made a new empty `save games`, and switching back never happened on Windows (the junction target came back as `\\?\C:\...`). **Confirmed for CK3:** Prince of Darkness started with an empty save list, `save games` pointed at its own folder and all 159 files waited in `save games (shared)`. **To confirm:** `default` shows them all again; VIC3 and EU5.

## Europa Universalis V: confirmed
At 23:16:10 the app made "Initial playset" the active one in `playsets.json`. At 23:16:15 the game's `logs/debug.log` said `Switching to playset index 1, Name: Initial playset` and listed the same 17 mods, in order. Loading mods was also confirmed by playing.

EU5 has no `launcher` folder, so the version showed as "unknown". The game writes it into `logs/debug.log` (`... matched game version 1.4.5`), so that is now the fallback for any Paradox game without `launcher-settings.json`. It is only there after the game has started once with a mod.

## Bannerlord
- Version `v1.5.6` from `Modules/Native/SubModule.xml`: read correctly.
- Installed official modules and their dependencies (from each `SubModule.xml`): `Native`; `SandBoxCore` → Native; `BirthAndDeath`, `CustomBattle`, `SandBox` (id `Sandbox`) → Native, SandBoxCore; `StoryMode` → … Sandbox; `NavalDLC` → … StoryMode; `Multiplayer`. A new playset now starts with all installed ones except Multiplayer, in that order.
- `Configs/LauncherData.xml` does not exist, so Import has nothing to offer; that is expected, not an error.
- Play starts `bin/Win64_Shipping_Client/Bannerlord.exe` directly (the game log used to say "Steam" here, which was wrong; it now says "the game executable"). **To confirm:** make a playset, press Play, check the modules in game.

## Workers & Resources: Soviet Republic
- Found by auto-detection in `C:\Program Files (x86)\Steam\steamapps\common\SovietRepublic` (marker `media_soviet/shaders_d3d11`). User folder: `<install>/media_soviet`. Play via: Steam (`steam://run/784150`).
- A first start wrote files only inside the install (`media_soviet/config.ini`, `log.html`). Nothing new in Documents or AppData.
- No Workshop items subscribed yet, so there was no `workshop/content/784150` folder and 0 mods. **To confirm:** subscribe to a mod and add one local mod to `workshop_wip`, Rescan, check names; make a playset with the local mod off, press Play, check that the mod is missing in game and its folder is in `workshop_wip_ronin_off`.

## Launcher import (CK3, Victoria 3)
The reader returned all 12 CK3 and 15 Victoria 3 playsets from copies of the real `launcher-v2.sqlite`. `dirPath` is stored with doubled backslashes; matching normalises it, so folders still match. One CK3 display name contains a non-UTF-8 byte and shows `?` in that spot.

## Tests on this PC
On a PC with the games installed, 12 tests in `test_detect.py` and `test_multigame.py` (Logos) fail before and after these changes: they expect "no game found" or "no logo" and find the real Steam install and Steam's logo cache. They are meant for a machine without the games, like CI.
